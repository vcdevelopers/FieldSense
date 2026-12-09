import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.tsx";
import "./index.css";

// Suppress known Radix UI aria-hidden warning that spams the console
const originalConsoleError = console.error;
console.error = (...args: any[]) => {
  if (typeof args[0] === 'string' && args[0].includes('Blocked aria-hidden on an element')) {
    return;
  }
  originalConsoleError(...args);
};

class ErrorBoundary extends React.Component<any, any> {
  constructor(props: any) {
    super(props);
    this.state = { hasError: false, error: null };
  }
  static getDerivedStateFromError(error: any) {
    return { hasError: true, error };
  }
  render() {
    if (this.state.hasError) {
      return (
        <div style={{ padding: 20, color: "red" }}>
          <h1>Something went wrong.</h1>
          <pre>{this.state.error?.toString()}</pre>
          <pre>{this.state.error?.stack}</pre>
        </div>
      );
    }
    return this.props.children;
  }
}

import {
  classifyAuthResponse,
  getCsrfTokenFromCookie,
  getLegacyCompatibilityHeaders,
  setTenantApiHeaders,
  isAuthEndpoint,
  isSameOriginApiRequest,
  isUnsafeHttpMethod,
  notifySessionExpired,
} from "./lib/authClient";

// Centralized fetch interceptor for same-origin /api/ requests
const originalFetch = window.fetch;
window.fetch = async function (...args) {
  const [resource, initConfig] = args;

  let url = "";
  let requestMethod = initConfig?.method;
  if (typeof resource === "string") {
    url = resource;
  } else if (resource instanceof URL) {
    url = resource.toString();
  } else if (resource && typeof resource === "object" && "url" in resource) {
    url = (resource as Request).url || "";
    if (!requestMethod) {
      requestMethod = (resource as Request).method;
    }
  }

  if (!isSameOriginApiRequest(url)) {
    return originalFetch(resource, initConfig);
  }

  const config: RequestInit = { ...(initConfig || {}) };
  if (!config.credentials) {
    config.credentials = "include";
  }

  const headers = new Headers(config.headers || (resource instanceof Request ? resource.headers : undefined));
  headers.delete("X-User-Id");
  headers.delete("X-User-Role");
  headers.delete("X-Organization-Id");

  if (isUnsafeHttpMethod(requestMethod)) {
    const csrfToken = getCsrfTokenFromCookie();
    if (csrfToken && !headers.has("X-CSRFToken")) {
      headers.set("X-CSRFToken", csrfToken);
    }
  }

  const pathname = new URL(url, window.location.origin).pathname;
  if (!setTenantApiHeaders(pathname, headers) && !isAuthEndpoint(url)) {
    const legacyHeaders = getLegacyCompatibilityHeaders();
    for (const [key, value] of Object.entries(legacyHeaders)) {
      if (!headers.has(key)) {
        headers.set(key, value);
      }
    }
  }

  config.headers = headers;
  const response = await originalFetch(resource, config);

  if (!isAuthEndpoint(url) && (response.status === 401 || response.status === 403)) {
    let detail = "";
    try {
      const cloned = response.clone();
      const body = await cloned.json();
      detail = body?.detail || body?.error || "";
    } catch {
      // Ignore non-JSON error bodies
    }
    if (classifyAuthResponse(response.status, detail, url) === "unauthenticated") {
      notifySessionExpired();
    }
  }

  return response;
};

createRoot(document.getElementById("root")!).render(
  <ErrorBoundary>
    <App />
  </ErrorBoundary>
);
