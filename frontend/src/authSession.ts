import api from "./api";
import { apiData } from "./envelope";
import { authBootstrapValidateStatus, csrfValidateStatus } from "./lib/apiEnv";

let inflight: Promise<boolean> | null = null;

/** Clear cached bootstrap after logout. */
export function resetAuthBootstrap(): void {
  inflight = null;
}

async function fetchCsrfCookie(): Promise<void> {
  await api.get("/api/auth/csrf/", { validateStatus: csrfValidateStatus }).catch(() => undefined);
}

async function validateMe(): Promise<boolean> {
  const res = await api.get("/api/auth/me/", {
    validateStatus: authBootstrapValidateStatus,
  });
  if (res.status === 401) {
    return false;
  }
  const data = apiData(res) as Record<string, unknown>;
  sessionStorage.setItem("skyline_user", JSON.stringify(data));
  return true;
}

async function refreshSession(): Promise<boolean> {
  const res = await api.post(
    "/api/auth/refresh/",
    {},
    {
      validateStatus: authBootstrapValidateStatus,
    },
  );
  return res.status === 200;
}

async function refreshThenValidate(): Promise<boolean> {
  if (!(await refreshSession())) {
    return false;
  }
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
  if (window.location.pathname === "/login") {
    return Promise.resolve(false);
  }
  if (inflight) {
    return inflight;
  }

  inflight = (async () => {
    try {
      await fetchCsrfCookie();
      if (await validateMe()) {
        return true;
      }
      if (await refreshThenValidate()) {
        return true;
      }
      sessionStorage.removeItem("skyline_user");
      return false;
    } catch {
      sessionStorage.removeItem("skyline_user");
      return false;
    }
  })().finally(() => {
    inflight = null;
  });

  return inflight;
}
