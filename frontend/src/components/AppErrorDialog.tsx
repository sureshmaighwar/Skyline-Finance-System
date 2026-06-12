import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";

import { subscribeAppErrorDialog } from "../lib/appErrorReporter";
import { Button, Card } from "./ui";

type DialogState = {
  title: string;
  message: string;
  retry?: () => void;
};

export function AppErrorDialogHost() {
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<DialogState | null>(null);

  useEffect(() => {
    return subscribeAppErrorDialog((payload) => {
      setState(payload);
      setOpen(true);
    });
  }, []);

  if (!open || !state) return null;

  return (
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-sm"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="app-error-title"
      aria-describedby="app-error-message"
    >
      <Card className="w-full max-w-md p-6 shadow-xl">
        <div className="flex items-start gap-3">
          <div className="rounded-full bg-rose-100 p-2 text-rose-600">
            <AlertTriangle className="h-5 w-5" />
          </div>
          <div className="min-w-0 flex-1">
            <h2 id="app-error-title" className="text-lg font-semibold text-slate-900">
              {state.title}
            </h2>
            <p id="app-error-message" className="mt-2 text-sm leading-relaxed text-slate-600">
              {state.message}
            </p>
          </div>
        </div>
        <div className="mt-6 flex flex-wrap justify-end gap-2">
          <Button variant="ghost" type="button" onClick={() => setOpen(false)}>
            Dismiss
          </Button>
          {state.retry ? (
            <Button
              type="button"
              onClick={() => {
                setOpen(false);
                state.retry?.();
              }}
            >
              Try again
            </Button>
          ) : null}
        </div>
      </Card>
    </div>
  );
}
