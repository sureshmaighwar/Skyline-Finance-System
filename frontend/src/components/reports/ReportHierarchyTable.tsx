import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, ChevronRight } from "lucide-react";

import type { ReportColumnDef, ReportResult, NumberFormatOptions } from "../../lib/reports";
import { isReportMoneyColumn } from "../../lib/reports";
import { buildAccountRegisterHref, parseAccountId } from "../../lib/reportRegisterLink";
import { cn } from "../../lib/utils";

type Props = {
  result: ReportResult | undefined;
  loading?: boolean;
  initializing?: boolean;
  numberFormat?: NumberFormatOptions;
  collapsedKeys?: Set<string>;
  onCollapsedKeysChange?: (keys: Set<string>) => void;
};

function formatPeriod(meta: ReportResult["meta"]): string {
  const from = meta.resolved_from_date ?? meta.from_date;
  const to = meta.resolved_to_date ?? meta.to_date;
  if (from && to) {
    if (from === to) return `As of ${to}`;
    return `${from} — ${to}`;
  }
  if (to) return `As of ${to}`;
  return "";
}

export function rowKey(row: ReportResult["rows"][0], index: number): string {
  if (row.row_key) return String(row.row_key);
  if (row.row_type === "section_header" && row.section) return `section:${row.section}`;
  if (row.row_type === "group_header" && row.section && row.account_type) {
    return `group:${row.section}:${row.account_type}`;
  }
  return `row:${index}`;
}

export function filterVisibleHierarchyRows(
  rows: ReportResult["rows"],
  collapsed: Set<string>,
): ReportResult["rows"] {
  const collapsedSections = new Set<string>();
  const collapsedGroups = new Set<string>();
  for (const key of collapsed) {
    if (key.startsWith("section:")) collapsedSections.add(key.slice(8));
    if (key.startsWith("group:")) collapsedGroups.add(key.slice(6));
  }

  let currentSection = "";
  let currentGroup = "";
  return rows.filter((row) => {
    const type = row.row_type;
    if (type === "section_header") {
      currentSection = row.section ? String(row.section) : "";
      currentGroup = "";
      return true;
    }
    if (type === "group_header") {
      currentGroup = row.row_key ? String(row.row_key).slice(6) : "";
      return !collapsedSections.has(currentSection);
    }
    if (type === "section_total" || type === "grand_total") return true;
    if (collapsedSections.has(currentSection)) return false;
    if (type === "detail" && currentGroup && collapsedGroups.has(currentGroup)) return false;
    return true;
  });
}

export function ReportHierarchyTable({
  result,
  loading,
  initializing,
  numberFormat,
  collapsedKeys,
  onCollapsedKeysChange,
}: Props) {
  const columns = result?.columns ?? [];
  const [internalCollapsed, setInternalCollapsed] = useState<Set<string>>(new Set());
  const collapsed = collapsedKeys ?? internalCollapsed;

  const setCollapsed = (updater: Set<string> | ((prev: Set<string>) => Set<string>)) => {
    const next = typeof updater === "function" ? updater(collapsed) : updater;
    if (onCollapsedKeysChange) {
      onCollapsedKeysChange(next);
    } else {
      setInternalCollapsed(next);
    }
  };

  const toggleCollapse = (key: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const visibleRows = useMemo(() => {
    if (!result?.rows?.length) return [];
    return filterVisibleHierarchyRows(result.rows, collapsed);
  }, [result?.rows, collapsed]);

  if (initializing || (loading && !result)) {
    return <p className="py-8 text-center text-sm text-slate-500">Loading report…</p>;
  }

  if (!result?.rows?.length) {
    const isPl = result?.meta.report_id === "profit_loss";
    return (
      <p className="py-8 text-center text-sm text-slate-500">
        {isPl ? "No income or expense activity for this period." : "No data for this period."}
      </p>
    );
  }

  const registerHrefForDetail = (row: ReportResult["rows"][0]) => {
    if (row.row_type !== "detail") return null;
    const accountId = parseAccountId(row.account_id);
    return accountId ? buildAccountRegisterHref(accountId, result.meta) : null;
  };

  const renderLabel = (row: ReportResult["rows"][0], index: number) => {
    const indent = row.indent_level ?? 0;
    const pad = indent * 1.25;
    const rowType = row.row_type;
    const isHeader = rowType === "section_header" || rowType === "group_header";
    const isTotal = rowType === "section_total" || rowType === "grand_total" || rowType === "subtotal";
    const key = rowKey(row, index);
    const canCollapse = rowType === "section_header" || rowType === "group_header";
    const isCollapsed = collapsed.has(key);
    const labelText = row.label ?? "—";
    const registerHref = registerHrefForDetail(row);

    const labelBody = registerHref ? (
      <Link to={registerHref} className="text-sky-700 underline-offset-2 hover:underline">
        {labelText}
      </Link>
    ) : (
      labelText
    );

    return (
      <span
        className={cn(
          "inline-flex items-center gap-1",
          isHeader && "font-semibold text-slate-900",
          isTotal && "font-semibold",
        )}
        style={{ paddingLeft: `${pad}rem` }}
      >
        {canCollapse ? (
          <button
            type="button"
            className="rounded p-0.5 text-slate-500 hover:bg-slate-100"
            onClick={() => toggleCollapse(key)}
            aria-label={isCollapsed ? "Expand" : "Collapse"}
          >
            {isCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </button>
        ) : (
          <span className="inline-block w-5" />
        )}
        {labelBody}
      </span>
    );
  };

  const renderMoney = (row: ReportResult["rows"][0], colId: string) => {
    const raw = row[colId];
    const text = raw == null || raw === "" ? "" : String(raw);
    const isNegative = text.startsWith("-") || text.startsWith("(");
    if (
      !text &&
      row.row_type !== "detail" &&
      row.row_type !== "section_total" &&
      row.row_type !== "grand_total"
    ) {
      return null;
    }
    const href = registerHrefForDetail(row);
    const registerHref = href && text ? href : null;
    const className = cn(
      "tabular-nums",
      isNegative && numberFormat?.negative_red && "font-medium text-red-600",
      registerHref && "text-sky-700 underline-offset-2 hover:underline",
    );
    if (registerHref) {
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

  return (
    <div className={cn("report-preview-scroll overflow-auto rounded border border-slate-200 bg-white", loading && "opacity-70")}>
      <div className="min-w-[480px]">
        <div className="border-b px-6 py-4 text-center">
          <div className="text-sm font-semibold text-slate-800">{result.meta.company_name}</div>
          {addressLines.map((line) => (
            <div key={line} className="text-xs text-slate-600">
              {line}
            </div>
          ))}
          <div className="text-lg font-normal text-slate-900">{result.meta.title}</div>
          {periodLabel ? <div className="text-xs text-slate-500">{periodLabel}</div> : null}
          {result.meta.footer_timestamp ? (
            <div className="mt-1 text-[11px] text-slate-400">{result.meta.footer_timestamp}</div>
          ) : null}
        </div>
        <table className="min-w-full text-sm">
          <thead className="report-sticky-header border-b bg-slate-50 text-left text-xs uppercase text-slate-500">
            <tr>
              {columns.map((col) => (
                <th
                  key={col.id}
                  className={cn(
                    "px-3 py-2 font-semibold",
                    (col.align === "right" || isReportMoneyColumn(col.id)) && "text-right",
                  )}
                >
                  {col.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visibleRows.map((row, idx) => {
              const rowType = row.row_type;
              const isTotal = rowType === "section_total" || rowType === "grand_total" || rowType === "subtotal";
              const isSection = rowType === "section_header";
              return (
                <tr
                  key={rowKey(row, idx)}
                  className={cn(
                    "border-b border-slate-100",
                    isTotal && "bg-slate-50",
                    isSection && "bg-slate-50/80",
                  )}
                >
                  {columns.map((col) => (
                    <td
                      key={col.id}
                      className={cn(
                        "px-3 py-2",
                        (col.align === "right" || isReportMoneyColumn(col.id)) && "text-right",
                      )}
                    >
                      {col.id === "label"
                        ? renderLabel(row, idx)
                        : isReportMoneyColumn(col.id)
                          ? renderMoney(row, col.id)
                          : (row[col.id] ?? "")}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
