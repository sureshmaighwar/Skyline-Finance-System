import { useMemo, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ChevronDown, ExternalLink } from "lucide-react";

import { QbDocumentListShell } from "../components/accounting/qb/QbDocumentListShell";
import { QbListFooterMeta, sortHintFromOrdering } from "../components/accounting/qb/QbListFooterMeta";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import { QbSortableHeader } from "../components/expenses/qb/QbSortableHeader";
import { ProjectFormDrawer } from "../components/projects/ProjectFormDrawer";
import { fetchProject, fetchProjectSummary, fetchProjectTransactions, type ProjectTransactionRow } from "../lib/projects";
import { readSessionRole } from "../lib/roleAccess";
import { formatAccountingMoney, type AppRole } from "../lib/utils";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import { last12MonthsRange } from "../lib/expenses";
import "../styles/quickbooks-expenses.css";

const ADD_LINKS = [
  { label: "Expense", href: "/dashboard/accounting-team/expenses/new" },
  { label: "Bill", href: "/dashboard/accounting-team/bills/new" },
  { label: "Journal Entry", href: "/dashboard/accounting-team/journal-entries/new" },
  { label: "Transfer", href: "/dashboard/accounting-team/transfers/new" },
  { label: "Invoice", href: "/dashboard/accounting-team/invoices/new" },
  { label: "Receive payment", href: "/dashboard/accounting-team/receive-payments/new" },
];

const PAGE_SIZE_OPTIONS = [50, 100, 200] as const;

const SOURCE_LABELS: Record<string, string> = {
  register: "Register",
  gl: "GL",
  expense: "Expense",
  bill: "Bill",
  journal: "Journal",
  invoice: "Invoice",
  invoice_payment: "Receive payment",
};

const SOURCE_PATHS: Record<string, (id: number) => string> = {
  expense: (id) => `/dashboard/accounting-team/expenses/${id}`,
  bill: (id) => `/dashboard/accounting-team/bills/${id}`,
  journal: (id) => `/dashboard/accounting-team/journal-entries/${id}`,
  invoice: (id) => `/dashboard/accounting-team/invoices/${id}`,
  invoice_payment: (id) => `/dashboard/accounting-team/receive-payments/${id}`,
};

const TX_TYPE_FILTERS = [
  ["", "All"],
  ["expense", "Expense"],
  ["bill", "Bill"],
  ["journal", "Journal"],
  ["invoice", "Invoice"],
  ["invoice_payment", "Receive payment"],
] as const;

function formatTxSource(source: string): string {
  return SOURCE_LABELS[source.toLowerCase()] ?? source;
}

function transactionHref(row: ProjectTransactionRow): string | null {
  const builder = SOURCE_PATHS[row.source];
  return builder ? builder(row.source_id) : null;
}

function receivePaymentHref(row: ProjectTransactionRow, projectId: number): string | null {
  if (row.source !== "invoice" || row.status.toLowerCase() === "paid") return null;
  const params = new URLSearchParams();
  if (row.name) params.set("unit", row.name);
  params.set("invoice", String(row.source_id));
  params.set("projectId", String(projectId));
  return `/dashboard/accounting-team/receive-payments?${params.toString()}`;
}

export default function ProjectDetailPage() {
  const { id } = useParams();
  const [searchParams] = useSearchParams();
  const projectId = Number(id);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const layoutRole: AppRole = readSessionRole() ?? "accounting_team";
  const defaultRange = last12MonthsRange();

  const [tab, setTab] = useState<"overview" | "transactions">(
    searchParams.get("tab") === "transactions" ? "transactions" : "overview",
  );
  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [txType, setTxType] = useState("");
  const [page, setPage] = useState(1);
  const [pageLimit, setPageLimit] = useState<number>(PAGE_SIZE_OPTIONS[0]);
  const [ordering, setOrdering] = useState("-date");
  const [addOpen, setAddOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const debouncedSearch = useDebouncedValue(search, 350);
  const effectiveDateFrom = debouncedSearch.trim() ? "" : dateFrom;
  const effectiveDateTo = debouncedSearch.trim() ? "" : dateTo;

  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => fetchProject(projectId),
    enabled: Number.isFinite(projectId),
  });

  const summaryQuery = useQuery({
    queryKey: ["project-summary", projectId],
    queryFn: () => fetchProjectSummary(projectId),
    enabled: Number.isFinite(projectId),
  });

  const txQuery = useQuery({
    queryKey: ["project-transactions", projectId, debouncedSearch, effectiveDateFrom, effectiveDateTo, txType, page, pageLimit, ordering],
    queryFn: () =>
      fetchProjectTransactions(projectId, {
        search: debouncedSearch,
        type: txType || undefined,
        date_from: effectiveDateFrom || undefined,
        date_to: effectiveDateTo || undefined,
        ordering,
        page,
        limit: pageLimit,
      }),
    enabled: Number.isFinite(projectId) && tab === "transactions",
    placeholderData: keepPreviousData,
  });

  const project = projectQuery.data;
  const currency = project?.customer_currency_code ?? "EGP";
  const summary = summaryQuery.data;
  const txRows = txQuery.data?.results ?? [];

  const sortDir = ordering.startsWith("-") ? "desc" : "asc";
  const activeSortKey = ordering.startsWith("-") ? ordering.slice(1) : ordering;

  const toggleSort = (key: string) => {
    setOrdering((prev) => (prev === key ? `-${key}` : prev === `-${key}` ? key : `-${key}`));
    setPage(1);
  };

  const addLinks = useMemo(
    () =>
      ADD_LINKS.map((link) => ({
        ...link,
        href: `${link.href}?projectId=${projectId}`,
      })),
    [projectId],
  );

  return (
    <DashboardLayout role={layoutRole} contentWidth="wide" title={project?.name ?? "Project"} subtitle="Project detail">
      <QbBackButton fallbackPath="/dashboard/accounting-team/projects" label="All projects" />
      <QbPageShell
        title={project?.name ?? "Project"}
        subtitle={
          project
            ? `${project.customer_name}${project.external_ref ? ` · File ${project.external_ref}` : ""}`
            : ""
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="qb-btn-secondary rounded px-4 py-2 text-sm" onClick={() => setEditOpen(true)}>
              Edit
            </button>
            <div className="relative">
              <button
                type="button"
                className="qb-btn-primary flex items-center gap-1 rounded px-4 py-2 text-sm font-semibold"
                onClick={() => setAddOpen((v) => !v)}
              >
                Add to project
                <ChevronDown className="h-4 w-4" />
              </button>
              {addOpen ? (
                <div className="absolute right-0 z-20 mt-1 min-w-[180px] rounded border border-slate-200 bg-white py-1 shadow-lg">
                  {addLinks.map((link) => (
                    <Link
                      key={link.label}
                      to={link.href}
                      className="block px-4 py-2 text-sm hover:bg-slate-50"
                      onClick={() => setAddOpen(false)}
                    >
                      {link.label}
                    </Link>
                  ))}
                </div>
              ) : null}
            </div>
          </div>
        }
      >
        <div className="mb-4 flex gap-4 border-b border-slate-200">
          <button
            type="button"
            className={`pb-2 text-sm font-semibold ${tab === "overview" ? "border-b-2 border-[var(--qb-green)] text-[var(--qb-green)]" : "text-slate-500"}`}
            onClick={() => setTab("overview")}
          >
            Overview
          </button>
          <button
            type="button"
            className={`pb-2 text-sm font-semibold ${tab === "transactions" ? "border-b-2 border-[var(--qb-green)] text-[var(--qb-green)]" : "text-slate-500"}`}
            onClick={() => setTab("transactions")}
          >
            Transactions
            {txQuery.data?.count != null ? (
              <span className="ml-1.5 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-normal text-slate-600">
                {txQuery.data.count}
              </span>
            ) : null}
          </button>
        </div>

        {tab === "overview" && summary ? (
          <div className="grid gap-4 md:grid-cols-3">
            <QbCard className="p-4">
              <p className="text-xs uppercase text-slate-500">Income</p>
              <p className="mt-1 text-2xl font-semibold tabular-nums">{formatAccountingMoney(summary.income, currency)}</p>
              <p className="mt-1 text-xs text-slate-500">
                {project?.summary_source === "quickbooks_import"
                  ? "QuickBooks Projects xlsx snapshot. Live totals update when GL links transactions."
                  : "Credits on journal lines linked to this project"}
              </p>
            </QbCard>
            <QbCard className="p-4">
              <p className="text-xs uppercase text-slate-500">Costs</p>
              <p className="mt-1 text-2xl font-semibold tabular-nums">{formatAccountingMoney(summary.costs, currency)}</p>
              <p className="mt-1 text-xs text-slate-500">Expenses, bills, and journal debits</p>
            </QbCard>
            <QbCard className="p-4">
              <p className="text-xs uppercase text-slate-500">Profit ({summary.profit_margin_pct}%)</p>
              <p className="mt-1 text-2xl font-semibold tabular-nums">{formatAccountingMoney(summary.profit, currency)}</p>
              {project?.budget_amount ? (
                <p className="mt-1 text-xs text-slate-500">
                  Budget {formatAccountingMoney(project.budget_amount, currency)}
                </p>
              ) : null}
            </QbCard>
          </div>
        ) : null}

        {tab === "transactions" ? (
          <QbCard className="overflow-hidden">
            <QbDocumentListShell
              colSpan={9}
              isLoading={txQuery.isLoading && !txQuery.data}
              isError={txQuery.isError}
              isEmpty={!txQuery.isLoading && txRows.length === 0}
              emptyTitle="No linked transactions yet"
              onRetry={() => void txQuery.refetch()}
              page={page}
              totalPages={txQuery.data?.total_pages ?? 1}
              onPageChange={setPage}
              footerExtra={
                txQuery.data ? (
                  <div className="space-y-1">
                    <QbListFooterMeta
                      page={page}
                      limit={pageLimit}
                      totalCount={txQuery.data.count}
                      itemLabel="transaction"
                      sortHint={sortHintFromOrdering(ordering)}
                    />
                    <p className="text-[10px] text-slate-400">GL rows are display-only when not linked to a document or register entry.</p>
                  </div>
                ) : null
              }
              toolbar={
                <>
                  <input
                    value={search}
                    onChange={(e) => {
                      setSearch(e.target.value);
                      setPage(1);
                    }}
                    placeholder="Search memo, name, number…"
                    className="qb-input min-w-[220px] flex-1 rounded-lg border px-3 py-2.5 text-sm"
                  />
                  <input
                    type="date"
                    value={dateFrom}
                    onChange={(e) => {
                      setDateFrom(e.target.value);
                      setPage(1);
                    }}
                    placeholder="From"
                    className="rounded-lg border px-3 py-2 text-sm"
                    title="From date"
                  />
                  <input
                    type="date"
                    value={dateTo}
                    onChange={(e) => {
                      setDateTo(e.target.value);
                      setPage(1);
                    }}
                    placeholder="To"
                    className="rounded-lg border px-3 py-2 text-sm"
                    title="To date"
                  />
                  <button
                    type="button"
                    className="rounded-lg border border-slate-200 px-3 py-2 text-xs text-slate-600 hover:bg-slate-50"
                    onClick={() => {
                      setDateFrom(defaultRange.from);
                      setDateTo(defaultRange.to);
                      setPage(1);
                    }}
                  >
                    Last 12 mo
                  </button>
                  <div className="flex flex-wrap gap-1">
                    {TX_TYPE_FILTERS.map(([value, label]) => (
                      <button
                        key={value || "all"}
                        type="button"
                        className={`rounded-full px-3 py-1 text-xs font-semibold ${
                          txType === value ? "bg-sky-600 text-white" : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                        }`}
                        onClick={() => {
                          setTxType(value);
                          setPage(1);
                        }}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  <select
                    value={String(pageLimit)}
                    onChange={(e) => {
                      setPageLimit(Number(e.target.value));
                      setPage(1);
                    }}
                    className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-semibold text-slate-700"
                    aria-label="Rows per page"
                  >
                    {PAGE_SIZE_OPTIONS.map((size) => (
                      <option key={size} value={String(size)}>
                        {size} per page
                      </option>
                    ))}
                  </select>
                </>
              }
              header={
                <thead className="border-b text-[11px] uppercase text-slate-500">
                  <tr>
                    <QbSortableHeader label="Date" sortKey="date" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                    <QbSortableHeader label="Type" sortKey="type" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                    <QbSortableHeader label="No." sortKey="number" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                    <QbSortableHeader label="Name" sortKey="name" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                    <th className="px-4 py-3 text-left font-semibold">Memo</th>
                    <th className="px-4 py-3 text-left font-semibold">Source</th>
                    <QbSortableHeader label="Amount" sortKey="amount" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} align="right" />
                    <th className="px-4 py-3 text-left font-semibold">Status</th>
                    <th className="px-4 py-3 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
              }
              rows={
                <>
                  {txRows.map((row) => {
                    const href = transactionHref(row);
                    const paymentHref = receivePaymentHref(row, projectId);
                    return (
                      <tr key={row.id} className={`border-b border-slate-100 ${href ? "hover:bg-slate-50" : ""}`}>
                        <td className="px-4 py-3">{row.date}</td>
                        <td className="px-4 py-3">{row.type}</td>
                        <td className="px-4 py-3">{row.number || "—"}</td>
                        <td className="px-4 py-3">{row.name || "—"}</td>
                        <td className="max-w-xs truncate px-4 py-3">{row.memo || "—"}</td>
                        <td className="px-4 py-3 text-xs text-slate-500">{formatTxSource(row.source)}</td>
                        <td className="px-4 py-3 text-right tabular-nums">
                          {formatAccountingMoney(row.amount, row.currency_code)}
                        </td>
                        <td className="px-4 py-3">{row.status}</td>
                        <td className="px-4 py-3 text-right">
                          <div className="flex flex-wrap items-center justify-end gap-3">
                            {paymentHref ? (
                              <button
                                type="button"
                                className="qb-link text-sm"
                                onClick={() => navigate(paymentHref)}
                              >
                                Receive payment
                              </button>
                            ) : null}
                            {href ? (
                              <Link to={href} className="inline-flex text-[var(--qb-green)] hover:opacity-80" title="Open document">
                                <ExternalLink className="h-4 w-4" />
                              </Link>
                            ) : null}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </>
              }
            />
          </QbCard>
        ) : null}
      </QbPageShell>

      {project ? (
        <ProjectFormDrawer
          open={editOpen}
          project={project}
          onClose={() => setEditOpen(false)}
          onSaved={() => {
            void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
            void queryClient.invalidateQueries({ queryKey: ["project-summary", projectId] });
          }}
        />
      ) : null}
    </DashboardLayout>
  );
}
