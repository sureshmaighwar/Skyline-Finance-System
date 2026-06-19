import type { ReactNode } from "react";

type QbTableStateProps = {
  colSpan: number;
  isLoading?: boolean;
  isError?: boolean;
  isEmpty?: boolean;
  emptyTitle?: string;
  emptyAction?: ReactNode;
  onRetry?: () => void;
  errorMessage?: string;
};

export function QbTableState({
  colSpan,
  isLoading,
  isError,
  isEmpty,
  emptyTitle = "No records yet",
  emptyAction,
  onRetry,
  errorMessage,
}: QbTableStateProps) {
  if (isLoading) {
    return (
      <tr>
        <td colSpan={colSpan} className="px-4 py-10 text-center text-slate-400">
          Loading…
        </td>
      </tr>
    );
  }
  if (isError) {
    return (
      <tr>
        <td colSpan={colSpan} className="px-4 py-10 text-center">
          <p className="text-rose-600">{errorMessage || "Failed to load data."}</p>
          {onRetry ? (
            <button type="button" className="mt-2 text-sm text-sky-600 hover:underline" onClick={onRetry}>
              Retry
            </button>
          ) : null}
        </td>
      </tr>
    );
  }
  if (isEmpty) {
    return (
      <tr>
        <td colSpan={colSpan} className="px-4 py-10 text-center">
          <p className="text-slate-500">{emptyTitle}</p>
          {emptyAction ? <div className="mt-3">{emptyAction}</div> : null}
        </td>
      </tr>
    );
  }
  return null;
}
