import { useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Plus } from "lucide-react";
import { toast } from "sonner";

import { QbDocumentListShell } from "../components/accounting/qb/QbDocumentListShell";
import { QbListFooterMeta, sortHintFromOrdering } from "../components/accounting/qb/QbListFooterMeta";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import { QbSortableHeader } from "../components/expenses/qb/QbSortableHeader";
import { ImportToolbarButton } from "../components/import/ImportToolbarButton";
import { ProjectFormDrawer } from "../components/projects/ProjectFormDrawer";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { deleteProject, fetchProjects, type ProjectListRow } from "../lib/projects";
import { readSessionRole } from "../lib/roleAccess";
import { formatAccountingMoney, type AppRole } from "../lib/utils";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

const STATUS_LABELS: Record<string, string> = {
  in_progress: "In progress",
  completed: "Completed",
  cancelled: "Cancelled",
};

const STATUS_STYLES: Record<string, string> = {
  in_progress: "bg-sky-100 text-sky-800",
  completed: "bg-emerald-100 text-emerald-800",
  cancelled: "bg-slate-100 text-slate-600",
};

function parseMoney(value: string | undefined): number {
  const parsed = Number.parseFloat(value ?? "0");
  return Number.isFinite(parsed) ? parsed : 0;
}

export default function ProjectsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const layoutRole: AppRole = readSessionRole() ?? "accounting_team";
  const fallbackPath =
    layoutRole === "receptionist"
      ? "/dashboard/receptionist"
      : layoutRole === "accounting_head"
        ? "/dashboard/accounting-head"
        : layoutRole === "ceo"
          ? "/dashboard/ceo"
          : layoutRole === "admin"
            ? "/dashboard/admin"
            : "/dashboard/accounting-team/bank-accounts";
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState("");
  const [ordering, setOrdering] = useState("name");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<ProjectListRow | null>(null);
  const debouncedSearch = useDebouncedValue(search, 350);

  const listLimit = 50;

  const listQuery = useQuery({
    queryKey: ["projects", debouncedSearch, page, ordering, statusFilter],
    queryFn: () =>
      fetchProjects({
        search: debouncedSearch,
        page,
        limit: listLimit,
        ordering,
        status: statusFilter || undefined,
        is_active: "true",
      }),
    placeholderData: keepPreviousData,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteProject,
    onSuccess: () => {
      toast.success("Project removed.");
      setDeleteTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Delete failed."),
  });

  const rows = listQuery.data?.results ?? [];
  const sortDir = ordering.startsWith("-") ? "desc" : "asc";
  const activeSortKey = ordering.startsWith("-") ? ordering.slice(1) : ordering;

  const toggleSort = (key: string) => {
    setOrdering((prev) => (prev === key ? `-${key}` : prev === `-${key}` ? key : `-${key}`));
    setPage(1);
  };

  const pageTotals = useMemo(() => {
    return rows.reduce(
      (acc, row) => {
        acc.income += parseMoney(row.income);
        acc.costs += parseMoney(row.costs);
        acc.profit += parseMoney(row.profit);
        if (row.status === "in_progress") acc.inProgress += 1;
        return acc;
      },
      { income: 0, costs: 0, profit: 0, inProgress: 0 },
    );
  }, [rows]);

  const totalCount = listQuery.data?.count ?? 0;

  return (
    <DashboardLayout role={layoutRole} contentWidth="wide" title="Projects" subtitle="Track jobs, files, and profitability.">
      <QbBackButton fallbackPath={fallbackPath} />
      <QbPageShell
        title="Projects"
        className="qb-page-compact"
        actions={
          <>
            <ImportToolbarButton entity="projects" onComplete={() => void listQuery.refetch()} />
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              className="qb-btn-primary inline-flex items-center gap-1 rounded px-4 py-2 text-sm font-semibold"
            >
              <Plus className="h-4 w-4" />
              New project
            </button>
          </>
        }
      >
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <QbCard className="px-4 py-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Projects</p>
            <p className="mt-1 text-2xl font-semibold text-slate-900">{totalCount}</p>
            <p className="text-xs text-slate-500">{pageTotals.inProgress} in progress on this page</p>
          </QbCard>
          <QbCard className="px-4 py-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Income (page)</p>
            <p className="mt-1 text-2xl font-semibold text-emerald-700">{formatAccountingMoney(String(pageTotals.income.toFixed(2)), "EGP")}</p>
          </QbCard>
          <QbCard className="px-4 py-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Costs (page)</p>
            <p className="mt-1 text-2xl font-semibold text-amber-700">{formatAccountingMoney(String(pageTotals.costs.toFixed(2)), "EGP")}</p>
          </QbCard>
          <QbCard className="px-4 py-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Profit (page)</p>
            <p className="mt-1 text-2xl font-semibold text-slate-900">{formatAccountingMoney(String(pageTotals.profit.toFixed(2)), "EGP")}</p>
          </QbCard>
        </div>

        <div className="mb-3 flex flex-wrap gap-2">
          {(
            [
              ["", "All"],
              ["in_progress", "In progress"],
              ["completed", "Completed"],
              ["cancelled", "Cancelled"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value || "all"}
              type="button"
              className={`rounded-full px-3 py-1 text-xs font-semibold ${
                statusFilter === value ? "bg-sky-600 text-white" : "border border-slate-200 bg-white text-slate-700"
              }`}
              onClick={() => {
                setStatusFilter(value);
                setPage(1);
              }}
            >
              {label}
            </button>
          ))}
        </div>

        <QbCard className="overflow-hidden">
          <QbDocumentListShell
            colSpan={9}
            isLoading={listQuery.isLoading && !listQuery.data}
            isError={listQuery.isError}
            isEmpty={!listQuery.isLoading && rows.length === 0}
            emptyTitle="No projects yet"
            onRetry={() => void listQuery.refetch()}
            emptyAction={
              <div className="flex flex-wrap justify-center gap-2">
                <ImportToolbarButton entity="projects" onComplete={() => void listQuery.refetch()} />
                <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold" onClick={() => setDrawerOpen(true)}>
                  New project
                </button>
              </div>
            }
            page={page}
            totalPages={listQuery.data?.total_pages ?? 1}
            onPageChange={setPage}
            footerExtra={
              <QbListFooterMeta
                page={page}
                limit={listLimit}
                totalCount={listQuery.data?.count ?? 0}
                itemLabel="project"
                sortHint={sortHintFromOrdering(ordering)}
              />
            }
            toolbar={
              <input
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search projects…"
                className="qb-input min-w-[220px] flex-1 rounded-lg border px-3 py-2.5 text-sm"
              />
            }
            header={
              <thead className="border-b bg-slate-50 text-[11px] uppercase text-slate-500">
                <tr>
                  <QbSortableHeader label="Project" sortKey="name" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <th className="px-4 py-3 text-left font-semibold">Customer</th>
                  <th className="px-4 py-3 text-left font-semibold">File / ref</th>
                  <th className="px-4 py-3 text-left font-semibold">Status</th>
                  <th className="px-4 py-3 text-right font-semibold">Income</th>
                  <th className="px-4 py-3 text-right font-semibold">Costs</th>
                  <th className="px-4 py-3 text-right font-semibold">Profit</th>
                  <th className="px-4 py-3 text-right font-semibold">Margin</th>
                  <th className="px-4 py-3 text-left font-semibold">Actions</th>
                </tr>
              </thead>
            }
            rows={rows.map((row) => (
              <tr
                key={row.id}
                className="cursor-pointer border-b border-slate-100 hover:bg-slate-50"
                onClick={() => navigate(`/dashboard/accounting-team/projects/${row.id}`)}
              >
                <td className="px-4 py-3 font-medium text-slate-900">{row.name}</td>
                <td className="px-4 py-3 text-slate-700">{row.customer_name}</td>
                <td className="px-4 py-3 font-mono text-xs text-slate-600">{row.external_ref || "—"}</td>
                <td className="px-4 py-3">
                  <span className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${STATUS_STYLES[row.status] ?? STATUS_STYLES.in_progress}`}>
                    {STATUS_LABELS[row.status] ?? row.status}
                  </span>
                </td>
                <td className="px-4 py-3 text-right tabular-nums">{formatAccountingMoney(row.income ?? "0", row.customer_currency_code ?? "EGP")}</td>
                <td className="px-4 py-3 text-right tabular-nums">{formatAccountingMoney(row.costs ?? "0", row.customer_currency_code ?? "EGP")}</td>
                <td className="px-4 py-3 text-right tabular-nums font-medium">{formatAccountingMoney(row.profit ?? "0", row.customer_currency_code ?? "EGP")}</td>
                <td className="px-4 py-3 text-right tabular-nums text-slate-600">{row.profit_margin_pct ?? "0"}%</td>
                <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                  <button type="button" className="qb-link text-sm" onClick={() => navigate(`/dashboard/accounting-team/projects/${row.id}`)}>
                    Open
                  </button>
                  <button type="button" className="qb-link ml-3 text-sm text-rose-600" onClick={() => setDeleteTarget(row)}>
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          />
        </QbCard>
      </QbPageShell>

      <ProjectFormDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} onSaved={() => void listQuery.refetch()} />

      <ConfirmDialog
        open={!!deleteTarget}
        title="Delete project?"
        description={deleteTarget ? `Remove "${deleteTarget.name}"? Linked transactions keep their history.` : ""}
        confirmLabel="Delete"
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
        loading={deleteMutation.isPending}
      />
    </DashboardLayout>
  );
}
