import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { CheckSquare, Download, Eye, Filter, Pencil, Plus, Printer, RefreshCw, Trash2, WalletCards } from "lucide-react";
import { accountingActionToast, appToast } from "../lib/appToast";

import api from "../api";
import { apiData } from "../envelope";
import { DashboardLayout, DashboardPageActions } from "../components/dashboard-layout";
import { Badge, Button, Card, CompactFilterBar, DataTable, Drawer, EmptyState, Field, Input, Modal, Pagination, SectionHeader, Select, SkeletonRows, SortHeader } from "../components/ui";
import {
  ApprovePaymentModal,
  ClearanceAuditPreview,
  ClearanceBadge,
  ClearanceToggleCell,
  ClearanceUncheckModal,
  ColumnVisibilityToggle,
  type ClearanceStatus,
  type ClearanceTogglePayload,
  type DropdownUser,
  formatDateTime,
  CustomRoomRangeModal,
  PaymentSummaryCards,
  type CustomRoomTotalResult,
  type PaymentClearanceRow,
  type PaymentTotals,
} from "../components/payment-clearance";
import { CreateAccountingPaymentModal } from "../components/accounting/CreateAccountingPaymentModal";
import { SplitTransactionModal } from "../components/accounting/SplitTransactionModal";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { SubTransactionsPanel } from "../components/accounting/SubTransactionsPanel";
import { ACCOUNTING_EDIT_EXPIRED_MESSAGE, isAccountingEditWindowOpen } from "../lib/accountingEditWindow";
import { formatRateToEgp } from "../lib/currencyRate";
import {
  accountingClearanceMobileCardClass,
  accountingClearanceRowClass,
  countSplitAttentionRows,
} from "../lib/accountingRowVisual";
import { deskTodayIso, reservationStayNights } from "../lib/dateRange";
import { fetchBankAccount } from "../lib/bankAccounts";
import { downloadBlob, formatCurrency } from "../lib/utils";

function defaultClearanceDateFilters() {
  const today = deskTodayIso();
  return { date_from: today, date_to: today };
}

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

type ColumnKey =
  | "transaction"
  | "room"
  | "reservation"
  | "check_in"
  | "check_out"
  | "total"
  | "method"
  | "amount"
  | "rate"
  | "converted"
  | "completion"
  | "paid"
  | "status"
  | "processed"
  | "actions"
  | "approve"
  | "currency"
  | "payer"
  | "payee"
  | "audit"
  | "stay_nights"
  | "service_date";

const columnLabels: Record<ColumnKey, string> = {
  transaction: "Transaction ID",
  room: "Room-Name",
  reservation: "Reservation ID",
  check_in: "Check-in",
  check_out: "Check-out",
  total: "Stay-Total",
  method: "Payment-Method",
  amount: "Original",
  rate: "Currency-Rate",
  converted: "Amount-in-EGP",
  completion: "Status",
  paid: "Guest balance",
  status: "Workflow",
  processed: "Processed",
  actions: "Action",
  approve: "Approve",
  currency: "Currency-Type",
  payer: "Payer",
  payee: "Payee",
  audit: "Audit",
  stay_nights: "Total-Stay-Nights",
  service_date: "Service date",
};

/** Fixed tail columns — always last, in this order (do not reorder). */
const tailColumns: ColumnKey[] = ["total", "stay_nights", "service_date", "completion", "paid", "approve", "actions"];
const fixedColumns: ColumnKey[] = tailColumns;

const defaultColumns: ColumnKey[] = [
  "transaction",
  "reservation",
  "room",
  "check_in",
  "check_out",
  "method",
  "currency",
  "amount",
  "rate",
  "converted",
  ...tailColumns,
];

const defaultReportColumns: ColumnKey[] = [...defaultColumns, "processed"];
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

const legacyColumnMap: Record<string, ColumnKey> = {
  clearance: "approve",
  status: "completion",
  stay_date: "stay_nights",
};

function mergeWithFixedColumns(columns: ColumnKey[]): ColumnKey[] {
  const body = columns.filter((col) => !tailColumns.includes(col));
  return [...body, ...tailColumns];
}

function readInitialColumns(): ColumnKey[] {
  try {
    const raw = window.sessionStorage.getItem(storageKey);
    if (!raw) return defaultColumns;
    const parsed = JSON.parse(raw) as string[];
    const valid = parsed
      .map((item) => (legacyColumnMap[item] ?? item) as ColumnKey)
      .filter((item): item is ColumnKey => item in columnLabels);
    return valid.length ? mergeWithFixedColumns(valid) : defaultColumns;
  } catch {
    return defaultColumns;
  }
}

function readInitialReportColumns(): ColumnKey[] {
  try {
    const raw = window.sessionStorage.getItem(reportColumnStorageKey);
    if (!raw) return defaultReportColumns;
    const parsed = JSON.parse(raw) as string[];
    const valid = parsed
      .map((item) => (legacyColumnMap[item] ?? item) as ColumnKey)
      .filter((item): item is ColumnKey => item in columnLabels);
    return valid.length ? valid : defaultReportColumns;
  } catch {
    return defaultReportColumns;
  }
}

function readInitialFilters() {
  const params = new URLSearchParams(window.location.search);
  const { date_from: defaultFrom, date_to: defaultTo } = defaultClearanceDateFilters();
  const urlFrom = params.get("date_from");
  const urlTo = params.get("date_to");
  return {
    search: params.get("search") || "",
    date_from: urlFrom || defaultFrom,
    date_to: urlTo || defaultTo,
    reservation_id: params.get("reservation_id") || "",
    method: params.get("method") || "",
    clearance_status: params.get("clearance_status") || "",
    cleared_by: params.get("cleared_by") || "",
    ordering: params.get("ordering") || "processed_desc",
  };
}

export default function TeamDashboard() {
  const queryClient = useQueryClient();
  const { accountId } = useParams();
  const bankAccountQuery = useQuery({
    queryKey: ["bank-account-receptionist", accountId],
    enabled: Boolean(accountId),
    queryFn: () => fetchBankAccount(Number(accountId)),
  });
  const bankAccount = bankAccountQuery.data;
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
  const [showEditConfirm, setShowEditConfirm] = useState(false);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [paymentForm, setPaymentForm] = useState({ reservation_id: "", amount: "", method: "Cash", notes: "" });
  const [customRangeOpen, setCustomRangeOpen] = useState(false);
  const [customRoomId, setCustomRoomId] = useState("");
  const [customDateFrom, setCustomDateFrom] = useState("");
  const [customDateTo, setCustomDateTo] = useState("");
  const [customRangeResult, setCustomRangeResult] = useState<CustomRoomTotalResult | null>(null);
  const [customRangeLoading, setCustomRangeLoading] = useState(false);
  const [highlightParentId, setHighlightParentId] = useState<number | null>(null);
  const [selectedReservationId, setSelectedReservationId] = useState<number | null>(null);
  const [splitRow, setSplitRow] = useState<PaymentClearanceRow | null>(null);
  const [rateDrafts, setRateDrafts] = useState<Record<number, string>>({});
  const [editWindowTick, setEditWindowTick] = useState(0);
  const rateTimers = useRef<Record<number, number>>({});

  useEffect(() => {
    const interval = window.setInterval(() => setEditWindowTick((tick) => tick + 1), 15_000);
    return () => window.clearInterval(interval);
  }, []);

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
            queue: "all",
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

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () =>
      apiData<Array<{ code: string; conversion_rate_to_egp: string }>>(await api.get("/api/config/currencies/")),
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

  const roomsQuery = useQuery({
    queryKey: ["rooms-dropdown"],
    enabled: customRangeOpen,
    queryFn: async () =>
      apiData<Array<{ id: number; label: string; room_number?: string; room_name?: string }>>(
        await api.get("/api/rooms/dropdown/"),
      ),
  });

  async function refreshClearanceListing() {
    await queryClient.invalidateQueries({ queryKey: ["payment-clearance"] });
    await queryClient.invalidateQueries({ queryKey: ["payment-totals"] });
    if (highlightParentId != null) {
      await queryClient.invalidateQueries({
        queryKey: ["sub-transactions", selectedReservationId ?? highlightParentId, highlightParentId],
      });
    }
    await Promise.all([clearanceQuery.refetch({ cancelRefetch: false }), totalsQuery.refetch({ cancelRefetch: false })]);
  }

  const applyCustomRange = useCallback(async () => {
    if (!customDateFrom || !customDateTo || customDateTo < customDateFrom) return;
    setCustomRangeLoading(true);
    try {
      const result = await apiData<CustomRoomTotalResult>(
        await api.get("/api/reports/custom-room-total/", {
          params: {
            room_id: customRoomId || undefined,
            from: customDateFrom,
            to: customDateTo,
          },
        }),
      );
      setCustomRangeResult(result);
      setCustomRangeOpen(false);
      appToast(`${result.room_label}: ${result.total_egp} EGP`, "success");
    } catch (error: unknown) {
      const message =
        error && typeof error === "object" && "response" in error
          ? String(
              (error as { response?: { data?: { error?: string; message?: string } } }).response?.data?.error ||
                (error as { response?: { data?: { message?: string } } }).response?.data?.message ||
                "Could not load custom range total.",
            )
          : "Could not load custom range total.";
      appToast(message, "error");
    } finally {
      setCustomRangeLoading(false);
    }
  }, [customDateFrom, customDateTo, customRoomId]);

  function scheduleRateUpdate(transactionId: number, rate: string) {
    window.clearTimeout(rateTimers.current[transactionId]);
    rateTimers.current[transactionId] = window.setTimeout(async () => {
      const numeric = Number(rate);
      if (!Number.isFinite(numeric) || numeric <= 0) return;
      const rounded = Number(formatRateToEgp(numeric));
      try {
        await api.patch(`/api/transactions/${transactionId}/rate/`, { rate: rounded });
        setRateDrafts((prev) => ({ ...prev, [transactionId]: formatRateToEgp(rounded) }));
        void queryClient.invalidateQueries({ queryKey: ["payment-totals"] });
        void clearanceQuery.refetch();
      } catch {
        appToast("Could not save conversion rate.", "error");
      }
    }, 450);
  }

  async function applyCatalogRate(transactionId: number, currencyCode: string) {
    const catalog = currenciesQuery.data?.find((item) => item.code.toUpperCase() === currencyCode.toUpperCase());
    if (!catalog) {
      appToast("No catalog rate found for this currency.", "error");
      return;
    }
    const rounded = formatRateToEgp(Number(catalog.conversion_rate_to_egp) || 0);
    setRateDrafts((prev) => ({ ...prev, [transactionId]: rounded }));
    scheduleRateUpdate(transactionId, rounded);
  }

  function tryOpenEditPayment(row: PaymentClearanceRow) {
    if (row.clearance.clearance_status === "approved_head") {
      accountingActionToast("Head-approved payments cannot be edited.");
      return;
    }
    if (!isAccountingEditWindowOpen(row)) {
      accountingActionToast(ACCOUNTING_EDIT_EXPIRED_MESSAGE);
      return;
    }
    openEditPayment(row);
  }

  function tryOpenDeletePayment(row: PaymentClearanceRow) {
    if (row.clearance.clearance_status === "approved_head") {
      accountingActionToast("Head-approved payments cannot be deleted.");
      return;
    }
    if (!isAccountingEditWindowOpen(row)) {
      accountingActionToast(ACCOUNTING_EDIT_EXPIRED_MESSAGE);
      return;
    }
    openDeletePayment(row);
  }

  function toggleSubsPanel(row: PaymentClearanceRow) {
    if (highlightParentId === row.transaction_id) {
      setHighlightParentId(null);
      setSelectedReservationId(null);
      return;
    }
    setHighlightParentId(row.transaction_id);
    setSelectedReservationId(row.reservation_id);
  }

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
      appToast("Payment approval updated.", "success");
      setCheckRow(null);
      setUncheckRow(null);
      void clearanceQuery.refetch();
      void totalsQuery.refetch();
      void reportPreviewQuery.refetch();
    },
    onError: (error) => {
      appToast(error instanceof Error ? error.message : "Failed to update payment clearance.", "error");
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
      appToast(bulkTeamAction === "check" ? "Selected payments cleared." : "Selected payments reversed.", "success");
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
    onError: (error) => appToast(error instanceof Error ? error.message : "Bulk clearance failed.", "error"),
  });

  const paymentEditMutation = useMutation({
    mutationFn: async () =>
      editRow
        ? apiData(
            await api.patch(`/api/transactions/${editRow.transaction_id}/`, {
              amount: paymentForm.amount,
              payment_method: paymentForm.method,
              notes: paymentForm.notes,
            }),
          )
        : Promise.reject(new Error("No payment selected.")),
    onSuccess: () => {
      appToast("Payment updated.", "success");
      setEditRow(null);
      setShowEditConfirm(false);
      setPaymentForm({ reservation_id: "", amount: "", method: "Cash", notes: "" });
      void clearanceQuery.refetch();
    },
    onError: (error) => appToast(error instanceof Error ? error.message : "Payment update failed.", "error"),
  });

  const paymentDeleteMutation = useMutation({
    mutationFn: async () =>
      deleteRow
        ? apiData(
            await api.delete(`/api/transactions/${deleteRow.transaction_id}/`, {
              data: {},
            }),
          )
        : Promise.reject(new Error("No payment selected.")),
    onSuccess: () => {
      appToast("Payment deleted.", "success");
      setDeleteRow(null);
      setShowDeleteConfirm(false);
      setPaymentForm({ reservation_id: "", amount: "", method: "Cash", notes: "" });
      void clearanceQuery.refetch();
    },
    onError: (error) => appToast(error instanceof Error ? error.message : "Payment delete failed.", "error"),
  });

  function openReportPreview() {
    setReportFilters(filters);
    setReportColumns((previous) => (previous.length ? previous : visibleColumns.length ? visibleColumns : defaultReportColumns));
    setReportOpen(true);
  }

  function printReportPreview() {
    window.print();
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
      appToast("Clearance report exported.", "success");
      setReportOpen(false);
    } catch (error) {
      appToast(error instanceof Error ? error.message : "Failed to export clearance report.", "error");
    }
  }

  const rows = clearanceQuery.data?.results || [];
  const firstRowByReservation = useMemo(() => {
    const seen = new Set<number>();
    const firstTxn = new Set<number>();
    for (const row of rows) {
      if (!seen.has(row.reservation_id)) {
        seen.add(row.reservation_id);
        firstTxn.add(row.transaction_id);
      }
    }
    return firstTxn;
  }, [rows]);
  const selectedRows = rows.filter((row) => selectedClearanceIds.includes(row.id));
  const selectedTeamCheckIds = selectedRows
    .filter((row) => row.clearance.clearance_status === "pending_team" || row.clearance.clearance_status === "rejected")
    .map((row) => row.id);
  const selectedTeamUncheckIds = selectedRows.filter((row) => row.clearance.clearance_status === "approved_team").map((row) => row.id);
  const totalPages = clearanceQuery.data?.total_pages || 1;
  const sortState = useMemo(() => readSortState(filters.ordering), [filters.ordering]);

  function clearFilters() {
    const { date_from, date_to } = defaultClearanceDateFilters();
    setFilters({
      search: "",
      date_from,
      date_to,
      reservation_id: "",
      method: "",
      clearance_status: "",
      cleared_by: "",
      ordering: "processed_desc",
    });
    setPage(1);
  }

  const defaultDates = useMemo(() => defaultClearanceDateFilters(), []);
  const activeFilterCount = [
    filters.date_from && filters.date_from !== defaultDates.date_from ? filters.date_from : "",
    filters.date_to && filters.date_to !== defaultDates.date_to ? filters.date_to : "",
    filters.reservation_id,
    filters.method,
    filters.clearance_status,
    filters.cleared_by,
    filters.ordering !== "processed_desc" ? filters.ordering : "",
  ].filter(Boolean).length;

  function toggleColumn(column: ColumnKey) {
    if (fixedColumns.includes(column)) return;
    setVisibleColumns((previous) => {
      if (previous.includes(column)) {
        const next = previous.filter((item) => item !== column);
        return mergeWithFixedColumns(next.length ? next : previous);
      }
      return mergeWithFixedColumns([...previous, column]);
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
    setShowEditConfirm(false);
    setPaymentForm({
      reservation_id: String(row.reservation_id),
      amount: String(row.amount),
      method: row.payment_method || "Cash",
      notes: row.notes || "",
    });
  }

  function openDeletePayment(row: PaymentClearanceRow) {
    setDeleteRow(row);
    setShowDeleteConfirm(false);
  }

  function renderCell(row: PaymentClearanceRow, column: ColumnKey) {
    void editWindowTick;
    const code = (row.currency_code || "EGP").toUpperCase();
    const rateValue = rateDrafts[row.transaction_id] ?? row.currency_rate ?? "1";

    switch (column) {
      case "approve":
        return teamSelectionMode ? (
          <ClearanceBadge status={row.clearance.clearance_status} />
        ) : (
          <ClearanceToggleCell row={row} role="team" onCheck={setCheckRow} onUncheck={setUncheckRow} />
        );
      case "actions": {
        const headLocked = row.clearance.clearance_status === "approved_head";
        return (
          <div className="flex flex-wrap gap-1">
            <Button variant="ghost" className="border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => setViewRow(row)}>
              <Eye className="h-3.5 w-3.5" />
              View
            </Button>
            <Button
              variant="ghost"
              className={`border border-slate-200 bg-white px-2 py-1 text-xs ${headLocked ? "opacity-50" : ""}`}
              disabled={headLocked}
              onClick={() => tryOpenEditPayment(row)}
            >
              <Pencil className="h-3.5 w-3.5" />
              Edit
            </Button>
            <Button
              variant="danger"
              className={`px-2 py-1 text-xs ${headLocked ? "opacity-50" : ""}`}
              disabled={headLocked}
              onClick={() => tryOpenDeletePayment(row)}
            >
              <Trash2 className="h-3.5 w-3.5" />
              Delete
            </Button>
            <Button
              variant="secondary"
              className="px-2 py-1 text-xs"
              disabled={!row.can_split}
              title={row.requires_split === false ? "Single-night stays are approved as one payment (no split)" : undefined}
              onClick={() => row.can_split && setSplitRow(row)}
            >
              {row.has_sub_transactions ? "Re-split" : "Split"}
            </Button>
            <Button
              variant="ghost"
              className={`border px-2 py-1 text-xs ${
                highlightParentId === row.transaction_id
                  ? "border-indigo-500 bg-indigo-600 text-white"
                  : "border-indigo-200 bg-indigo-50 text-indigo-700"
              }`}
              onClick={() => toggleSubsPanel(row)}
            >
              Subs
            </Button>
          </div>
        );
      }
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
            <button
              type="button"
              className={`font-medium text-left ${highlightParentId === row.transaction_id ? "text-indigo-700" : "text-slate-900"}`}
              onClick={() => toggleSubsPanel(row)}
            >
              #{row.transaction_id}
            </button>
          </div>
        );
      case "room":
        return <span className="text-slate-700">{row.room_name || "—"}</span>;
      case "reservation":
        return (
          <div className="flex flex-col gap-1">
            <span className="text-slate-700">{row.reservation_id_display || row.reservation_id}</span>
            {row.needs_split_attention ? (
              <span className="inline-flex max-w-fit items-center rounded-md border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-900">
                Split required
              </span>
            ) : null}
          </div>
        );
      case "check_in":
        return <span className="text-slate-600">{row.check_in?.slice(0, 10) || "—"}</span>;
      case "check_out":
        return <span className="text-slate-600">{row.check_out?.slice(0, 10) || "—"}</span>;
      case "total":
        return (
          <span className="font-semibold text-slate-800" title="Reservation invoice total (EGP ledger)">
            {row.reservation_total ? `${formatCurrency(row.reservation_total)} EGP` : "—"}
          </span>
        );
      case "method":
        return <span className="text-slate-700">{row.payment_method || row.transaction_type || "—"}</span>;
      case "amount":
        return (
          <span className="font-semibold text-slate-900">
            {formatCurrency(row.amount)} {code}
          </span>
        );
      case "rate":
        if (code === "EGP") return <span className="text-slate-400">—</span>;
        {
          const catalogRow = currenciesQuery.data?.find((item) => item.code.toUpperCase() === code);
          const catalogRate = catalogRow ? formatRateToEgp(Number(catalogRow.conversion_rate_to_egp) || 0) : null;
          return (
            <div className="space-y-1">
              <Input
                className="max-w-[120px] py-1 text-sm"
                inputMode="decimal"
                step="0.01"
                value={rateValue}
                onChange={(e) => {
                  const value = e.target.value;
                  setRateDrafts((prev) => ({ ...prev, [row.transaction_id]: value }));
                  scheduleRateUpdate(row.transaction_id, value);
                }}
                onBlur={() => {
                  const rounded = formatRateToEgp(Number(rateValue) || 0);
                  if (Number(rateValue) !== Number(rounded)) {
                    setRateDrafts((prev) => ({ ...prev, [row.transaction_id]: rounded }));
                    scheduleRateUpdate(row.transaction_id, rounded);
                  }
                }}
              />
              <p className="text-[11px] text-slate-500">
                1 {code} = {formatRateToEgp(Number(rateValue) || 0)} EGP
              </p>
              {catalogRate ? (
                <div className="flex flex-wrap items-center gap-1 text-[11px] text-slate-500">
                  <span>Catalog: {catalogRate} EGP</span>
                  <Button
                    variant="ghost"
                    className="h-auto border border-slate-200 px-1.5 py-0.5 text-[10px]"
                    onClick={() => void applyCatalogRate(row.transaction_id, code)}
                  >
                    Use catalog
                  </Button>
                </div>
              ) : null}
            </div>
          );
        }
      case "converted": {
        const egpValue = row.amount_egp || row.converted_amount_egp;
        const rateDisplay = formatRateToEgp(Number(rateValue) || 0);
        return (
          <div className="space-y-0.5">
            <span className="font-semibold text-indigo-800">
              {egpValue != null && egpValue !== "" ? `${formatCurrency(egpValue)} EGP` : "—"}
            </span>
            {code !== "EGP" && row.amount ? (
              <p className="text-[11px] text-slate-500">
                {formatCurrency(row.amount)} {code} @ {rateDisplay} → EGP
              </p>
            ) : null}
          </div>
        );
      }
      case "currency":
        return (
          <div className="space-y-0.5">
            <span className="text-slate-700">{code}</span>
            {row.amount ? (
              <p className="text-[11px] text-slate-500">
                {formatCurrency(row.amount)} {code}
              </p>
            ) : null}
          </div>
        );
      case "completion": {
        const label = row.completion_label || (row.completion_status === "complete" ? "Complete" : "Incomplete");
        const complete = label === "Complete";
        const failed = label === "Failed" || label === "Cancelled";
        return (
          <Badge
            className={
              complete
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : failed
                  ? "border-rose-200 bg-rose-50 text-rose-800"
                  : "border-amber-200 bg-amber-50 text-amber-800"
            }
          >
            {label}
          </Badge>
        );
      }
      case "paid": {
        const fullyPaid = row.paid_status === "fully_paid";
        const paid = row.reservation_paid_egp;
        const total = row.reservation_total;
        const outstanding = row.reservation_outstanding_egp;
        const showDetails = firstRowByReservation.has(row.transaction_id);
        const tooltip =
          paid && total
            ? `Reservation: Paid ${formatCurrency(paid)} of ${formatCurrency(total)} EGP${!fullyPaid && outstanding ? ` · Due ${formatCurrency(outstanding)} EGP` : ""}`
            : "Whole reservation balance for this stay.";
        return (
          <div className="space-y-1" title={tooltip}>
            <Badge className={fullyPaid ? "border-indigo-200 bg-indigo-50 text-indigo-800" : "border-orange-200 bg-orange-50 text-orange-800"}>
              {fullyPaid ? "Fully-Paid" : "Partial Paid"}
            </Badge>
            {showDetails && paid && total ? (
              <p className="text-xs text-slate-500">
                Paid {formatCurrency(paid)} of {formatCurrency(total)} EGP
              </p>
            ) : null}
            {showDetails && !fullyPaid && outstanding ? (
              <p className="text-xs text-slate-500">Due {formatCurrency(outstanding)} EGP</p>
            ) : null}
          </div>
        );
      }
      case "status":
        return (
          <div className="space-y-1">
            <ClearanceBadge status={row.clearance.clearance_status} />
            {row.has_sub_transactions ? (
              <p className="text-xs text-slate-500">{row.sub_transaction_count} sub-txn(s)</p>
            ) : null}
          </div>
        );
      case "stay_nights": {
        const nights = reservationStayNights(row.check_in, row.check_out, row.nights);
        return (
          <span className="font-medium text-slate-800" title={row.check_in && row.check_out ? `${row.check_in.slice(0, 10)} → ${row.check_out.slice(0, 10)}` : undefined}>
            {nights != null ? `${nights} night${nights === 1 ? "" : "s"}` : "—"}
          </span>
        );
      }
      case "service_date":
        return <span className="text-slate-600">{formatDateTime(row.processed_at)}</span>;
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
      title={bankAccount ? `${bankAccount.code} — Receptionist` : "Accounting Team"}
      subtitle={
        bankAccount
          ? `${bankAccount.name} · Payment clearance`
          : "Approve payments, convert foreign amounts to EGP, split by night, and track cleared totals on the dashboard cards."
      }
      actions={
        <DashboardPageActions>
          <Button variant="secondary" className="w-full sm:w-auto" onClick={openReportPreview}>
            <Download className="h-4 w-4" />
            Preview Export
          </Button>
        </DashboardPageActions>
      }
    >
      {bankAccount ? (
        <div className="mb-2">
          <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />
          <div className="text-sm text-slate-500">
            <Link to="/dashboard/accounting-team/bank-accounts" className="text-sky-600 hover:underline">
              Bank Accounts
            </Link>
            {" › "}
            <span className="text-slate-700">{bankAccount.name}</span>
            {" › "}
            <span className="font-medium text-slate-800">Receptionist</span>
          </div>
        </div>
      ) : null}
      <div className="space-y-6">
        <PaymentSummaryCards
          totals={totalsQuery.data?.totals}
          customRangeValue={customRangeResult?.total_egp}
          customRangeHint={
            customRangeResult
              ? `${customRangeResult.room_label} · ${customRangeResult.from} → ${customRangeResult.to}`
              : undefined
          }
          onCustomRangeClick={() => {
            const today = new Date().toISOString().slice(0, 10);
            setCustomDateFrom((prev) => prev || today);
            setCustomDateTo((prev) => prev || today);
            setCustomRangeOpen(true);
          }}
        />

        <Card>
          <SectionHeader
            title="Clearance Filters"
            description="Filter by date, reservation, payment method, clearance status, and cleared-by user. Filters sync into the URL."
            action={
              <ColumnVisibilityToggle
                columns={columnLabels}
                visibleColumns={visibleColumns}
                lockedColumns={fixedColumns}
                onToggle={toggleColumn}
                onReset={() => setVisibleColumns(defaultColumns)}
              />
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

        {rows.length > 0 && countSplitAttentionRows(rows) > 0 ? (
          <div
            className="flex flex-col gap-1 rounded-2xl border border-amber-200 bg-linear-to-r from-amber-50 to-orange-50 px-4 py-3 text-sm text-amber-950 shadow-sm sm:flex-row sm:items-center sm:justify-between"
            role="status"
          >
            <p>
              <strong>{countSplitAttentionRows(rows)}</strong> multi-night payment
              {countSplitAttentionRows(rows) === 1 ? "" : "s"} on this page still need night splits. Until split, the full
              payment counts on <strong>Pending</strong>; after split, only sub-line amounts count (not the parent lump).
            </p>
          </div>
        ) : null}

        <p className="text-xs text-slate-500">
          <strong>Original</strong> = amount in payment currency (e.g. 7.81 EUR) · <strong>Amount-in-EGP</strong> = ledger value with FX subline on foreign rows ·{" "}
          <strong>Stay-Total</strong> = full reservation invoice (EGP) · <strong>Guest balance</strong> = badge on every row; paid/due details on the first payment row per stay ·{" "}
          <strong>Workflow</strong> = accounting approval status. Hidden or cancelled reception payments are not listed here.
        </p>

        <Card>
          <SectionHeader
            title="Payment clearance"
            description={`Showing payments processed ${filters.date_from === filters.date_to ? `on ${filters.date_from}` : `from ${filters.date_from} to ${filters.date_to}`} (default: today). Multi-night rows: amber = needs split, orange = approved but not split, sky = partial split, rose = awaiting team approve.`}
            action={
              <>
                <Badge className="border-slate-200 bg-slate-50 text-slate-600">{clearanceQuery.data?.count ?? 0} row(s)</Badge>
                <Button
                  variant="ghost"
                  className="w-full border border-slate-200 bg-white sm:w-auto"
                  disabled={clearanceQuery.isFetching}
                  onClick={() => void refreshClearanceListing()}
                >
                  <RefreshCw className={`h-4 w-4 ${clearanceQuery.isFetching ? "animate-spin" : ""}`} />
                  {clearanceQuery.isFetching ? "Refreshing…" : "Refresh listing"}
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
                    <Card
                      key={row.id}
                      className={`p-4 shadow-none ${accountingClearanceMobileCardClass(row, highlightParentId)}`}
                    >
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
                        {visibleColumns.filter((column) => !["transaction", "approve", "actions"].includes(column)).map((column) => (
                          <div key={column} className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                            <p className="text-xs uppercase tracking-[0.2em] text-slate-400">{columnLabels[column]}</p>
                            <div className="mt-2 text-sm">{renderCell(row, column)}</div>
                          </div>
                        ))}
                      </div>
                      <div className="mt-4 flex flex-wrap gap-2">{renderCell(row, "actions")}</div>
                      {!teamSelectionMode ? <div className="mt-3">{renderCell(row, "approve")}</div> : null}
                    </Card>
                  ))}
                </div>

                <div className="hidden min-w-0 md:block">
                  <DataTable
                    columnKeys={visibleColumns}
                    columns={visibleColumns.map((column) => {
                      const sortable: Partial<Record<ColumnKey, string>> = {
                        transaction: "transaction",
                        reservation: "reservation",
                        room: "room",
                        check_in: "check_in",
                        check_out: "check_out",
                        method: "method",
                        currency: "currency",
                        converted: "amount",
                        amount: "amount",
                        completion: "completion",
                        paid: "paid",
                        stay_nights: "check_in",
                        total: "reservation",
                        service_date: "processed",
                        processed: "processed",
                      };
                      const sortField = sortable[column];
                      if (sortField) {
                        return (
                          <SortHeader
                            key={column}
                            label={columnLabels[column]}
                            active={sortState.field === sortField}
                            direction={sortState.direction}
                            onClick={() => toggleSort(sortField)}
                          />
                        );
                      }
                      return <span key={column}>{columnLabels[column]}</span>;
                    })}
                    scrollClassName="max-h-[62vh] overflow-auto"
                    stickyHeader
                  >
                    {rows.map((row, rowIndex) => (
                      <tr
                        key={row.id}
                        className={accountingClearanceRowClass(row, { selectedParentId: highlightParentId, rowIndex })}
                      >
                        {visibleColumns.map((column) => (
                          <td key={`${row.id}-${column}`} className="max-w-[260px] border-slate-100 px-4 py-3.5 align-top text-slate-700">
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

        <SubTransactionsPanel
          parentTransactionId={highlightParentId}
          highlightParentId={highlightParentId}
          reservationId={selectedReservationId}
          parentRow={rows.find((row) => row.transaction_id === highlightParentId) ?? null}
          onRefreshParent={() => void refreshClearanceListing()}
        />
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
                <option value="transaction_desc">Transaction ID ↓</option>
                <option value="transaction_asc">Transaction ID ↑</option>
                <option value="reservation_desc">Reservation ID ↓</option>
                <option value="reservation_asc">Reservation ID ↑</option>
                <option value="room_desc">Room ↓</option>
                <option value="room_asc">Room ↑</option>
                <option value="check_in_desc">Check-in ↓</option>
                <option value="check_in_asc">Check-in ↑</option>
                <option value="check_out_desc">Check-out ↓</option>
                <option value="check_out_asc">Check-out ↑</option>
                <option value="amount_desc">Amount (EGP) ↓</option>
                <option value="amount_asc">Amount (EGP) ↑</option>
                <option value="method_desc">Payment method ↓</option>
                <option value="method_asc">Payment method ↑</option>
                <option value="completion_desc">Status ↓</option>
                <option value="completion_asc">Status ↑</option>
                <option value="paid_desc">Paid ↓</option>
                <option value="paid_asc">Paid ↑</option>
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
        <div className="qb-no-print space-y-5">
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
            <div className="qb-print-report">
              <h3 className="mb-3 text-lg font-semibold text-slate-900">Clearance Report Preview</h3>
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
            </div>
          ) : (
            <EmptyState title="No rows in this report range" description="Adjust date range, filters, or clearance status before exporting." />
          )}

          <div className="qb-no-print flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setReportOpen(false)}>
              Cancel
            </Button>
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={printReportPreview} disabled={(reportPreviewQuery.data?.count ?? 0) === 0}>
              <Printer className="h-4 w-4" />
              Print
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

      <Drawer
        open={Boolean(editRow)}
        onClose={() => {
          setEditRow(null);
          setShowEditConfirm(false);
        }}
        title="Edit payment"
        description="Changes reset team approval for review."
      >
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
          <Button className="w-full" disabled={!paymentForm.amount} onClick={() => setShowEditConfirm(true)}>
            Review edit
          </Button>
        </div>
      </Drawer>

      <Drawer
        open={Boolean(deleteRow)}
        onClose={() => {
          setDeleteRow(null);
          setShowDeleteConfirm(false);
        }}
        title="Delete payment"
        description="This marks the payment as deleted and keeps the audit trail."
      >
        <div className="space-y-4">
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            Transaction #{deleteRow?.transaction_id} · {formatCurrency(deleteRow?.amount || 0)}{" "}
            {deleteRow?.currency_code ? deleteRow.currency_code.toUpperCase() : ""}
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
              Transaction #{editRow.transaction_id}: {formatCurrency(editRow.amount)} {editRow.currency_code || ""} →{" "}
              {formatCurrency(paymentForm.amount)} {editRow.currency_code || ""}
            </p>
            <div className="flex gap-3">
              <Button variant="ghost" className="flex-1 border border-slate-200" onClick={() => setShowEditConfirm(false)}>
                Cancel
              </Button>
              <Button className="flex-1" loading={paymentEditMutation.isPending} onClick={() => paymentEditMutation.mutate()}>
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
              Permanently mark transaction #{deleteRow.transaction_id} as deleted? Reservation balance will adjust.
            </p>
            <div className="flex gap-3">
              <Button variant="ghost" className="flex-1 border border-slate-200" onClick={() => setShowDeleteConfirm(false)}>
                Cancel
              </Button>
              <Button variant="danger" className="flex-1" loading={paymentDeleteMutation.isPending} onClick={() => paymentDeleteMutation.mutate()}>
                Confirm removal
              </Button>
            </div>
          </div>
        ) : null}
      </Modal>

      <CreateAccountingPaymentModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onSuccess={() => {
          void refreshClearanceListing();
        }}
      />

      <CustomRoomRangeModal
        open={customRangeOpen}
        loading={customRangeLoading}
        rooms={(roomsQuery.data || []).map((room) => ({ id: room.id, label: room.label }))}
        roomId={customRoomId}
        dateFrom={customDateFrom}
        dateTo={customDateTo}
        onClose={() => setCustomRangeOpen(false)}
        onRoomChange={setCustomRoomId}
        onDateFromChange={setCustomDateFrom}
        onDateToChange={setCustomDateTo}
        onApply={() => void applyCustomRange()}
      />

      <SplitTransactionModal
        open={Boolean(splitRow)}
        row={splitRow}
        loading={false}
        bankReceptionist={Boolean(bankAccount)}
        onClose={() => setSplitRow(null)}
        onSuccess={() => {
          const parentId = splitRow?.transaction_id ?? null;
          void refreshClearanceListing();
          if (parentId != null) setHighlightParentId(parentId);
        }}
      />

      <ApprovePaymentModal
        open={Boolean(checkRow)}
        row={checkRow}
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
