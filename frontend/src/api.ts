import axios from "axios";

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

    // When the SPA is served by Django itself, prefer same-origin requests and
    // ignore mismatched localhost/127.0.0.1 env values to avoid CORS preflights.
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
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("skyline_access");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error?.response?.status === 401) {
      localStorage.removeItem("skyline_access");
      localStorage.removeItem("skyline_refresh");
      localStorage.removeItem("skyline_user");

      if (typeof window !== "undefined" && window.location.pathname !== "/login") {
        window.location.href = "/login";
      }
    }
    return Promise.reject(error);
  },
);

export default api;
