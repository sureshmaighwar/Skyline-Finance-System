import { appToast } from "./appToast";

export type AppErrorSeverity = "toast" | "dialog";

export type AppErrorOptions = {
  severity?: AppErrorSeverity;
  title?: string;
  retry?: () => void;
};

type DialogListener = (payload: {
  title: string;
  message: string;
  retry?: () => void;
}) => void;

const dialogListeners = new Set<DialogListener>();

export function subscribeAppErrorDialog(listener: DialogListener): () => void {
  dialogListeners.add(listener);
  return () => dialogListeners.delete(listener);
}

function isChunkLoadError(message: string): boolean {
  const lower = message.toLowerCase();
  return (
    lower.includes("failed to fetch dynamically imported module") ||
    lower.includes("loading chunk") ||
    lower.includes("unable to preload css")
  );
}

export function reportAppError(message: string, options: AppErrorOptions = {}): void {
  const severity = options.severity ?? (isChunkLoadError(message) ? "dialog" : "toast");
  const title = options.title ?? (isChunkLoadError(message) ? "Page failed to load" : "Something went wrong");
  const retry = options.retry ?? (isChunkLoadError(message) ? () => window.location.reload() : undefined);

  if (severity === "dialog") {
    dialogListeners.forEach((listener) => listener({ title, message, retry }));
    return;
  }

  appToast(message, "error");
}

export function formatUnknownError(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  if (typeof error === "string" && error) return error;
  return fallback;
}
