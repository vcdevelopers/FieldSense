import axios, { AxiosHeaders } from "axios";
import {
  classifyAuthResponse,
  getCsrfTokenFromCookie,
  getLegacyCompatibilityHeaders,
  isAuthEndpoint,
  isSameOriginApiRequest,
  isUnsafeHttpMethod,
  notifySessionExpired,
} from "./authClient";

const BASE_URL = import.meta.env.VITE_API_URL || "";

const api = axios.create({
  baseURL: BASE_URL,
  withCredentials: true,
  headers: {
    "Content-Type": "application/json",
  },
});

api.interceptors.request.use(
  (config) => {
    const fullUrl = `${config.baseURL || ""}${config.url || ""}`;
    if (isSameOriginApiRequest(fullUrl || config.url || "")) {
      config.withCredentials = true;
      const headers = AxiosHeaders.from(config.headers);
      headers.delete("X-User-Id");
      headers.delete("X-User-Role");
      headers.delete("X-Organization-Id");

      if (isUnsafeHttpMethod(config.method)) {
        const csrfToken = getCsrfTokenFromCookie();
        if (csrfToken) {
          headers.set("X-CSRFToken", csrfToken);
        }
      }

      // Temporary Phase 2A.2 legacy header compatibility for non-auth endpoints only
      if (!isAuthEndpoint(fullUrl || config.url || "")) {
        const legacyHeaders = getLegacyCompatibilityHeaders();
        for (const [key, value] of Object.entries(legacyHeaders)) {
          if (!headers.has(key)) {
            headers.set(key, value);
          }
        }
      }
      config.headers = headers;
    } else {
      // Never send credentials or CSRF tokens to external origins
      config.withCredentials = false;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status;
    const url = error?.config?.url || "";
    const detail = error?.response?.data?.detail || error?.response?.data?.error || "";
    if (
      status &&
      isSameOriginApiRequest(url) &&
      !url.includes("/api/auth/login/") &&
      !url.includes("/api/auth/csrf/") &&
      !url.includes("/api/auth/logout/")
    ) {
      const kind = classifyAuthResponse(status, detail, url);
      if (kind === "unauthenticated") {
        notifySessionExpired();
      }
    }
    return Promise.reject(error);
  }
);

export default api;
