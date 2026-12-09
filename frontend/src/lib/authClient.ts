/**
 * Centralized authentication helpers, CSRF cookie reader, same-origin API guard,
 * auth/error classification, and temporary Phase 2A.2 legacy header compatibility.
 */

export interface VerifiedUserProfile {
  id: string;
  employeeId?: string;
  fullName: string;
  email: string;
  roleCode: string;
  departmentId?: string | null;
  organizationId?: string | null;
  isGlobalAdmin?: boolean;
  modulesEnabled?: string[];
  defaultDashboard?: string;
  profilePhoto?: string | null;
  trackingEnabled?: boolean;
  permissions?: Record<string, unknown>;
}

export type AuthFailureKind =
  | "unauthenticated"
  | "csrf_failure"
  | "permission_denied"
  | "rate_limited"
  | "server_error"
  | "unknown";

const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

const SESSION_AUTH_FAILURE_PHRASES = [
  "authentication credentials were not provided",
  "session is no longer valid",
  "account is disabled",
  "organization is inactive",
  "vendor account is not active",
  "no user id provided",
];

let currentVerifiedProfile: VerifiedUserProfile | null = null;
let sessionExpiredListeners: Array<() => void> = [];
let sessionExpiredPending = false;

export function setVerifiedProfile(profile: VerifiedUserProfile | null): void {
  currentVerifiedProfile = profile;
  if (profile) {
    sessionExpiredPending = false;
  }
}

export function getVerifiedProfile(): VerifiedUserProfile | null {
  return currentVerifiedProfile;
}

/**
 * Return only the explicitly authorized Global Superadmin tenant-context header.
 * Employee identity and role remain session-derived and are never sent by the client.
 */
export function getLegacyCompatibilityHeaders(): Record<string, string> {
  if (!currentVerifiedProfile?.isGlobalAdmin) {
    return {};
  }
  let orgId = "null";
  if (
    currentVerifiedProfile.isGlobalAdmin &&
    typeof sessionStorage !== "undefined"
  ) {
    const selectedOrgId = sessionStorage.getItem("organizationId");
    if (selectedOrgId && selectedOrgId !== "undefined") {
      orgId = selectedOrgId;
    }
  }
  return orgId && orgId !== "null"
    ? { "X-Organization-Id": orgId }
    : {};
}

/** CRM and Inventory use the session for identity and only accept a tenant selection. */
export function setTenantApiHeaders(pathname: string, headers: Headers): boolean {
  if (!/^\/api\/(crm|inventory)\//.test(pathname)) return false;
  const { "X-Organization-Id": organizationId } = getLegacyCompatibilityHeaders();
  headers.delete("X-User-Id");
  headers.delete("X-User-Role");
  headers.delete("X-Organization-Id");
  if (organizationId) headers.set("X-Organization-Id", organizationId);
  return true;
}

const GLOBAL_ORGANIZATION_MODULES = "fieldsense_global_organization_modules";

export function selectGlobalOrganization(organizationId: string | null, modules: string[] = []): boolean {
  if (!currentVerifiedProfile?.isGlobalAdmin || typeof sessionStorage === "undefined") return false;
  sessionStorage.setItem("organizationId", organizationId || "null");
  if (organizationId) {
    sessionStorage.setItem(GLOBAL_ORGANIZATION_MODULES, JSON.stringify({
      userId: currentVerifiedProfile.id, organizationId, modules,
    }));
  } else {
    sessionStorage.removeItem(GLOBAL_ORGANIZATION_MODULES);
  }
  return true;
}

function selectedOrganizationModules(profile: VerifiedUserProfile, organizationId: string): string[] {
  if (profile.isGlobalAdmin && organizationId !== "null") {
    try {
      const selection = JSON.parse(sessionStorage.getItem(GLOBAL_ORGANIZATION_MODULES) || "null");
      if (selection?.userId === profile.id && selection.organizationId === organizationId && Array.isArray(selection.modules)) {
        return selection.modules.filter((module: unknown) => typeof module === "string");
      }
    } catch {
      sessionStorage.removeItem(GLOBAL_ORGANIZATION_MODULES);
    }
  }
  return profile.modulesEnabled || [];
}

export function syncUiProfileToSessionStorage(profile: VerifiedUserProfile): void {
  if (typeof sessionStorage === "undefined") return;
  const existingOrgId = sessionStorage.getItem("organizationId");
  const orgIdToStore =
    profile.isGlobalAdmin &&
    existingOrgId &&
    existingOrgId !== "null" &&
    existingOrgId !== "undefined"
      ? existingOrgId
      : profile.organizationId || "null";
  sessionStorage.setItem("userRole", profile.roleCode || "");
  sessionStorage.setItem("userName", profile.fullName || "User");
  sessionStorage.setItem("employeeId", profile.employeeId || profile.id || "");
  sessionStorage.setItem("userId", profile.id || "");
  sessionStorage.setItem("organizationId", orgIdToStore);
  sessionStorage.setItem("isGlobalAdmin", profile.isGlobalAdmin ? "true" : "false");
  sessionStorage.setItem("modulesEnabled", JSON.stringify(selectedOrganizationModules(profile, orgIdToStore)));
  sessionStorage.setItem("permissions", JSON.stringify(profile.permissions || {}));
  sessionStorage.setItem("trackingEnabled", profile.trackingEnabled ? "true" : "false");
  sessionStorage.setItem("defaultDashboard", profile.defaultDashboard || "");
}

export function clearAuthSessionStorage(): void {
  if (typeof sessionStorage === "undefined") return;
  const authKeys = [
    "userRole",
    "userName",
    "employeeId",
    "userId",
    "organizationId",
    GLOBAL_ORGANIZATION_MODULES,
    "isGlobalAdmin",
    "modulesEnabled",
    "permissions",
    "trackingEnabled",
    "defaultDashboard",
    "isAdminLoggedIn",
  ];
  authKeys.forEach((key) => sessionStorage.removeItem(key));
}

export function isSameOriginApiRequest(url: string, currentOrigin?: string): boolean {
  if (!url || typeof url !== "string") return false;
  if (url.startsWith("/api/")) return true;
  const origin =
    currentOrigin || (typeof window !== "undefined" ? window.location.origin : "");
  if (!origin) return false;
  try {
    const parsed = new URL(url, origin);
    return parsed.origin === origin && parsed.pathname.startsWith("/api/");
  } catch {
    return false;
  }
}

export function isAuthEndpoint(url: string): boolean {
  if (!url) return false;
  return (
    url.includes("/api/auth/login/") ||
    url.includes("/api/auth/csrf/") ||
    url.includes("/api/auth/logout/") ||
    url.includes("/api/auth/me/")
  );
}

export function isUnsafeHttpMethod(method?: string): boolean {
  return UNSAFE_METHODS.has((method || "GET").toUpperCase());
}

export function getCsrfTokenFromCookie(cookieSource?: string): string {
  const cookies =
    cookieSource !== undefined
      ? cookieSource
      : typeof document !== "undefined"
      ? document.cookie
      : "";
  if (!cookies) return "";
  const parts = cookies.split(";");
  for (const part of parts) {
    const [rawName, ...rest] = part.trim().split("=");
    if (rawName === "csrftoken") {
      return decodeURIComponent(rest.join("="));
    }
  }
  return "";
}

export function classifyAuthResponse(
  status: number,
  detailOrError?: string,
  requestUrl?: string
): AuthFailureKind {
  const msg = (detailOrError || "").toLowerCase();

  if (status === 429) return "rate_limited";
  if (status >= 500) return "server_error";
  if (status === 401) return "unauthenticated";

  if (status === 403) {
    if (msg.includes("csrf")) {
      return "csrf_failure";
    }
    if (requestUrl && requestUrl.includes("/api/auth/me/")) {
      return "unauthenticated";
    }
    if (SESSION_AUTH_FAILURE_PHRASES.some((phrase) => msg.includes(phrase))) {
      return "unauthenticated";
    }
    return "permission_denied";
  }

  return "unknown";
}

export function onSessionExpired(listener: () => void): () => void {
  sessionExpiredListeners.push(listener);
  return () => {
    sessionExpiredListeners = sessionExpiredListeners.filter((l) => l !== listener);
  };
}

export function notifySessionExpired(): void {
  if (sessionExpiredPending) return;
  sessionExpiredPending = true;
  currentVerifiedProfile = null;
  clearAuthSessionStorage();
  sessionExpiredListeners.forEach((listener) => {
    try {
      listener();
    } catch {
      // Ignore listener errors
    }
  });
}

export async function bootstrapCsrfToken(): Promise<string> {
  const res = await fetch("/api/auth/csrf/", {
    method: "GET",
    credentials: "include",
  });
  let token = "";
  try {
    const data = await res.json();
    if (data?.csrfToken) {
      token = data.csrfToken;
    }
  } catch {
    // Fall back to cookie
  }
  return token || getCsrfTokenFromCookie();
}
