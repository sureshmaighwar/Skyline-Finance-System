import ReactDOM from "react-dom/client";
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";
import { Toaster } from "sonner";

import App from "./App";
import { AppErrorBoundary } from "./components/AppErrorBoundary";
import { AppErrorDialogHost } from "./components/AppErrorDialog";
import { formatUnknownError, reportAppError } from "./lib/appErrorReporter";
import { appToast } from "./lib/appToast";
import { getApiErrorMessage } from "./lib/apiErrors";
import { shouldSilenceApiErrors } from "./lib/apiEnv";
import "./styles.css";
import "./styles/quickbooks-expenses.css";
import "./styles/quickbooks-bank.css";

function isExtensionNoise(message: string): boolean {
  const lower = message.toLowerCase();
  return (
    lower.includes("message channel closed") ||
    lower.includes("extension context invalidated") ||
    lower.includes("chrome-extension")
  );
}

if (import.meta.env.PROD && typeof window !== "undefined") {
  window.addEventListener("unhandledrejection", (event) => {
    const message = formatUnknownError(event.reason, "");
    if (!message || isExtensionNoise(message)) return;
    event.preventDefault();
    reportAppError(message);
  });

  window.addEventListener("error", (event) => {
    if (!event.message || isExtensionNoise(event.message)) return;
    reportAppError(event.message, { severity: "toast" });
  });
}

const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (error) => {
      if (!shouldSilenceApiErrors()) return;
      appToast(getApiErrorMessage(error, "Could not load data. Please try again."), "error");
    },
  }),
  mutationCache: new MutationCache({
    onError: (error) => {
      if (!shouldSilenceApiErrors()) return;
      appToast(getApiErrorMessage(error, "Action failed. Please try again."), "error");
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      gcTime: 5 * 60_000,
      retry: 1,
      refetchOnWindowFocus: false,
      throwOnError: false,
    },
    mutations: {
      throwOnError: false,
    },
  },
});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={queryClient}>
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AppErrorBoundary>
        <App />
        <AppErrorDialogHost />
        <Toaster richColors position="top-right" closeButton visibleToasts={3} duration={4000} />
      </AppErrorBoundary>
    </BrowserRouter>
  </QueryClientProvider>,
);
