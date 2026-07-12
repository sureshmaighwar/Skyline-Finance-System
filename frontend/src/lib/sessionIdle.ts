import { useEffect, useRef } from "react";
import { useLocation } from "react-router-dom";

import api, { clearSessionAndRedirectLogin } from "../api";

const ACTIVITY_EVENTS = ["mousedown", "keydown", "scroll", "touchstart"] as const;

function idleMinutes(): number {
  const raw = Number(import.meta.env.VITE_SESSION_IDLE_MINUTES);
  return Number.isFinite(raw) && raw > 0 ? raw : 480;
}

/**
 * Log out after a period with no user activity. Matches server JWT access TTL by default.
 * Refresh tokens are not renewed while idle, so the session ends cleanly.
 */
export function useSessionIdleTimeout(): void {
  const location = useLocation();
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastActivityRef = useRef<number>(Date.now());

  useEffect(() => {
    if (location.pathname === "/login") {
      return undefined;
    }

    const idleMs = idleMinutes() * 60_000;

    const clearTimer = () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };

    const schedule = () => {
      clearTimer();
      timerRef.current = setTimeout(async () => {
        const elapsed = Date.now() - lastActivityRef.current;
        if (elapsed < idleMs) {
          schedule();
          return;
        }
        try {
          await api.post("/api/auth/logout/");
        } catch {
          /* still clear client state */
        }
        clearSessionAndRedirectLogin();
      }, idleMs);
    };

    const onActivity = () => {
      lastActivityRef.current = Date.now();
      schedule();
    };

    ACTIVITY_EVENTS.forEach((event) => window.addEventListener(event, onActivity, { passive: true }));
    schedule();

    return () => {
      clearTimer();
      ACTIVITY_EVENTS.forEach((event) => window.removeEventListener(event, onActivity));
    };
  }, [location.pathname]);
}
