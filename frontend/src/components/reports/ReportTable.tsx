import { Link } from "react-router-dom";

import type { ReportColumnDef, ReportResult, NumberFormatOptions } from "../../lib/reports";
import {
  isReportAccountLinkColumn,
  isReportMoneyColumn,
} from "../../lib/reports";
import { buildAccountRegisterHref, parseAccountId } from "../../lib/reportRegisterLink";
import { cn } from "../../lib/utils";

type Props = {
  result: ReportResult | undefined;
  loading?: boolean;
  initializing?: boolean;
  numberFormat?: NumberFormatOptions;
  sortBy?: string;
  sortDir?: "asc" | "desc";
  onSort?: (columnId: string) => void;
  page?: number;
  totalPages?: number;
  onPageChange?: (page: number) => void;
};

function formatPeriod(meta: ReportResult["meta"]): string {
  if (meta.from_date && meta.to_date) {
    if (meta.from_date === meta.to_date) return `As of ${meta.to_date}`;
    return `${meta.from_date} — ${meta.to_date}`;
  }
  if (meta.to_date) return `As of ${meta.to_date}`;
  if (meta.from_date) return `From ${meta.from_date}`;
  return "";
}

function displayColumn(col: ReportColumnDef, reportId?: string): ReportColumnDef {
  if (reportId === "transaction_detail_by_account" && col.id === "source") {
    return { ...col, id: "transaction_type", label: "Transaction Type" };
  }
  if (reportId === "transaction_detail_by_account" && col.id === "transaction_type") {
    return { ...col, label: "Transaction Type" };
  }
  return col;
}

function sourceFallbackLabel(value: unknown): string {
  const raw = String(value ?? "").trim();
  const labels: Record<string, string> = {
    bill: "Bill",
    bill_payment: "Bill Payment",
    expense: "Expense",
    invoice: "Invoice",
    invoice_payment: "Invoice Payment",
    journal: "Journal Entry",
    manual: "Manual",
    receptionist: "Receptionist Payment",
    register: "Register",
    transfer: "Transfer",
  };
  return labels[raw] ?? raw.replace(/_/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
}

export function ReportTable({
  result,
  loading,
  initializing,
  numberFormat,
  sortBy,
  sortDir,
  onSort,
  page,
  totalPages,
  onPageChange,
}: Props) {
  const reportId = result?.meta.report_id;
  const columns = (result?.columns ?? []).map((col) => displayColumn(col, reportId));

  if (initializing || (loading && !result)) {
    return <p className="py-8 text-center text-sm text-slate-500">Loading report…</p>;
  }

  if (!result) {
    return null;
  }

  const registerHrefForRow = (row: ReportResult["rows"][0]) => {
    const accountId = parseAccountId(row.account_id);
    return accountId ? buildAccountRegisterHref(accountId, result.meta) : null;
  };

  const renderCell = (row: ReportResult["rows"][0], col: ReportColumnDef) => {
    const raw =
      reportId === "transaction_detail_by_account" && col.id === "transaction_type"
        ? row.transaction_type || sourceFallbackLabel(row.source)
        : row[col.id];
    const text = raw == null ? "" : String(raw);
    const isNegative = text.startsWith("-") || text.startsWith("(");
    const alignRight = col.align === "right" || isReportMoneyColumn(col.id);
    const registerHref = registerHrefForRow(row);
    const isLinkColumn =
      registerHref &&
      text &&
      (isReportMoneyColumn(col.id) || isReportAccountLinkColumn(col.id));
    const className = cn(
      alignRight && "tabular-nums",
      isNegative && numberFormat?.negative_red && "font-medium text-red-600",
      isLinkColumn && "text-sky-700 underline-offset-2 hover:underline",
    );
    if (isLinkColumn && registerHref) {
      return (
        <Link to={registerHref} className={className}>
          {text || "—"}
        </Link>
      );
    }
    return <span className={className}>{text || "—"}</span>;
  };

  const periodLabel = formatPeriod(result.meta);
  const addressLines = result.meta.company_address_lines ?? [];
  const showPager = totalPages != null && totalPages > 1 && onPageChange && page != null;

  return (
    <div className="space-y-2">
      <div
        className={cn(
          "report-preview-scroll max-h-[calc(100vh-280px)] overflow-auto rounded border border-slate-200 bg-white",
          loading && "opacity-70",
        )}
      >
        <div className="min-w-max">
          <div className="border-b px-6 py-4 text-center">
            <div className="text-sm font-semibold text-slate-800">{result.meta.company_name}</div>
            {addressLines.map((line) => (
              <div key={line} className="text-xs text-slate-600">
                {line}
              </div>
            ))}
            <div className="text-lg font-normal text-slate-900">{result.meta.title}</div>
            {periodLabel ? <div className="text-xs text-slate-500">{periodLabel}</div> : null}
            {result.meta.account ? <div className="text-xs text-slate-500">Account: {result.meta.account}</div> : null}
            {result.meta.footer_timestamp ? (
              <div className="mt-1 text-[11px] text-slate-400">{result.meta.footer_timestamp}</div>
            ) : null}
          </div>
          <table className="min-w-full text-sm">
            <thead className="report-sticky-header border-b bg-slate-50 text-left text-xs uppercase text-slate-500">
              <tr>
                {columns.map((col) => {
                  const sortable = col.sortable && onSort;
                  const active = sortBy === col.id;
                  return (
                    <th
                      key={col.id}
                      className={cn(
                        "px-3 py-2 font-semibold",
                        (col.align === "right" || isReportMoneyColumn(col.id)) && "text-right",
                        sortable && "cursor-pointer select-none hover:bg-slate-100",
                      )}
                      onClick={sortable ? () => onSort(col.id) : undefined}
                    >
                      <span className="inline-flex items-center gap-1">
                        {col.label}
                        {active ? <span className="text-emerald-600">{sortDir === "desc" ? "↓" : "↑"}</span> : null}
                      </span>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {result.rows?.length ? (
                result.rows.map((row, idx) => (
                  <tr key={idx} className="border-b border-slate-100">
                    {columns.map((col) => (
                      <td
                        key={col.id}
                        className={cn(
                          "px-3 py-2",
                          (col.align === "right" || isReportMoneyColumn(col.id)) && "text-right",
                        )}
                      >
                        {renderCell(row, col)}
                      </td>
                    ))}
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={Math.max(columns.length, 1)} className="px-3 py-8 text-center text-sm text-slate-500">
                    No transactions for this period.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
      {showPager ? (
        <div className="flex items-center justify-between text-sm text-slate-600">
          <span>
            Page {page} of {totalPages}
            {result.count != null ? ` · ${result.count} rows` : ""}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              className="rounded border border-slate-200 px-3 py-1 disabled:opacity-40"
              onClick={() => onPageChange(page - 1)}
            >
              Previous
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              className="rounded border border-slate-200 px-3 py-1 disabled:opacity-40"
              onClick={() => onPageChange(page + 1)}
            >
              Next
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
