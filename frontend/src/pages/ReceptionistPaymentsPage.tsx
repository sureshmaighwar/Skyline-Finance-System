import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { CreditCard, Eye, Filter, Pencil, RefreshCw, Search, Trash2, WalletCards } from "lucide-react";

import api from "../api";
import { apiData } from "../envelope";
import { DashboardLayout, DashboardPageActions } from "../components/dashboard-layout";
import { Badge, Button, Card, CompactFilterBar, DataTable, Drawer, EmptyState, Field, Input, Pagination, SectionHeader, Select, SkeletonRows, SortHeader } from "../components/ui";
import { ClearanceAuditPreview, type PaymentClearanceRow } from "../components/payment-clearance";
import { formatCurrency } from "../lib/utils";

type PaymentRow = {
  id: number;
  reservation_id: number;
  amount: string;
  currency_code?: string | null;
  currency_rate?: string | null;
  payment_method?: string | null;
  transaction_type?: string | null;
  transaction_status: string;
  processed_at?: string | null;
  notes?: string;
  clearance?: PaymentClearanceRow["clearance"] | null;
};

type PaymentsResponse = {
  count: number;
  page: number;
  limit: number;
  total_pages: number;
  results: PaymentRow[];
};

const pageSize = 20;
type SortField = "processed" | "amount" | "reservation" | "status" | "method";

function formatDateTime(value?: string | null): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value.slice(0, 16);
  return new Intl.DateTimeFormat("en-US", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function statusBadgeClass(status: string): string {
  const normalized = status.toLowerCase();
  if (normalized === "completed") return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (normalized === "split") return "border-indigo-200 bg-indigo-50 text-indigo-700";
  if (normalized === "pending") return "border-amber-200 bg-amber-50 text-amber-700";
  return "border-slate-200 bg-slate-50 text-slate-700";
}

function readSortState(ordering: string): { field: SortField; direction: "asc" | "desc" } {
  const [field, direction] = ordering.split("_") as [SortField | undefined, "asc" | "desc" | undefined];
  return {
    field: field || "processed",
    direction: direction || "desc",
  };
}

export default function ReceptionistPaymentsPage() {
  const [filters, setFilters] = useState({
    date_from: "",
    date_to: "",
    reservation_id: "",
    method: "",
    status: "",
    ordering: "processed_desc",
  });
  const [page, setPage] = useState(1);
  const [filterDrawerOpen, setFilterDrawerOpen] = useState(false);
  const [viewRow, setViewRow] = useState<PaymentRow | null>(null);
  const [editRow, setEditRow] = useState<PaymentRow | null>(null);
  const [deleteRow, setDeleteRow] = useState<PaymentRow | null>(null);
  const [form, setForm] = useState({ amount: "", method: "Cash", notes: "", reason: "" });

  const paymentsQuery = useQuery({
    queryKey: ["receptionist-payments", filters, page],
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    refetchOnWindowFocus: false,
    queryFn: async () =>
      apiData<PaymentsResponse>(
        await api.get("/api/transactions/mine/", {
          params: {
            date_from: filters.date_from || undefined,
            date_to: filters.date_to || undefined,
            reservation_id: filters.reservation_id || undefined,
            method: filters.method || undefined,
            status: filters.status || undefined,
            ordering: filters.ordering,
            page,
            limit: pageSize,
          },
        }),
      ),
  });

  const rows = paymentsQuery.data?.results || [];
  const totalPages = paymentsQuery.data?.total_pages || 1;
  const totalAmount = useMemo(() => rows.reduce((sum, row) => sum + Number(row.amount || 0), 0), [rows]);
  const sortState = readSortState(filters.ordering);

  useEffect(() => {
    setPage(1);
  }, [filters]);

  const editMutation = useMutation({
    mutationFn: async () =>
      editRow
        ? apiData(
            await api.patch(`/api/transactions/${editRow.id}/`, {
              amount: form.amount,
              payment_method: form.method,
              notes: form.notes,
              reason: form.reason,
            }),
          )
        : Promise.reject(new Error("No payment selected.")),
    onSuccess: () => {
      setEditRow(null);
      setForm({ amount: "", method: "Cash", notes: "", reason: "" });
      void paymentsQuery.refetch();
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async () =>
      deleteRow
        ? apiData(await api.delete(`/api/transactions/${deleteRow.id}/`, { data: { reason: form.reason } }))
        : Promise.reject(new Error("No payment selected.")),
    onSuccess: () => {
      setDeleteRow(null);
      setForm({ amount: "", method: "Cash", notes: "", reason: "" });
      void paymentsQuery.refetch();
    },
  });

  function clearFilters() {
    setFilters({
      date_from: "",
      date_to: "",
      reservation_id: "",
      method: "",
      status: "",
      ordering: "processed_desc",
    });
    setPage(1);
  }

  const activeFilterCount = [
    filters.date_from,
    filters.date_to,
    filters.method,
    filters.status,
    filters.ordering !== "processed_desc" ? filters.ordering : "",
  ].filter(Boolean).length;

  function toggleSort(field: SortField) {
    setFilters((previous) => {
      const current = readSortState(previous.ordering);
      const nextDirection = current.field === field && current.direction === "asc" ? "desc" : "asc";
      return { ...previous, ordering: `${field}_${nextDirection}` };
    });
  }

  function openEdit(row: PaymentRow) {
    setEditRow(row);
    setForm({ amount: row.amount, method: row.payment_method || "Cash", notes: row.notes || "", reason: "" });
  }

  function toClearanceRow(row: PaymentRow): PaymentClearanceRow | null {
    if (!row.clearance) return null;
    return {
      id: row.clearance.id,
      transaction_id: row.id,
      reservation_id: row.reservation_id,
      amount: row.amount,
      payment_method: row.payment_method,
      transaction_type: row.transaction_type,
      transaction_status: row.transaction_status,
      currency_code: row.currency_code,
      currency_rate: row.currency_rate,
      processed_at: row.processed_at,
      clearance: row.clearance,
    };
  }

  return (
    <DashboardLayout
      role="receptionist"
      title="Payment Transactions"
      subtitle="Review your captured payments with clear filters, responsive cards, and paginated audit-friendly history."
      actions={
        <DashboardPageActions>
          <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">{paymentsQuery.data?.count ?? 0} transaction(s)</Badge>
          <Badge className="border-emerald-200 bg-emerald-50 text-emerald-700">Page total {formatCurrency(totalAmount)}</Badge>
        </DashboardPageActions>
      }
    >
      <div className="space-y-6">
        <Card>
          <SectionHeader
            title="Payment Filters"
            description="Filter by date, reservation, method, status, and sort order before reviewing transactions."
            action={
              <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => void paymentsQuery.refetch()}>
                <RefreshCw className="h-4 w-4" />
                Refresh
              </Button>
            }
          />

          <CompactFilterBar
            searchValue={filters.reservation_id}
            searchPlaceholder="Search by reservation ID"
            onSearchChange={(value) => setFilters((prev) => ({ ...prev, reservation_id: value.replace(/\D/g, "") }))}
            onClear={clearFilters}
            onOpenFilters={() => setFilterDrawerOpen(true)}
            activeFilterCount={activeFilterCount}
          />
          <div className="hidden">
            <Field label="Date from">
              <Input type="date" value={filters.date_from} onChange={(event) => setFilters((prev) => ({ ...prev, date_from: event.target.value }))} />
            </Field>
            <Field label="Date to">
              <Input type="date" value={filters.date_to} onChange={(event) => setFilters((prev) => ({ ...prev, date_to: event.target.value }))} />
            </Field>
            <Field label="Reservation ID">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <Input
                  className="pl-10"
                  inputMode="numeric"
                  placeholder="e.g. 1024"
                  value={filters.reservation_id}
                  onChange={(event) => setFilters((prev) => ({ ...prev, reservation_id: event.target.value.replace(/\D/g, "") }))}
                />
              </div>
            </Field>
            <Field label="Method">
              <Select value={filters.method} onChange={(event) => setFilters((prev) => ({ ...prev, method: event.target.value }))}>
                <option value="">All methods</option>
                <option value="Cash">Cash</option>
                <option value="Instapay">Instapay</option>
                <option value="Others">Others</option>
              </Select>
            </Field>
            <Field label="Status">
              <Select value={filters.status} onChange={(event) => setFilters((prev) => ({ ...prev, status: event.target.value }))}>
                <option value="">All statuses</option>
                <option value="completed">Completed</option>
                <option value="split">Split</option>
                <option value="pending">Pending</option>
              </Select>
            </Field>
            <Field label="Sort by">
              <Select value={filters.ordering} onChange={(event) => setFilters((prev) => ({ ...prev, ordering: event.target.value }))}>
                <option value="processed_desc">Newest first</option>
                <option value="processed_asc">Oldest first</option>
                <option value="amount_desc">Highest amount</option>
                <option value="amount_asc">Lowest amount</option>
                <option value="reservation_desc">Highest reservation</option>
                <option value="reservation_asc">Lowest reservation</option>
                <option value="status_asc">Status A-Z</option>
                <option value="status_desc">Status Z-A</option>
                <option value="method_asc">Method A-Z</option>
                <option value="method_desc">Method Z-A</option>
              </Select>
            </Field>
            <div className="flex items-end sm:col-span-2 xl:col-span-6 xl:justify-end">
              <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={clearFilters}>
                <Filter className="h-4 w-4" />
                Clear filters
              </Button>
            </div>
          </div>
        </Card>

        <Card>
          <SectionHeader
            title="Payment History"
            description="Only transactions captured by the current receptionist are shown here."
            action={
              <>
                <Badge className="border-slate-200 bg-slate-50 text-slate-600">Paginated list</Badge>
                <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => void paymentsQuery.refetch()}>
                  <RefreshCw className="h-4 w-4" />
                  Refresh listing
                </Button>
              </>
            }
          />
          <div className="px-4 pb-4 sm:px-6 sm:pb-6">
            {paymentsQuery.isLoading ? (
              <SkeletonRows rows={8} />
            ) : rows.length > 0 ? (
              <>
                <div className="space-y-3 md:hidden">
                  {rows.map((row) => (
                    <Card key={row.id} className="p-4 shadow-none">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <p className="text-base font-semibold text-slate-900">Transaction #{row.id}</p>
                          <p className="text-sm text-slate-500">Reservation {row.reservation_id}</p>
                        </div>
                        <Badge className={statusBadgeClass(row.transaction_status)}>{row.transaction_status}</Badge>
                      </div>

                      <div className="mt-4 grid gap-3 sm:grid-cols-2">
                        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                          <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Amount</p>
                          <p className="mt-2 text-sm font-semibold text-slate-900">{formatCurrency(row.amount)}</p>
                        </div>
                        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                          <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Method</p>
                          <p className="mt-2 text-sm text-slate-700">{row.payment_method || "-"}</p>
                        </div>
                        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                          <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Currency</p>
                          <p className="mt-2 text-sm text-slate-700">
                            {row.currency_code || "-"} {row.currency_rate ? `at ${Number(row.currency_rate).toFixed(2)}` : ""}
                          </p>
                        </div>
                        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                          <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Processed</p>
                          <p className="mt-2 text-sm text-slate-700">{formatDateTime(row.processed_at)}</p>
                        </div>
                      </div>
                      <div className="mt-4 flex flex-wrap gap-2">
                        <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setViewRow(row)}>
                          <Eye className="h-4 w-4" />
                          View
                        </Button>
                        <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => openEdit(row)} disabled={row.clearance?.clearance_status === "approved_head"}>
                          <Pencil className="h-4 w-4" />
                          Edit
                        </Button>
                        <Button variant="danger" className="w-auto" onClick={() => setDeleteRow(row)} disabled={row.clearance?.clearance_status === "approved_head"}>
                          <Trash2 className="h-4 w-4" />
                          Delete
                        </Button>
                      </div>
                    </Card>
                  ))}
                </div>

                <div className="hidden min-w-0 md:block">
                  <DataTable
                    columns={[
                      "Transaction",
                      <SortHeader
                        key="reservation"
                        label="Reservation"
                        active={sortState.field === "reservation"}
                        direction={sortState.direction}
                        onClick={() => toggleSort("reservation")}
                      />,
                      <SortHeader
                        key="amount"
                        label="Amount"
                        active={sortState.field === "amount"}
                        direction={sortState.direction}
                        onClick={() => toggleSort("amount")}
                      />,
                      <SortHeader
                        key="method"
                        label="Method"
                        active={sortState.field === "method"}
                        direction={sortState.direction}
                        onClick={() => toggleSort("method")}
                      />,
                      "Currency",
                      "Rate",
                      <SortHeader
                        key="status"
                        label="Status"
                        active={sortState.field === "status"}
                        direction={sortState.direction}
                        onClick={() => toggleSort("status")}
                      />,
                      <SortHeader
                        key="processed"
                        label="Processed"
                        active={sortState.field === "processed"}
                        direction={sortState.direction}
                        onClick={() => toggleSort("processed")}
                      />,
                      "Actions",
                    ]}
                    scrollClassName="max-h-[62vh] overflow-auto"
                    stickyHeader
                  >
                    {rows.map((row) => (
                      <tr key={row.id} className="hover:bg-slate-50/80">
                        <td className="px-4 py-3 font-medium text-slate-900">#{row.id}</td>
                        <td className="px-4 py-3 text-slate-700">{row.reservation_id}</td>
                        <td className="px-4 py-3 font-semibold text-slate-900">{formatCurrency(row.amount)}</td>
                        <td className="px-4 py-3 text-slate-700">{row.payment_method || "-"}</td>
                        <td className="px-4 py-3 text-slate-700">{row.currency_code || "-"}</td>
                        <td className="px-4 py-3 text-slate-700">{row.currency_rate ? Number(row.currency_rate).toFixed(2) : "-"}</td>
                        <td className="px-4 py-3">
                          <Badge className={statusBadgeClass(row.transaction_status)}>{row.transaction_status}</Badge>
                        </td>
                        <td className="px-4 py-3 text-slate-500">{formatDateTime(row.processed_at)}</td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-2">
                          <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => setViewRow(row)}>
                            <Eye className="h-3.5 w-3.5" />
                          </Button>
                          <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => openEdit(row)} disabled={row.clearance?.clearance_status === "approved_head"}>
                            <Pencil className="h-3.5 w-3.5" />
                          </Button>
                          <Button variant="danger" className="w-auto px-2 py-1 text-xs" onClick={() => setDeleteRow(row)} disabled={row.clearance?.clearance_status === "approved_head"}>
                            <Trash2 className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </td>
                      </tr>
                    ))}
                  </DataTable>
                </div>
              </>
            ) : (
              <EmptyState
                title="No payment transactions found"
                description="Try clearing filters, changing the date range, or capture a new payment from the Reception Desk."
                action={<WalletCards className="h-5 w-5 text-indigo-500" />}
              />
            )}

            <Pagination page={page} totalPages={totalPages} onPageChange={setPage} />
          </div>
        </Card>
      </div>

      <Drawer
        open={filterDrawerOpen}
        onClose={() => setFilterDrawerOpen(false)}
        title="Custom payment filters"
        description="Pick detailed filters only when needed. Changes auto-apply to your payment list."
      >
        <div className="space-y-5">
          <div>
            <p className="text-sm font-medium text-slate-700">Shortcut filters</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setFilters((prev) => ({ ...prev, status: "completed" }))}>
                Completed
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setFilters((prev) => ({ ...prev, method: "Cash" }))}>
                Cash
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setFilters((prev) => ({ ...prev, method: "Instapay" }))}>
                Instapay
              </Button>
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Date from">
              <Input type="date" value={filters.date_from} onChange={(event) => setFilters((prev) => ({ ...prev, date_from: event.target.value }))} />
            </Field>
            <Field label="Date to">
              <Input type="date" value={filters.date_to} onChange={(event) => setFilters((prev) => ({ ...prev, date_to: event.target.value }))} />
            </Field>
            <Field label="Method">
              <Select value={filters.method} onChange={(event) => setFilters((prev) => ({ ...prev, method: event.target.value }))}>
                <option value="">All methods</option>
                <option value="Cash">Cash</option>
                <option value="Instapay">Instapay</option>
                <option value="Others">Others</option>
              </Select>
            </Field>
            <Field label="Status">
              <Select value={filters.status} onChange={(event) => setFilters((prev) => ({ ...prev, status: event.target.value }))}>
                <option value="">All statuses</option>
                <option value="completed">Completed</option>
                <option value="pending">Pending</option>
                <option value="failed">Failed</option>
              </Select>
            </Field>
            <Field label="Sort by">
              <Select value={filters.ordering} onChange={(event) => setFilters((prev) => ({ ...prev, ordering: event.target.value }))}>
                <option value="processed_desc">Newest first</option>
                <option value="processed_asc">Oldest first</option>
                <option value="amount_desc">Highest amount</option>
                <option value="amount_asc">Lowest amount</option>
                <option value="reservation_desc">Highest reservation</option>
                <option value="reservation_asc">Lowest reservation</option>
                <option value="status_asc">Status A-Z</option>
                <option value="status_desc">Status Z-A</option>
                <option value="method_asc">Method A-Z</option>
                <option value="method_desc">Method Z-A</option>
              </Select>
            </Field>
          </div>
          <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={clearFilters}>
            <Filter className="h-4 w-4" />
            Clear all payment filters
          </Button>
        </div>
      </Drawer>

      <Drawer open={Boolean(viewRow)} onClose={() => setViewRow(null)} title="Payment details" description="View payment details and audit reasons.">
        {viewRow ? (
          <div className="space-y-4">
            <Card className="p-4 shadow-none">
              <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Transaction</p>
              <p className="mt-2 font-semibold text-slate-900">#{viewRow.id}</p>
              <p className="mt-1 text-sm text-slate-500">Reservation {viewRow.reservation_id}</p>
            </Card>
            {toClearanceRow(viewRow) ? <ClearanceAuditPreview row={toClearanceRow(viewRow)!} /> : null}
          </div>
        ) : null}
      </Drawer>

      <Drawer open={Boolean(editRow)} onClose={() => setEditRow(null)} title="Edit payment" description="Editing requires a reason and resets approval for review.">
        <div className="space-y-4">
          <Field label="Amount">
            <Input value={form.amount} onChange={(event) => setForm((prev) => ({ ...prev, amount: event.target.value }))} />
          </Field>
          <Field label="Payment method">
            <Select value={form.method} onChange={(event) => setForm((prev) => ({ ...prev, method: event.target.value }))}>
              <option value="Cash">Cash</option>
              <option value="Instapay">Instapay</option>
              <option value="Others">Others</option>
            </Select>
          </Field>
          <Field label="Notes">
            <Input value={form.notes} onChange={(event) => setForm((prev) => ({ ...prev, notes: event.target.value }))} />
          </Field>
          <Field label="Reason for edit">
            <Input value={form.reason} onChange={(event) => setForm((prev) => ({ ...prev, reason: event.target.value }))} placeholder="Explain why this payment is being edited" />
          </Field>
          <Button className="w-full" loading={editMutation.isPending} disabled={form.reason.trim().length < 10 || !form.amount} onClick={() => editMutation.mutate()}>
            Save edit
          </Button>
        </div>
      </Drawer>

      <Drawer open={Boolean(deleteRow)} onClose={() => setDeleteRow(null)} title="Delete payment" description="Deletion is soft and requires an audit reason.">
        <div className="space-y-4">
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            Transaction #{deleteRow?.id} will be marked deleted and remain visible in audit history.
          </div>
          <Field label="Reason for delete">
            <Input value={form.reason} onChange={(event) => setForm((prev) => ({ ...prev, reason: event.target.value }))} placeholder="Explain why this payment is being deleted" />
          </Field>
          <Button variant="danger" className="w-full" loading={deleteMutation.isPending} disabled={form.reason.trim().length < 10} onClick={() => deleteMutation.mutate()}>
            Delete payment
          </Button>
        </div>
      </Drawer>
    </DashboardLayout>
  );
}
