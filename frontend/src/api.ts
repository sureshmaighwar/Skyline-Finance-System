import axios, { type AxiosRequestConfig, type AxiosError } from "axios";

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
});

api.defaults.xsrfCookieName = "csrftoken";
api.defaults.xsrfHeaderName = "X-CSRFToken";

let refreshInFlight: Promise<void> | null = null;

function refreshAccessToken(): Promise<void> {
  if (!refreshInFlight) {
    refreshInFlight = api
      .post("/api/auth/refresh/", {}, {
        validateStatus: (status) => status === 200 || status === 401,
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

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const original = error.config as (AxiosRequestConfig & { _retry?: boolean }) | undefined;
    const status = error.response?.status;

    if (status === 401 && original && !original._retry) {
      const url = String(original.url || "");
      if (
        url.includes("/api/auth/login/") ||
        url.includes("/api/auth/refresh/") ||
        url.includes("/api/auth/csrf/") ||
        url.includes("/api/auth/me/")
      ) {
        return Promise.reject(error);
      }
      original._retry = true;
      try {
        await refreshAccessToken();
        return api(original);
      } catch {
        try {
          sessionStorage.removeItem("skyline_user");
        } catch {
          /* ignore */
        }
        if (typeof window !== "undefined" && window.location.pathname !== "/login") {
          window.location.href = "/login";
        }
        return Promise.reject(error);
      }
    }

    return Promise.reject(error);
  },
);

export default api;
