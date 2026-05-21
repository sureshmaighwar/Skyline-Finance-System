import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { CheckSquare, CircleDashed, Download, Eye, Filter, Pencil, Plus, RefreshCw, Trash2, WalletCards } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { DashboardLayout, DashboardPageActions } from "../components/dashboard-layout";
import { Badge, Button, Card, CompactFilterBar, DataTable, Drawer, EmptyState, Field, Input, Modal, Pagination, SectionHeader, Select, SkeletonRows, SortHeader } from "../components/ui";
import {
  ClearanceAuditPreview,
  ClearanceBadge,
  ClearanceCheckModal,
  ClearanceToggleCell,
  ClearanceUncheckModal,
  ColumnVisibilityToggle,
  type ClearanceStatus,
  type ClearanceTogglePayload,
  type DropdownUser,
  formatDateTime,
  PaymentSummaryCards,
  type PaymentClearanceRow,
  type PaymentTotals,
} from "../components/payment-clearance";
import { downloadBlob, formatCurrency } from "../lib/utils";

type ClearanceResponse = {
  count: number;
  page: number;
  limit: number;
  total_pages: number;
  results: PaymentClearanceRow[];
};

type PaymentTotalsResponse = {
  totals: PaymentTotals;
  breakdown: Array<{ clearance_status: ClearanceStatus; amount: string }>;
};

type SplitRow = {
  id: number;
  parent_transaction_log_id: number;
  split_amount: string;
  split_type: string;
  split_currency_code?: string;
  description?: string;
};

type ColumnKey = "clearance" | "transaction" | "reservation" | "method" | "amount" | "currency" | "status" | "processed" | "payer" | "payee" | "audit";

const columnLabels: Record<ColumnKey, string> = {
  clearance: "Clearance",
  transaction: "Transaction",
  reservation: "Reservation",
  method: "Method",
  amount: "Amount",
  currency: "Currency",
  status: "Payment Status",
  processed: "Processed",
  payer: "Payer",
  payee: "Payee",
  audit: "Audit",
};

const defaultColumns: ColumnKey[] = ["clearance", "transaction", "reservation", "method", "amount", "status", "processed"];
const defaultReportColumns: ColumnKey[] = ["clearance", "transaction", "reservation", "method", "amount", "currency", "status", "processed", "payer", "payee"];
const pageSize = 20;

function readSortState(ordering: string): { field: string; direction: "asc" | "desc" } {
  const parts = ordering.split("_");
  const direction = parts[parts.length - 1];
  const field = parts.slice(0, -1).join("_") || "processed";
  return {
    field,
    direction: direction === "asc" ? "asc" : "desc",
  };
}

const storageKey = "skyline_team_clearance_columns";
const reportColumnStorageKey = "skyline_team_clearance_report_columns";

function readInitialColumns(): ColumnKey[] {
  try {
    const raw = window.sessionStorage.getItem(storageKey);
    if (!raw) return defaultColumns;
    const parsed = JSON.parse(raw) as string[];
    const valid = parsed.filter((item): item is ColumnKey => item in columnLabels);
    return valid.length ? valid : defaultColumns;
  } catch {
    return defaultColumns;
  }
}

function readInitialReportColumns(): ColumnKey[] {
  try {
    const raw = window.sessionStorage.getItem(reportColumnStorageKey);
    if (!raw) return defaultReportColumns;
    const parsed = JSON.parse(raw) as string[];
    const valid = parsed.filter((item): item is ColumnKey => item in columnLabels);
    return valid.length ? valid : defaultReportColumns;
  } catch {
    return defaultReportColumns;
  }
}

function readInitialFilters() {
  const params = new URLSearchParams(window.location.search);
  return {
    search: params.get("search") || "",
    date_from: params.get("date_from") || "",
    date_to: params.get("date_to") || "",
    reservation_id: params.get("reservation_id") || "",
    method: params.get("method") || "",
    clearance_status: params.get("clearance_status") || "",
    cleared_by: params.get("cleared_by") || "",
    ordering: params.get("ordering") || "processed_desc",
  };
}

export default function TeamDashboard() {
  const [filters, setFilters] = useState(readInitialFilters);
  const [debouncedFilters, setDebouncedFilters] = useState(filters);
  const [page, setPage] = useState(Number(new URLSearchParams(window.location.search).get("page") || 1));
  const [visibleColumns, setVisibleColumns] = useState<ColumnKey[]>(readInitialColumns);
  const [reportOpen, setReportOpen] = useState(false);
  const [filterDrawerOpen, setFilterDrawerOpen] = useState(false);
  const [reportFilters, setReportFilters] = useState(filters);
  const [reportColumns, setReportColumns] = useState<ColumnKey[]>(readInitialReportColumns);
  const [checkRow, setCheckRow] = useState<PaymentClearanceRow | null>(null);
  const [uncheckRow, setUncheckRow] = useState<PaymentClearanceRow | null>(null);
  const [selectedClearanceIds, setSelectedClearanceIds] = useState<number[]>([]);
  const [teamSelectionMode, setTeamSelectionMode] = useState(false);
  const [bulkTeamOpen, setBulkTeamOpen] = useState(false);
  const [bulkTeamAction, setBulkTeamAction] = useState<"check" | "uncheck">("check");
  const [bulkPayerId, setBulkPayerId] = useState("");
  const [bulkPayeeId, setBulkPayeeId] = useState("");
  const [bulkTeamReason, setBulkTeamReason] = useState("");
  const [viewRow, setViewRow] = useState<PaymentClearanceRow | null>(null);
  const [editRow, setEditRow] = useState<PaymentClearanceRow | null>(null);
  const [deleteRow, setDeleteRow] = useState<PaymentClearanceRow | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [paymentForm, setPaymentForm] = useState({ reservation_id: "", amount: "", method: "Cash", notes: "", reason: "" });

  useEffect(() => {
    const timeout = window.setTimeout(() => setDebouncedFilters(filters), 350);
    return () => window.clearTimeout(timeout);
  }, [filters]);

  useEffect(() => {
    setPage(1);
  }, [debouncedFilters]);

  useEffect(() => {
    window.sessionStorage.setItem(storageKey, JSON.stringify(visibleColumns));
  }, [visibleColumns]);

  useEffect(() => {
    window.sessionStorage.setItem(reportColumnStorageKey, JSON.stringify(reportColumns));
  }, [reportColumns]);

  useEffect(() => {
    const params = new URLSearchParams();
    Object.entries(debouncedFilters).forEach(([key, value]) => {
      if (value) params.set(key, value);
    });
    if (page > 1) params.set("page", String(page));
    const query = params.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${query ? `?${query}` : ""}`);
  }, [debouncedFilters, page]);

  const clearanceQuery = useQuery({
    queryKey: ["payment-clearance", debouncedFilters, page],
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    refetchOnWindowFocus: false,
    queryFn: async () =>
      apiData<ClearanceResponse>(
        await api.get("/api/transactions/clearance/", {
          params: {
            queue: "team_pending",
            date_from: debouncedFilters.date_from || undefined,
            date_to: debouncedFilters.date_to || undefined,
            q: debouncedFilters.search || undefined,
            reservation_id: debouncedFilters.reservation_id || undefined,
            method: debouncedFilters.method || undefined,
            clearance_status: debouncedFilters.clearance_status || undefined,
            cleared_by: debouncedFilters.cleared_by || undefined,
            ordering: debouncedFilters.ordering,
            page,
            limit: pageSize,
          },
        }),
      ),
  });

  const totalsQuery = useQuery({
    queryKey: ["payment-totals", debouncedFilters.date_from, debouncedFilters.date_to, debouncedFilters.clearance_status],
    queryFn: async () =>
      apiData<PaymentTotalsResponse>(
        await api.get("/api/reports/payment-totals/", {
          params: {
            range_type: debouncedFilters.date_from || debouncedFilters.date_to ? "custom" : "daily",
            start_date: debouncedFilters.date_from || undefined,
            end_date: debouncedFilters.date_to || undefined,
            clearance_status: debouncedFilters.clearance_status || undefined,
          },
        }),
      ),
  });

  const receptionistsQuery = useQuery({
    queryKey: ["dropdown-receptionists"],
    queryFn: async () => apiData<DropdownUser[]>(await api.get("/api/users/dropdown/receptionists/")),
  });

  const accountingUsersQuery = useQuery({
    queryKey: ["dropdown-accounting-team"],
    queryFn: async () => apiData<DropdownUser[]>(await api.get("/api/users/dropdown/accounting-team/")),
  });

  const splitsQuery = useQuery({
    queryKey: ["unsettled-splits"],
    queryFn: async () => apiData<{ results: SplitRow[] }>(await api.get("/api/transactions/splits/unsettled/")),
  });

  const reportPreviewQuery = useQuery({
    queryKey: ["clearance-report-preview", reportFilters, reportColumns],
    enabled: reportOpen,
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    refetchOnWindowFocus: false,
    queryFn: async () =>
      apiData<ClearanceResponse>(
        await api.get("/api/transactions/clearance/", {
          params: {
            date_from: reportFilters.date_from || undefined,
            date_to: reportFilters.date_to || undefined,
            q: reportFilters.search || undefined,
            reservation_id: reportFilters.reservation_id || undefined,
            method: reportFilters.method || undefined,
            clearance_status: reportFilters.clearance_status || undefined,
            cleared_by: reportFilters.cleared_by || undefined,
            ordering: reportFilters.ordering,
            page: 1,
            limit: 50,
          },
        }),
      ),
  });

  const clearanceMutation = useMutation({
    mutationFn: async ({ row, payload }: { row: PaymentClearanceRow; payload: ClearanceTogglePayload }) =>
      apiData(await api.patch(`/api/transactions/clearance/${row.id}/toggle/`, payload)),
    onSuccess: () => {
      toast.success("Payment clearance updated.");
      setCheckRow(null);
      setUncheckRow(null);
      void clearanceQuery.refetch();
      void totalsQuery.refetch();
      void reportPreviewQuery.refetch();
    },
    onError: (error) => {
      toast.error(error instanceof Error ? error.message : "Failed to update payment clearance.");
    },
  });

  const bulkTeamMutation = useMutation({
    mutationFn: async () => {
      const bulkRows = (clearanceQuery.data?.results || []).filter((row) => selectedClearanceIds.includes(row.id));
      const clearanceIds =
        bulkTeamAction === "check"
          ? bulkRows.filter((row) => row.clearance.clearance_status === "pending_team" || row.clearance.clearance_status === "rejected").map((row) => row.id)
          : bulkRows.filter((row) => row.clearance.clearance_status === "approved_team").map((row) => row.id);
      return apiData(
        await api.patch("/api/transactions/clearance/bulk-toggle/", {
          action: bulkTeamAction,
          clearance_ids: clearanceIds,
          ...(bulkTeamAction === "check" ? { payer_id: Number(bulkPayerId), payee_id: Number(bulkPayeeId) } : { reason: bulkTeamReason }),
        }),
      );
    },
    onSuccess: () => {
      toast.success(bulkTeamAction === "check" ? "Selected payments cleared." : "Selected payments reversed.");
      setSelectedClearanceIds([]);
      setTeamSelectionMode(false);
      setBulkTeamOpen(false);
      setBulkTeamAction("check");
      setBulkPayerId("");
      setBulkPayeeId("");
      setBulkTeamReason("");
      void clearanceQuery.refetch();
      void totalsQuery.refetch();
      void reportPreviewQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Bulk clearance failed."),
  });

  const paymentEditMutation = useMutation({
    mutationFn: async () =>
      editRow
        ? apiData(
            await api.patch(`/api/transactions/${editRow.transaction_id}/`, {
              amount: paymentForm.amount,
              payment_method: paymentForm.method,
              notes: paymentForm.notes,
              reason: paymentForm.reason,
            }),
          )
        : Promise.reject(new Error("No payment selected.")),
    onSuccess: () => {
      toast.success("Payment updated with audit reason.");
      setEditRow(null);
      setPaymentForm({ reservation_id: "", amount: "", method: "Cash", notes: "", reason: "" });
      void clearanceQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Payment update failed."),
  });

  const paymentDeleteMutation = useMutation({
    mutationFn: async () =>
      deleteRow
        ? apiData(
            await api.delete(`/api/transactions/${deleteRow.transaction_id}/`, {
              data: { reason: paymentForm.reason },
            }),
          )
        : Promise.reject(new Error("No payment selected.")),
    onSuccess: () => {
      toast.success("Payment deleted with audit reason.");
      setDeleteRow(null);
      setPaymentForm({ reservation_id: "", amount: "", method: "Cash", notes: "", reason: "" });
      void clearanceQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Payment delete failed."),
  });

  const paymentCreateMutation = useMutation({
    mutationFn: async () =>
      apiData(
        await api.post("/api/transactions/receptionist/", {
          reservation_id: Number(paymentForm.reservation_id),
          transaction_type: paymentForm.method,
          currency_code: "EGP",
          amount: paymentForm.amount,
          notes: paymentForm.notes,
        }),
      ),
    onSuccess: () => {
      toast.success("Payment created.");
      setCreateOpen(false);
      setPaymentForm({ reservation_id: "", amount: "", method: "Cash", notes: "", reason: "" });
      void clearanceQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Payment creation failed."),
  });

  const settleMutation = useMutation({
    mutationFn: async (splitId: number) => apiData(await api.patch(`/api/transactions/splits/${splitId}/settle/`, {})),
    onSuccess: () => {
      toast.success("Split marked as settled.");
      void splitsQuery.refetch();
    },
    onError: (error) => {
      toast.error(error instanceof Error ? error.message : "Failed to settle split.");
    },
  });

  function openReportPreview() {
    setReportFilters(filters);
    setReportColumns((previous) => (previous.length ? previous : visibleColumns.length ? visibleColumns : defaultReportColumns));
    setReportOpen(true);
  }

  async function exportCsv() {
    try {
      const res = await api.get("/api/transactions/clearance/export.csv", {
        responseType: "blob",
        params: {
          date_from: reportFilters.date_from || undefined,
          date_to: reportFilters.date_to || undefined,
          q: reportFilters.search || undefined,
          reservation_id: reportFilters.reservation_id || undefined,
          method: reportFilters.method || undefined,
          clearance_status: reportFilters.clearance_status || undefined,
          cleared_by: reportFilters.cleared_by || undefined,
          ordering: reportFilters.ordering,
          columns: reportColumns.join(","),
        },
      });
      const label = [reportFilters.date_from || "start", reportFilters.date_to || "latest"].join("_to_");
      downloadBlob(res.data, `payment_clearance_report_${label}.csv`);
      toast.success("Clearance report exported.");
      setReportOpen(false);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Failed to export clearance report.");
    }
  }

  const rows = clearanceQuery.data?.results || [];
  const selectedRows = rows.filter((row) => selectedClearanceIds.includes(row.id));
  const selectedTeamCheckIds = selectedRows
    .filter((row) => row.clearance.clearance_status === "pending_team" || row.clearance.clearance_status === "rejected")
    .map((row) => row.id);
  const selectedTeamUncheckIds = selectedRows.filter((row) => row.clearance.clearance_status === "approved_team").map((row) => row.id);
  const totalPages = clearanceQuery.data?.total_pages || 1;
  const sortState = useMemo(() => readSortState(filters.ordering), [filters.ordering]);

  function clearFilters() {
    setFilters({
      search: "",
      date_from: "",
      date_to: "",
      reservation_id: "",
      method: "",
      clearance_status: "",
      cleared_by: "",
      ordering: "processed_desc",
    });
    setPage(1);
  }

  const activeFilterCount = [
    filters.date_from,
    filters.date_to,
    filters.reservation_id,
    filters.method,
    filters.clearance_status,
    filters.cleared_by,
    filters.ordering !== "processed_desc" ? filters.ordering : "",
  ].filter(Boolean).length;

  function toggleColumn(column: ColumnKey) {
    setVisibleColumns((previous) => {
      if (previous.includes(column)) {
        const next = previous.filter((item) => item !== column);
        return next.length ? next : previous;
      }
      return [...previous, column];
    });
  }

  function toggleReportColumn(column: ColumnKey) {
    setReportColumns((previous) => {
      if (previous.includes(column)) {
        const next = previous.filter((item) => item !== column);
        return next.length ? next : previous;
      }
      return [...previous, column];
    });
  }

  function toggleSort(field: string) {
    setFilters((previous) => {
      const [currentField, currentDirection] = previous.ordering.split("_");
      const nextDirection = currentField === field && currentDirection === "asc" ? "desc" : "asc";
      return { ...previous, ordering: `${field}_${nextDirection}` };
    });
  }

  function toggleSelection(clearanceId: number, checked: boolean) {
    setSelectedClearanceIds((previous) => (checked ? [...new Set([...previous, clearanceId])] : previous.filter((id) => id !== clearanceId)));
  }

  function toggleTeamSelectionMode() {
    setTeamSelectionMode((previous) => {
      const next = !previous;
      if (!next) setSelectedClearanceIds([]);
      return next;
    });
  }

  function openEditPayment(row: PaymentClearanceRow) {
    setEditRow(row);
    setPaymentForm({ reservation_id: String(row.reservation_id), amount: String(row.amount), method: row.payment_method || "Cash", notes: "", reason: "" });
  }

  function openDeletePayment(row: PaymentClearanceRow) {
    setDeleteRow(row);
    setPaymentForm((previous) => ({ ...previous, reason: "" }));
  }

  function renderCell(row: PaymentClearanceRow, column: ColumnKey) {
    switch (column) {
      case "clearance":
        return (
          <div className="space-y-2">
            {teamSelectionMode ? (
              <ClearanceBadge status={row.clearance.clearance_status} />
            ) : (
              <ClearanceToggleCell row={row} role="team" onCheck={setCheckRow} onUncheck={setUncheckRow} />
            )}
            <div className="flex flex-wrap gap-2">
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => setViewRow(row)}>
                <Eye className="h-3.5 w-3.5" />
                View
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => openEditPayment(row)} disabled={row.clearance.clearance_status === "approved_head"}>
                <Pencil className="h-3.5 w-3.5" />
                Edit
              </Button>
              <Button variant="danger" className="w-auto px-2 py-1 text-xs" onClick={() => openDeletePayment(row)} disabled={row.clearance.clearance_status === "approved_head"}>
                <Trash2 className="h-3.5 w-3.5" />
                Delete
              </Button>
            </div>
          </div>
        );
      case "transaction":
        return (
          <div className="flex items-center gap-3">
            {teamSelectionMode ? (
              <input
                type="checkbox"
                disabled={!["pending_team", "rejected", "approved_team"].includes(row.clearance.clearance_status)}
                checked={selectedClearanceIds.includes(row.id)}
                onChange={(event) => toggleSelection(row.id, event.target.checked)}
              />
            ) : null}
            <span className="font-medium text-slate-900">#{row.transaction_id}</span>
          </div>
        );
      case "reservation":
        return <span className="text-slate-700">{row.reservation_id}</span>;
      case "method":
        return <span className="text-slate-700">{row.payment_method || "-"}</span>;
      case "amount":
        return <span className="font-semibold text-slate-900">{formatCurrency(row.amount)}</span>;
      case "currency":
        return <span className="text-slate-700">{row.currency_code || "EGP"}</span>;
      case "status":
        return <Badge className="border-slate-200 bg-slate-50 text-slate-700">{row.transaction_status}</Badge>;
      case "processed":
        return <span className="text-slate-500">{formatDateTime(row.processed_at)}</span>;
      case "payer":
        return <span className="text-slate-700">{row.clearance.payer_name || "-"}</span>;
      case "payee":
        return <span className="text-slate-700">{row.clearance.payee_name || "-"}</span>;
      case "audit":
        return <ClearanceAuditPreview row={row} />;
      default:
        return "-";
    }
  }

  return (
    <DashboardLayout
      role="accounting_team"
      title="Accounting Team"
      subtitle="Clear captured payments, review audit history, export finance data, and settle split work items."
      actions={
        <DashboardPageActions>
          <Badge className="border-amber-200 bg-amber-50 text-amber-700">{splitsQuery.data?.results.length ?? 0} unsettled split(s)</Badge>
          <Button variant="secondary" className="w-full sm:w-auto" onClick={openReportPreview}>
            <Download className="h-4 w-4" />
            Preview Export
          </Button>
        </DashboardPageActions>
      }
    >
      <div className="space-y-6">
        <PaymentSummaryCards totals={totalsQuery.data?.totals} />

        <Card>
          <SectionHeader
            title="Clearance Filters"
            description="Filter by date, reservation, payment method, clearance status, and cleared-by user. Filters sync into the URL."
            action={
              <div className="flex flex-wrap items-center gap-2">
                <ColumnVisibilityToggle columns={columnLabels} visibleColumns={visibleColumns} onToggle={toggleColumn} onReset={() => setVisibleColumns(defaultColumns)} />
                <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => void clearanceQuery.refetch()}>
                  <RefreshCw className="h-4 w-4" />
                  Refresh
                </Button>
              </div>
            }
          />
          <CompactFilterBar
            searchValue={filters.search}
            searchPlaceholder="Search transaction, reservation, payer, payee..."
            onSearchChange={(value) => setFilters((prev) => ({ ...prev, search: value }))}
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
              <Input
                inputMode="numeric"
                placeholder="Filter by reservation"
                value={filters.reservation_id}
                onChange={(event) => setFilters((prev) => ({ ...prev, reservation_id: event.target.value.replace(/\D/g, "") }))}
              />
            </Field>
            <Field label="Method">
              <Select value={filters.method} onChange={(event) => setFilters((prev) => ({ ...prev, method: event.target.value }))}>
                <option value="">All methods</option>
                <option value="Cash">Cash</option>
                <option value="Instapay">Instapay</option>
                <option value="Others">Others</option>
              </Select>
            </Field>
            <Field label="Clearance status">
              <Select value={filters.clearance_status} onChange={(event) => setFilters((prev) => ({ ...prev, clearance_status: event.target.value }))}>
                <option value="">All statuses</option>
                <option value="pending_team">Pending Team</option>
                <option value="approved_team">Team Cleared</option>
                <option value="approved_head">Fully Approved</option>
                <option value="rejected">Returned</option>
              </Select>
            </Field>
            <Field label="Cleared by">
              <Select value={filters.cleared_by} onChange={(event) => setFilters((prev) => ({ ...prev, cleared_by: event.target.value }))}>
                <option value="">Anyone</option>
                {(accountingUsersQuery.data || []).map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.full_name || user.email}
                  </option>
                ))}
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
            <div className="flex items-end sm:col-span-2 xl:col-span-5 xl:justify-end">
              <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={clearFilters}>
                <Filter className="h-4 w-4" />
                Clear filters
              </Button>
            </div>
          </div>
        </Card>

        <Card>
          <SectionHeader
            title="Payment Clearance"
            description="Check rows after payer/payee verification. Reversals require a reason and are stored in row history."
            action={
              <>
                <Badge className="border-slate-200 bg-slate-50 text-slate-600">{clearanceQuery.data?.count ?? 0} row(s)</Badge>
                <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => void clearanceQuery.refetch()}>
                  <RefreshCw className="h-4 w-4" />
                  Refresh listing
                </Button>
                <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => setCreateOpen(true)}>
                  <Plus className="h-4 w-4" />
                  Create payment
                </Button>
                <Button variant={teamSelectionMode ? "secondary" : "ghost"} className="w-full border border-slate-200 sm:w-auto" onClick={toggleTeamSelectionMode}>
                  <CheckSquare className="h-4 w-4" />
                  {teamSelectionMode ? "Exit selection" : "Multiple selection"}
                </Button>
                {teamSelectionMode ? (
                  <>
                    <Button
                      variant="secondary"
                      className="w-full sm:w-auto"
                      disabled={!selectedTeamCheckIds.length}
                      onClick={() => {
                        setBulkTeamAction("check");
                        setBulkTeamOpen(true);
                      }}
                    >
                      <CheckSquare className="h-4 w-4" />
                      Check selected ({selectedTeamCheckIds.length})
                    </Button>
                    <Button
                      variant="danger"
                      className="w-full sm:w-auto"
                      disabled={!selectedTeamUncheckIds.length}
                      onClick={() => {
                        setBulkTeamAction("uncheck");
                        setBulkTeamOpen(true);
                      }}
                    >
                      <CheckSquare className="h-4 w-4" />
                      Uncheck selected ({selectedTeamUncheckIds.length})
                    </Button>
                  </>
                ) : null}
              </>
            }
          />
          <div className="px-4 pb-4 sm:px-6 sm:pb-6">
            {clearanceQuery.isLoading ? (
              <SkeletonRows rows={8} />
            ) : rows.length ? (
              <>
                <div className="space-y-3 md:hidden">
                  {rows.map((row) => (
                    <Card key={row.id} className="p-4 shadow-none">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                            <div className="flex items-start gap-3">
                              {teamSelectionMode ? (
                                <input
                                  className="mt-1"
                                  type="checkbox"
                                  disabled={!["pending_team", "rejected", "approved_team"].includes(row.clearance.clearance_status)}
                                  checked={selectedClearanceIds.includes(row.id)}
                                  onChange={(event) => toggleSelection(row.id, event.target.checked)}
                                />
                              ) : null}
                              <div>
                                <p className="text-base font-semibold text-slate-900">Transaction #{row.transaction_id}</p>
                                <p className="text-sm text-slate-500">Reservation {row.reservation_id}</p>
                              </div>
                            </div>
                        <ClearanceBadge status={row.clearance.clearance_status} />
                      </div>
                      <div className="mt-4 grid gap-3 sm:grid-cols-2">
                        {visibleColumns.filter((column) => !["clearance", "transaction", "reservation"].includes(column)).map((column) => (
                          <div key={column} className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                            <p className="text-xs uppercase tracking-[0.2em] text-slate-400">{columnLabels[column]}</p>
                            <div className="mt-2 text-sm">{renderCell(row, column)}</div>
                          </div>
                        ))}
                      </div>
                      {!teamSelectionMode ? (
                      <div className="mt-4">
                        <ClearanceToggleCell row={row} role="team" onCheck={setCheckRow} onUncheck={setUncheckRow} />
                      </div>
                      ) : null}
                      <div className="mt-4 flex flex-wrap gap-2">
                        <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setViewRow(row)}>
                          <Eye className="h-4 w-4" />
                          View
                        </Button>
                        <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => openEditPayment(row)} disabled={row.clearance.clearance_status === "approved_head"}>
                          <Pencil className="h-4 w-4" />
                          Edit
                        </Button>
                        <Button variant="danger" className="w-auto" onClick={() => openDeletePayment(row)} disabled={row.clearance.clearance_status === "approved_head"}>
                          <Trash2 className="h-4 w-4" />
                          Delete
                        </Button>
                      </div>
                    </Card>
                  ))}
                </div>

                <div className="hidden min-w-0 md:block">
                  <DataTable
                    columns={visibleColumns.map((column) => {
                      if (column === "amount") {
                        return <SortHeader key={column} label={columnLabels[column]} active={sortState.field === "amount"} direction={sortState.direction} onClick={() => toggleSort("amount")} />;
                      }
                      if (column === "reservation") {
                        return (
                          <SortHeader
                            key={column}
                            label={columnLabels[column]}
                            active={sortState.field === "reservation"}
                            direction={sortState.direction}
                            onClick={() => toggleSort("reservation")}
                          />
                        );
                      }
                      if (column === "processed") {
                        return (
                          <SortHeader
                            key={column}
                            label={columnLabels[column]}
                            active={sortState.field === "processed"}
                            direction={sortState.direction}
                            onClick={() => toggleSort("processed")}
                          />
                        );
                      }
                      return columnLabels[column];
                    })}
                    scrollClassName="max-h-[62vh] overflow-auto"
                    stickyHeader
                  >
                    {rows.map((row) => (
                      <tr key={row.id} className="hover:bg-slate-50/80">
                        {visibleColumns.map((column) => (
                          <td key={`${row.id}-${column}`} className="max-w-[260px] px-4 py-3 align-top text-slate-700">
                            {renderCell(row, column)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </DataTable>
                </div>
              </>
            ) : (
              <EmptyState title="No payments matched" description="Adjust filters or wait for receptionist payments to appear." action={<WalletCards className="h-5 w-5 text-indigo-500" />} />
            )}
            <Pagination page={page} totalPages={totalPages} onPageChange={setPage} />
          </div>
        </Card>

        <Card>
          <SectionHeader
            title="Unsettled Splits"
            description="Keep reconciliation split work visible while payment clearance moves through its own audit workflow."
            action={<Badge className="border-emerald-200 bg-emerald-50 text-emerald-700">{splitsQuery.data?.results.length ?? 0} pending</Badge>}
          />
          <div className="px-4 pb-4 sm:px-6 sm:pb-6">
            {splitsQuery.isLoading ? (
              <SkeletonRows rows={5} />
            ) : (splitsQuery.data?.results.length ?? 0) > 0 ? (
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {(splitsQuery.data?.results || []).map((split) => (
                  <Card key={split.id} className="p-4 shadow-none">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="text-base font-semibold text-slate-900">Split #{split.id}</p>
                        <p className="text-sm text-slate-500">Parent transaction {split.parent_transaction_log_id}</p>
                      </div>
                      <p className="text-sm font-medium text-slate-900">{formatCurrency(split.split_amount)}</p>
                    </div>
                    <Button
                      type="button"
                      variant="success"
                      className="mt-4 w-full"
                      loading={settleMutation.isPending && settleMutation.variables === split.id}
                      onClick={() => settleMutation.mutate(split.id)}
                    >
                      <CircleDashed className="h-4 w-4" />
                      Mark settled
                    </Button>
                  </Card>
                ))}
              </div>
            ) : (
              <EmptyState title="All splits are settled" description="Nothing is waiting for reconciliation right now." action={<WalletCards className="h-5 w-5 text-emerald-500" />} />
            )}
          </div>
        </Card>
      </div>

      <Drawer
        open={filterDrawerOpen}
        onClose={() => setFilterDrawerOpen(false)}
        title="Custom clearance filters"
        description="Pick the filters you need. Changes auto-apply and sync into the URL."
      >
        <div className="space-y-5">
          <div>
            <p className="text-sm font-medium text-slate-700">Shortcut filters</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setFilters((prev) => ({ ...prev, clearance_status: "pending_team" }))}>
                Pending team
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setFilters((prev) => ({ ...prev, clearance_status: "approved_team" }))}>
                Team cleared
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setFilters((prev) => ({ ...prev, clearance_status: "rejected" }))}>
                Returned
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
            <Field label="Reservation ID">
              <Input inputMode="numeric" placeholder="Filter by reservation" value={filters.reservation_id} onChange={(event) => setFilters((prev) => ({ ...prev, reservation_id: event.target.value.replace(/\D/g, "") }))} />
            </Field>
            <Field label="Method">
              <Select value={filters.method} onChange={(event) => setFilters((prev) => ({ ...prev, method: event.target.value }))}>
                <option value="">All methods</option>
                <option value="Cash">Cash</option>
                <option value="Instapay">Instapay</option>
                <option value="Others">Others</option>
              </Select>
            </Field>
            <Field label="Clearance status">
              <Select value={filters.clearance_status} onChange={(event) => setFilters((prev) => ({ ...prev, clearance_status: event.target.value }))}>
                <option value="">All statuses</option>
                <option value="pending_team">Pending Team</option>
                <option value="approved_team">Team Cleared</option>
                <option value="approved_head">Fully Approved</option>
                <option value="rejected">Returned</option>
              </Select>
            </Field>
            <Field label="Cleared by">
              <Select value={filters.cleared_by} onChange={(event) => setFilters((prev) => ({ ...prev, cleared_by: event.target.value }))}>
                <option value="">Anyone</option>
                {(accountingUsersQuery.data || []).map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.full_name || user.email}
                  </option>
                ))}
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
              </Select>
            </Field>
          </div>
          <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={clearFilters}>
            <Filter className="h-4 w-4" />
            Clear all filters
          </Button>
        </div>
      </Drawer>

      <Modal
        open={reportOpen}
        onClose={() => setReportOpen(false)}
        title="Clearance Report Preview"
        description="Choose date range, filters, and columns before exporting the final clearance report."
        maxWidthClass="max-w-6xl"
      >
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-6">
            <Field label="Date from">
              <Input type="date" value={reportFilters.date_from} onChange={(event) => setReportFilters((prev) => ({ ...prev, date_from: event.target.value }))} />
            </Field>
            <Field label="Date to">
              <Input type="date" value={reportFilters.date_to} onChange={(event) => setReportFilters((prev) => ({ ...prev, date_to: event.target.value }))} />
            </Field>
            <Field label="Reservation ID">
              <Input
                inputMode="numeric"
                placeholder="Optional"
                value={reportFilters.reservation_id}
                onChange={(event) => setReportFilters((prev) => ({ ...prev, reservation_id: event.target.value.replace(/\D/g, "") }))}
              />
            </Field>
            <Field label="Method">
              <Select value={reportFilters.method} onChange={(event) => setReportFilters((prev) => ({ ...prev, method: event.target.value }))}>
                <option value="">All methods</option>
                <option value="Cash">Cash</option>
                <option value="Instapay">Instapay</option>
                <option value="Others">Others</option>
              </Select>
            </Field>
            <Field label="Clearance status">
              <Select value={reportFilters.clearance_status} onChange={(event) => setReportFilters((prev) => ({ ...prev, clearance_status: event.target.value }))}>
                <option value="">All statuses</option>
                <option value="pending_team">Pending Team</option>
                <option value="approved_team">Team Cleared</option>
                <option value="approved_head">Fully Approved</option>
                <option value="rejected">Returned</option>
              </Select>
            </Field>
            <Field label="Sort by">
              <Select value={reportFilters.ordering} onChange={(event) => setReportFilters((prev) => ({ ...prev, ordering: event.target.value }))}>
                <option value="processed_desc">Newest first</option>
                <option value="processed_asc">Oldest first</option>
                <option value="amount_desc">Highest amount</option>
                <option value="amount_asc">Lowest amount</option>
                <option value="reservation_desc">Highest reservation</option>
                <option value="reservation_asc">Lowest reservation</option>
              </Select>
            </Field>
          </div>

          <Card className="border-dashed p-4 shadow-none">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <p className="text-sm font-semibold text-slate-900">Report columns</p>
                <p className="mt-1 text-sm text-slate-500">Only selected columns appear in the preview and exported CSV.</p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="ghost" className="border border-slate-200 bg-white" onClick={() => setReportColumns(visibleColumns)}>
                  Use table columns
                </Button>
                <Button type="button" variant="ghost" className="border border-slate-200 bg-white" onClick={() => setReportColumns(defaultReportColumns)}>
                  Full detail
                </Button>
              </div>
            </div>
            <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {(Object.keys(columnLabels) as ColumnKey[]).map((column) => (
                <label key={column} className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
                  <input type="checkbox" checked={reportColumns.includes(column)} onChange={() => toggleReportColumn(column)} />
                  {columnLabels[column]}
                </label>
              ))}
            </div>
          </Card>

          <div className="grid gap-4 md:grid-cols-3">
            <Card className="p-4 shadow-none">
              <p className="text-sm text-slate-500">Matching rows</p>
              <p className="mt-2 text-2xl font-semibold text-slate-900">{reportPreviewQuery.data?.count ?? 0}</p>
            </Card>
            <Card className="p-4 shadow-none">
              <p className="text-sm text-slate-500">Preview rows</p>
              <p className="mt-2 text-2xl font-semibold text-slate-900">{reportPreviewQuery.data?.results.length ?? 0}</p>
            </Card>
            <Card className="p-4 shadow-none">
              <p className="text-sm text-slate-500">Selected columns</p>
              <p className="mt-2 text-2xl font-semibold text-slate-900">{reportColumns.length}</p>
            </Card>
          </div>

          {reportPreviewQuery.isLoading ? (
            <SkeletonRows rows={6} />
          ) : (reportPreviewQuery.data?.results.length ?? 0) > 0 ? (
            <DataTable columns={reportColumns.map((column) => columnLabels[column])} scrollClassName="max-h-[50vh] overflow-auto" stickyHeader>
              {(reportPreviewQuery.data?.results || []).slice(0, 10).map((row) => (
                <tr key={row.id} className="hover:bg-slate-50/80">
                  {reportColumns.map((column) => (
                    <td key={`${row.id}-${column}`} className="max-w-[260px] px-4 py-3 align-top text-slate-700">
                      {renderCell(row, column)}
                    </td>
                  ))}
                </tr>
              ))}
            </DataTable>
          ) : (
            <EmptyState title="No rows in this report range" description="Adjust date range, filters, or clearance status before exporting." />
          )}

          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setReportOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => void exportCsv()} disabled={!reportColumns.length || (reportPreviewQuery.data?.count ?? 0) === 0}>
              <Download className="h-4 w-4" />
              Export selected report
            </Button>
          </div>
        </div>
      </Modal>

      <Modal
        open={bulkTeamOpen}
        onClose={() => setBulkTeamOpen(false)}
        title={bulkTeamAction === "check" ? "Check selected payments" : "Uncheck selected payments"}
        description={
          bulkTeamAction === "check"
            ? "Select payer and receiving team member once for the selected pending rows."
            : "Provide one audit reason to reverse the selected team-cleared rows."
        }
      >
        <div className="space-y-4">
          <div className="rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm text-indigo-700">
            {bulkTeamAction === "check" ? selectedTeamCheckIds.length : selectedTeamUncheckIds.length} payment(s) ready for this bulk action.
          </div>
          {bulkTeamAction === "check" ? (
            <>
              <Field label="Payer (Who paid?)">
                <Select value={bulkPayerId} onChange={(event) => setBulkPayerId(event.target.value)}>
                  <option value="">Select receptionist</option>
                  {(receptionistsQuery.data || []).map((user) => (
                    <option key={user.id} value={user.id}>
                      {user.full_name || user.email}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Payee (Who received / cleared?)">
                <Select value={bulkPayeeId} onChange={(event) => setBulkPayeeId(event.target.value)}>
                  <option value="">Select accounting team member</option>
                  {(accountingUsersQuery.data || []).map((user) => (
                    <option key={user.id} value={user.id}>
                      {user.full_name || user.email}
                    </option>
                  ))}
                </Select>
              </Field>
            </>
          ) : (
            <Field label="Reason for bulk uncheck">
              <Input
                value={bulkTeamReason}
                onChange={(event) => setBulkTeamReason(event.target.value)}
                placeholder="Explain why these selected payments are being unchecked"
              />
            </Field>
          )}
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setBulkTeamOpen(false)}>
              Cancel
            </Button>
            <Button
              loading={bulkTeamMutation.isPending}
              disabled={
                bulkTeamAction === "check"
                  ? !bulkPayerId || !bulkPayeeId || !selectedTeamCheckIds.length
                  : bulkTeamReason.trim().length < 10 || !selectedTeamUncheckIds.length
              }
              onClick={() => bulkTeamMutation.mutate()}
            >
              <CheckSquare className="h-4 w-4" />
              {bulkTeamAction === "check" ? "Check selected" : "Uncheck selected"}
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={Boolean(viewRow)} onClose={() => setViewRow(null)} title="Payment details" description="View payment data and audit history.">
        {viewRow ? (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <Card className="p-4 shadow-none">
                <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Transaction</p>
                <p className="mt-2 font-semibold text-slate-900">#{viewRow.transaction_id}</p>
              </Card>
              <Card className="p-4 shadow-none">
                <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Amount</p>
                <p className="mt-2 font-semibold text-slate-900">{formatCurrency(viewRow.amount)}</p>
              </Card>
            </div>
            <ClearanceAuditPreview row={viewRow} />
          </div>
        ) : null}
      </Modal>

      <Modal open={Boolean(editRow)} onClose={() => setEditRow(null)} title="Edit payment" description="Editing requires a reason and resets approval for review.">
        <div className="space-y-4">
          <Field label="Amount">
            <Input value={paymentForm.amount} onChange={(event) => setPaymentForm((prev) => ({ ...prev, amount: event.target.value }))} />
          </Field>
          <Field label="Payment method">
            <Select value={paymentForm.method} onChange={(event) => setPaymentForm((prev) => ({ ...prev, method: event.target.value }))}>
              <option value="Cash">Cash</option>
              <option value="Instapay">Instapay</option>
              <option value="Others">Others</option>
            </Select>
          </Field>
          <Field label="Notes">
            <Input value={paymentForm.notes} onChange={(event) => setPaymentForm((prev) => ({ ...prev, notes: event.target.value }))} />
          </Field>
          <Field label="Reason for edit">
            <Input value={paymentForm.reason} onChange={(event) => setPaymentForm((prev) => ({ ...prev, reason: event.target.value }))} placeholder="Explain why this payment is being edited" />
          </Field>
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setEditRow(null)}>
              Cancel
            </Button>
            <Button loading={paymentEditMutation.isPending} disabled={paymentForm.reason.trim().length < 10 || !paymentForm.amount} onClick={() => paymentEditMutation.mutate()}>
              Save edit
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={Boolean(deleteRow)} onClose={() => setDeleteRow(null)} title="Delete payment" description="Payments are soft-deleted with an audit reason.">
        <div className="space-y-4">
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            This will mark transaction #{deleteRow?.transaction_id} as deleted and keep the audit trail.
          </div>
          <Field label="Reason for delete">
            <Input value={paymentForm.reason} onChange={(event) => setPaymentForm((prev) => ({ ...prev, reason: event.target.value }))} placeholder="Explain why this payment is being deleted" />
          </Field>
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setDeleteRow(null)}>
              Cancel
            </Button>
            <Button variant="danger" loading={paymentDeleteMutation.isPending} disabled={paymentForm.reason.trim().length < 10} onClick={() => paymentDeleteMutation.mutate()}>
              Delete payment
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Create payment" description="Accounting Team can create a payment for an existing reservation.">
        <div className="space-y-4">
          <Field label="Reservation ID">
            <Input inputMode="numeric" value={paymentForm.reservation_id} onChange={(event) => setPaymentForm((prev) => ({ ...prev, reservation_id: event.target.value.replace(/\D/g, "") }))} />
          </Field>
          <Field label="Amount">
            <Input value={paymentForm.amount} onChange={(event) => setPaymentForm((prev) => ({ ...prev, amount: event.target.value }))} />
          </Field>
          <Field label="Payment method">
            <Select value={paymentForm.method} onChange={(event) => setPaymentForm((prev) => ({ ...prev, method: event.target.value }))}>
              <option value="Cash">Cash</option>
              <option value="Instapay">Instapay</option>
              <option value="Others">Others</option>
            </Select>
          </Field>
          <Field label="Notes">
            <Input value={paymentForm.notes} onChange={(event) => setPaymentForm((prev) => ({ ...prev, notes: event.target.value }))} />
          </Field>
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button loading={paymentCreateMutation.isPending} disabled={!paymentForm.reservation_id || !paymentForm.amount} onClick={() => paymentCreateMutation.mutate()}>
              Create payment
            </Button>
          </div>
        </div>
      </Modal>

      <ClearanceCheckModal
        open={Boolean(checkRow)}
        row={checkRow}
        title="Check Payment Clearance"
        description="Confirm who paid and who received before moving the row to Team Cleared."
        receptionists={receptionistsQuery.data || []}
        accountingUsers={accountingUsersQuery.data || []}
        loading={clearanceMutation.isPending}
        onClose={() => setCheckRow(null)}
        onSubmit={(payload) => checkRow && clearanceMutation.mutate({ row: checkRow, payload })}
      />
      <ClearanceUncheckModal
        open={Boolean(uncheckRow)}
        row={uncheckRow}
        title="Reverse Team Clearance"
        description="Move this row back to pending team review with an audit reason."
        loading={clearanceMutation.isPending}
        onClose={() => setUncheckRow(null)}
        onSubmit={(payload) => uncheckRow && clearanceMutation.mutate({ row: uncheckRow, payload })}
      />
    </DashboardLayout>
  );
}
