import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Plus, Settings2 } from "lucide-react";
import { toast } from "sonner";

import { QbDocumentListShell } from "../components/accounting/qb/QbDocumentListShell";
import { QbListFooterMeta, sortHintFromOrdering } from "../components/accounting/qb/QbListFooterMeta";
import { QbInvoiceCustomerSelect } from "../components/accounting/qb/QbInvoiceCustomerSelect";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbDrawer, QbPageShell } from "../components/expenses/qb/QbShell";
import { QbSortableHeader } from "../components/expenses/qb/QbSortableHeader";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { ExportMenuButton } from "../components/export/ExportMenuButton";
import {
  deleteInvoice,
  exportInvoices,
  fetchInvoices,
  INVOICE_COLUMNS,
  parseCustomerSelection,
  type InvoiceColumnId,
  type InvoiceListRow,
} from "../lib/invoices";
import { getApiErrorMessage } from "../lib/apiErrors";
import { formatExpenseMoney, last12MonthsRange } from "../lib/expenses";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";
import "../styles/quickbooks-invoices.css";

const COLUMN_STORAGE_KEY = "skyline_invoices_columns";

function canDeleteInvoice(_row: InvoiceListRow): boolean {
  return true;
}

function deleteBlockedReason(row: InvoiceListRow): string {
  if (row.status === "paid" || row.status === "partial") {
    return "Deletes linked receive payments and register rows first.";
  }
  return "This invoice will be permanently deleted.";
}

function readColumns(): InvoiceColumnId[] {
  try {
    const raw = sessionStorage.getItem(COLUMN_STORAGE_KEY);
    if (raw) return JSON.parse(raw) as InvoiceColumnId[];
  } catch {
    /* ignore */
  }
  return INVOICE_COLUMNS.filter((c) => c.default).map((c) => c.id);
}

export default function InvoicesPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const defaultRange = last12MonthsRange();

  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState(defaultRange.from);
  const [dateTo, setDateTo] = useState(defaultRange.to);
  const [status, setStatus] = useState("");
  const [customerValue, setCustomerValue] = useState("");
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("-invoice_date");
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [visibleColumns, setVisibleColumns] = useState<InvoiceColumnId[]>(readColumns);
  const [deleteTarget, setDeleteTarget] = useState<InvoiceListRow | null>(null);

  const debouncedSearch = useDebouncedValue(search, 350);
  const { customer_room_id, customer_unit_label } = parseCustomerSelection(customerValue);

  useEffect(() => {
    sessionStorage.setItem(COLUMN_STORAGE_KEY, JSON.stringify(visibleColumns));
  }, [visibleColumns]);

  const listLimit = 20;

  const listQuery = useQuery({
    queryKey: ["invoices", debouncedSearch, dateFrom, dateTo, status, customer_room_id, customer_unit_label, page, ordering],
    queryFn: () =>
      fetchInvoices({
        search: debouncedSearch,
        date_from: dateFrom,
        date_to: dateTo,
        status: status || undefined,
        customer_room_id: customer_room_id ?? undefined,
        customer_unit_label: customer_unit_label || undefined,
        page,
        limit: listLimit,
        ordering,
      }),
    placeholderData: keepPreviousData,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteInvoice,
    onSuccess: () => {
      toast.success("Invoice deleted.");
      setDeleteTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["invoices"] });
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Delete failed.")),
  });

  const rows = listQuery.data?.results ?? [];
  const sortDir = ordering.startsWith("-") ? "desc" : "asc";
  const activeSortKey = ordering.startsWith("-") ? ordering.slice(1) : ordering;
  const show = (id: InvoiceColumnId) => visibleColumns.includes(id);

  const toggleSort = (key: string) => {
    setOrdering((prev) => (prev === key ? `-${key}` : prev === `-${key}` ? key : `-${key}`));
    setPage(1);
  };

  const colSpan = useMemo(() => visibleColumns.length, [visibleColumns]);

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Invoices" subtitle="Customer invoices and balances.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/receive-payments" />
      <QbPageShell
        title="Invoices"
        className="qb-page-compact"
        actions={
          <button type="button" onClick={() => navigate("/dashboard/accounting-team/invoices/new")} className="qb-btn-primary inline-flex items-center gap-1 rounded px-4 py-2 text-sm font-semibold">
            <Plus className="h-4 w-4" />
            New invoice
          </button>
        }
      >
        <QbCard className="overflow-hidden">
          <QbDocumentListShell
            colSpan={colSpan}
            isLoading={listQuery.isLoading && !listQuery.data}
            isError={listQuery.isError}
            isEmpty={!listQuery.isLoading && rows.length === 0}
            emptyTitle="No invoices yet"
            onRetry={() => void listQuery.refetch()}
            emptyAction={
              <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold" onClick={() => navigate("/dashboard/accounting-team/invoices/new")}>
                New invoice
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
                itemLabel="invoice"
                sortHint={sortHintFromOrdering(ordering)}
              />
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
                    placeholder="Search invoices…"
                    className="qb-input min-w-[220px] flex-1 rounded-lg border px-3 py-2.5 text-sm"
                  />
                  <input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
                  <input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
                  <select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm">
                    <option value="">All statuses</option>
                    <option value="open">Open</option>
                    <option value="partial">Partial</option>
                    <option value="paid">Paid</option>
                    <option value="overdue">Overdue</option>
                  </select>
                  <div className="min-w-[220px]">
                    <QbInvoiceCustomerSelect
                      value={customerValue}
                      onChange={(value) => {
                        setCustomerValue(value);
                        setPage(1);
                      }}
                      placeholder="All customers"
                    />
                    {customerValue ? (
                      <button type="button" className="qb-link mt-1 text-xs" onClick={() => { setCustomerValue(""); setPage(1); }}>
                        Clear customer filter
                      </button>
                    ) : null}
                  </div>
                </div>
                <div className="qb-list-toolbar-actions">
                  <button type="button" className="rounded border px-3 py-2 text-sm" onClick={() => setColumnsOpen(true)}>
                    <Settings2 className="mr-1 inline h-4 w-4" />
                    Columns
                  </button>
                  <ExportMenuButton
                    onExport={(format) =>
                      exportInvoices(format, {
                        search: debouncedSearch,
                        date_from: dateFrom,
                        date_to: dateTo,
                        status,
                        customer_room_id: customer_room_id ? String(customer_room_id) : undefined,
                        customer_unit_label: customer_unit_label || undefined,
                      })
                    }
                  />
                </div>
              </>
            }
            header={
              <thead className="border-b text-[11px] uppercase text-slate-500">
                <tr>
                  {show("invoice_no") ? <QbSortableHeader label="Invoice no." sortKey="invoice_no" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} /> : null}
                  {show("customer_label") ? <th className="px-4 py-3 text-left font-semibold">Customer</th> : null}
                  {show("invoice_date") ? <QbSortableHeader label="Invoice date" sortKey="invoice_date" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} /> : null}
                  {show("due_date") ? <QbSortableHeader label="Due date" sortKey="due_date" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} /> : null}
                  {show("status") ? <th className="px-4 py-3 text-left font-semibold">Status</th> : null}
                  {show("total") ? <QbSortableHeader label="Total" sortKey="total" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} align="right" /> : null}
                  {show("balance_due") ? <QbSortableHeader label="Balance due" sortKey="balance_due" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} align="right" /> : null}
                  {show("currency_code") ? <th className="px-4 py-3 text-left font-semibold">Currency</th> : null}
                  {show("actions") ? <th className="px-4 py-3 text-right font-semibold">Actions</th> : null}
                </tr>
              </thead>
            }
            rows={
              <>
                {rows.map((row) => (
                  <tr key={row.id} className="cursor-pointer border-b border-slate-100 hover:bg-slate-50" onClick={() => navigate(`/dashboard/accounting-team/invoices/${row.id}`)}>
                    {show("invoice_no") ? <td className="px-4 py-3 font-medium text-sky-700">{row.invoice_no || row.id}</td> : null}
                    {show("customer_label") ? <td className="px-4 py-3">{row.customer_label}</td> : null}
                    {show("invoice_date") ? <td className="px-4 py-3">{row.invoice_date}</td> : null}
                    {show("due_date") ? <td className="px-4 py-3">{row.due_date ?? "—"}</td> : null}
                    {show("status") ? (
                      <td className="px-4 py-3">
                        <span className={`rounded px-2 py-0.5 text-xs capitalize ${row.status === "paid" ? "bg-emerald-50 text-emerald-700" : row.status === "overdue" ? "bg-amber-50 text-amber-800" : "bg-slate-100 text-slate-700"}`}>
                          {row.status}
                        </span>
                      </td>
                    ) : null}
                    {show("total") ? <td className="px-4 py-3 text-right tabular-nums">{formatExpenseMoney(row.total, row.currency_code ?? "EGP")}</td> : null}
                    {show("balance_due") ? <td className="px-4 py-3 text-right tabular-nums">{formatExpenseMoney(row.balance_due, row.currency_code ?? "EGP")}</td> : null}
                    {show("currency_code") ? <td className="px-4 py-3">{row.currency_code}</td> : null}
                    {show("actions") ? (
                      <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                        <div className="flex flex-wrap items-center justify-end gap-2">
                          {row.status !== "paid" ? (
                            <button
                              type="button"
                              className="qb-link text-sm"
                              onClick={() => {
                                const params = new URLSearchParams();
                                if (row.customer_room_id) params.set("room", String(row.customer_room_id));
                                if (row.customer_unit_label) params.set("unit", row.customer_unit_label);
                                params.set("invoice", String(row.id));
                                navigate(`/dashboard/accounting-team/receive-payments?${params.toString()}`);
                              }}
                            >
                              Receive payment
                            </button>
                          ) : null}
                          <button type="button" className="text-sm text-red-600 hover:underline" onClick={() => setDeleteTarget(row)} title={deleteBlockedReason(row)}>
                            Delete
                          </button>
                        </div>
                      </td>
                    ) : null}
                  </tr>
                ))}
              </>
            }
          />
        </QbCard>
      </QbPageShell>

      <QbDrawer open={columnsOpen} onClose={() => setColumnsOpen(false)} title="Columns">
        <div className="space-y-2 p-4">
          {INVOICE_COLUMNS.map((col) => (
            <label key={col.id} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={visibleColumns.includes(col.id)}
                onChange={(e) =>
                  setVisibleColumns((prev) =>
                    e.target.checked ? [...prev, col.id] : prev.filter((id) => id !== col.id),
                  )
                }
              />
              {col.label}
            </label>
          ))}
        </div>
      </QbDrawer>

      <ConfirmDialog
        open={deleteTarget !== null}
        title={deleteTarget ? `Delete invoice ${deleteTarget.invoice_no || deleteTarget.id}?` : "Delete invoice?"}
        description={
          deleteTarget && (deleteTarget.status === "paid" || deleteTarget.status === "partial")
            ? deleteBlockedReason(deleteTarget)
            : undefined
        }
        loading={deleteMutation.isPending}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
      />
    </DashboardLayout>
  );
}
