import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { unlinkSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { tmpdir } from "node:os";
import { join } from "node:path";

const tmpOut = join(tmpdir(), `authClient.test.${Date.now()}.mjs`);
buildSync({
  entryPoints: [new URL("./authClient.ts", import.meta.url).pathname],
  bundle: true,
  format: "esm",
  platform: "node",
  outfile: tmpOut,
});

const {
  setVerifiedProfile,
  selectGlobalOrganization,
  syncUiProfileToSessionStorage,
  getVerifiedProfile,
  getLegacyCompatibilityHeaders,
  setTenantApiHeaders,
  isSameOriginApiRequest,
  isAuthEndpoint,
  isUnsafeHttpMethod,
  getCsrfTokenFromCookie,
  classifyAuthResponse,
  onSessionExpired,
  notifySessionExpired,
} = await import(pathToFileURL(tmpOut).href);

try {
  unlinkSync(tmpOut);
} catch {
  // ignore cleanup error
}

describe("authClient helpers", () => {
  it("prevents CSRF/credential leakage to external origins", () => {
    const origin = "https://fieldsense.vibecopilot.ai";
    assert.equal(isSameOriginApiRequest("/api/auth/login/", origin), true);
    assert.equal(isSameOriginApiRequest("https://fieldsense.vibecopilot.ai/api/ops/attendance/", origin), true);
    assert.equal(isSameOriginApiRequest("https://nominatim.openstreetmap.org/reverse?format=json", origin), false);
    assert.equal(isSameOriginApiRequest("https://evil.example.com/api/auth/login/", origin), false);
    assert.equal(isSameOriginApiRequest("/static/logo.png", origin), false);
  });

  it("identifies auth endpoints and unsafe HTTP methods", () => {
    assert.equal(isAuthEndpoint("/api/auth/login/"), true);
    assert.equal(isAuthEndpoint("/api/auth/csrf/"), true);
    assert.equal(isAuthEndpoint("/api/auth/logout/"), true);
    assert.equal(isAuthEndpoint("/api/auth/me/"), true);
    assert.equal(isAuthEndpoint("/api/ops/attendance/"), false);

    assert.equal(isUnsafeHttpMethod("POST"), true);
    assert.equal(isUnsafeHttpMethod("patch"), true);
    assert.equal(isUnsafeHttpMethod("DELETE"), true);
    assert.equal(isUnsafeHttpMethod("GET"), false);
  });

  it("reads rotated CSRF tokens dynamically from cookie", () => {
    assert.equal(getCsrfTokenFromCookie("sessionid=abc; csrftoken=tok_1"), "tok_1");
    assert.equal(getCsrfTokenFromCookie("csrftoken=tok_2_rotated; Path=/"), "tok_2_rotated");
    assert.equal(getCsrfTokenFromCookie("sessionid=abc"), "");
  });

  it("distinguishes session expiry, CSRF failure, rate limit, and permission denial", () => {
    assert.equal(classifyAuthResponse(401, "Invalid credentials", "/api/ops/attendance/"), "unauthenticated");
    assert.equal(classifyAuthResponse(403, "Authentication credentials were not provided.", "/api/ops/attendance/"), "unauthenticated");
    assert.equal(classifyAuthResponse(403, "Session is no longer valid.", "/api/ops/tracking-entries/"), "unauthenticated");
    assert.equal(classifyAuthResponse(403, "Forbidden", "/api/auth/me/"), "unauthenticated");
    assert.equal(classifyAuthResponse(403, "CSRF Failed: CSRF token missing.", "/api/auth/login/"), "csrf_failure");
    assert.equal(classifyAuthResponse(403, "You do not have permission to perform this action.", "/api/ops/regularization-requests/"), "permission_denied");
    assert.equal(classifyAuthResponse(429, "Too many login attempts", "/api/auth/login/"), "rate_limited");
    assert.equal(classifyAuthResponse(502, "Bad Gateway", "/api/ops/attendance/"), "server_error");
  });

  it("derives only Global Superadmin tenant context from the verified profile", () => {
    setVerifiedProfile(null);
    assert.deepEqual(getLegacyCompatibilityHeaders(), {});

    setVerifiedProfile({
      id: "emp-uuid-1",
      employeeId: "EMP0001",
      fullName: "Alice",
      email: "alice@test.com",
      roleCode: "EMPLOYEE",
      organizationId: "org-1",
    });
    assert.equal(getVerifiedProfile()?.id, "emp-uuid-1");
    assert.deepEqual(getLegacyCompatibilityHeaders(), {});
  });

  it("uses the verified tenant without identity headers for CRM and Inventory", () => {
    setVerifiedProfile({ id: "employee", roleCode: "EMPLOYEE", organizationId: "verified-tenant" });
    const headers = new Headers({
      "X-User-Id": "caller-supplied-id",
      "X-User-Role": "ADMIN",
      "X-Organization-Id": "caller-supplied-tenant",
    });
    assert.equal(setTenantApiHeaders("/api/crm/sales-executives/", headers), true);
    assert.equal(headers.has("X-Organization-Id"), false);
    assert.equal(headers.has("X-User-Id"), false);
    assert.equal(headers.has("X-User-Role"), false);
    setVerifiedProfile(null);
    assert.equal(setTenantApiHeaders("/api/inventory/products/", headers), true);
    assert.equal(headers.has("X-Organization-Id"), false);
    assert.equal(setTenantApiHeaders("/api/ops/attendance/", headers), false);
  });

  it("preserves only the active Global Superadmin tenant's modules through refresh", () => {
    const previousStorage = globalThis.sessionStorage;
    const values = new Map();
    globalThis.sessionStorage = {
      getItem: key => values.get(key) ?? null,
      setItem: (key, value) => values.set(key, value),
      removeItem: key => values.delete(key),
    };
    try {
      const profile = { id: "global", roleCode: "ADMIN", isGlobalAdmin: true, modulesEnabled: [] };
      setVerifiedProfile(profile);
      assert.equal(selectGlobalOrganization("org-a", ["Sales Executive"]), true);
      syncUiProfileToSessionStorage(profile);
      assert.equal(getLegacyCompatibilityHeaders()["X-Organization-Id"], "org-a");
      assert.equal(values.get("modulesEnabled"), '["Sales Executive"]');
      selectGlobalOrganization("org-b", ["Inventory Management"]);
      syncUiProfileToSessionStorage(profile);
      assert.equal(values.get("modulesEnabled"), '["Inventory Management"]');
      assert.equal(getLegacyCompatibilityHeaders()["X-Organization-Id"], "org-b");
      selectGlobalOrganization(null);
      syncUiProfileToSessionStorage(profile);
      assert.equal(values.get("modulesEnabled"), "[]");

      const employee = { id: "employee", roleCode: "EMPLOYEE", organizationId: "org-a", modulesEnabled: ["Reports"] };
      setVerifiedProfile(employee);
      assert.equal(selectGlobalOrganization("org-b", ["Inventory Management"]), false);
      syncUiProfileToSessionStorage(employee);
      assert.equal(values.get("modulesEnabled"), '["Reports"]');
      assert.deepEqual(getLegacyCompatibilityHeaders(), {});
    } finally {
      setVerifiedProfile(null);
      if (previousStorage === undefined) delete globalThis.sessionStorage;
      else globalThis.sessionStorage = previousStorage;
    }
  });

  it("deduplicates simultaneous session expiry notifications until re-authenticated", () => {
    let count = 0;
    const unsubscribe = onSessionExpired(() => {
      count += 1;
    });

    setVerifiedProfile({
      id: "emp-1",
      fullName: "Alice",
      email: "a@test.com",
      roleCode: "EMPLOYEE",
    });
    notifySessionExpired();
    notifySessionExpired();
    assert.equal(count, 1);
    assert.equal(getVerifiedProfile(), null);

    // Re-authentication resets expiry guard
    setVerifiedProfile({
      id: "emp-1",
      fullName: "Alice",
      email: "a@test.com",
      roleCode: "EMPLOYEE",
    });
    notifySessionExpired();
    assert.equal(count, 2);

    unsubscribe();
  });
});
