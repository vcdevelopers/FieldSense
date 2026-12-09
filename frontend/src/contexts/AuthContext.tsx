import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  bootstrapCsrfToken,
  classifyAuthResponse,
  clearAuthSessionStorage,
  getCsrfTokenFromCookie,
  onSessionExpired,
  setVerifiedProfile,
  syncUiProfileToSessionStorage,
  VerifiedUserProfile,
} from "@/lib/authClient";

export type AuthStatus = "initializing" | "authenticated" | "unauthenticated" | "error";

interface LoginResult {
  ok: boolean;
  error?: string;
  code?: string;
}

interface AuthContextValue {
  status: AuthStatus;
  user: VerifiedUserProfile | null;
  errorMessage: string | null;
  login: (email: string, password: string) => Promise<LoginResult>;
  logout: () => Promise<{ ok: boolean; error?: string }>;
  refreshSession: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const AUTH_BROADCAST_CHANNEL = "fieldsense_auth";
const LOGOUT_STORAGE_KEY = "fieldsense_logout_at";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<AuthStatus>("initializing");
  const [user, setUser] = useState<VerifiedUserProfile | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const requestSeqRef = useRef(0);
  const loginInFlightRef = useRef(false);

  const applyAuthenticatedUser = useCallback((profile: VerifiedUserProfile) => {
    setVerifiedProfile(profile);
    syncUiProfileToSessionStorage(profile);
    setUser(profile);
    setErrorMessage(null);
    setStatus("authenticated");
  }, []);

  const applyUnauthenticated = useCallback(() => {
    setVerifiedProfile(null);
    clearAuthSessionStorage();
    setUser(null);
    setErrorMessage(null);
    setStatus("unauthenticated");
  }, []);

  const refreshSession = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    setStatus((prev) => (prev === "authenticated" ? prev : "initializing"));
    setErrorMessage(null);

    try {
      const res = await fetch("/api/auth/me/", {
        method: "GET",
        credentials: "include",
      });

      if (seq !== requestSeqRef.current) return;

      if (res.ok) {
        const profile = (await res.json()) as VerifiedUserProfile;
        if (seq !== requestSeqRef.current) return;
        applyAuthenticatedUser(profile);
        return;
      }

      let detail = "";
      try {
        const errData = await res.json();
        detail = errData?.detail || errData?.error || "";
      } catch {
        // ignore JSON parse errors
      }

      const kind = classifyAuthResponse(res.status, detail, "/api/auth/me/");
      if (kind === "unauthenticated") {
        applyUnauthenticated();
      } else {
        setErrorMessage(detail || "Unable to verify your session right now.");
        setStatus("error");
      }
    } catch {
      if (seq !== requestSeqRef.current) return;
      setErrorMessage("Network error while verifying session. Please retry.");
      setStatus("error");
    }
  }, [applyAuthenticatedUser, applyUnauthenticated]);

  useEffect(() => {
    refreshSession();
  }, [refreshSession]);

  useEffect(() => {
    return onSessionExpired(() => {
      requestSeqRef.current += 1;
      queryClient.clear();
      applyUnauthenticated();
      if (window.location.pathname !== "/login") {
        window.location.replace("/login");
      }
    });
  }, [applyUnauthenticated, queryClient]);

  // Cross-tab logout synchronization
  useEffect(() => {
    const handleRemoteLogout = () => {
      requestSeqRef.current += 1;
      queryClient.clear();
      applyUnauthenticated();
      if (window.location.pathname !== "/login") {
        window.location.replace("/login");
      }
    };

    let channel: BroadcastChannel | null = null;
    if (typeof BroadcastChannel !== "undefined") {
      channel = new BroadcastChannel(AUTH_BROADCAST_CHANNEL);
      channel.onmessage = (event) => {
        if (event?.data?.type === "logout") {
          handleRemoteLogout();
        }
      };
    }

    const onStorage = (event: StorageEvent) => {
      if (event.key === LOGOUT_STORAGE_KEY && event.newValue) {
        handleRemoteLogout();
      }
    };
    window.addEventListener("storage", onStorage);

    return () => {
      if (channel) channel.close();
      window.removeEventListener("storage", onStorage);
    };
  }, [applyUnauthenticated, queryClient]);

  const login = useCallback(
    async (email: string, password: string): Promise<LoginResult> => {
      if (loginInFlightRef.current) {
        return { ok: false, error: "Login already in progress." };
      }
      loginInFlightRef.current = true;
      const seq = ++requestSeqRef.current;

      try {
        const csrfToken = await bootstrapCsrfToken();

        const res = await fetch("/api/auth/login/", {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({ email, password }),
        });

        let data: Record<string, unknown> = {};
        try {
          data = await res.json();
        } catch {
          data = {};
        }

        if (!res.ok) {
          const errMsg = String(data.error || data.detail || "");
          const kind = classifyAuthResponse(res.status, errMsg, "/api/auth/login/");
          if (kind === "rate_limited") {
            return {
              ok: false,
              code: "rate_limited",
              error: errMsg || "Too many login attempts. Please wait and try again.",
            };
          }
          if (kind === "csrf_failure") {
            return {
              ok: false,
              code: "csrf_failure",
              error: "Security verification failed (CSRF). Please refresh and try again.",
            };
          }
          if (kind === "server_error") {
            return {
              ok: false,
              code: "server_error",
              error: "Server error during login. Please try again shortly.",
            };
          }
          return {
            ok: false,
            code: String(data.code || "invalid_credentials"),
            error: errMsg || "Invalid username or password",
          };
        }

        // Verify profile from /api/auth/me/ to confirm session cookie is active
        const meRes = await fetch("/api/auth/me/", {
          method: "GET",
          credentials: "include",
        });

        if (!meRes.ok) {
          return {
            ok: false,
            code: "session_verification_failed",
            error: "Login succeeded, but session verification failed. Please check browser cookie settings.",
          };
        }

        const verifiedProfile = (await meRes.json()) as VerifiedUserProfile;
        if (seq === requestSeqRef.current) {
          queryClient.clear();
          applyAuthenticatedUser(verifiedProfile);
        }
        return { ok: true };
      } catch {
        return {
          ok: false,
          code: "network_error",
          error: "Network error. Could not connect to the server.",
        };
      } finally {
        loginInFlightRef.current = false;
      }
    },
    [applyAuthenticatedUser, queryClient]
  );

  const logout = useCallback(async (): Promise<{ ok: boolean; error?: string }> => {
    const seq = ++requestSeqRef.current;
    try {
      const csrfToken = getCsrfTokenFromCookie() || (await bootstrapCsrfToken());
      const res = await fetch("/api/auth/logout/", {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
        },
      });

      if (!res.ok && res.status !== 401 && res.status !== 403) {
        return { ok: false, error: "Could not complete server logout. Please try again." };
      }

      if (seq === requestSeqRef.current) {
        queryClient.clear();
        applyUnauthenticated();
      }

      try {
        if (typeof BroadcastChannel !== "undefined") {
          const ch = new BroadcastChannel(AUTH_BROADCAST_CHANNEL);
          ch.postMessage({ type: "logout", at: Date.now() });
          ch.close();
        }
        localStorage.setItem(LOGOUT_STORAGE_KEY, String(Date.now()));
      } catch {
        // Ignore broadcast errors
      }

      return { ok: true };
    } catch {
      return {
        ok: false,
        error: "Network error during logout. Server session may still be active.",
      };
    }
  }, [applyUnauthenticated, queryClient]);

  return (
    <AuthContext.Provider
      value={{
        status,
        user,
        errorMessage,
        login,
        logout,
        refreshSession,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
