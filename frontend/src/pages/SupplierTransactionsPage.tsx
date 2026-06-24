import { useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { ChevronDown, ExternalLink, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { QbDocumentListShell } from "../components/accounting/qb/QbDocumentListShell";
import { QbListFooterMeta } from "../components/accounting/qb/QbListFooterMeta";
import { DashboardLayout } from "../components/dashboard-layout";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbDrawer, QbPageShell } from "../components/expenses/qb/QbShell";
import {
  deleteBill,
  fetchSupplierTransactions,
  fetchSuppliers,
  type SupplierTransactionRow,
} from "../lib/accountingDocs";
import { getApiErrorMessage } from "../lib/apiErrors";
import { last12MonthsRange } from "../lib/expenses";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import { formatAccountingMoney } from "../lib/utils";
import { ImportToolbarButton } from "../components/import/ImportToolbarButton";
import api from "../api";
import { apiData } from "../envelope";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

const TX_TYPES = ["", "Bill", "Bill Payment", "Expense", "Vendor Credit"] as const;
const DEFAULT_LIMIT = 50;
const PAGE_SIZE_OPTIONS = [25, 50, 100] as const;

function canDeleteRow(row: SupplierTransactionRow): boolean {
  if (row.type === "Bill" || row.type === "Vendor Credit") {
    if (row.status === "paid" || row.status === "partial") return false;
    return row.status === "open" || row.type === "Vendor Credit";
  }
  if (row.type === "Expense") return row.status !== "paid";
  return false;
}

function deleteBlockedReason(row: SupplierTransactionRow): string {
  if (row.type === "Bill Payment") return "Bill payments cannot be deleted from this screen.";
  if (row.status === "paid") return "Paid transactions cannot be deleted.";
  if (row.status === "partial") return "Partially paid bills cannot be deleted.";
  return "This transaction cannot be deleted.";
}

function statusClass(status: string): string {
  if (status === "overdue") return "bg-rose-100 text-rose-800";
  if (status === "paid") return "bg-emerald-100 text-emerald-800";
  if (status === "open" || status === "partial") return "bg-amber-100 text-amber-900";
  return "bg-slate-100 text-slate-700";
}

function downloadSupplierTransactionsCsv(rows: SupplierTransactionRow[], supplierName: string) {
  const header = ["Date", "Type", "No.", "Category", "Memo", "Total", "Running balance", "Status"];
  const lines = rows.map((row) =>
    [row.date, row.type, row.ref, row.category_label ?? "", row.memo, row.amount, row.running_balance ?? row.balance, row.status]
      .map((cell) => `"${String(cell ?? "").replace(/"/g, '""')}"`)
      .join(","),
  );
  const blob = new Blob(["\uFEFF", [header.join(","), ...lines].join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `supplier-transactions-${supplierName.replace(/\s+/g, "-").toLowerCase()}.csv`;
  anchor.click();
  URL.revokeObjectURL(url);
}

export default function SupplierTransactionsPage() {
  const { id } = useParams();
  const supplierId = Number(id);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const defaultRange = last12MonthsRange();

  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [typeFilter, setTypeFilter] = useState<(typeof TX_TYPES)[number]>("");
  const [page, setPage] = useState(1);
  const [pageLimit, setPageLimit] = useState<number>(DEFAULT_LIMIT);
  const [showAll, setShowAll] = useState(false);
  const [drawerRow, setDrawerRow] = useState<SupplierTransactionRow | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<SupplierTransactionRow | null>(null);
  const [sidebarSearch, setSidebarSearch] = useState("");
  const [newTxOpen, setNewTxOpen] = useState(false);

  const debouncedSearch = useDebouncedValue(search, 350);
  const debouncedSidebarSearch = useDebouncedValue(sidebarSearch, 300);

  const effectiveLimit = showAll ? 10000 : pageLimit;

  const suppliersListQuery = useQuery({
    queryKey: ["suppliers", "hub-sidebar", debouncedSidebarSearch],
    queryFn: () => fetchSuppliers({ search: debouncedSidebarSearch, limit: 500, is_active: "true" }),
  });

  const listQuery = useQuery({
    queryKey: ["supplier-transactions", supplierId, page, effectiveLimit, debouncedSearch, dateFrom, dateTo, typeFilter],
    enabled: Number.isFinite(supplierId),
    queryFn: () =>
      fetchSupplierTransactions(supplierId, {
        page,
        limit: effectiveLimit,
        search: debouncedSearch || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        type: typeFilter || undefined,
      }),
    placeholderData: keepPreviousData,
  });

  const errorMessage = useMemo(
    () => (listQuery.isError ? getApiErrorMessage(listQuery.error, "Could not load supplier transactions.") : undefined),
    [listQuery.error, listQuery.isError],
  );

  const deleteMutation = useMutation({
    mutationFn: async (row: SupplierTransactionRow) => {
      if (row.type === "Bill" || row.type === "Vendor Credit") {
        return deleteBill(row.source_id);
      }
      if (row.type === "Expense") {
        return apiData(await api.delete(`/api/expenses/${row.source_id}/`));
      }
      throw new Error("Bill payments cannot be deleted from this screen.");
    },
    onSuccess: () => {
      toast.success("Transaction deleted.");
      setDeleteTarget(null);
      setDrawerRow(null);
      void queryClient.invalidateQueries({ queryKey: ["supplier-transactions", supplierId] });
      void queryClient.invalidateQueries({ queryKey: ["suppliers"] });
      void queryClient.invalidateQueries({ queryKey: ["suppliers-summary"] });
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Delete failed.")),
  });

  const supplier = listQuery.data?.supplier;
  const rows = listQuery.data?.results ?? [];
  const totalCount = listQuery.data?.count ?? 0;
  const importHint = listQuery.data?.import_hint;
  const sidebarSuppliers = suppliersListQuery.data?.results ?? [];

  return (
    <DashboardLayout
      role="accounting_team"
      contentWidth="wide"
      title={supplier?.display_name ?? "Supplier transactions"}
      subtitle="Vendor register — bills, payments, credits, and linked expenses."
    >
      <QbBackButton fallbackPath="/dashboard/accounting-team/suppliers" />
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start">
        <aside className="w-full shrink-0 rounded-lg border border-slate-200 bg-white lg:w-64 xl:w-72">
          <div className="border-b border-slate-100 p-3">
            <input
              value={sidebarSearch}
              onChange={(e) => setSidebarSearch(e.target.value)}
              placeholder="Search suppliers…"
              className="qb-input w-full rounded-lg border px-3 py-2 text-sm"
            />
          </div>
          <ul className="max-h-[420px] overflow-y-auto">
            {sidebarSuppliers.map((row) => (
              <li key={row.id}>
                <button
                  type="button"
                  className={`flex w-full flex-col px-3 py-2.5 text-left text-sm hover:bg-sky-50 ${
                    row.id === supplierId ? "border-l-4 border-sky-600 bg-sky-50/80" : "border-l-4 border-transparent"
                  }`}
                  onClick={() => navigate(`/dashboard/accounting-team/suppliers/${row.id}/transactions`)}
                >
                  <span className="font-medium text-slate-900">{row.display_name}</span>
                  <span className="text-xs tabular-nums text-slate-600">
                    {formatAccountingMoney(row.open_balance ?? "0", row.currency_code ?? "EGP")}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </aside>

        <div className="min-w-0 flex-1">
      <QbPageShell
        title={supplier?.display_name ?? "Supplier transactions"}
        className="qb-page-compact"
        actions={
          supplier ? (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="rounded border border-slate-200 bg-white px-3 py-2 text-sm font-semibold hover:bg-slate-50"
                onClick={() => navigate(`/dashboard/accounting-team/suppliers/${supplier.id}`)}
              >
                Edit
              </button>
              <ImportToolbarButton entity="supplier_transactions" onComplete={() => void listQuery.refetch()} />
              <div className="relative">
                <button
                  type="button"
                  className="qb-btn-primary inline-flex items-center gap-1 rounded px-4 py-2 text-sm font-semibold"
                  onClick={() => setNewTxOpen((open) => !open)}
                >
                  New transaction
                  <ChevronDown className="h-4 w-4" />
                </button>
                {newTxOpen ? (
                  <div className="absolute right-0 z-20 mt-1 min-w-[180px] rounded-lg border border-slate-200 bg-white py-1 shadow-lg">
                    <button
                      type="button"
                      className="block w-full px-4 py-2 text-left text-sm hover:bg-slate-50"
                      onClick={() => {
                        setNewTxOpen(false);
                        navigate(`/dashboard/accounting-team/bills/new?supplier=${supplier.id}`);
                      }}
                    >
                      Create bill
                    </button>
                    <button
                      type="button"
                      className="block w-full px-4 py-2 text-left text-sm hover:bg-slate-50"
                      onClick={() => {
                        setNewTxOpen(false);
                        navigate(`/dashboard/accounting-team/pay-bills?supplier=${supplier.id}`);
                      }}
                    >
                      Pay bills
                    </button>
                    <button
                      type="button"
                      className="block w-full px-4 py-2 text-left text-sm hover:bg-slate-50"
                      onClick={() => {
                        setNewTxOpen(false);
                        navigate(`/dashboard/accounting-team/expenses/new?supplier=${supplier.id}`);
                      }}
                    >
                      Create expense
                    </button>
                  </div>
                ) : null}
              </div>
            </div>
          ) : null
        }
      >
        {supplier ? (
          <div className="mb-4 grid gap-4 lg:grid-cols-[1fr_auto]">
            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Supplier details</p>
              <p className="mt-2 text-lg font-semibold text-slate-900">{supplier.display_name}</p>
              {supplier.company_name ? <p className="text-sm text-slate-600">{supplier.company_name}</p> : null}
              {supplier.email ? <p className="text-sm text-slate-600">{supplier.email}</p> : null}
              {supplier.phone ? <p className="text-sm text-slate-600">{supplier.phone}</p> : null}
              {importHint ? <p className="mt-2 text-xs text-amber-800">{importHint}</p> : null}
            </div>
            <div className="min-w-[220px] rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Summary</p>
              <div className="mt-3 space-y-3">
                <div className="flex items-center gap-2">
                  <span className="h-8 w-1 rounded bg-amber-400" aria-hidden />
                  <div>
                    <p className="text-xs text-slate-500">Live open balance</p>
                    <p className="text-[10px] text-slate-400">From open bills in the system (may differ from supplier list QB reference)</p>
                    <p className="text-lg font-semibold tabular-nums text-slate-900">
                      {formatAccountingMoney(supplier.open_balance, supplier.currency_code)}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="h-8 w-1 rounded bg-rose-500" aria-hidden />
                  <div>
                    <p className="text-xs text-slate-500">Overdue payment</p>
                    <p className="text-lg font-semibold tabular-nums text-slate-900">
                      {formatAccountingMoney(supplier.overdue_balance ?? "0", supplier.currency_code)}
                    </p>
                  </div>
                </div>
              </div>
              <p className="mt-3 text-xs text-slate-500">{totalCount} transactions</p>
            </div>
          </div>
        ) : null}

        {supplier ? (
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <span className="text-xs text-slate-600">
              {totalCount} transaction{totalCount === 1 ? "" : "s"}
              {!showAll && (listQuery.data?.total_pages ?? 1) > 1
                ? ` · page ${page} of ${listQuery.data?.total_pages ?? 1}`
                : ""}
            </span>
            <select
              value={showAll ? "all" : String(pageLimit)}
              onChange={(e) => {
                const value = e.target.value;
                if (value === "all") {
                  setShowAll(true);
                } else {
                  setShowAll(false);
                  setPageLimit(Number(value));
                }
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
              <option value="all">Show all</option>
            </select>
          </div>
        ) : null}

        <QbCard className="overflow-hidden">
          <QbDocumentListShell
            colSpan={8}
            isLoading={listQuery.isLoading && !listQuery.data}
            isError={listQuery.isError}
            errorMessage={errorMessage}
            isEmpty={!listQuery.isLoading && !listQuery.isError && rows.length === 0}
            emptyTitle="No transactions yet"
            onRetry={() => void listQuery.refetch()}
            page={page}
            totalPages={listQuery.data?.total_pages ?? 1}
            onPageChange={setPage}
            footerExtra={
              showAll ? (
                <QbListFooterMeta page={1} limit={totalCount} totalCount={totalCount} itemLabel="transaction" />
              ) : (
                <QbListFooterMeta page={page} limit={pageLimit} totalCount={totalCount} itemLabel="transaction" />
              )
            }
            toolbar={
              <>
                <div className="qb-list-toolbar-filters">
                  <input
                    value={search}
                    onChange={(e) => {
                      setSearch(e.target.value);
                      setPage(1);
                    }}
                    placeholder="Search ref, memo, type…"
                    className="qb-input min-w-[200px] flex-1 rounded-lg border px-3 py-2.5 text-sm"
                  />
                  <input
                    type="date"
                    value={dateFrom}
                    onChange={(e) => {
                      setDateFrom(e.target.value);
                      setPage(1);
                    }}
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
                    className="rounded-lg border px-3 py-2 text-sm"
                    title="To date"
                  />
                  <select
                    value={typeFilter}
                    onChange={(e) => {
                      setTypeFilter(e.target.value as (typeof TX_TYPES)[number]);
                      setPage(1);
                    }}
                    className="rounded-lg border px-3 py-2 text-sm"
                  >
                    {TX_TYPES.map((value) => (
                      <option key={value || "all"} value={value}>
                        {value || "All types"}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="qb-list-toolbar-actions">
                  <button
                    type="button"
                    className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-semibold hover:bg-slate-50"
                    disabled={rows.length === 0}
                    onClick={() => downloadSupplierTransactionsCsv(rows, supplier?.display_name ?? "supplier")}
                  >
                    Export CSV
                  </button>
                  {(dateFrom || dateTo) ? (
                    <button
                      type="button"
                      className="text-xs text-sky-600 hover:underline"
                      onClick={() => {
                        setDateFrom("");
                        setDateTo("");
                        setPage(1);
                      }}
                    >
                      Clear dates
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="text-xs text-sky-600 hover:underline"
                      onClick={() => {
                        setDateFrom(defaultRange.from);
                        setDateTo(defaultRange.to);
                        setPage(1);
                      }}
                    >
                      Last 12 months
                    </button>
                  )}
                </div>
              </>
            }
            header={
              <thead className="border-b bg-slate-50/80 text-[11px] uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3 text-left font-semibold">Date</th>
                  <th className="px-4 py-3 text-left font-semibold">Type</th>
                  <th className="px-4 py-3 text-left font-semibold">No.</th>
                  <th className="max-w-[180px] px-4 py-3 text-left font-semibold">Category</th>
                  <th className="max-w-[200px] px-4 py-3 text-left font-semibold">Memo</th>
                  <th className="px-4 py-3 text-right font-semibold">Total</th>
                  <th className="px-4 py-3 text-right font-semibold">Balance</th>
                  <th className="px-4 py-3 text-left font-semibold">Actions</th>
                </tr>
              </thead>
            }
            rows={
              <>
                {rows.map((row) => (
                  <tr
                    key={`${row.type}-${row.source_id}-${row.date}-${row.ref}`}
                    className="cursor-pointer border-b border-slate-100 hover:bg-sky-50/60"
                    onClick={() => setDrawerRow(row)}
                  >
                    <td className="px-4 py-3 tabular-nums">{row.date}</td>
                    <td className="px-4 py-3 font-medium">{row.type}</td>
                    <td className="px-4 py-3">{row.ref}</td>
                    <td className="max-w-[180px] truncate px-4 py-3 text-slate-600" title={row.category_label}>
                      {row.category_label || "—"}
                    </td>
                    <td className="max-w-[200px] truncate px-4 py-3" dir="auto" title={row.memo}>
                      {row.memo || "—"}
                    </td>
                    <td
                      className={`px-4 py-3 text-right tabular-nums font-medium ${
                        Number.parseFloat(row.amount) < 0 ? "text-rose-700" : "text-slate-900"
                      }`}
                    >
                      {formatAccountingMoney(row.amount, row.currency_code)}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      {row.running_balance != null && row.running_balance !== ""
                        ? formatAccountingMoney(
                            row.running_balance,
                            row.running_balance_currency_code ?? supplier?.currency_code ?? row.currency_code,
                          )
                        : row.balance
                          ? formatAccountingMoney(row.balance, row.currency_code)
                          : "—"}
                    </td>
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          className="text-sky-600 text-xs font-semibold"
                          onClick={() => navigate(row.edit_path)}
                        >
                          View
                        </button>
                        {canDeleteRow(row) ? (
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
                ))}
              </>
            }
          />
        </QbCard>
      </QbPageShell>
        </div>
      </div>

      <QbDrawer
        open={drawerRow !== null}
        title={drawerRow?.type ?? "Transaction"}
        subtitle={drawerRow ? `${drawerRow.date} · Ref ${drawerRow.ref}` : undefined}
        onClose={() => setDrawerRow(null)}
        footer={
          drawerRow ? (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className="inline-flex items-center gap-1 rounded-lg border px-3 py-2 text-sm font-semibold hover:bg-white"
                onClick={() => navigate(drawerRow.edit_path)}
              >
                <ExternalLink className="h-4 w-4" />
                Open record
              </button>
              {canDeleteRow(drawerRow) ? (
                <button
                  type="button"
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-200 px-3 py-2 text-sm font-semibold text-rose-700 hover:bg-rose-50"
                  onClick={() => setDeleteTarget(drawerRow)}
                >
                  <Trash2 className="h-4 w-4" />
                  Delete
                </button>
              ) : null}
            </div>
          ) : null
        }
      >
        {drawerRow ? (
          <dl className="space-y-3 text-sm">
            <div>
              <dt className="text-xs uppercase text-slate-500">Type</dt>
              <dd className="font-medium">{drawerRow.type}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-slate-500">Memo</dt>
              <dd dir="auto">{drawerRow.memo || "—"}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-slate-500">Amount</dt>
              <dd className="font-semibold tabular-nums">
                {formatAccountingMoney(drawerRow.amount, drawerRow.currency_code)}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-slate-500">Running balance</dt>
              <dd className="tabular-nums">
                {drawerRow.running_balance
                  ? formatAccountingMoney(drawerRow.running_balance, supplier?.currency_code ?? drawerRow.currency_code)
                  : "—"}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-slate-500">Status</dt>
              <dd className="capitalize">{drawerRow.status || "—"}</dd>
            </div>
          </dl>
        ) : null}
      </QbDrawer>

      <ConfirmDialog
        open={deleteTarget !== null}
        title={deleteTarget ? `Delete ${deleteTarget.type} ${deleteTarget.ref}?` : "Delete transaction?"}
        loading={deleteMutation.isPending}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget)}
      />
    </DashboardLayout>
  );
}
