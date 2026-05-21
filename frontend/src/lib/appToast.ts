import { toast } from "sonner";

const APP_TOAST_ID = "skyline-app-toast";

/** Show one toast at a time — each call replaces the previous message. */
export function appToast(message: string, type: "success" | "error" | "warning" | "info" = "success") {
  toast.dismiss(APP_TOAST_ID);
  toast[type](message, { id: APP_TOAST_ID });
}
