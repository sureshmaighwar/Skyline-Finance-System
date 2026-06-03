import axios, {
  type AxiosRequestConfig,
  type AxiosError,
  type AxiosResponse,
} from "axios";

import {
  apiValidateStatus,
  authBootstrapValidateStatus,
  shouldSilenceApiErrors,
} from "./lib/apiEnv";

function resolveApiBase(): string {
  const configured = (import.meta.env.VITE_API_BASE || "").trim();
  if (!configured || typeof window === "undefined") {
    return configured;
  }

  try {
    const configuredUrl = new URL(configured, window.location.origin);
    const currentUrl = new URL(window.location.origin);
    const isLoopbackPair =
      configuredUrl.port === currentUrl.port &&
      ["localhost", "127.0.0.1"].includes(configuredUrl.hostname) &&
      ["localhost", "127.0.0.1"].includes(currentUrl.hostname);

    if (configuredUrl.origin === currentUrl.origin || isLoopbackPair) {
      return "";
    }
  } catch {
    return configured;
  }

  return configured;
}

const api = axios.create({
  baseURL: resolveApiBase(),
  headers: { "Content-Type": "application/json" },
  withCredentials: true,
  validateStatus: apiValidateStatus,
});

api.defaults.xsrfCookieName = "csrftoken";
api.defaults.xsrfHeaderName = "X-CSRFToken";

let refreshInFlight: Promise<void> | null = null;

function isAuthSkipUrl(url: string): boolean {
  return (
    url.includes("/api/auth/login/") ||
    url.includes("/api/auth/refresh/") ||
    url.includes("/api/auth/csrf/") ||
    url.includes("/api/auth/me/")
  );
}

function clearSessionAndRedirectLogin(): void {
  try {
    sessionStorage.removeItem("skyline_user");
  } catch {
    /* ignore */
  }
  if (typeof window !== "undefined" && window.location.pathname !== "/login") {
    window.location.href = "/login";
  }
}

function refreshAccessToken(): Promise<void> {
  if (!refreshInFlight) {
    refreshInFlight = api
      .post("/api/auth/refresh/", {}, {
        validateStatus: authBootstrapValidateStatus,
      })
      .then((res) => {
        if (res.status !== 200) {
          throw new Error("refresh_failed");
        }
      })
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

type RetryConfig = AxiosRequestConfig & { _retry?: boolean };

async function tryRefreshAndRetry(original: RetryConfig): Promise<AxiosResponse | null> {
  const url = String(original.url || "");
  if (isAuthSkipUrl(url) || original._retry) {
    return null;
  }

  original._retry = true;
  try {
    await refreshAccessToken();
    return api(original);
  } catch {
    clearSessionAndRedirectLogin();
    return null;
  }
}

api.interceptors.response.use(
  async (response) => {
    if (shouldSilenceApiErrors() && response.status === 401) {
      const retried = await tryRefreshAndRetry(response.config as RetryConfig);
      if (retried) {
        return retried;
      }
    }
    return response;
  },
  async (error: AxiosError) => {
    const original = error.config as RetryConfig | undefined;
    const status = error.response?.status;

    if (!shouldSilenceApiErrors() && status === 401 && original && !original._retry) {
      const url = String(original.url || "");
      if (isAuthSkipUrl(url)) {
        return Promise.reject(error);
      }
      original._retry = true;
      try {
        await refreshAccessToken();
        return api(original);
      } catch {
        clearSessionAndRedirectLogin();
        return Promise.reject(error);
      }
    }

    return Promise.reject(error);
  },
);

export default api;
