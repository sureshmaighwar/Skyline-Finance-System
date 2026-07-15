import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { DashboardLayout } from "../components/dashboard-layout";
import { ReportCustomizeDrawer } from "../components/reports/ReportCustomizeDrawer";
import { ReportExportMenu } from "../components/reports/ReportExportMenu";
import { ReportFilterBar } from "../components/reports/ReportFilterBar";
import { ReportHierarchyTable } from "../components/reports/ReportHierarchyTable";
import { ReportTable } from "../components/reports/ReportTable";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbPageShell } from "../components/expenses/qb/QbShell";
import { getApiErrorMessage } from "../lib/apiErrors";
import { fetchBankAccounts } from "../lib/bankAccounts";
import {
  loadReportPrefs,
  mergeColumnPrefs,
  resolveEffectiveColumns,
  saveReportPrefs,
} from "../lib/reportPreferences";
import { resolveDatePreset } from "../lib/reportDatePresets";
import {
  fetchReportCatalog,
  normalizeReportCatalogItem,
  normalizeReportResult,
  runReport,
  type NumberFormatOptions,
  type ReportDatePreset,
  type ReportRunParams,
} from "../lib/reports";
import "../styles/quickbooks-expenses.css";

const CATALOG_STALE_MS = 5 * 60_000;

const ALL_DATES_REPORT_IDS = new Set([
  "balance_sheet",
  "balance_sheet_detail",
  "balance_sheet_summary",
  "trial_balance",
  "account_balances",
  "budget_overview",
  "profit_loss",
  "profit_loss_detail",
  "profit_loss_comparison",
]);

function defaultPresetForReport(reportId: string): ReportDatePreset {
  return ALL_DATES_REPORT_IDS.has(reportId) ? "all_dates" : "this_month";
}

export default function ReportViewerPage() {
  const { reportId = "balance_sheet" } = useParams<{ reportId: string }>();
  const catalogQuery = useQuery({
    queryKey: ["financial-reports-catalog"],
    queryFn: fetchReportCatalog,
    staleTime: CATALOG_STALE_MS,
  });

  const catalogItem = useMemo(
    () => {
      const item = catalogQuery.data?.reports.find((report) => report.id === reportId);
      return item ? normalizeReportCatalogItem(item) : undefined;
    },
    [catalogQuery.data?.reports, reportId],
  );
  const companyName = catalogQuery.data?.company_name ?? "SkyLine Tours";

  const initialPreset = defaultPresetForReport(reportId);
  const initialRange = useMemo(() => resolveDatePreset(initialPreset), [initialPreset]);

  const [preset, setPreset] = useState<ReportDatePreset>(initialPreset);
  const [fromDate, setFromDate] = useState(initialRange.fromDate);
  const [toDate, setToDate] = useState(initialRange.toDate);
  const [customizeOpen, setCustomizeOpen] = useState(false);
  const [selectedColumns, setSelectedColumns] = useState<string[]>([]);
  const [numberFormat, setNumberFormat] = useState<NumberFormatOptions>({});
  const [search, setSearch] = useState("");
  const [hideZero, setHideZero] = useState(false);
  const [accountId, setAccountId] = useState<number | "">("");
  const [booleanFilters, setBooleanFilters] = useState<Record<string, boolean>>({});
  const [page, setPage] = useState(1);
  const [sortBy, setSortBy] = useState<string | undefined>();
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [collapsedRowKeys, setCollapsedRowKeys] = useState<Set<string>>(new Set());
  const [selectFilters, setSelectFilters] = useState<Record<string, string>>({});

  const accountsQuery = useQuery({
    queryKey: ["report-filter-accounts"],
    queryFn: () => fetchBankAccounts({ is_active: "true", limit: 500, page: 1, include_balance: "false" }),
    enabled: !!catalogItem?.supports_account_filter,
    staleTime: CATALOG_STALE_MS,
  });

  useEffect(() => {
    setPage(1);
    setSortBy(undefined);
    setSortDir("asc");
    setSearch("");
    setHideZero(false);
    setAccountId("");
    setSelectFilters({});
    setCollapsedRowKeys(new Set());
    const nextPreset = defaultPresetForReport(reportId);
    setPreset(nextPreset);
    const range = resolveDatePreset(nextPreset);
    setFromDate(range.fromDate);
    setToDate(range.toDate);

    if (!catalogItem) {
      setSelectedColumns([]);
      setNumberFormat({});
      setBooleanFilters({});
      return;
    }

    const catalogIds = catalogItem.columns.map((column) => column.id);
    const defaults = catalogItem.default_columns?.length ? catalogItem.default_columns : catalogIds;
    setSelectedColumns(mergeColumnPrefs(reportId, defaults, catalogIds));
    const saved = loadReportPrefs(reportId);
    setNumberFormat(saved?.numberFormat ?? {});

    const boolDefaults: Record<string, boolean> = {};
    const selectDefaults: Record<string, string> = {};
    for (const filter of catalogItem.filters ?? []) {
      if (filter.type === "boolean" && filter.id !== "hide_zero_balances") {
        boolDefaults[filter.id] = filter.default ?? true;
      }
      if (filter.type === "select" && typeof filter.default === "string") {
        selectDefaults[filter.id] = filter.default;
      }
    }
    setBooleanFilters(boolDefaults);
    setSelectFilters(selectDefaults);
  }, [reportId, catalogItem?.id]);

  const extraBooleanFilters = useMemo(
    () => (catalogItem?.filters ?? []).filter((filter) => filter.type === "boolean" && filter.id !== "hide_zero_balances"),
    [catalogItem?.filters],
  );

  const extraSelectFilters = useMemo(
    () => (catalogItem?.filters ?? []).filter((filter) => filter.type === "select"),
    [catalogItem?.filters],
  );

  const effectiveColumns = useMemo(
    () => resolveEffectiveColumns(catalogItem, selectedColumns),
    [catalogItem, selectedColumns],
  );

  const handlePresetChange = (next: ReportDatePreset) => {
    setPreset(next);
    setPage(1);
    if (next !== "custom") {
      const range = resolveDatePreset(next);
      setFromDate(range.fromDate);
      setToDate(range.toDate);
    }
  };

  const requiresAccount = reportId === "transaction_detail_by_account";

  const runParams: ReportRunParams = useMemo(
    () => ({
      report_id: reportId,
      preset,
      from_date: preset === "custom" ? fromDate : undefined,
      to_date: preset === "custom" ? toDate : undefined,
      columns: effectiveColumns.length ? effectiveColumns : undefined,
      filters: {
        ...(search.trim() ? { search: search.trim() } : {}),
        ...(hideZero ? { hide_zero_balances: true } : {}),
        ...Object.fromEntries(Object.entries(selectFilters).filter(([, value]) => value)),
        ...booleanFilters,
      },
      number_format: numberFormat,
      page,
      limit: 50,
      sort_by: sortBy,
      sort_dir: sortDir,
      ...(accountId ? { account_id: Number(accountId) } : {}),
    }),
    [
      reportId,
      preset,
      fromDate,
      toDate,
      effectiveColumns,
      numberFormat,
      search,
      hideZero,
      selectFilters,
      booleanFilters,
      page,
      sortBy,
      sortDir,
      accountId,
    ],
  );

  const canRun =
    !!reportId &&
    !!catalogItem &&
    catalogItem.available !== false &&
    effectiveColumns.length > 0 &&
    (!requiresAccount || !!accountId);

  const reportQuery = useQuery({
    queryKey: ["financial-report-run", runParams],
    queryFn: () => runReport(runParams),
    enabled: canRun,
    placeholderData: keepPreviousData,
  });
  const reportResult = useMemo(
    () => (reportQuery.data ? normalizeReportResult(reportQuery.data) : undefined),
    [reportQuery.data],
  );

  useEffect(() => {
    const meta = reportResult?.meta;
    if (!meta) return;
    if (meta.resolved_from_date) setFromDate(meta.resolved_from_date);
    if (meta.resolved_to_date) setToDate(meta.resolved_to_date);
  }, [reportResult?.meta?.resolved_from_date, reportResult?.meta?.resolved_to_date]);

  const title = catalogItem?.title ?? reportId;
  const renderMode = catalogItem?.render_mode ?? reportResult?.meta.render_mode ?? "table";
  const presets = catalogItem?.date_presets ?? [
    "this_month",
    "last_month",
    "this_year_to_date",
    "last_year",
    "custom",
  ];

  const handleSort = (columnId: string) => {
    if (sortBy === columnId) {
      setSortDir((direction) => (direction === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(columnId);
      setSortDir("asc");
    }
    setPage(1);
  };

  const handleApplyCustomize = (cols: string[], fmt: NumberFormatOptions) => {
    saveReportPrefs(reportId, { columns: cols, numberFormat: fmt });
  };

  const catalogErrorMessage = catalogQuery.error
    ? getApiErrorMessage(catalogQuery.error, "Could not load report catalog.")
    : null;
  const catalogAuthError = catalogErrorMessage
    ? /401|unauthorized|not authenticated/i.test(catalogErrorMessage)
    : false;

  if (catalogItem?.available === false) {
    return (
      <DashboardLayout role="accounting_team" contentWidth="wide" title={title} subtitle="Financial report">
        <QbBackButton fallbackPath="/dashboard/accounting-team/reports" />
        <QbPageShell title={title} className="qb-page-compact">
          <p className="py-8 text-center text-sm text-slate-600">
            This report is coming soon and is not available yet.
          </p>
        </QbPageShell>
      </DashboardLayout>
    );
  }

  const exportFrom = reportResult?.meta.resolved_from_date ?? fromDate;
  const exportTo = reportResult?.meta.resolved_to_date ?? toDate;

  const renderReportBody = () => {
    if (catalogQuery.isLoading) {
      return <p className="py-8 text-center text-sm text-slate-500">Loading report list…</p>;
    }

    if (catalogQuery.isError) {
      return (
        <div className="py-8 text-center">
          <p className="text-sm text-red-600">{catalogErrorMessage}</p>
          {catalogAuthError ? (
            <p className="mt-2 text-sm text-slate-600">
              Your session may have expired.{" "}
              <a href="/login" className="font-medium text-emerald-700 underline">
                Sign in again
              </a>
            </p>
          ) : null}
          <button
            type="button"
            className="qb-btn-primary mt-4 rounded px-4 py-2 text-sm font-medium"
            onClick={() => catalogQuery.refetch()}
          >
            Retry
          </button>
        </div>
      );
    }

    if (!catalogItem) {
      return <p className="py-8 text-center text-sm text-slate-500">Report not found in catalog.</p>;
    }

    if (requiresAccount && !accountId) {
      return (
        <p className="py-8 text-center text-sm text-slate-500">
          Select an account above to view transaction detail for that register.
        </p>
      );
    }

    if (renderMode === "hierarchy") {
      return (
        <ReportHierarchyTable
          result={reportResult}
          loading={reportQuery.isFetching && !reportResult}
          initializing={false}
          numberFormat={numberFormat}
          collapsedKeys={collapsedRowKeys}
          onCollapsedKeysChange={setCollapsedRowKeys}
        />
      );
    }

    return (
      <ReportTable
        result={reportResult}
        loading={reportQuery.isFetching && !reportResult}
        initializing={false}
        numberFormat={numberFormat}
        sortBy={sortBy}
        sortDir={sortDir}
        onSort={catalogItem.supports_sort ? handleSort : undefined}
        page={reportResult?.page ?? page}
        totalPages={reportResult?.total_pages}
        onPageChange={catalogItem.supports_pagination ? setPage : undefined}
      />
    );
  };

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title={title} subtitle="Financial report">
      <QbBackButton fallbackPath="/dashboard/accounting-team/reports" />
      <QbPageShell
        title={title}
        className="qb-page-compact"
        actions={
          <ReportExportMenu
            params={runParams}
            companyName={companyName}
            resolvedFromDate={exportFrom}
            resolvedToDate={exportTo}
            collapsedRowKeys={[...collapsedRowKeys]}
            disabled={!reportResult}
          />
        }
      >
        <ReportFilterBar
          preset={preset}
          fromDate={fromDate}
          toDate={toDate}
          presets={presets}
          search={search}
          hideZero={hideZero}
          showSearch={!!catalogItem?.filters?.some((filter) => filter.id === "search")}
          showHideZero={!!catalogItem?.filters?.some((filter) => filter.id === "hide_zero_balances")}
          showAccountFilter={!!catalogItem?.supports_account_filter}
          accountId={accountId}
          accountOptions={(accountsQuery.data?.results ?? []).map((account) => ({
            id: account.id,
            label: `${account.code} ${account.name}`.trim(),
          }))}
          accountRequired={requiresAccount}
          booleanFilters={extraBooleanFilters}
          booleanFilterValues={booleanFilters}
          selectFilters={extraSelectFilters}
          selectFilterValues={selectFilters}
          onBooleanFilterChange={(id, value) => {
            setBooleanFilters((prev) => ({ ...prev, [id]: value }));
            setPage(1);
          }}
          onSelectFilterChange={(id, value) => {
            setSelectFilters((prev) => ({ ...prev, [id]: value }));
            setPage(1);
          }}
          onPresetChange={handlePresetChange}
          onFromDateChange={(value) => {
            setFromDate(value);
            setPreset("custom");
            setPage(1);
          }}
          onToDateChange={(value) => {
            setToDate(value);
            setPreset("custom");
            setPage(1);
          }}
          onSearchChange={setSearch}
          onHideZeroChange={setHideZero}
          onAccountChange={(value) => {
            setAccountId(value);
            setPage(1);
          }}
          onCustomize={() => setCustomizeOpen(true)}
        />

        {reportResult?.meta.zero_activity_note ? (
          <p className="mb-3 rounded border border-amber-100 bg-amber-50 px-3 py-2 text-sm text-amber-900">
            {reportResult.meta.zero_activity_note}
          </p>
        ) : null}

        {reportResult?.meta.balance_warning ? (
          <p className="mb-3 rounded border border-red-100 bg-red-50 px-3 py-2 text-sm text-red-900">
            {reportResult.meta.balance_warning}
          </p>
        ) : null}

        {renderReportBody()}

        {reportQuery.isError ? (
          <p className="mt-2 text-sm text-red-600">
            {reportQuery.error instanceof Error ? reportQuery.error.message : "Report failed."}
          </p>
        ) : null}
      </QbPageShell>

      <ReportCustomizeDrawer
        open={customizeOpen}
        onClose={() => setCustomizeOpen(false)}
        reportId={reportId}
        allColumns={catalogItem?.columns ?? []}
        selectedColumns={effectiveColumns}
        onColumnsChange={setSelectedColumns}
        numberFormat={numberFormat}
        onNumberFormatChange={setNumberFormat}
        onApply={handleApplyCustomize}
      />
    </DashboardLayout>
  );
}
