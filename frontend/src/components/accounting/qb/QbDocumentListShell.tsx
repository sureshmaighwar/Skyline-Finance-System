import { type ReactNode } from "react";

import { Pagination } from "../../ui";
import { QbTableState } from "./QbTableState";

type QbDocumentListShellProps = {
  toolbar?: ReactNode;
  header: ReactNode;
  colSpan: number;
  isLoading?: boolean;
  isError?: boolean;
  isEmpty?: boolean;
  emptyTitle?: string;
  emptyAction?: ReactNode;
  onRetry?: () => void;
  errorMessage?: string;
  page: number;
  totalPages: number;
  onPageChange: (page: number) => void;
  rows: ReactNode;
  footerExtra?: ReactNode;
};

/** Shared list table wrapper: toolbar, loading/error/empty states, pagination footer. */
export function QbDocumentListShell({
  toolbar,
  header,
  colSpan,
  isLoading,
  isError,
  isEmpty,
  emptyTitle,
  emptyAction,
  onRetry,
  errorMessage,
  page,
  totalPages,
  onPageChange,
  rows,
  footerExtra,
}: QbDocumentListShellProps) {
  const showRows = !isLoading && !isError && !isEmpty;

  return (
    <>
      {toolbar ? <div className="qb-list-toolbar">{toolbar}</div> : null}
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          {header}
          <tbody>
            <QbTableState
              colSpan={colSpan}
              isLoading={isLoading}
              isError={isError}
              isEmpty={isEmpty}
              emptyTitle={emptyTitle}
              emptyAction={emptyAction}
              onRetry={onRetry}
              errorMessage={errorMessage}
            />
            {showRows ? rows : null}
          </tbody>
        </table>
      </div>
      <div className="flex flex-col gap-2 border-t px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        {footerExtra}
        <Pagination page={page} totalPages={Math.max(1, totalPages)} onPageChange={onPageChange} />
      </div>
    </>
  );
}
