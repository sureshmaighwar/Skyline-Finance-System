import { toast } from "sonner";

const APP_TOAST_ID = "skyline-app-toast";
export const ACCOUNTING_ACTION_TOAST_ID = "skyline-accounting-action-toast";

const DEFAULT_DURATION_MS = 4000;

/** Show one toast at a time — Sonner replaces by id without dismiss blink. */
export function appToast(message: string, type: "success" | "error" | "warning" | "info" = "success") {
  toast[type](message, { id: APP_TOAST_ID, duration: DEFAULT_DURATION_MS });
}

/** Warning toasts for repeated edit/delete clicks — separate slot from generic app toasts. */
export function accountingActionToast(message: string) {
  toast.warning(message, { id: ACCOUNTING_ACTION_TOAST_ID, duration: DEFAULT_DURATION_MS });
}
