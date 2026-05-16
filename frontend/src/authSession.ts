import api from "./api";
import { apiData } from "./envelope";

let inflight: Promise<boolean> | null = null;

/** Clear cached bootstrap after logout. */
export function resetAuthBootstrap(): void {
  inflight = null;
}

/**
 * Ensure we have a valid session: reuse sessionStorage user hint or call /api/auth/me/
 * with credentials (httpOnly JWT cookies).
 */
export function bootstrapSession(): Promise<boolean> {
  if (typeof window === "undefined") {
    return Promise.resolve(false);
  }
  if (sessionStorage.getItem("skyline_user")) {
    return Promise.resolve(true);
  }
  if (inflight) {
    return inflight;
  }
  inflight = api
    .get("/api/auth/me/")
    .then((res) => {
      const data = apiData(res) as Record<string, unknown>;
      sessionStorage.setItem("skyline_user", JSON.stringify(data));
      return true;
    })
    .catch(() => false)
    .finally(() => {
      inflight = null;
    });
  return inflight;
}
