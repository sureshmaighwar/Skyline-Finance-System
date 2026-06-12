import { Component, type ErrorInfo, type ReactNode } from "react";

import { formatUnknownError, reportAppError } from "../lib/appErrorReporter";
import { Button, Card } from "./ui";

type Props = {
  children: ReactNode;
};

type State = {
  hasError: boolean;
  message: string;
};

function isChunkLoadError(error: Error): boolean {
  const msg = error.message.toLowerCase();
  return (
    msg.includes("failed to fetch dynamically imported module") ||
    msg.includes("loading chunk") ||
    msg.includes("unable to preload css")
  );
}

export class AppErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || "An unexpected error occurred." };
  }

  componentDidCatch(error: Error, _info: ErrorInfo): void {
    if (import.meta.env.PROD) {
      reportAppError(formatUnknownError(error, "An unexpected error occurred."), {
        severity: isChunkLoadError(error) ? "dialog" : "toast",
        title: isChunkLoadError(error) ? "Page failed to load" : "Something went wrong",
        retry: isChunkLoadError(error) ? () => window.location.reload() : undefined,
      });
    }
  }

  render() {
    if (this.state.hasError) {
      const chunk = isChunkLoadError(new Error(this.state.message));
      return (
        <div className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
          <Card className="w-full max-w-md p-8 text-center">
            <p className="text-sm font-semibold uppercase tracking-[0.2em] text-rose-500">Error</p>
            <h1 className="mt-2 text-xl font-semibold text-slate-900">
              {chunk ? "This page failed to load" : "Something went wrong"}
            </h1>
            <p className="mt-3 text-sm text-slate-600">
              {chunk
                ? "Please refresh the page or try again in a moment."
                : "An unexpected error occurred. You can refresh and try again."}
            </p>
            <div className="mt-6 flex justify-center gap-2">
              <Button type="button" onClick={() => window.location.reload()}>
                Refresh page
              </Button>
            </div>
          </Card>
        </div>
      );
    }

    return this.props.children;
  }
}
