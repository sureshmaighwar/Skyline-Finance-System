import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CreditCard, Eye, Filter, Loader2, Pencil, RefreshCw, Search, Settings2, Trash2, WalletCards } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { bootstrapSession } from "../authSession";
import { apiData } from "../envelope";
import { defaultPaymentFilters, periodToDateRange, type PeriodPreset } from "../lib/dateRange";
import { DashboardLayout, DashboardPageActions } from "../components/dashboard-layout";
import { Badge, Button, Card, CompactFilterBar, DataTable, Drawer, EmptyState, Field, Input, Modal, Pagination, SectionHeader, Select, SkeletonRows, SortHeader } from "../components/ui";
import { ClearanceAuditPreview, type PaymentClearanceRow } from "../components/payment-clearance";
import { PaymentCollectionTable } from "../components/PaymentCollectionTable";
import { AmountInput } from "../components/AmountInput";
import { isReceptionEditWindowOpen } from "../lib/receptionEditWindow";
import { formatDateTimeCompact } from "../lib/formatDate";
import { parseAmountInput } from "../lib/numberFormat";
import { cn, formatCurrency } from "../lib/utils";

/** Single toast slot — new warnings replace the previous one. */
const PAYMENT_ACTION_TOAST_ID = "receptionist-payment-action";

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
  room_name?: string;
  can_edit?: boolean;
  can_delete?: boolean;
  editable_until?: string | null;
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

type PaymentColumnKey =
  | "transaction"
  | "room"
  | "reservation"
  | "amount"
  | "method"
  | "currency"
  | "rate"
  | "status"
  | "processed"
  | "notes"
  | "actions";

const PAYMENT_COLUMN_LABELS: Record<PaymentColumnKey, string> = {
  transaction: "Transaction",
  room: "Room",
  reservation: "Reservation",
  amount: "Amount",
  method: "Method",
  currency: "Currency",
  rate: "Rate",
  status: "Status",
  processed: "Processed",
  notes: "Notes",
  actions: "Actions",
};

const DEFAULT_VISIBLE_COLUMNS: PaymentColumnKey[] = [
  "transaction",
  "room",
  "reservation",
  "amount",
  "method",
  "currency",
  "rate",
  "status",
  "processed",
  "actions",
];

function formatDateTime(value?: string | null): string {
  return formatDateTimeCompact(value);
}

function apiErrorMessage(error: unknown, fallback: string): string {
  const data =
    typeof error === "object" && error !== null && "response" in error
      ? (error as { response?: { data?: { message?: string; error?: string } } }).response?.data
      : undefined;
  return data?.message || data?.error || fallback;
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
  const [filters, setFilters] = useState(defaultPaymentFilters);
  const [page, setPage] = useState(1);
  const [filterDrawerOpen, setFilterDrawerOpen] = useState(false);
  const [showColumnOptions, setShowColumnOptions] = useState(false);
  const [visibleColumns, setVisibleColumns] = useState<PaymentColumnKey[]>(DEFAULT_VISIBLE_COLUMNS);
  const [viewRow, setViewRow] = useState<PaymentRow | null>(null);
  const [editRow, setEditRow] = useState<PaymentRow | null>(null);
  const [deleteRow, setDeleteRow] = useState<PaymentRow | null>(null);
  const [form, setForm] = useState({ amount: "", method: "Cash", notes: "", currency_code: "EGP" });
  const [showEditConfirm, setShowEditConfirm] = useState(false);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [sessionReady, setSessionReady] = useState(false);
  /** Re-evaluate 30-minute edit window without waiting for refetch */
  const [editWindowTick, setEditWindowTick] = useState(0);

  useEffect(() => {
    let cancelled = false;
    bootstrapSession().then((ok) => {
      if (!cancelled) setSessionReady(ok);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => setEditWindowTick((value) => value + 1), 15_000);
    return () => window.clearInterval(timer);
  }, []);

  const queryClient = useQueryClient();

  const paymentsQuery = useQuery({
    queryKey: ["receptionist-payments", filters, page],
    enabled: sessionReady,
    placeholderData: keepPreviousData,
    staleTime: 0,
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
  void editWindowTick;

  useEffect(() => {
    setPage(1);
  }, [filters]);

  const editMutation = useMutation({
    mutationFn: async () =>
      editRow
        ? apiData(
            await api.patch(`/api/transactions/${editRow.id}/`, {
              amount: parseAmountInput(form.amount),
              payment_method: form.method,
              notes: form.notes,
            }),
          )
        : Promise.reject(new Error("No payment selected.")),
    onSuccess: () => {
      toast.success("Payment updated.");
      setEditRow(null);
      setShowEditConfirm(false);
      setForm({ amount: "", method: "Cash", notes: "", currency_code: "EGP" });
      void queryClient.invalidateQueries({ queryKey: ["collection-stats"] });
      void queryClient.invalidateQueries({ queryKey: ["reservation-current-stay"] });
      void paymentsQuery.refetch();
    },
    onError: (error: unknown) => {
      toast.error(apiErrorMessage(error, "Failed to update payment."), { id: PAYMENT_ACTION_TOAST_ID });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async () =>
      deleteRow
        ? apiData(await api.patch(`/api/transactions/${deleteRow.id}/hide/`, {}))
        : Promise.reject(new Error("No payment selected.")),
    onSuccess: () => {
      toast.success("Payment removed. The amount has been returned to the reservation balance.");
      setDeleteRow(null);
      setShowDeleteConfirm(false);
      setForm({ amount: "", method: "Cash", notes: "", currency_code: "EGP" });
      void queryClient.invalidateQueries({ queryKey: ["collection-stats"] });
      void queryClient.invalidateQueries({ queryKey: ["reservation-current-stay"] });
      void paymentsQuery.refetch();
    },
    onError: (error: unknown) => {
      toast.error(apiErrorMessage(error, "Failed to remove payment."), { id: PAYMENT_ACTION_TOAST_ID });
    },
  });

  function isHeadApproved(row: PaymentRow): boolean {
    return row.clearance?.clearance_status === "approved_head";
  }

  function isEditAllowed(row: PaymentRow): boolean {
    if (isHeadApproved(row)) return false;
    return isReceptionEditWindowOpen(row);
  }

  function isDeleteAllowed(row: PaymentRow): boolean {
    if (isHeadApproved(row)) return false;
    return isReceptionEditWindowOpen(row);
  }

  function showPaymentActionToast(message: string) {
    toast.warning(message, { id: PAYMENT_ACTION_TOAST_ID });
  }

  function tryOpenEdit(row: PaymentRow) {
    if (isHeadApproved(row)) {
      showPaymentActionToast("This payment is fully approved and cannot be edited.");
      return;
    }
    if (!isReceptionEditWindowOpen(row)) {
      showPaymentActionToast("You can no longer edit this payment. The 30-minute reception window has expired.");
      return;
    }
    openEdit(row);
  }

  function tryOpenDelete(row: PaymentRow) {
    if (isHeadApproved(row)) {
      showPaymentActionToast("This payment is fully approved and cannot be hidden.");
      return;
    }
    if (!isReceptionEditWindowOpen(row)) {
      showPaymentActionToast("You can no longer hide this payment. The 30-minute reception window has expired.");
      return;
    }
    setDeleteRow(row);
  }

  function renderPaymentActions(row: PaymentRow, layout: "table" | "card") {
    const editAllowed = isEditAllowed(row);
    const deleteAllowed = isDeleteAllowed(row);
    const compact = layout === "table";
    const iconClass = compact ? "h-3.5 w-3.5" : "h-4 w-4";
    const padClass = compact ? "px-2 py-1 text-xs" : "w-auto";

    return (
      <div className="flex flex-wrap gap-2">
        <Button
          variant="ghost"
          className={cn("border border-slate-200 bg-white text-slate-700 hover:bg-slate-50", padClass, compact ? "w-auto" : "")}
          onClick={() => setViewRow(row)}
        >
          <Eye className={iconClass} />
          {!compact ? " View" : null}
        </Button>
        <Button
          variant="ghost"
          className={cn(
            padClass,
            compact ? "w-auto" : "",
            editAllowed
              ? "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              : "cursor-not-allowed border border-slate-200 bg-slate-100 text-slate-400 hover:bg-slate-100",
          )}
          onClick={() => tryOpenEdit(row)}
          title={editAllowed ? "Edit payment" : "Edit window closed (30 minutes)"}
          aria-label={editAllowed ? "Edit payment" : "Edit unavailable — time limit expired"}
        >
          <Pencil className={iconClass} />
          {!compact ? " Edit" : null}
        </Button>
        <Button
          variant={deleteAllowed ? "danger" : "ghost"}
          className={cn(
            padClass,
            compact ? "w-auto" : "",
            deleteAllowed
              ? ""
              : "cursor-not-allowed border border-slate-200 bg-slate-100 text-slate-400 hover:bg-slate-100",
          )}
          onClick={() => tryOpenDelete(row)}
          title={deleteAllowed ? "Hide payment" : "Hide window closed (30 minutes)"}
          aria-label={deleteAllowed ? "Hide payment" : "Hide unavailable — time limit expired"}
        >
          <Trash2 className={iconClass} />
          {!compact ? " Delete" : null}
        </Button>
      </div>
    );
  }

  function applyPeriodPreset(preset: PeriodPreset) {
    const range = periodToDateRange(preset, filters.date_from, filters.date_to);
    setFilters((prev) => ({ ...prev, period: preset, date_from: range.date_from, date_to: range.date_to }));
    setPage(1);
  }

  function clearFilters() {
    setFilters(defaultPaymentFilters());
    setVisibleColumns(DEFAULT_VISIBLE_COLUMNS);
    setPage(1);
  }

  function toggleColumn(column: PaymentColumnKey) {
    setVisibleColumns((prev) => {
      if (prev.includes(column)) {
        if (prev.length <= 1) return prev;
        return prev.filter((item) => item !== column);
      }
      return [...prev, column];
    });
  }

  const activeFilterCount = [
    filters.period !== "daily" ? filters.period : "",
    filters.method,
    filters.status,
    filters.reservation_id,
    filters.ordering !== "processed_desc" ? filters.ordering : "",
    visibleColumns.length !== DEFAULT_VISIBLE_COLUMNS.length ? "columns" : "",
  ].filter(Boolean).length;

  async function refreshPaymentHistory() {
    if (!sessionReady) {
      toast.warning("Session is still loading. Please wait a moment.");
      return;
    }
    const result = await paymentsQuery.refetch();
    if (result.isError) {
      const message =
        result.error instanceof Error ? result.error.message : "Could not refresh the payment list.";
      toast.error(message, { id: PAYMENT_ACTION_TOAST_ID });
    }
  }

  const isRefreshingList = paymentsQuery.isFetching && Boolean(paymentsQuery.data);

  function toggleSort(field: SortField) {
    setFilters((previous) => {
      const current = readSortState(previous.ordering);
      const nextDirection = current.field === field && current.direction === "asc" ? "desc" : "asc";
      return { ...previous, ordering: `${field}_${nextDirection}` };
    });
  }

  function openEdit(row: PaymentRow) {
    setEditRow(row);
    setForm({
      amount: row.amount,
      method: row.payment_method || "Cash",
      notes: row.notes || "",
      currency_code: row.currency_code || "EGP",
    });
  }

  const editNotesRequired = form.method === "Other";
  const editCurrencyLocked = form.method === "Instapay" || form.method === "Visa";

  const periodLabels: Record<PeriodPreset, string> = {
    daily: "Daily (today)",
    weekly: "Weekly (Mon–Sun)",
    monthly: "Monthly",
    yearly: "Yearly",
    custom: "Custom range",
  };

  function renderColumnHeader(column: PaymentColumnKey) {
    if (column === "reservation") {
      return (
        <SortHeader
          key="reservation"
          label="Reservation"
          active={sortState.field === "reservation"}
          direction={sortState.direction}
          onClick={() => toggleSort("reservation")}
        />
      );
    }
    if (column === "amount") {
      return (
        <SortHeader
          key="amount"
          label="Amount"
          active={sortState.field === "amount"}
          direction={sortState.direction}
          onClick={() => toggleSort("amount")}
        />
      );
    }
    if (column === "method") {
      return (
        <SortHeader
          key="method"
          label="Method"
          active={sortState.field === "method"}
          direction={sortState.direction}
          onClick={() => toggleSort("method")}
        />
      );
    }
    if (column === "status") {
      return (
        <SortHeader
          key="status"
          label="Status"
          active={sortState.field === "status"}
          direction={sortState.direction}
          onClick={() => toggleSort("status")}
        />
      );
    }
    if (column === "processed") {
      return (
        <SortHeader
          key="processed"
          label="Processed"
          active={sortState.field === "processed"}
          direction={sortState.direction}
          onClick={() => toggleSort("processed")}
        />
      );
    }
    return PAYMENT_COLUMN_LABELS[column];
  }

  function renderColumnCell(column: PaymentColumnKey, row: PaymentRow) {
    switch (column) {
      case "transaction":
        return <span className="font-medium text-slate-900">#{row.id}</span>;
      case "room":
        return row.room_name || "—";
      case "reservation":
        return row.reservation_id;
      case "amount":
        return <span className="font-semibold text-slate-900">{formatCurrency(row.amount)}</span>;
      case "method":
        return row.payment_method || "-";
      case "currency":
        return row.currency_code || "-";
      case "rate":
        return row.currency_rate ? Number(row.currency_rate).toFixed(2) : "-";
      case "status":
        return <Badge className={statusBadgeClass(row.transaction_status)}>{row.transaction_status}</Badge>;
      case "processed":
        return <span className="whitespace-nowrap text-slate-500">{formatDateTime(row.processed_at)}</span>;
      case "notes":
        return <span className="max-w-48 truncate text-slate-600">{row.notes?.trim() || "—"}</span>;
      case "actions":
        return renderPaymentActions(row, "table");
      default:
        return null;
    }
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
        <PaymentCollectionTable />

        <Card>
          <SectionHeader
            title="Payment Filters"
            description="Filter by date, reservation, method, status, and sort order. Use Refresh listing below to reload the table."
          />

          <CompactFilterBar
            searchValue={filters.reservation_id}
            searchPlaceholder="Search by reservation ID"
            onSearchChange={(value) => setFilters((prev) => ({ ...prev, reservation_id: value.replace(/\D/g, "") }))}
            onClear={clearFilters}
            onOpenFilters={() => setFilterDrawerOpen(true)}
            activeFilterCount={activeFilterCount}
          />
          <p className="mt-2 text-xs text-slate-500">
            Showing payments from <span className="font-medium text-slate-700">{filters.date_from}</span> to{" "}
            <span className="font-medium text-slate-700">{filters.date_to}</span>
            {filters.period === "daily" ? " (today by default)" : ` · ${periodLabels[filters.period]}`}
          </p>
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
                <option value="Visa">Visa</option>
                <option value="Other">Other</option>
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
            description={`Only your captured payments between ${filters.date_from} and ${filters.date_to}. Change period in Custom filters.`}
            action={
              <div className="flex w-full flex-wrap items-center justify-end gap-2 sm:w-auto">
                <Badge className="border-slate-200 bg-slate-50 text-slate-600">Paginated list</Badge>
                <Button
                  type="button"
                  variant="ghost"
                  className="w-auto border border-slate-200 bg-white"
                  loading={isRefreshingList}
                  disabled={!sessionReady || paymentsQuery.isFetching}
                  onClick={() => void refreshPaymentHistory()}
                >
                  {!isRefreshingList ? <RefreshCw className="h-4 w-4" /> : null}
                  Refresh listing
                </Button>
              </div>
            }
          />
          <div className="relative px-4 pb-4 sm:px-6 sm:pb-6">
            {isRefreshingList ? (
              <div
                className="pointer-events-none absolute inset-x-4 top-0 z-10 flex justify-center rounded-lg bg-white/80 py-3 sm:inset-x-6"
                aria-live="polite"
              >
                <span className="inline-flex items-center gap-2 text-sm font-medium text-indigo-700">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Updating payment list…
                </span>
              </div>
            ) : null}
            {!sessionReady || paymentsQuery.isLoading ? (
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
                          <p className="mt-2 whitespace-nowrap text-sm text-slate-700">{formatDateTime(row.processed_at)}</p>
                        </div>
                      </div>
                      <div className="mt-4">{renderPaymentActions(row, "card")}</div>
                    </Card>
                  ))}
                </div>

                <div className="hidden min-w-0 md:block">
                  <DataTable
                    columns={visibleColumns.map((column) => renderColumnHeader(column))}
                    scrollClassName="max-h-[62vh] overflow-auto"
                    stickyHeader
                  >
                    {rows.map((row) => (
                      <tr key={row.id} className="hover:bg-slate-50/80">
                        {visibleColumns.map((column) => (
                          <td key={column} className="px-4 py-3 text-slate-700">
                            {renderColumnCell(column, row)}
                          </td>
                        ))}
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
          <Field label="Period">
            <Select
              value={filters.period}
              onChange={(event) => {
                const preset = event.target.value as PeriodPreset;
                if (preset === "custom") {
                  setFilters((prev) => ({ ...prev, period: "custom" }));
                } else {
                  applyPeriodPreset(preset);
                }
              }}
            >
              {(Object.keys(periodLabels) as PeriodPreset[]).map((preset) => (
                <option key={preset} value={preset}>
                  {periodLabels[preset]}
                </option>
              ))}
            </Select>
          </Field>
          <p className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
            Active range: <span className="font-semibold text-slate-800">{filters.date_from}</span> →{" "}
            <span className="font-semibold text-slate-800">{filters.date_to}</span>
          </p>
          {filters.period === "custom" ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="From">
                <Input
                  type="date"
                  value={filters.date_from}
                  onChange={(event) =>
                    setFilters((prev) => ({
                      ...prev,
                      period: "custom",
                      date_from: event.target.value,
                      date_to: prev.date_to || event.target.value,
                    }))
                  }
                />
              </Field>
              <Field label="To">
                <Input
                  type="date"
                  value={filters.date_to}
                  onChange={(event) => setFilters((prev) => ({ ...prev, period: "custom", date_to: event.target.value }))}
                />
              </Field>
            </div>
          ) : null}
          <div>
            <p className="text-sm font-medium text-slate-700">Quick filters</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => applyPeriodPreset("daily")}>
                Today
              </Button>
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
            <Field label="Method">
              <Select value={filters.method} onChange={(event) => setFilters((prev) => ({ ...prev, method: event.target.value }))}>
                <option value="">All methods</option>
                <option value="Cash">Cash</option>
                <option value="Instapay">Instapay</option>
                <option value="Visa">Visa</option>
                <option value="Other">Other</option>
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
            <div className="sm:col-span-2">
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
          </div>
          <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4">
            <button
              type="button"
              className="flex w-full items-center justify-between text-sm font-semibold text-slate-800"
              onClick={() => setShowColumnOptions((open) => !open)}
            >
              <span className="inline-flex items-center gap-2">
                <Settings2 className="h-4 w-4 text-indigo-600" />
                Table columns
              </span>
              <span className="text-xs font-normal text-slate-500">{visibleColumns.length} visible</span>
            </button>
            {showColumnOptions ? (
              <div className="mt-4 grid gap-2 sm:grid-cols-2">
                {(Object.keys(PAYMENT_COLUMN_LABELS) as PaymentColumnKey[]).map((column) => (
                  <label key={column} className="flex cursor-pointer items-center gap-2 rounded-lg border border-white bg-white px-3 py-2 text-sm text-slate-700 shadow-sm">
                    <input
                      type="checkbox"
                      className="h-4 w-4 rounded border-slate-300 text-indigo-600"
                      checked={visibleColumns.includes(column)}
                      onChange={() => toggleColumn(column)}
                    />
                    {PAYMENT_COLUMN_LABELS[column]}
                  </label>
                ))}
              </div>
            ) : null}
          </div>
          <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={clearFilters}>
            <Filter className="h-4 w-4" />
            Reset to today & default columns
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

      <Drawer open={Boolean(editRow)} onClose={() => { setEditRow(null); setShowEditConfirm(false); }} title="Edit payment" description="Update amount or method. Reservation balance will adjust automatically.">
        <div className="space-y-4">
          <Field label="Amount">
            <AmountInput value={form.amount} onChange={(parsed) => setForm((prev) => ({ ...prev, amount: parsed }))} />
          </Field>
          <Field label="Payment method">
            <Select
              value={form.method}
              onChange={(event) => {
                const method = event.target.value;
                setForm((prev) => ({
                  ...prev,
                  method,
                  currency_code: method === "Instapay" || method === "Visa" ? "EGP" : prev.currency_code,
                }));
              }}
            >
              <option value="Cash">Cash</option>
              <option value="Instapay">Instapay</option>
              <option value="Visa">Visa</option>
              <option value="Other">Other</option>
            </Select>
          </Field>
          <Field label="Currency">
            <Input value={form.currency_code} readOnly disabled className={editCurrencyLocked ? "bg-slate-100" : undefined} />
          </Field>
          <Field label={editNotesRequired ? "Notes (required)" : "Notes"}>
            <Input value={form.notes} onChange={(event) => setForm((prev) => ({ ...prev, notes: event.target.value }))} />
          </Field>
          <Button
            className="w-full"
            disabled={!form.amount || (editNotesRequired && !form.notes.trim())}
            onClick={() => setShowEditConfirm(true)}
          >
            Review edit
          </Button>
        </div>
      </Drawer>

      <Drawer open={Boolean(deleteRow)} onClose={() => { setDeleteRow(null); setShowDeleteConfirm(false); }} title="Remove payment" description="Within 30 minutes, reception can remove a payment. The amount returns to the reservation balance.">
        <div className="space-y-4">
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            Transaction #{deleteRow?.id} · {formatCurrency(deleteRow?.amount || 0)} {deleteRow?.currency_code || ""} will be removed.
            Any paid amount will be added back to the reservation pending balance.
          </div>
          <Button variant="danger" className="w-full" onClick={() => setShowDeleteConfirm(true)}>
            Review removal
          </Button>
        </div>
      </Drawer>

      <Modal
        open={showEditConfirm && Boolean(editRow)}
        onClose={() => setShowEditConfirm(false)}
        title="Confirm payment edit"
        maxWidthClass="max-w-md"
      >
        {editRow ? (
          <div className="space-y-4">
            <p className="text-sm text-slate-600">
              Update transaction <strong>#{editRow.id}</strong> from{" "}
              <strong>
                {formatCurrency(editRow.amount)} {editRow.currency_code || ""}
              </strong>{" "}
              to{" "}
              <strong>
                {formatCurrency(parseAmountInput(form.amount) || 0)} {form.currency_code}
              </strong>
              ? The reservation balance will adjust accordingly.
            </p>
            <div className="flex gap-2">
              <Button variant="ghost" className="flex-1 border border-slate-200" onClick={() => setShowEditConfirm(false)}>
                Cancel
              </Button>
              <Button className="flex-1" loading={editMutation.isPending} onClick={() => editMutation.mutate()}>
                Confirm edit
              </Button>
            </div>
          </div>
        ) : null}
      </Modal>

      <Modal
        open={showDeleteConfirm && Boolean(deleteRow)}
        onClose={() => setShowDeleteConfirm(false)}
        title="Confirm payment removal"
        maxWidthClass="max-w-md"
      >
        {deleteRow ? (
          <div className="space-y-4">
            <p className="text-sm text-slate-600">
              Remove transaction <strong>#{deleteRow.id}</strong> ({formatCurrency(deleteRow.amount)} {deleteRow.currency_code || ""})?
              This amount will return to reservation <strong>{deleteRow.reservation_id}</strong> as pending balance.
            </p>
            <div className="flex gap-2">
              <Button variant="ghost" className="flex-1 border border-slate-200" onClick={() => setShowDeleteConfirm(false)}>
                Cancel
              </Button>
              <Button variant="danger" className="flex-1" loading={deleteMutation.isPending} onClick={() => deleteMutation.mutate()}>
                Confirm removal
              </Button>
            </div>
          </div>
        ) : null}
      </Modal>
    </DashboardLayout>
  );
}
