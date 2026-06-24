import { useState } from "react";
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
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { ExportMenuButton } from "../components/export/ExportMenuButton";
import { deleteBill, exportBills, fetchBills, voidRegisterBillPayments, type BillListRow } from "../lib/accountingDocs";
import { ImportToolbarButton } from "../components/import/ImportToolbarButton";
import { getApiErrorMessage } from "../lib/apiErrors";
import { formatExpenseMoney } from "../lib/expenses";
import { last12MonthsRange } from "../lib/expenses";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

function isRegisterManualBill(row: BillListRow): boolean {
  return row.supplier_name === "Register Manual" || (row.bill_no || "").startsWith("RM-");
}

function canVoidBill(row: BillListRow): boolean {
  return (row.status === "paid" || row.status === "partial") && isRegisterManualBill(row);
}

function canDeleteBill(row: BillListRow): boolean {
  if (row.status === "paid") return false;
  if (row.status === "partial") return false;
  if (row.status === "open") return true;
  return Number.parseFloat(row.balance_due) < 0;
}

function deleteBlockedReason(row: BillListRow): string {
  if (row.status === "paid") return "Paid bills cannot be deleted.";
  if (row.status === "partial") return "Pay bills or void workflow required for partial bills.";
  return "This bill cannot be deleted.";
}

export default function BillsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const defaultRange = last12MonthsRange();

  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState(defaultRange.from);
  const [dateTo, setDateTo] = useState(defaultRange.to);
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("-bill_date");
  const [statusFilter, setStatusFilter] = useState<"" | "unpaid" | "paid">("");
  const [deleteTarget, setDeleteTarget] = useState<BillListRow | null>(null);
  const [voidTarget, setVoidTarget] = useState<BillListRow | null>(null);

  const debouncedSearch = useDebouncedValue(search, 350);

  const listLimit = 20;

  const listQuery = useQuery({
    queryKey: ["bills", debouncedSearch, dateFrom, dateTo, page, ordering, statusFilter],
    queryFn: () =>
      fetchBills({
        search: debouncedSearch,
        date_from: dateFrom,
        date_to: dateTo,
        page,
        limit: listLimit,
        ordering,
        status: statusFilter || undefined,
      }),
    placeholderData: keepPreviousData,
  });

  const voidMutation = useMutation({
    mutationFn: voidRegisterBillPayments,
    onSuccess: () => {
      toast.success("Bill payments voided.");
      setVoidTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["bills"] });
      void queryClient.invalidateQueries({ queryKey: ["pay-bills"] });
      void queryClient.invalidateQueries({ queryKey: ["suppliers-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["bank-register"] });
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Void failed.")),
  });

  const deleteMutation = useMutation({
    mutationFn: deleteBill,
    onSuccess: () => {
      toast.success("Bill deleted.");
      setDeleteTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["bills"] });
      void queryClient.invalidateQueries({ queryKey: ["suppliers-summary"] });
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Delete failed.")),
  });

  const rows = listQuery.data?.results ?? [];
  const sortDir = ordering.startsWith("-") ? "desc" : "asc";
  const activeSortKey = ordering.startsWith("-") ? ordering.slice(1) : ordering;

  const toggleSort = (key: string) => {
    setOrdering((prev) => (prev === key ? `-${key}` : prev === `-${key}` ? key : `-${key}`));
    setPage(1);
  };

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Bills" subtitle="Accounts payable bills.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/pay-bills" />
      <QbPageShell
        title="Bills"
        className="qb-page-compact"
        actions={
          <>
            <ImportToolbarButton entity="bills" onComplete={() => void listQuery.refetch()} />
            <button type="button" onClick={() => navigate("/dashboard/accounting-team/bills/new")} className="qb-btn-primary inline-flex items-center gap-1 rounded px-4 py-2 text-sm font-semibold">
              <Plus className="h-4 w-4" />
              New bill
            </button>
          </>
        }
      >
        <div className="mb-3 flex flex-wrap gap-2">
          {(
            [
              ["", "All"],
              ["unpaid", "Unpaid"],
              ["paid", "Paid"],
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
            colSpan={8}
            isLoading={listQuery.isLoading && !listQuery.data}
            isError={listQuery.isError}
            isEmpty={!listQuery.isLoading && rows.length === 0}
            emptyTitle="No bills yet"
            onRetry={() => void listQuery.refetch()}
            emptyAction={
              <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold" onClick={() => navigate("/dashboard/accounting-team/bills/new")}>
                New bill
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
                itemLabel="bill"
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
                  placeholder="Search bills…"
                  className="qb-input min-w-[220px] flex-1 rounded-lg border px-3 py-2.5 text-sm"
                />
                <input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
                <input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
                <ExportMenuButton
                  onExport={(format) => exportBills(format, { search: debouncedSearch, date_from: dateFrom, date_to: dateTo })}
                />
              </>
            }
            header={
              <thead className="border-b text-[11px] uppercase text-slate-500">
                <tr>
                  <QbSortableHeader label="Bill no." sortKey="bill_no" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <th className="px-4 py-3 text-left font-semibold">Supplier</th>
                  <QbSortableHeader label="Date" sortKey="bill_date" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <QbSortableHeader label="Due" sortKey="due_date" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <th className="px-4 py-3 text-left font-semibold">Status</th>
                  <QbSortableHeader label="Total" sortKey="total" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} align="right" />
                  <QbSortableHeader label="Balance" sortKey="balance_due" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} align="right" />
                  <th className="px-4 py-3 text-left font-semibold">Actions</th>
                </tr>
              </thead>
            }
            rows={
              <>
                {rows.map((row) => {
                  const deletable = canDeleteBill(row);
                  const voidable = canVoidBill(row);
                  return (
                  <tr key={row.id} className="cursor-pointer border-b hover:bg-sky-50/60" onClick={() => navigate(`/dashboard/accounting-team/bills/${row.id}`)}>
                    <td className="px-4 py-3 font-medium">{row.bill_no || row.id}</td>
                    <td className="px-4 py-3">{row.supplier_name}</td>
                    <td className="px-4 py-3">{row.bill_date}</td>
                    <td className="px-4 py-3">{row.due_date ?? "—"}</td>
                    <td className="px-4 py-3 capitalize">{row.status}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{formatExpenseMoney(row.total, row.currency_code ?? undefined)}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{formatExpenseMoney(row.balance_due, row.currency_code ?? undefined)}</td>
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      <div className="flex flex-wrap gap-2">
                        {voidable ? (
                          <button
                            type="button"
                            className="text-amber-700 text-xs font-semibold"
                            onClick={() => setVoidTarget(row)}
                          >
                            Void
                          </button>
                        ) : null}
                        {deletable ? (
                          <button
                            type="button"
                            className="text-rose-600 text-xs font-semibold"
                            onClick={() => setDeleteTarget(row)}
                          >
                            Delete
                          </button>
                        ) : (
                          <span className="cursor-not-allowed text-xs text-slate-400" title={deleteBlockedReason(row)}>
                            Delete
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                  );
                })}
              </>
            }
          />
        </QbCard>
      </QbPageShell>
      <ConfirmDialog
        open={voidTarget !== null}
        title={voidTarget ? `Void payments on bill ${voidTarget.bill_no || voidTarget.id}?` : "Void bill payments?"}
        description="Removes linked bill payments and register rows. The bill will reopen."
        confirmLabel="Void"
        loading={voidMutation.isPending}
        onClose={() => setVoidTarget(null)}
        onConfirm={() => voidTarget && voidMutation.mutate(voidTarget.id)}
      />
      <ConfirmDialog
        open={deleteTarget !== null}
        title={deleteTarget ? `Delete bill ${deleteTarget.bill_no || deleteTarget.id}?` : "Delete bill?"}
        loading={deleteMutation.isPending}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
      />
    </DashboardLayout>
  );
}
