import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import { QbDocumentListShell } from "../components/accounting/qb/QbDocumentListShell";
import { QbListFooterMeta, sortHintFromOrdering } from "../components/accounting/qb/QbListFooterMeta";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import { QbSortableHeader } from "../components/expenses/qb/QbSortableHeader";
import { deleteTransfer, fetchTransfers, type TransferListRow } from "../lib/accountingDocs";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { ImportToolbarButton } from "../components/import/ImportToolbarButton";
import { last12MonthsRange } from "../lib/expenses";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

export default function TransfersPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const defaultRange = last12MonthsRange();

  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState(defaultRange.from);
  const [dateTo, setDateTo] = useState(defaultRange.to);
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("-transfer_date");
  const [deleteTarget, setDeleteTarget] = useState<TransferListRow | null>(null);

  const debouncedSearch = useDebouncedValue(search, 350);
  const listLimit = 20;

  const listQuery = useQuery({
    queryKey: ["transfers", debouncedSearch, dateFrom, dateTo, page, ordering],
    queryFn: () =>
      fetchTransfers({
        search: debouncedSearch,
        date_from: dateFrom,
        date_to: dateTo,
        page,
        limit: listLimit,
        ordering,
      }),
    placeholderData: keepPreviousData,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteTransfer,
    onSuccess: () => {
      toast.success("Transfer deleted.");
      setDeleteTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["transfers"] });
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

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Transfers" subtitle="Move funds between bank accounts.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />
      <QbPageShell
        title="Transfers"
        className="qb-page-compact"
        actions={
          <>
            <ImportToolbarButton entity="transfers" onComplete={() => void queryClient.invalidateQueries({ queryKey: ["transfers"] })} />
            <button type="button" onClick={() => navigate("/dashboard/accounting-team/transfers/new")} className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold">
              New transfer
            </button>
          </>
        }
      >
        <QbCard className="overflow-hidden">
          <QbDocumentListShell
            colSpan={6}
            isLoading={listQuery.isLoading && !listQuery.data}
            isError={listQuery.isError}
            isEmpty={!listQuery.isLoading && rows.length === 0}
            emptyTitle="No transfers yet"
            onRetry={() => void listQuery.refetch()}
            emptyAction={
              <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold" onClick={() => navigate("/dashboard/accounting-team/transfers/new")}>
                New transfer
              </button>
            }
            page={page}
            totalPages={listQuery.data?.total_pages ?? 1}
            onPageChange={setPage}
            footerExtra={
              <QbListFooterMeta
                page={page}
                limit={listLimit}
                totalCount={listQuery.data?.count ?? 0}
                itemLabel="transfer"
                sortHint={sortHintFromOrdering(ordering)}
              />
            }
            toolbar={
              <>
                <input
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                  placeholder="Search transfers…"
                  className="qb-input min-w-[220px] flex-1 rounded-lg border px-3 py-2.5 text-sm"
                />
                <input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
                <input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
              </>
            }
            header={
              <thead className="border-b text-[11px] uppercase text-slate-500">
                <tr>
                  <QbSortableHeader label="Date" sortKey="transfer_date" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <th className="px-4 py-3 text-left font-semibold">From</th>
                  <th className="px-4 py-3 text-left font-semibold">To</th>
                  <QbSortableHeader label="Amount" sortKey="amount" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} align="right" />
                  <th className="px-4 py-3 text-left font-semibold">Currency</th>
                  <th className="px-4 py-3 text-left font-semibold">Actions</th>
                </tr>
              </thead>
            }
            rows={
              <>
                {rows.map((row: TransferListRow) => (
                  <tr key={row.id} className="border-b hover:bg-sky-50/60">
                    <td className="px-4 py-3">{row.transfer_date}</td>
                    <td className="px-4 py-3">{row.from_account_label}</td>
                    <td className="px-4 py-3">{row.to_account_label}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{row.amount}</td>
                    <td className="px-4 py-3">{row.currency_code}</td>
                    <td className="px-4 py-3">
                      <button type="button" className="mr-2 text-sky-600 text-xs font-semibold" onClick={() => navigate(`/dashboard/accounting-team/transfers/${row.id}`)}>
                        Edit
                      </button>
                      <button type="button" className="text-rose-600 text-xs font-semibold" onClick={() => setDeleteTarget(row)}>
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </>
            }
          />
        </QbCard>
      </QbPageShell>
      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete transfer?"
        description={deleteTarget ? `${deleteTarget.from_account_label} → ${deleteTarget.to_account_label} · ${deleteTarget.amount}` : undefined}
        loading={deleteMutation.isPending}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
      />
    </DashboardLayout>
  );
}
