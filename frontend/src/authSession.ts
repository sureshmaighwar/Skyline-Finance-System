import axios from "axios";

import api from "./api";
import { apiData } from "./envelope";

let inflight: Promise<boolean> | null = null;

/** Clear cached bootstrap after logout. */
export function resetAuthBootstrap(): void {
  inflight = null;
}

async function fetchCsrfCookie(): Promise<void> {
  await api.get("/api/auth/csrf/").catch(() => undefined);
}

async function validateMe(): Promise<boolean> {
  const res = await api.get("/api/auth/me/");
  const data = apiData(res) as Record<string, unknown>;
  sessionStorage.setItem("skyline_user", JSON.stringify(data));
  return true;
}

async function refreshThenValidate(): Promise<boolean> {
  await api.post("/api/auth/refresh/", {});
  return validateMe();
}

/**
 * Ensure a valid session (httpOnly JWT cookies). Always hits the server —
 * sessionStorage alone is not enough (avoids 401 on first payments load).
 */
export function bootstrapSession(): Promise<boolean> {
  if (typeof window === "undefined") {
    return Promise.resolve(false);
  }
  if (inflight) {
    return inflight;
  }

  inflight = (async () => {
    await fetchCsrfCookie();
    try {
      return await validateMe();
    } catch (error) {
      if (axios.isAxiosError(error) && error.response?.status === 401) {
        try {
          return await refreshThenValidate();
        } catch {
          sessionStorage.removeItem("skyline_user");
          return false;
        }
      }
      sessionStorage.removeItem("skyline_user");
      return false;
    }
  })().finally(() => {
    inflight = null;
  });

  return inflight;
}
