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
import { appToast } from "./lib/appToast";
import { getApiErrorMessage } from "./lib/apiErrors";

function resolveApiBase(): string {
  const configured = (import.meta.env.VITE_API_BASE || "").trim();
  if (typeof window === "undefined") {
    return configured;
  }

  const host = window.location.hostname;
  const port = window.location.port;
  const isLocalDevHost = host === "localhost" || host === "127.0.0.1";
  if (isLocalDevHost && port !== "8000") {
    return "";
  }

  if (!configured) {
    return "";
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

export function clearSessionAndRedirectLogin(): void {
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
    if (response.status === 429) {
      appToast("Too many requests. Please wait a moment and try again.", "warning");
    } else if (response.status === 403) {
      const code = (response.data as { error?: { code?: string } })?.error?.code;
      if (code === "ip_blocked") {
        appToast("Access from this network is blocked. Contact an administrator.", "error");
      } else {
        appToast("You do not have permission for this action.", "error");
      }
    }

    if (shouldSilenceApiErrors() && response.status === 401) {
      const retried = await tryRefreshAndRetry(response.config as RetryConfig);
      if (retried) {
        return retried;
      }
    }

    if (shouldSilenceApiErrors() && response.status >= 500) {
      const url = String(response.config.url || "");
      if (!isAuthSkipUrl(url)) {
        appToast("Server error. Please try again in a moment.", "error");
      }
    }

    return response;
  },
  async (error: AxiosError) => {
    const original = error.config as RetryConfig | undefined;
    const status = error.response?.status;

    if (status === 429) {
      appToast("Too many requests. Please wait a moment and try again.", "warning");
    } else if (status === 403) {
      appToast("You do not have permission for this action.", "error");
    }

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

    if (shouldSilenceApiErrors()) {
      const url = String(original?.url || "");
      if (!isAuthSkipUrl(url) && (!status || status >= 500 || !error.response)) {
        appToast(getApiErrorMessage(error, "Unable to reach the server. Please try again."), "error");
      }
    }

    return Promise.reject(error);
  },
);

export default api;
