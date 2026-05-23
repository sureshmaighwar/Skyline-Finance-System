import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { BarChart3, CheckSquare, Coins, Download, Eye, Filter, Lock, Pencil, Plus, RefreshCw, Settings2, Trash2, WalletCards } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import {
  foreignToEgp,
  formatUnitsPerEgp,
  oneEgpEqualsLabel,
  parsePositiveNumber,
  rateFromUnitsPerEgp,
  unitsPerEgp,
} from "../lib/currencyRate";
import { DashboardLayout, DashboardPageActions } from "../components/dashboard-layout";
import { Badge, Button, Card, CompactFilterBar, DataTable, Drawer, EmptyState, Field, Input, Modal, Pagination, SectionHeader, Select, SkeletonRows, SortHeader } from "../components/ui";
import {
  CeoFeedbackBanner,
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
  TeamClearanceReadOnly,
} from "../components/payment-clearance";
import { downloadBlob, formatCurrency } from "../lib/utils";

function getApiErrorMessage(error: unknown, fallback: string): string {
  const data = (error as { response?: { data?: { error?: unknown; message?: unknown } } }).response?.data;
  return (typeof data?.error === "string" && data.error) || (typeof data?.message === "string" && data.message) || (error instanceof Error ? error.message : fallback);
}

type Currency = {
  id: number;
  code: string;
  name: string;
  arabic_name: string;
  conversion_rate_to_egp: string;
  is_fixed: boolean;
  is_active: boolean;
};

type TransactionRow = {
  id: number;
  reservation_id: number;
  amount: string;
  currency_code?: string | null;
  currency_rate?: string | null;
  transaction_type?: string | null;
  payment_method?: string | null;
  payment_reference?: string | null;
  transaction_status: string;
  processed_at?: string | null;
  created_by?: string | null;
  processed_by?: string | number | null;
  notes?: string;
  clearance?: PaymentClearanceRow["clearance"] | null;
};

type TabKey = "clearance" | "payments" | "currencies" | "reports" | "configuration";
type HeadClearanceQueue = "head_pending" | "ceo_returns" | "sent_to_ceo";
type EditableCurrency = {
  id?: number;
  code: string;
  name: string;
  arabic_name: string;
  conversion_rate_to_egp: string;
  is_active: boolean;
};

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

type ApprovalFilter = "" | "approved" | "not_approved";

type ClearanceColumnKey =
  | "clearance"
  | "head_approval"
  | "transaction"
  | "reservation"
  | "method"
  | "amount"
  | "currency"
  | "status"
  | "processed"
  | "payer"
  | "payee"
  | "head_received_from"
  | "audit";

const clearanceColumnLabels: Record<ClearanceColumnKey, string> = {
  clearance: "Clearance",
  head_approval: "Head Approval",
  transaction: "Transaction",
  reservation: "Reservation",
  method: "Method",
  amount: "Amount",
  currency: "Currency",
  status: "Payment Status",
  processed: "Processed",
  payer: "Payer",
  payee: "Payee",
  head_received_from: "Head Received From",
  audit: "Audit",
};

const defaultClearanceColumns: ClearanceColumnKey[] = ["clearance", "head_approval", "transaction", "reservation", "method", "amount", "status", "processed", "payee"];

const previewColumnLabels: Record<string, string> = {
  id: "Transaction",
  reservation_id: "Reservation",
  processed_at: "Processed",
  transaction_type: "Type",
  payment_method: "Method",
  amount: "Amount",
  transaction_status: "Status",
  payment_reference: "Reference",
  currency_code: "Currency",
  currency_rate: "Rate",
  created_by: "Captured By",
  processed_by: "Processed By",
  notes: "Notes",
};

function formatPreviewColumnLabel(column: string): string {
  return (
    previewColumnLabels[column] ||
    column
      .replace(/_/g, " ")
      .replace(/\b\w/g, (character) => character.toUpperCase())
  );
}

function currencyRateHint(currency: { code: string; conversion_rate_to_egp: string }): string | null {
  if (currency.code === "EGP") return null;
  const rate = Number(currency.conversion_rate_to_egp);
  if (!Number.isFinite(rate) || rate <= 0) return null;
  const units = unitsPerEgp(rate);
  if (units == null) return null;
  return oneEgpEqualsLabel(units, currency.code);
}

function formatPreviewValue(row: TransactionRow, column: string): string {
  switch (column) {
    case "id":
      return `#${row.id}`;
    case "reservation_id":
      return String(row.reservation_id);
    case "amount":
      return formatCurrency(row.amount);
    case "processed_at":
      return row.processed_at ? row.processed_at.replace("T", " ").slice(0, 16) : "—";
    case "transaction_type":
      return row.transaction_type || "—";
    case "payment_method":
      return row.payment_method || "—";
    case "payment_reference":
      return row.payment_reference || "—";
    case "transaction_status":
      return row.transaction_status || "—";
    case "currency_code":
      return row.currency_code || "—";
    case "currency_rate":
      return row.currency_rate ? String(row.currency_rate) : "—";
    case "created_by":
      return row.created_by || "—";
    case "processed_by":
      return row.processed_by ? String(row.processed_by) : "—";
    default:
      return "—";
  }
}

export default function HeadDashboard() {
  const [activeTab, setActiveTab] = useState<TabKey>("clearance");
  const [headClearanceQueue, setHeadClearanceQueue] = useState<HeadClearanceQueue>("head_pending");
  const [cols, setCols] = useState<string[]>([]);
  const [reportDate, setReportDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [previewOpen, setPreviewOpen] = useState(false);
  const [clearanceFilterDrawerOpen, setClearanceFilterDrawerOpen] = useState(false);
  const [paymentFilterDrawerOpen, setPaymentFilterDrawerOpen] = useState(false);
  const [currencyDrawerOpen, setCurrencyDrawerOpen] = useState(false);
  const [editingCurrency, setEditingCurrency] = useState<EditableCurrency | null>(null);
  const [unitsPerEgpInput, setUnitsPerEgpInput] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<Currency | null>(null);
  const [sortBy, setSortBy] = useState<"code" | "name" | "rate" | "status">("code");
  const [sortDirection, setSortDirection] = useState<"asc" | "desc">("asc");
  const [paymentSortBy, setPaymentSortBy] = useState<"id" | "reservation" | "type" | "amount" | "status" | "processed">("processed");
  const [paymentSortDirection, setPaymentSortDirection] = useState<"asc" | "desc">("desc");
  const [paymentFilters, setPaymentFilters] = useState({
    search: "",
    date_from: "",
    date_to: "",
    reservation_id: "",
    method: "",
    status: "",
    team_approval: "" as ApprovalFilter,
    head_approval: "" as ApprovalFilter,
    approval_date_from: "",
    approval_date_to: "",
    amount_min: "",
    amount_max: "",
    ordering: "processed_desc",
  });
  const [clearanceFilters, setClearanceFilters] = useState({
    search: "",
    date_from: "",
    date_to: "",
    reservation_id: "",
    method: "",
    cleared_by: "",
    approval_date_from: "",
    approval_date_to: "",
    amount_min: "",
    amount_max: "",
    ordering: "processed_desc",
  });
  const [paymentPage, setPaymentPage] = useState(1);
  const [clearancePage, setClearancePage] = useState(1);
  const [clearanceColumns, setClearanceColumns] = useState<ClearanceColumnKey[]>(defaultClearanceColumns);
  const [headCheckRow, setHeadCheckRow] = useState<PaymentClearanceRow | null>(null);
  const [headUncheckRow, setHeadUncheckRow] = useState<PaymentClearanceRow | null>(null);
  const [selectedHeadClearanceIds, setSelectedHeadClearanceIds] = useState<number[]>([]);
  const [headSelectionMode, setHeadSelectionMode] = useState(false);
  const [bulkHeadOpen, setBulkHeadOpen] = useState(false);
  const [bulkHeadAction, setBulkHeadAction] = useState<"check" | "uncheck">("check");
  const [bulkHeadPayeeId, setBulkHeadPayeeId] = useState("");
  const [bulkHeadReason, setBulkHeadReason] = useState("");
  const [headViewRow, setHeadViewRow] = useState<PaymentClearanceRow | null>(null);
  const [headEditRow, setHeadEditRow] = useState<TransactionRow | null>(null);
  const [headDeleteRow, setHeadDeleteRow] = useState<TransactionRow | null>(null);
  const [headCreateOpen, setHeadCreateOpen] = useState(false);
  const [headPaymentForm, setHeadPaymentForm] = useState({ reservation_id: "", amount: "", method: "Cash", notes: "", reason: "" });
  const [resubmitRow, setResubmitRow] = useState<PaymentClearanceRow | null>(null);
  const [resubmitNote, setResubmitNote] = useState("");

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () => apiData<Currency[]>(await api.get("/api/config/currencies/")),
  });

  const paymentsQuery = useQuery({
    queryKey: ["head-payments", paymentFilters, paymentPage],
    enabled: activeTab === "payments",
    placeholderData: keepPreviousData,
    queryFn: async () =>
      apiData<{ count: number; page: number; limit: number; total_pages: number; results: TransactionRow[] }>(
        await api.get("/api/transactions/", {
          params: {
            q: paymentFilters.search || undefined,
            reservation_id: paymentFilters.reservation_id || undefined,
            date_from: paymentFilters.date_from || undefined,
            date_to: paymentFilters.date_to || undefined,
            method: paymentFilters.method || undefined,
            status: paymentFilters.status || undefined,
            team_approval: paymentFilters.team_approval || undefined,
            head_approval: paymentFilters.head_approval || undefined,
            approval_date_from: paymentFilters.approval_date_from || undefined,
            approval_date_to: paymentFilters.approval_date_to || undefined,
            amount_min: paymentFilters.amount_min || undefined,
            amount_max: paymentFilters.amount_max || undefined,
            ordering: paymentFilters.ordering,
            page: paymentPage,
            limit: 20,
          },
        }),
      ),
  });

  const clearanceQuery = useQuery({
    queryKey: ["head-clearance", headClearanceQueue, clearanceFilters, clearancePage],
    enabled: activeTab === "clearance",
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    refetchOnWindowFocus: false,
    queryFn: async () =>
      apiData<ClearanceResponse>(
        await api.get("/api/transactions/clearance/", {
          params: {
            queue: headClearanceQueue,
            date_from: clearanceFilters.date_from || undefined,
            date_to: clearanceFilters.date_to || undefined,
            q: clearanceFilters.search || undefined,
            reservation_id: clearanceFilters.reservation_id || undefined,
            method: clearanceFilters.method || undefined,
            cleared_by: clearanceFilters.cleared_by || undefined,
            approval_date_from: clearanceFilters.approval_date_from || undefined,
            approval_date_to: clearanceFilters.approval_date_to || undefined,
            amount_min: clearanceFilters.amount_min || undefined,
            amount_max: clearanceFilters.amount_max || undefined,
            ordering: clearanceFilters.ordering,
            page: clearancePage,
            limit: 20,
          },
        }),
      ),
  });

  const clearanceTotalsQuery = useQuery({
    queryKey: ["head-clearance-totals", headClearanceQueue, clearanceFilters.date_from, clearanceFilters.date_to],
    enabled: activeTab === "clearance",
    queryFn: async () =>
      apiData<PaymentTotalsResponse>(
        await api.get("/api/reports/payment-totals/", {
          params: {
            range_type: clearanceFilters.date_from || clearanceFilters.date_to ? "custom" : "daily",
            start_date: clearanceFilters.date_from || undefined,
            end_date: clearanceFilters.date_to || undefined,
            clearance_status:
              headClearanceQueue === "head_pending"
                ? "approved_team"
                : headClearanceQueue === "sent_to_ceo"
                  ? "approved_head"
                  : undefined,
          },
        }),
      ),
  });

  const receptionistsQuery = useQuery({
    queryKey: ["head-dropdown-receptionists"],
    enabled: activeTab === "clearance",
    queryFn: async () => apiData<DropdownUser[]>(await api.get("/api/users/dropdown/receptionists/")),
  });

  const accountingUsersQuery = useQuery({
    queryKey: ["head-dropdown-accounting-team"],
    enabled: activeTab === "clearance" || activeTab === "payments",
    queryFn: async () => apiData<DropdownUser[]>(await api.get("/api/users/dropdown/accounting-team/")),
  });

  const columnConfigQuery = useQuery({
    queryKey: ["report-columns"],
    queryFn: async () => apiData<{ columns: string[]; available: string[] }>(await api.get("/api/reports/column-config/")),
  });

  const reportPreviewQuery = useQuery({
    queryKey: ["report-preview", reportDate],
    enabled: activeTab === "reports" || previewOpen,
    queryFn: async () =>
      apiData<{ results: TransactionRow[] }>(
        await api.get("/api/transactions/", {
          params: {
            date_from: reportDate,
            date_to: reportDate,
            limit: 100,
          },
        }),
      ),
  });

  const availableColumns = columnConfigQuery.data?.available || [];
  const persistedColumns = columnConfigQuery.data?.columns || [];
  const selectedColumns = cols.length ? cols : persistedColumns.length ? persistedColumns : availableColumns;

  useEffect(() => {
    setClearancePage(1);
    setSelectedHeadClearanceIds([]);
    setHeadSelectionMode(false);
  }, [clearanceFilters, headClearanceQueue]);

  useEffect(() => {
    setPaymentPage(1);
  }, [paymentFilters]);

  const activeClearanceFilterCount = [
    clearanceFilters.date_from,
    clearanceFilters.date_to,
    clearanceFilters.reservation_id,
    clearanceFilters.method,
    clearanceFilters.cleared_by,
    clearanceFilters.approval_date_from,
    clearanceFilters.approval_date_to,
    clearanceFilters.amount_min,
    clearanceFilters.amount_max,
    clearanceFilters.ordering !== "processed_desc" ? clearanceFilters.ordering : "",
  ].filter(Boolean).length;

  const activePaymentFilterCount = [
    paymentFilters.date_from,
    paymentFilters.date_to,
    paymentFilters.reservation_id,
    paymentFilters.method,
    paymentFilters.status,
    paymentFilters.team_approval,
    paymentFilters.head_approval,
    paymentFilters.approval_date_from,
    paymentFilters.approval_date_to,
    paymentFilters.amount_min,
    paymentFilters.amount_max,
    paymentFilters.ordering !== "processed_desc" ? paymentFilters.ordering : "",
  ].filter(Boolean).length;

  const createCurrencyMutation = useMutation({
    mutationFn: async (payload: EditableCurrency) =>
      apiData(
        await api.post("/api/config/currencies/", {
          name: payload.name,
          arabic_name: payload.arabic_name,
          conversion_rate_to_egp: payload.conversion_rate_to_egp,
        }),
      ),
    onSuccess: () => {
      toast.success("Currency created.");
      setCurrencyDrawerOpen(false);
      setEditingCurrency(null);
      setUnitsPerEgpInput("");
      void currenciesQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Failed to create currency."),
  });

  const updateCurrencyMutation = useMutation({
    mutationFn: async (payload: EditableCurrency) =>
      apiData(
        await api.put(`/api/config/currencies/${payload.id}/`, {
          name: payload.name,
          arabic_name: payload.arabic_name,
          conversion_rate_to_egp: payload.conversion_rate_to_egp,
          is_active: payload.is_active,
        }),
      ),
    onSuccess: () => {
      toast.success("Currency updated.");
      setCurrencyDrawerOpen(false);
      setEditingCurrency(null);
      setUnitsPerEgpInput("");
      void currenciesQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Failed to update currency."),
  });

  const deleteCurrencyMutation = useMutation({
    mutationFn: async (currencyId: number) => apiData(await api.delete(`/api/config/currencies/${currencyId}/`)),
    onSuccess: () => {
      toast.success("Currency deactivated.");
      void currenciesQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Failed to deactivate currency."),
  });

  const saveColumnsMutation = useMutation({
    mutationFn: async (nextColumns: string[]) => apiData(await api.put("/api/reports/column-config/", { columns: nextColumns })),
    onSuccess: () => {
      toast.success("Report columns updated.");
      void columnConfigQuery.refetch();
    },
    onError: (error) => toast.error(error instanceof Error ? error.message : "Failed to save report columns."),
  });

  const clearanceMutation = useMutation({
    mutationFn: async ({ row, payload }: { row: PaymentClearanceRow; payload: ClearanceTogglePayload }) =>
      apiData(await api.patch(`/api/transactions/clearance/${row.id}/toggle/`, payload)),
    onSuccess: () => {
      toast.success("Head clearance updated.");
      setHeadCheckRow(null);
      setHeadUncheckRow(null);
      void clearanceQuery.refetch();
      void paymentsQuery.refetch();
      void clearanceTotalsQuery.refetch();
    },
    onError: (error) => toast.error(getApiErrorMessage(error, "Failed to update head clearance.")),
  });

  const bulkHeadMutation = useMutation({
    mutationFn: async () => {
      const visibleRows =
        activeTab === "payments"
          ? paymentRows.map(transactionToClearanceRow).filter((row): row is PaymentClearanceRow => Boolean(row))
          : clearanceQuery.data?.results || [];
      const selectedRows = visibleRows.filter((row) => selectedHeadClearanceIds.includes(row.id));
      const clearanceIds =
        bulkHeadAction === "check"
          ? selectedRows.filter((row) => row.clearance.clearance_status === "approved_team").map((row) => row.id)
          : selectedRows.filter((row) => row.clearance.clearance_status === "approved_head").map((row) => row.id);
      return apiData(
        await api.patch("/api/transactions/clearance/bulk-toggle/", {
          action: bulkHeadAction,
          clearance_ids: clearanceIds,
          ...(bulkHeadAction === "check" ? { payee_id: Number(bulkHeadPayeeId) } : { reason: bulkHeadReason }),
        }),
      );
    },
    onSuccess: () => {
      toast.success(bulkHeadAction === "check" ? "Selected payments approved." : "Selected Head approvals reversed.");
      setSelectedHeadClearanceIds([]);
      setHeadSelectionMode(false);
      setBulkHeadOpen(false);
      setBulkHeadAction("check");
      setBulkHeadPayeeId("");
      setBulkHeadReason("");
      void clearanceQuery.refetch();
      void paymentsQuery.refetch();
      void clearanceTotalsQuery.refetch();
    },
    onError: (error) => toast.error(getApiErrorMessage(error, "Bulk approval failed.")),
  });

  const headPaymentEditMutation = useMutation({
    mutationFn: async () =>
      headEditRow
        ? apiData(
            await api.patch(`/api/transactions/${headEditRow.id}/`, {
              amount: headPaymentForm.amount,
              payment_method: headPaymentForm.method,
              notes: headPaymentForm.notes,
              reason: headPaymentForm.reason,
            }),
          )
        : Promise.reject(new Error("No payment selected.")),
    onSuccess: () => {
      toast.success("Payment updated with audit reason.");
      setHeadEditRow(null);
      setHeadPaymentForm({ reservation_id: "", amount: "", method: "Cash", notes: "", reason: "" });
      void paymentsQuery.refetch();
      void clearanceQuery.refetch();
    },
    onError: (error) => toast.error(getApiErrorMessage(error, "Payment update failed.")),
  });

  const headPaymentDeleteMutation = useMutation({
    mutationFn: async () =>
      headDeleteRow
        ? apiData(await api.delete(`/api/transactions/${headDeleteRow.id}/`, { data: { reason: headPaymentForm.reason } }))
        : Promise.reject(new Error("No payment selected.")),
    onSuccess: () => {
      toast.success("Payment deleted with audit reason.");
      setHeadDeleteRow(null);
      setHeadPaymentForm({ reservation_id: "", amount: "", method: "Cash", notes: "", reason: "" });
      void paymentsQuery.refetch();
      void clearanceQuery.refetch();
    },
    onError: (error) => toast.error(getApiErrorMessage(error, "Payment delete failed.")),
  });

  const resubmitToCeoMutation = useMutation({
    mutationFn: async () =>
      resubmitRow
        ? apiData(await api.patch(`/api/transactions/clearance/${resubmitRow.id}/resubmit-ceo/`, { note: resubmitNote }))
        : Promise.reject(new Error("No report selected.")),
    onSuccess: () => {
      toast.success("Report resubmitted to CEO for review.");
      setResubmitRow(null);
      setResubmitNote("");
      void clearanceQuery.refetch();
      void paymentsQuery.refetch();
    },
    onError: (error) => toast.error(getApiErrorMessage(error, "Failed to resubmit to CEO.")),
  });

  const headPaymentCreateMutation = useMutation({
    mutationFn: async () =>
      apiData(
        await api.post("/api/transactions/receptionist/", {
          reservation_id: Number(headPaymentForm.reservation_id),
          transaction_type: headPaymentForm.method,
          currency_code: "EGP",
          amount: headPaymentForm.amount,
          notes: headPaymentForm.notes,
          reason: headPaymentForm.reason,
        }),
      ),
    onSuccess: () => {
      toast.success("Payment created with audit reason.");
      setHeadCreateOpen(false);
      setHeadPaymentForm({ reservation_id: "", amount: "", method: "Cash", notes: "", reason: "" });
      void paymentsQuery.refetch();
      void clearanceQuery.refetch();
    },
    onError: (error) => toast.error(getApiErrorMessage(error, "Payment creation failed.")),
  });

  async function downloadPdf() {
    try {
      const res = await api.post(
        "/api/reports/daily-transactions/",
        { date: reportDate, include_settled_only: false, column_selection: selectedColumns },
        { responseType: "blob" },
      );
      downloadBlob(res.data, `daily-${reportDate}.pdf`);
      toast.success("PDF generated successfully.");
      setPreviewOpen(false);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Failed to generate PDF.");
    }
  }

  const currencies = useMemo(() => {
    const rows = [...(currenciesQuery.data || [])];
    const mult = sortDirection === "asc" ? 1 : -1;
    rows.sort((left, right) => {
      switch (sortBy) {
        case "code":
          return left.code.localeCompare(right.code) * mult;
        case "name":
          return left.name.localeCompare(right.name) * mult;
        case "rate":
          return (Number(left.conversion_rate_to_egp) - Number(right.conversion_rate_to_egp)) * mult;
        case "status":
          return Number(left.is_active) === Number(right.is_active) ? 0 : left.is_active ? -1 * mult : 1 * mult;
        default:
          return 0;
      }
    });
    return rows;
  }, [currenciesQuery.data, sortBy, sortDirection]);

  const summary = useMemo(
    () => ({
      total: currencies.length,
      active: currencies.filter((currency) => currency.is_active).length,
      locked: currencies.filter((currency) => currency.code === "EGP" || currency.is_fixed).length,
    }),
    [currencies],
  );

  const paymentRows = useMemo(() => {
    return paymentsQuery.data?.results || [];
  }, [paymentsQuery.data]);

  const visibleHeadSelectionRows =
    activeTab === "payments"
      ? paymentRows.map(transactionToClearanceRow).filter((row): row is PaymentClearanceRow => Boolean(row))
      : clearanceQuery.data?.results || [];
  const selectedHeadRows = visibleHeadSelectionRows.filter((row) => selectedHeadClearanceIds.includes(row.id));
  const selectedHeadCheckIds = selectedHeadRows.filter((row) => row.clearance.clearance_status === "approved_team").map((row) => row.id);
  const selectedHeadUncheckIds = selectedHeadRows.filter((row) => row.clearance.clearance_status === "approved_head").map((row) => row.id);

  const paymentSummary = useMemo(
    () => ({
      count: paymentRows.length,
      totalAmount: paymentRows.reduce((sum, row) => sum + Number(row.amount || 0), 0),
      latestProcessedAt: paymentRows.find((row) => row.processed_at)?.processed_at?.slice(0, 10) || "—",
    }),
    [paymentRows],
  );

  const previewRows = reportPreviewQuery.data?.results || [];

  function beginCreateCurrency() {
    setEditingCurrency({
      code: "",
      name: "",
      arabic_name: "",
      conversion_rate_to_egp: "1.0000",
      is_active: true,
    });
    setUnitsPerEgpInput("1");
    setCurrencyDrawerOpen(true);
  }

  function beginEditCurrency(currency: Currency) {
    const rate = Number(currency.conversion_rate_to_egp);
    setEditingCurrency({
      id: currency.id,
      code: currency.code,
      name: currency.name,
      arabic_name: currency.arabic_name || "",
      conversion_rate_to_egp: currency.conversion_rate_to_egp,
      is_active: currency.is_active,
    });
    setUnitsPerEgpInput(rate > 0 ? formatUnitsPerEgp(rate) : "");
    setCurrencyDrawerOpen(true);
  }

  function handleCurrencyRateInput(value: string) {
    setEditingCurrency((prev) => (prev ? { ...prev, conversion_rate_to_egp: value } : prev));
    const parsed = parsePositiveNumber(value);
    if (parsed != null) {
      setUnitsPerEgpInput(formatUnitsPerEgp(parsed));
    }
  }

  function handleUnitsPerEgpInput(value: string) {
    setUnitsPerEgpInput(value);
    const parsed = parsePositiveNumber(value);
    if (parsed != null) {
      setEditingCurrency((prev) => (prev ? { ...prev, conversion_rate_to_egp: rateFromUnitsPerEgp(parsed) } : prev));
    }
  }

  function submitCurrency() {
    if (!editingCurrency) return;
    if (editingCurrency.id) {
      updateCurrencyMutation.mutate(editingCurrency);
    } else {
      createCurrencyMutation.mutate(editingCurrency);
    }
  }

  function toggleSort(next: typeof sortBy) {
    if (sortBy === next) {
      setSortDirection((prev) => (prev === "asc" ? "desc" : "asc"));
      return;
    }
    setSortBy(next);
    setSortDirection("asc");
  }

  function togglePaymentSort(next: typeof paymentSortBy) {
    const nextDirection = paymentSortBy === next && paymentSortDirection === "asc" ? "desc" : "asc";
    if (paymentSortBy === next) {
      setPaymentSortDirection(nextDirection);
    } else {
      setPaymentSortBy(next);
      setPaymentSortDirection(next === "processed" ? "desc" : "asc");
    }
    const fieldMap: Record<typeof paymentSortBy, string> = {
      id: "processed",
      reservation: "reservation",
      type: "method",
      amount: "amount",
      status: "status",
      processed: "processed",
    };
    const direction = paymentSortBy === next ? nextDirection : next === "processed" ? "desc" : "asc";
    setPaymentFilters((previous) => ({ ...previous, ordering: `${fieldMap[next]}_${direction}` }));
  }

  function clearPaymentFilters() {
    setPaymentFilters({
      search: "",
      date_from: "",
      date_to: "",
      reservation_id: "",
      method: "",
      status: "",
      team_approval: "",
      head_approval: "",
      approval_date_from: "",
      approval_date_to: "",
      amount_min: "",
      amount_max: "",
      ordering: "processed_desc",
    });
    setPaymentSortBy("processed");
    setPaymentSortDirection("desc");
    setPaymentPage(1);
  }

  function clearClearanceFilters() {
    setClearanceFilters({
      search: "",
      date_from: "",
      date_to: "",
      reservation_id: "",
      method: "",
      cleared_by: "",
      approval_date_from: "",
      approval_date_to: "",
      amount_min: "",
      amount_max: "",
      ordering: "processed_desc",
    });
    setClearancePage(1);
  }

  function toggleClearanceColumn(column: ClearanceColumnKey) {
    setClearanceColumns((previous) => {
      if (previous.includes(column)) {
        const next = previous.filter((item) => item !== column);
        return next.length ? next : previous;
      }
      return [...previous, column];
    });
  }

  function toggleClearanceSort(field: string) {
    setClearanceFilters((previous) => {
      const [currentField, currentDirection] = previous.ordering.split("_");
      const nextDirection = currentField === field && currentDirection === "asc" ? "desc" : "asc";
      return { ...previous, ordering: `${field}_${nextDirection}` };
    });
  }

  function renderClearanceCell(row: PaymentClearanceRow, column: ClearanceColumnKey) {
    switch (column) {
      case "clearance":
        return <TeamClearanceReadOnly row={row} />;
      case "head_approval":
        return (
          <div className="space-y-2">
            <CeoFeedbackBanner row={row} />
            {headSelectionMode ? (
              <ClearanceBadge status={row.clearance.clearance_status} />
            ) : headClearanceQueue === "ceo_returns" ? (
              <Button variant="secondary" className="w-full sm:w-auto" onClick={() => setResubmitRow(row)}>
                Resubmit to CEO
              </Button>
            ) : headClearanceQueue === "head_pending" && row.clearance.clearance_status === "approved_team" ? (
              <ClearanceToggleCell row={row} role="head" onCheck={setHeadCheckRow} onUncheck={setHeadUncheckRow} />
            ) : (
              <ClearanceBadge status={row.clearance.clearance_status} />
            )}
            <div className="flex flex-wrap gap-2">
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => setHeadViewRow(row)}>
                <Eye className="h-3.5 w-3.5" />
                View
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => openHeadEditPayment(clearanceToTransactionRow(row))}>
                <Pencil className="h-3.5 w-3.5" />
                Edit
              </Button>
              <Button variant="danger" className="w-auto px-2 py-1 text-xs" onClick={() => openHeadDeletePayment(clearanceToTransactionRow(row))}>
                <Trash2 className="h-3.5 w-3.5" />
                Delete
              </Button>
            </div>
          </div>
        );
      case "transaction":
        return (
          <div className="flex items-center gap-3">
            {headSelectionMode && headClearanceQueue === "head_pending" ? (
              <input
                type="checkbox"
                disabled={row.clearance.clearance_status !== "approved_team"}
                checked={selectedHeadClearanceIds.includes(row.id)}
                onChange={(event) => toggleHeadSelection(row.id, event.target.checked)}
              />
            ) : null}
            <span className="font-medium text-slate-900">#{row.transaction_id}</span>
          </div>
        );
      case "reservation":
        return <span className="text-slate-700">{row.reservation_id}</span>;
      case "method":
        return <span className="text-slate-700">{row.payment_method || "—"}</span>;
      case "amount":
        return <span className="font-semibold text-slate-900">{formatCurrency(row.amount)}</span>;
      case "currency":
        return <span className="text-slate-700">{row.currency_code || "EGP"}</span>;
      case "status":
        return <Badge className="border-slate-200 bg-slate-50 text-slate-700">{row.transaction_status}</Badge>;
      case "processed":
        return <span className="text-slate-500">{formatDateTime(row.processed_at)}</span>;
      case "payer":
        return <span className="text-slate-700">{row.clearance.payer_name || "—"}</span>;
      case "payee":
        return <span className="text-slate-700">{row.clearance.payee_name || "—"}</span>;
      case "head_received_from":
        return (
          <div className="text-slate-700">
            <div>{row.clearance.head_received_from_name || "—"}</div>
            <div className="text-xs text-slate-500">{formatDateTime(row.clearance.head_received_at)}</div>
          </div>
        );
      case "audit":
        return <ClearanceAuditPreview row={row} />;
      default:
        return "—";
    }
  }

  function renderPaymentApproval(row: TransactionRow) {
    const status = row.clearance?.clearance_status;
    const teamApproved = status === "approved_team" || status === "approved_head";
    const headApproved = status === "approved_head";
    return (
      <div className="flex min-w-[190px] flex-col gap-2">
        <Badge className={teamApproved ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-amber-200 bg-amber-50 text-amber-700"}>
          Team: {teamApproved ? "Approved" : "Not approved"}
        </Badge>
        <Badge className={headApproved ? "border-indigo-200 bg-indigo-50 text-indigo-700" : "border-slate-200 bg-slate-50 text-slate-600"}>
          Head: {headApproved ? "Approved" : "Not approved"}
        </Badge>
        {status ? <ClearanceBadge status={status} /> : null}
      </div>
    );
  }

  function transactionToClearanceRow(row: TransactionRow): PaymentClearanceRow | null {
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

  function clearanceToTransactionRow(row: PaymentClearanceRow): TransactionRow {
    return {
      id: row.transaction_id,
      reservation_id: row.reservation_id,
      amount: row.amount,
      currency_code: row.currency_code,
      currency_rate: row.currency_rate,
      transaction_type: row.transaction_type,
      payment_method: row.payment_method,
      transaction_status: row.transaction_status,
      processed_at: row.processed_at,
      clearance: row.clearance,
    };
  }

  function toggleHeadSelection(clearanceId: number, checked: boolean) {
    setSelectedHeadClearanceIds((previous) => (checked ? [...new Set([...previous, clearanceId])] : previous.filter((id) => id !== clearanceId)));
  }

  function toggleHeadSelectionMode() {
    setHeadSelectionMode((previous) => {
      const next = !previous;
      if (!next) setSelectedHeadClearanceIds([]);
      return next;
    });
  }

  function openHeadEditPayment(row: TransactionRow) {
    setHeadEditRow(row);
    setHeadPaymentForm({
      reservation_id: String(row.reservation_id),
      amount: String(row.amount),
      method: row.payment_method || "Cash",
      notes: row.notes || "",
      reason: "",
    });
  }

  function openHeadDeletePayment(row: TransactionRow) {
    setHeadDeleteRow(row);
    setHeadPaymentForm((previous) => ({ ...previous, reason: "" }));
  }

  const tabs: { key: TabKey; label: string; icon: typeof Coins }[] = [
    { key: "clearance", label: "Clearance", icon: Lock },
    { key: "payments", label: "Payments", icon: WalletCards },
    { key: "currencies", label: "Currencies", icon: Coins },
    { key: "reports", label: "Reports", icon: BarChart3 },
    { key: "configuration", label: "Configuration", icon: Settings2 },
  ];

  return (
    <DashboardLayout
      role="accounting_head"
      title="Accounting Head"
      subtitle="Review captured payments, control currencies, and finalize finance reporting from one workspace."
      actions={
        <DashboardPageActions>
          <Badge className="border-emerald-200 bg-emerald-50 text-emerald-700">{summary.active} active currencies</Badge>
        </DashboardPageActions>
      }
    >
      <div className="space-y-6">
        <Card className="p-3">
          <div className="flex flex-wrap gap-2">
            {tabs.map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setActiveTab(tab.key)}
                className={
                  activeTab === tab.key
                    ? "inline-flex w-full items-center justify-center gap-2 rounded-2xl border border-indigo-400/35 bg-linear-to-r from-indigo-600 to-slate-900 px-4 py-2 text-sm font-medium text-white shadow-lg shadow-indigo-200/40 transition sm:w-auto"
                    : "inline-flex w-full items-center justify-center gap-2 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-2 text-sm font-medium text-slate-700 transition hover:border-slate-300 hover:bg-white sm:w-auto"
                }
              >
                <tab.icon className="h-4 w-4" />
                {tab.label}
              </button>
            ))}
          </div>
        </Card>

        {activeTab === "clearance" ? (
          <>
            <PaymentSummaryCards totals={clearanceTotalsQuery.data?.totals} />

            <Card>
              <SectionHeader
                title="Head Clearance Filters"
                description="Review only team-cleared, fully approved, or returned rows. Pending team rows stay hidden until Team clears them."
                action={
                  <div className="flex flex-wrap items-center gap-2">
                    <ColumnVisibilityToggle
                      columns={clearanceColumnLabels}
                      visibleColumns={clearanceColumns}
                      onToggle={toggleClearanceColumn}
                      onReset={() => setClearanceColumns(defaultClearanceColumns)}
                    />
                    <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => void clearanceQuery.refetch()}>
                      <RefreshCw className="h-4 w-4" />
                      Refresh
                    </Button>
                  </div>
                }
              />
              <CompactFilterBar
                searchValue={clearanceFilters.search}
                searchPlaceholder="Search transaction, reservation, payer, payee..."
                onSearchChange={(value) => setClearanceFilters((prev) => ({ ...prev, search: value }))}
                onClear={clearClearanceFilters}
                onOpenFilters={() => setClearanceFilterDrawerOpen(true)}
                activeFilterCount={activeClearanceFilterCount}
              />
              <div className="hidden">
                <Field label="Search anything">
                  <Input
                    placeholder="Transaction, reservation, payer, payee..."
                    value={clearanceFilters.search}
                    onChange={(event) => setClearanceFilters((prev) => ({ ...prev, search: event.target.value }))}
                  />
                </Field>
                <Field label="Date from">
                  <Input type="date" value={clearanceFilters.date_from} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, date_from: event.target.value }))} />
                </Field>
                <Field label="Date to">
                  <Input type="date" value={clearanceFilters.date_to} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, date_to: event.target.value }))} />
                </Field>
                <Field label="Reservation ID">
                  <Input
                    inputMode="numeric"
                    placeholder="Filter by reservation"
                    value={clearanceFilters.reservation_id}
                    onChange={(event) => setClearanceFilters((prev) => ({ ...prev, reservation_id: event.target.value.replace(/\D/g, "") }))}
                  />
                </Field>
                <Field label="Method">
                  <Select value={clearanceFilters.method} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, method: event.target.value }))}>
                    <option value="">All methods</option>
                    <option value="Cash">Cash</option>
                    <option value="Instapay">Instapay</option>
                    <option value="Others">Others</option>
                  </Select>
                </Field>
                <Field label="Cleared by team">
                  <Select value={clearanceFilters.cleared_by} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, cleared_by: event.target.value }))}>
                    <option value="">Anyone</option>
                    {(accountingUsersQuery.data || []).map((user) => (
                      <option key={user.id} value={user.id}>
                        {user.full_name || user.email}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Approval date from">
                  <Input
                    type="date"
                    value={clearanceFilters.approval_date_from}
                    onChange={(event) => setClearanceFilters((prev) => ({ ...prev, approval_date_from: event.target.value }))}
                  />
                </Field>
                <Field label="Approval date to">
                  <Input
                    type="date"
                    value={clearanceFilters.approval_date_to}
                    onChange={(event) => setClearanceFilters((prev) => ({ ...prev, approval_date_to: event.target.value }))}
                  />
                </Field>
                <Field label="Min amount">
                  <Input
                    inputMode="decimal"
                    placeholder="0.00"
                    value={clearanceFilters.amount_min}
                    onChange={(event) => setClearanceFilters((prev) => ({ ...prev, amount_min: event.target.value }))}
                  />
                </Field>
                <Field label="Max amount">
                  <Input
                    inputMode="decimal"
                    placeholder="0.00"
                    value={clearanceFilters.amount_max}
                    onChange={(event) => setClearanceFilters((prev) => ({ ...prev, amount_max: event.target.value }))}
                  />
                </Field>
                <Field label="Sort by">
                  <Select value={clearanceFilters.ordering} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, ordering: event.target.value }))}>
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
                  <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={clearClearanceFilters}>
                    <Filter className="h-4 w-4" />
                    Clear filters
                  </Button>
                </div>
              </div>
            </Card>

            <div className="flex flex-wrap gap-2 px-1">
              <Button
                variant={headClearanceQueue === "head_pending" ? "secondary" : "ghost"}
                className="w-auto border border-slate-200"
                onClick={() => setHeadClearanceQueue("head_pending")}
              >
                Pending Head Approval
              </Button>
              <Button
                variant={headClearanceQueue === "ceo_returns" ? "secondary" : "ghost"}
                className="w-auto border border-slate-200"
                onClick={() => setHeadClearanceQueue("ceo_returns")}
              >
                CEO Returns
              </Button>
              <Button
                variant={headClearanceQueue === "sent_to_ceo" ? "secondary" : "ghost"}
                className="w-auto border border-slate-200"
                onClick={() => setHeadClearanceQueue("sent_to_ceo")}
              >
                Sent to CEO
              </Button>
            </div>

            <Card>
              <SectionHeader
                title={
                  headClearanceQueue === "head_pending"
                    ? "Head Approval Queue"
                    : headClearanceQueue === "ceo_returns"
                      ? "CEO Return Queue"
                      : "Sent to CEO"
                }
                description={
                  headClearanceQueue === "head_pending"
                    ? "Only team-cleared reports not yet approved by Head appear here (same rule as CEO pending review)."
                    : headClearanceQueue === "ceo_returns"
                      ? "Reports returned or rejected by CEO — fix and resubmit to CEO."
                      : "Reports already forwarded to CEO (read-only)."
                }
                action={
                  <>
                    <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">{clearanceQuery.data?.count ?? 0} row(s)</Badge>
                    <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => void clearanceQuery.refetch()}>
                      <RefreshCw className="h-4 w-4" />
                      Refresh listing
                    </Button>
                    <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => setHeadCreateOpen(true)}>
                      <Plus className="h-4 w-4" />
                      Create payment
                    </Button>
                    {headClearanceQueue === "head_pending" ? (
                    <Button variant={headSelectionMode ? "secondary" : "ghost"} className="w-full border border-slate-200 sm:w-auto" onClick={toggleHeadSelectionMode}>
                      <CheckSquare className="h-4 w-4" />
                      {headSelectionMode ? "Exit selection" : "Multiple selection"}
                    </Button>
                    ) : null}
                    {headSelectionMode && headClearanceQueue === "head_pending" ? (
                      <>
                        <Button
                          variant="secondary"
                          className="w-full sm:w-auto"
                          disabled={!selectedHeadCheckIds.length}
                          onClick={() => {
                            setBulkHeadAction("check");
                            setBulkHeadOpen(true);
                          }}
                        >
                          <CheckSquare className="h-4 w-4" />
                          Check selected ({selectedHeadCheckIds.length})
                        </Button>
                        <Button
                          variant="danger"
                          className="w-full sm:w-auto"
                          disabled={!selectedHeadUncheckIds.length}
                          onClick={() => {
                            setBulkHeadAction("uncheck");
                            setBulkHeadOpen(true);
                          }}
                        >
                          <CheckSquare className="h-4 w-4" />
                          Uncheck selected ({selectedHeadUncheckIds.length})
                        </Button>
                      </>
                    ) : null}
                  </>
                }
              />
              <div className="px-4 pb-4 sm:px-6 sm:pb-6">
                {clearanceQuery.isLoading ? (
                  <SkeletonRows rows={8} />
                ) : (clearanceQuery.data?.results.length ?? 0) > 0 ? (
                  <>
                    <div className="space-y-3 md:hidden">
                      {(clearanceQuery.data?.results || []).map((row) => (
                        <Card key={row.id} className="p-4 shadow-none">
                          <div className="flex flex-wrap items-start justify-between gap-3">
                            <div className="flex items-start gap-3">
                              {headSelectionMode && headClearanceQueue === "head_pending" ? (
                                <input
                                  className="mt-1"
                                  type="checkbox"
                                  disabled={row.clearance.clearance_status !== "approved_team"}
                                  checked={selectedHeadClearanceIds.includes(row.id)}
                                  onChange={(event) => toggleHeadSelection(row.id, event.target.checked)}
                                />
                              ) : null}
                              <div>
                                <p className="text-base font-semibold text-slate-900">Transaction #{row.transaction_id}</p>
                                <p className="text-sm text-slate-500">Reservation {row.reservation_id}</p>
                              </div>
                            </div>
                            <ClearanceBadge status={row.clearance.clearance_status} />
                          </div>
                          <CeoFeedbackBanner row={row} />
                          <div className="mt-4 grid gap-3 sm:grid-cols-2">
                            {clearanceColumns.filter((column) => !["clearance", "head_approval", "transaction", "reservation"].includes(column)).map((column) => (
                              <div key={column} className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                                <p className="text-xs uppercase tracking-[0.2em] text-slate-400">{clearanceColumnLabels[column]}</p>
                                <div className="mt-2 text-sm">{renderClearanceCell(row, column)}</div>
                              </div>
                            ))}
                          </div>
                          <div className="mt-4">
                            <TeamClearanceReadOnly row={row} />
                            {!headSelectionMode ? (
                            <div className="mt-3 space-y-2">
                              {headClearanceQueue === "ceo_returns" ? (
                                <Button variant="secondary" className="w-full sm:w-auto" onClick={() => setResubmitRow(row)}>
                                  Resubmit to CEO
                                </Button>
                              ) : headClearanceQueue === "head_pending" && row.clearance.clearance_status === "approved_team" ? (
                                <ClearanceToggleCell row={row} role="head" onCheck={setHeadCheckRow} onUncheck={setHeadUncheckRow} />
                              ) : (
                                <ClearanceBadge status={row.clearance.clearance_status} />
                              )}
                            </div>
                            ) : null}
                          </div>
                          <div className="mt-4 flex flex-wrap gap-2">
                            <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setHeadViewRow(row)}>
                              <Eye className="h-4 w-4" />
                              View
                            </Button>
                            <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => openHeadEditPayment(clearanceToTransactionRow(row))}>
                              <Pencil className="h-4 w-4" />
                              Edit
                            </Button>
                            <Button variant="danger" className="w-auto" onClick={() => openHeadDeletePayment(clearanceToTransactionRow(row))}>
                              <Trash2 className="h-4 w-4" />
                              Delete
                            </Button>
                          </div>
                        </Card>
                      ))}
                    </div>

                    <div className="hidden min-w-0 md:block">
                      <DataTable
                        columns={clearanceColumns.map((column) => {
                          if (column === "amount") {
                            return <SortHeader key={column} label={clearanceColumnLabels[column]} active={clearanceFilters.ordering.startsWith("amount")} direction={clearanceFilters.ordering.endsWith("asc") ? "asc" : "desc"} onClick={() => toggleClearanceSort("amount")} />;
                          }
                          if (column === "reservation") {
                            return <SortHeader key={column} label={clearanceColumnLabels[column]} active={clearanceFilters.ordering.startsWith("reservation")} direction={clearanceFilters.ordering.endsWith("asc") ? "asc" : "desc"} onClick={() => toggleClearanceSort("reservation")} />;
                          }
                          if (column === "processed") {
                            return <SortHeader key={column} label={clearanceColumnLabels[column]} active={clearanceFilters.ordering.startsWith("processed")} direction={clearanceFilters.ordering.endsWith("asc") ? "asc" : "desc"} onClick={() => toggleClearanceSort("processed")} />;
                          }
                          return clearanceColumnLabels[column];
                        })}
                        scrollClassName="max-h-[62vh] overflow-auto"
                        stickyHeader
                      >
                        {(clearanceQuery.data?.results || []).map((row) => (
                          <tr key={row.id} className="hover:bg-slate-50/80">
                            {clearanceColumns.map((column) => (
                              <td key={`${row.id}-${column}`} className="max-w-[260px] px-4 py-3 align-top text-slate-700">
                                {renderClearanceCell(row, column)}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </DataTable>
                    </div>
                  </>
                ) : (
                  <EmptyState
                    title={
                      headClearanceQueue === "head_pending"
                        ? "No rows pending Head approval"
                        : headClearanceQueue === "ceo_returns"
                          ? "No CEO returns"
                          : "Nothing sent to CEO yet"
                    }
                    description={
                      headClearanceQueue === "head_pending"
                        ? "Only team-cleared reports waiting for Head appear in this queue."
                        : headClearanceQueue === "ceo_returns"
                          ? "CEO-rejected or returned reports will show here for resubmission."
                          : "Head-approved reports waiting for or with CEO will appear here."
                    }
                  />
                )}
                <Pagination page={clearancePage} totalPages={clearanceQuery.data?.total_pages || 1} onPageChange={setClearancePage} />
              </div>
            </Card>
          </>
        ) : null}

        {activeTab === "payments" ? (
          <>
            <Card>
              <SectionHeader
                title="Payment Filters"
                description="Review payments captured by reception before reporting or finance follow-up."
                action={<Badge className="border-slate-200 bg-slate-50 text-slate-600">Reception payment review</Badge>}
              />
              <CompactFilterBar
                searchValue={paymentFilters.search}
                searchPlaceholder="Search transaction, reservation, method, user..."
                onSearchChange={(value) => setPaymentFilters((prev) => ({ ...prev, search: value }))}
                onClear={clearPaymentFilters}
                onOpenFilters={() => setPaymentFilterDrawerOpen(true)}
                activeFilterCount={activePaymentFilterCount}
              />
              <div className="hidden">
                <Field label="Search anything">
                  <Input
                    placeholder="Transaction, reservation, method, user..."
                    value={paymentFilters.search}
                    onChange={(event) => setPaymentFilters((prev) => ({ ...prev, search: event.target.value }))}
                  />
                </Field>
                <Field label="Date from">
                  <Input
                    type="date"
                    value={paymentFilters.date_from}
                    onChange={(event) => setPaymentFilters((prev) => ({ ...prev, date_from: event.target.value }))}
                  />
                </Field>
                <Field label="Date to">
                  <Input
                    type="date"
                    value={paymentFilters.date_to}
                    onChange={(event) => setPaymentFilters((prev) => ({ ...prev, date_to: event.target.value }))}
                  />
                </Field>
                <Field label="Reservation ID">
                  <Input
                    placeholder="Filter by reservation"
                    value={paymentFilters.reservation_id}
                    onChange={(event) => setPaymentFilters((prev) => ({ ...prev, reservation_id: event.target.value }))}
                  />
                </Field>
                <Field label="Method">
                  <Select value={paymentFilters.method} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, method: event.target.value }))}>
                    <option value="">All methods</option>
                    <option value="Cash">Cash</option>
                    <option value="Instapay">Instapay</option>
                    <option value="Others">Others</option>
                    <option value="Booking.com">Booking.com</option>
                  </Select>
                </Field>
                <Field label="Payment status">
                  <Select value={paymentFilters.status} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, status: event.target.value }))}>
                    <option value="">All statuses</option>
                    <option value="completed">Completed</option>
                    <option value="pending">Pending</option>
                    <option value="failed">Failed</option>
                    <option value="cancelled">Cancelled</option>
                  </Select>
                </Field>
                <Field label="Team approval">
                  <Select value={paymentFilters.team_approval} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, team_approval: event.target.value as ApprovalFilter }))}>
                    <option value="">Team: all</option>
                    <option value="approved">Team approved</option>
                    <option value="not_approved">Team not approved</option>
                  </Select>
                </Field>
                <Field label="Head approval">
                  <Select value={paymentFilters.head_approval} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, head_approval: event.target.value as ApprovalFilter }))}>
                    <option value="">Head: all</option>
                    <option value="approved">Head approved</option>
                    <option value="not_approved">Head not approved</option>
                  </Select>
                </Field>
                <Field label="Approval date from">
                  <Input
                    type="date"
                    value={paymentFilters.approval_date_from}
                    onChange={(event) => setPaymentFilters((prev) => ({ ...prev, approval_date_from: event.target.value }))}
                  />
                </Field>
                <Field label="Approval date to">
                  <Input
                    type="date"
                    value={paymentFilters.approval_date_to}
                    onChange={(event) => setPaymentFilters((prev) => ({ ...prev, approval_date_to: event.target.value }))}
                  />
                </Field>
                <Field label="Min amount">
                  <Input
                    inputMode="decimal"
                    placeholder="0.00"
                    value={paymentFilters.amount_min}
                    onChange={(event) => setPaymentFilters((prev) => ({ ...prev, amount_min: event.target.value }))}
                  />
                </Field>
                <Field label="Max amount">
                  <Input
                    inputMode="decimal"
                    placeholder="0.00"
                    value={paymentFilters.amount_max}
                    onChange={(event) => setPaymentFilters((prev) => ({ ...prev, amount_max: event.target.value }))}
                  />
                </Field>
                <Field label="Sort by">
                  <Select value={paymentFilters.ordering} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, ordering: event.target.value }))}>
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
                  <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={clearPaymentFilters}>
                    <Filter className="h-4 w-4" />
                    Clear filters
                  </Button>
                </div>
              </div>
            </Card>

            <Card>
              <SectionHeader
                title="Payment Listing"
                description="Finance-friendly listing of receptionist-captured transactions with audit context."
                action={
                  <>
                    <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">{paymentsQuery.data?.count ?? 0} matched payment(s)</Badge>
                    <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => void paymentsQuery.refetch()}>
                      <RefreshCw className="h-4 w-4" />
                      Refresh listing
                    </Button>
                    <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => setHeadCreateOpen(true)}>
                      <Plus className="h-4 w-4" />
                      Create payment
                    </Button>
                    <Button variant={headSelectionMode ? "secondary" : "ghost"} className="w-full border border-slate-200 sm:w-auto" onClick={toggleHeadSelectionMode}>
                      <CheckSquare className="h-4 w-4" />
                      {headSelectionMode ? "Exit selection" : "Multiple selection"}
                    </Button>
                    {headSelectionMode ? (
                      <>
                        <Button
                          variant="secondary"
                          className="w-full sm:w-auto"
                          disabled={!selectedHeadCheckIds.length}
                          onClick={() => {
                            setBulkHeadAction("check");
                            setBulkHeadOpen(true);
                          }}
                        >
                          <CheckSquare className="h-4 w-4" />
                          Check selected ({selectedHeadCheckIds.length})
                        </Button>
                        <Button
                          variant="danger"
                          className="w-full sm:w-auto"
                          disabled={!selectedHeadUncheckIds.length}
                          onClick={() => {
                            setBulkHeadAction("uncheck");
                            setBulkHeadOpen(true);
                          }}
                        >
                          <CheckSquare className="h-4 w-4" />
                          Uncheck selected ({selectedHeadUncheckIds.length})
                        </Button>
                      </>
                    ) : null}
                  </>
                }
              />

              <div className="grid gap-4 px-4 pb-4 sm:grid-cols-2 sm:px-6 sm:pb-6 xl:grid-cols-3">
                <Card className="p-4 shadow-none">
                  <p className="text-sm text-slate-500">Visible payments</p>
                  <p className="mt-2 text-2xl font-semibold text-slate-900">{paymentSummary.count}</p>
                </Card>
                <Card className="p-4 shadow-none">
                  <p className="text-sm text-slate-500">Visible amount</p>
                  <p className="mt-2 text-2xl font-semibold text-slate-900">{formatCurrency(paymentSummary.totalAmount)}</p>
                </Card>
                <Card className="p-4 shadow-none">
                  <p className="text-sm text-slate-500">Latest processed date</p>
                  <p className="mt-2 text-2xl font-semibold text-slate-900">{paymentSummary.latestProcessedAt}</p>
                </Card>
              </div>

              <div className="px-4 pb-4 sm:px-6 sm:pb-6">
                {paymentsQuery.isLoading ? (
                  <SkeletonRows rows={7} />
                ) : paymentRows.length ? (
                  <>
                    <div className="space-y-3 md:hidden">
                      {paymentRows.map((row) => (
                        <Card key={row.id} className="p-4 shadow-none">
                          <div className="flex items-start justify-between gap-3">
                            {(() => {
                              const approvalRow = transactionToClearanceRow(row);
                              const canBulkSelect = approvalRow ? ["approved_team", "approved_head"].includes(approvalRow.clearance.clearance_status) : false;
                              return (
                                <div className="flex items-start gap-3">
                                  {headSelectionMode ? (
                                    <input
                                      className="mt-1"
                                      type="checkbox"
                                      disabled={!canBulkSelect}
                                      checked={Boolean(approvalRow && selectedHeadClearanceIds.includes(approvalRow.id))}
                                      onChange={(event) => approvalRow && toggleHeadSelection(approvalRow.id, event.target.checked)}
                                    />
                                  ) : null}
                                  <div>
                                    <p className="text-base font-semibold text-slate-900">#{row.id}</p>
                                    <p className="text-sm text-slate-500">Reservation {row.reservation_id}</p>
                                  </div>
                                </div>
                              );
                            })()}
                            <Badge className="border-slate-200 bg-slate-50 text-slate-700">{row.transaction_status}</Badge>
                          </div>
                          <div className="mt-4 grid gap-3 sm:grid-cols-2">
                            <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                              <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Payment</p>
                              <p className="mt-2 text-sm text-slate-700">{row.transaction_type || "—"}</p>
                              <p className="mt-1 text-xs text-slate-500">{row.payment_reference || row.payment_method || "No reference"}</p>
                            </div>
                            <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                              <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Amount</p>
                              <p className="mt-2 text-sm font-medium text-slate-900">{formatCurrency(row.amount)}</p>
                            </div>
                            <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                              <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Currency</p>
                              <p className="mt-2 text-sm text-slate-700">{row.currency_code || "—"}</p>
                              <p className="mt-1 text-xs text-slate-500">{row.currency_rate ? `Rate ${row.currency_rate}` : "Default rate"}</p>
                            </div>
                            <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                              <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Captured by</p>
                              <p className="mt-2 text-sm text-slate-700">{row.created_by || "—"}</p>
                              <p className="mt-1 text-xs text-slate-500">{row.processed_at ? row.processed_at.replace("T", " ").slice(0, 16) : "—"}</p>
                            </div>
                            <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 sm:col-span-2">
                              <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Approval</p>
                              <div className="mt-2">{renderPaymentApproval(row)}</div>
                            </div>
                          </div>
                          <div className="mt-4 flex flex-wrap gap-2">
                            {transactionToClearanceRow(row) ? (
                              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setHeadViewRow(transactionToClearanceRow(row))}>
                                <Eye className="h-4 w-4" />
                                View
                              </Button>
                            ) : null}
                            <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => openHeadEditPayment(row)}>
                              <Pencil className="h-4 w-4" />
                              Edit
                            </Button>
                            <Button variant="danger" className="w-auto" onClick={() => openHeadDeletePayment(row)}>
                              <Trash2 className="h-4 w-4" />
                              Delete
                            </Button>
                          </div>
                        </Card>
                      ))}
                    </div>

                    <div className="hidden md:block">
                      <DataTable
                        columns={[
                          <SortHeader key="id" label="Transaction" active={paymentSortBy === "id"} direction={paymentSortDirection} onClick={() => togglePaymentSort("id")} />,
                          <SortHeader key="reservation" label="Reservation" active={paymentSortBy === "reservation"} direction={paymentSortDirection} onClick={() => togglePaymentSort("reservation")} />,
                          <SortHeader key="type" label="Payment" active={paymentSortBy === "type"} direction={paymentSortDirection} onClick={() => togglePaymentSort("type")} />,
                          <SortHeader key="amount" label="Amount" active={paymentSortBy === "amount"} direction={paymentSortDirection} onClick={() => togglePaymentSort("amount")} />,
                          "Currency",
                          <SortHeader key="status" label="Status" active={paymentSortBy === "status"} direction={paymentSortDirection} onClick={() => togglePaymentSort("status")} />,
                          "Approval",
                          "Captured by",
                          <SortHeader key="processed" label="Processed" active={paymentSortBy === "processed"} direction={paymentSortDirection} onClick={() => togglePaymentSort("processed")} />,
                          "Actions",
                        ]}
                        scrollClassName="max-h-[60vh] overflow-auto"
                        stickyHeader
                      >
                        {paymentRows.map((row) => (
                          <tr key={row.id} className="hover:bg-slate-50/80">
                            <td className="px-4 py-3 font-medium text-slate-900">
                              {(() => {
                                const approvalRow = transactionToClearanceRow(row);
                                const canApprove = approvalRow?.clearance.clearance_status === "approved_team";
                                const canReverseHead = approvalRow?.clearance.clearance_status === "approved_head";
                                const canToggleHead = canApprove || canReverseHead;
                                return (
                                  <div className="flex items-center gap-3">
                                    {headSelectionMode ? (
                                      <input
                                        type="checkbox"
                                        disabled={!canToggleHead}
                                        checked={Boolean(approvalRow && selectedHeadClearanceIds.includes(approvalRow.id))}
                                        onChange={(event) => approvalRow && toggleHeadSelection(approvalRow.id, event.target.checked)}
                                      />
                                    ) : null}
                                    <button
                                      type="button"
                                      className="font-semibold text-indigo-700 hover:text-indigo-900 disabled:text-slate-900"
                                      disabled={headSelectionMode || !canToggleHead || !approvalRow}
                                      onClick={() => {
                                        if (!approvalRow) return;
                                        if (canReverseHead) {
                                          setHeadUncheckRow(approvalRow);
                                        } else {
                                          setHeadCheckRow(approvalRow);
                                        }
                                      }}
                                      title={canReverseHead ? "Click to reverse Head approval with reason" : canApprove ? "Click to approve Head receipt" : "Not ready for Head approval"}
                                    >
                                      #{row.id}
                                    </button>
                                    {approvalRow ? (
                                      <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => setHeadViewRow(approvalRow)}>
                                        <Eye className="h-3.5 w-3.5" />
                                      </Button>
                                    ) : null}
                                  </div>
                                );
                              })()}
                            </td>
                            <td className="px-4 py-3 text-slate-600">{row.reservation_id}</td>
                            <td className="px-4 py-3 text-slate-600">
                              <div className="font-medium text-slate-800">{row.transaction_type || "—"}</div>
                              <div className="text-xs text-slate-500">{row.payment_reference || row.payment_method || "No reference"}</div>
                            </td>
                            <td className="px-4 py-3 text-slate-900">{formatCurrency(row.amount)}</td>
                            <td className="px-4 py-3 text-slate-600">
                              <div>{row.currency_code || "—"}</div>
                              <div className="text-xs text-slate-500">{row.currency_rate ? `Rate ${row.currency_rate}` : "Default rate"}</div>
                            </td>
                            <td className="px-4 py-3">
                              <Badge className="border-slate-200 bg-slate-50 text-slate-700">{row.transaction_status}</Badge>
                            </td>
                            <td className="px-4 py-3 text-slate-600">{renderPaymentApproval(row)}</td>
                            <td className="px-4 py-3 text-slate-600">{row.created_by || "—"}</td>
                            <td className="px-4 py-3 text-slate-500">{row.processed_at ? row.processed_at.replace("T", " ").slice(0, 16) : "—"}</td>
                            <td className="px-4 py-3">
                              <div className="flex flex-wrap gap-2">
                                <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => transactionToClearanceRow(row) && setHeadViewRow(transactionToClearanceRow(row))}>
                                  <Eye className="h-3.5 w-3.5" />
                                </Button>
                                <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => openHeadEditPayment(row)}>
                                  <Pencil className="h-3.5 w-3.5" />
                                </Button>
                                <Button variant="danger" className="w-auto px-2 py-1 text-xs" onClick={() => openHeadDeletePayment(row)}>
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
                    title="No payments matched the current filters"
                    description="Broaden the review window or wait for new receptionist activity."
                  />
                )}
                <Pagination page={paymentPage} totalPages={paymentsQuery.data?.total_pages || 1} onPageChange={setPaymentPage} />
              </div>
            </Card>
          </>
        ) : null}

        {activeTab === "currencies" ? (
          <Card>
            <SectionHeader
              title="Currencies"
              description="Manage available currencies and their rate to EGP. EGP remains fixed and protected."
              action={
                <Button className="w-auto" onClick={beginCreateCurrency}>
                  <Plus className="h-4 w-4" />
                  Add currency
                </Button>
              }
            />
            <div className="grid gap-4 px-4 pb-4 sm:grid-cols-2 sm:px-6 sm:pb-6 xl:grid-cols-3">
              <Card className="p-4 shadow-none">
                <p className="text-sm text-slate-500">Total currencies</p>
                <p className="mt-2 text-2xl font-semibold text-slate-900">{summary.total}</p>
              </Card>
              <Card className="p-4 shadow-none">
                <p className="text-sm text-slate-500">Active</p>
                <p className="mt-2 text-2xl font-semibold text-slate-900">{summary.active}</p>
              </Card>
              <Card className="p-4 shadow-none">
                <p className="text-sm text-slate-500">Locked</p>
                <p className="mt-2 text-2xl font-semibold text-slate-900">{summary.locked}</p>
              </Card>
            </div>

            <div className="px-4 pb-4 sm:px-6 sm:pb-6">
              {currenciesQuery.isLoading ? (
                <SkeletonRows rows={6} />
              ) : currencies.length ? (
                <>
                  <div className="space-y-3 md:hidden">
                    {currencies.map((currency) => {
                      const locked = currency.code === "EGP" || currency.is_fixed;
                      const rateHint = currencyRateHint(currency);
                      return (
                        <Card key={currency.id} className="p-4 shadow-none">
                          <div className="flex items-start justify-between gap-3">
                            <div>
                              <p className="text-base font-semibold text-slate-900">{currency.code}</p>
                              <p className="text-sm text-slate-500">{currency.name}</p>
                              {currency.arabic_name ? <p className="text-sm text-slate-500" dir="rtl">{currency.arabic_name}</p> : null}
                            </div>
                            <Badge className={currency.is_active ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-rose-200 bg-rose-50 text-rose-700"}>
                              {currency.is_active ? "Active" : "Inactive"}
                            </Badge>
                          </div>
                          <div className="mt-4 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                            <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Rate to EGP</p>
                            <p className="mt-2 text-sm font-medium text-slate-900">{formatCurrency(currency.conversion_rate_to_egp)}</p>
                            {rateHint ? <p className="mt-1 text-xs text-slate-500">{rateHint}</p> : null}
                          </div>
                          <div className="mt-4 flex flex-col gap-2 sm:flex-row">
                            <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => beginEditCurrency(currency)} disabled={locked}>
                              {locked ? <Lock className="h-4 w-4" /> : null}
                              Edit
                            </Button>
                            <Button
                              variant="danger"
                              className="w-full sm:w-auto"
                              disabled={locked || deleteCurrencyMutation.isPending}
                              onClick={() => setDeleteTarget(currency)}
                            >
                              <Trash2 className="h-4 w-4" />
                              Delete
                            </Button>
                          </div>
                        </Card>
                      );
                    })}
                  </div>

                  <div className="hidden md:block">
                    <DataTable
                      columns={[
                        <SortHeader key="code" label="Code" active={sortBy === "code"} direction={sortDirection} onClick={() => toggleSort("code")} />,
                        <SortHeader key="name" label="English / Arabic Name" active={sortBy === "name"} direction={sortDirection} onClick={() => toggleSort("name")} />,
                        <SortHeader key="rate" label="Rate → EGP" active={sortBy === "rate"} direction={sortDirection} onClick={() => toggleSort("rate")} />,
                        <SortHeader key="status" label="Status" active={sortBy === "status"} direction={sortDirection} onClick={() => toggleSort("status")} />,
                        "Actions",
                      ]}
                      scrollClassName="max-h-[50vh] overflow-auto"
                      stickyHeader
                    >
                      {currencies.map((currency) => {
                        const locked = currency.code === "EGP" || currency.is_fixed;
                        const rateHint = currencyRateHint(currency);
                        return (
                          <tr key={currency.id} className="hover:bg-slate-50/80">
                            <td className="px-4 py-3 font-medium text-slate-900">{currency.code}</td>
                            <td className="px-4 py-3 text-slate-600">
                              <div className="font-medium text-slate-800">{currency.name}</div>
                              <div className="text-xs text-slate-500" dir="rtl">{currency.arabic_name || "—"}</div>
                            </td>
                            <td className="px-4 py-3 text-slate-900">
                              <div>{formatCurrency(currency.conversion_rate_to_egp)}</div>
                              {rateHint ? <div className="mt-0.5 text-xs text-slate-500">{rateHint}</div> : null}
                            </td>
                            <td className="px-4 py-3">
                              <Badge className={currency.is_active ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-rose-200 bg-rose-50 text-rose-700"}>
                                {currency.is_active ? "Active" : "Inactive"}
                              </Badge>
                            </td>
                            <td className="px-4 py-3">
                              <div className="flex flex-wrap gap-2">
                                <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => beginEditCurrency(currency)} disabled={locked}>
                                  {locked ? <Lock className="h-4 w-4" /> : null}
                                  Edit
                                </Button>
                                <Button
                                  variant="danger"
                                  className="w-auto"
                                  disabled={locked || deleteCurrencyMutation.isPending}
                                  onClick={() => setDeleteTarget(currency)}
                                >
                                  <Trash2 className="h-4 w-4" />
                                  Delete
                                </Button>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </DataTable>
                  </div>
                </>
              ) : (
                <EmptyState title="No currencies available" description="Create the first currency to begin finance configuration." />
              )}
            </div>
          </Card>
        ) : null}

        {activeTab === "reports" ? (
          <Card>
            <SectionHeader
              title="Reports"
              description="Choose the report date, preview the captured payment rows, then export the PDF."
              action={
                <Button className="w-auto" onClick={() => setPreviewOpen(true)}>
                  <Eye className="h-4 w-4" />
                  Preview report
                </Button>
              }
            />
            <div className="grid gap-6 px-4 pb-4 sm:px-6 sm:pb-6 xl:grid-cols-[0.45fr_0.55fr]">
              <Card className="p-5 shadow-none">
                <Field label="Report date">
                  <Input type="date" value={reportDate} onChange={(event) => setReportDate(event.target.value)} />
                </Field>
                <div className="mt-4 space-y-3 text-sm text-slate-500">
                  <p>The preview uses the selected date and the currently active report column configuration.</p>
                  <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3">
                    <div className="font-medium text-slate-700">{reportPreviewQuery.data?.results.length ?? 0} row(s) ready for preview</div>
                    <div className="mt-1 text-xs text-slate-500">Pulls payment activity from the transaction listing endpoint for the selected date.</div>
                  </div>
                </div>
              </Card>

              <Card className="p-5 shadow-none">
                <p className="text-sm font-medium text-slate-700">Selected columns</p>
                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  {availableColumns.map((column) => {
                    const checked = selectedColumns.includes(column);
                    return (
                      <label key={column} className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() =>
                            setCols((prev) => {
                              const base = prev.length ? prev : selectedColumns;
                              return checked ? base.filter((item) => item !== column) : [...base, column];
                            })
                          }
                        />
                        {column}
                      </label>
                    );
                  })}
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Button variant="secondary" className="w-auto" onClick={() => saveColumnsMutation.mutate(selectedColumns)}>
                    Save columns
                  </Button>
                  <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setCols(persistedColumns)}>
                    Reset
                  </Button>
                </div>
              </Card>
            </div>
          </Card>
        ) : null}

        {activeTab === "configuration" ? (
          <Card>
            <SectionHeader title="Configuration" description="Server-side report settings currently active for the finance head." />
            <div className="px-4 pb-4 sm:px-6 sm:pb-6">
              {columnConfigQuery.isLoading ? (
                <SkeletonRows rows={4} />
              ) : (
                <div className="grid gap-4 md:grid-cols-2">
                  <Card className="p-5 shadow-none">
                    <p className="text-sm font-medium text-slate-700">Saved column keys</p>
                    <p className="mt-3 text-sm leading-7 text-slate-500">{persistedColumns.join(", ") || "No saved columns yet."}</p>
                  </Card>
                  <Card className="p-5 shadow-none">
                    <p className="text-sm font-medium text-slate-700">Available keys</p>
                    <p className="mt-3 text-sm leading-7 text-slate-500">{availableColumns.join(", ") || "No column metadata returned."}</p>
                  </Card>
                </div>
              )}
            </div>
          </Card>
        ) : null}
      </div>

      <Drawer
        open={clearanceFilterDrawerOpen}
        onClose={() => setClearanceFilterDrawerOpen(false)}
        title="Custom clearance filters"
        description="Refine the active queue tab. Workflow stage is set by Pending / CEO Returns / Sent to CEO above the table."
      >
        <div className="space-y-5">
          <p className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
            Stage is controlled by the queue tabs on the clearance listing. Use the filters below for dates, reservation, method, and cleared-by only.
          </p>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Date from">
              <Input type="date" value={clearanceFilters.date_from} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, date_from: event.target.value }))} />
            </Field>
            <Field label="Date to">
              <Input type="date" value={clearanceFilters.date_to} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, date_to: event.target.value }))} />
            </Field>
            <Field label="Reservation ID">
              <Input inputMode="numeric" placeholder="Filter by reservation" value={clearanceFilters.reservation_id} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, reservation_id: event.target.value.replace(/\D/g, "") }))} />
            </Field>
            <Field label="Method">
              <Select value={clearanceFilters.method} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, method: event.target.value }))}>
                <option value="">All methods</option>
                <option value="Cash">Cash</option>
                <option value="Instapay">Instapay</option>
                <option value="Others">Others</option>
              </Select>
            </Field>
            <Field label="Cleared by team">
              <Select value={clearanceFilters.cleared_by} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, cleared_by: event.target.value }))}>
                <option value="">Anyone</option>
                {(accountingUsersQuery.data || []).map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.full_name || user.email}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Approval date from">
              <Input type="date" value={clearanceFilters.approval_date_from} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, approval_date_from: event.target.value }))} />
            </Field>
            <Field label="Approval date to">
              <Input type="date" value={clearanceFilters.approval_date_to} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, approval_date_to: event.target.value }))} />
            </Field>
            <Field label="Min amount">
              <Input inputMode="decimal" placeholder="0.00" value={clearanceFilters.amount_min} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, amount_min: event.target.value }))} />
            </Field>
            <Field label="Max amount">
              <Input inputMode="decimal" placeholder="0.00" value={clearanceFilters.amount_max} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, amount_max: event.target.value }))} />
            </Field>
            <Field label="Sort by">
              <Select value={clearanceFilters.ordering} onChange={(event) => setClearanceFilters((prev) => ({ ...prev, ordering: event.target.value }))}>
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
          <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={clearClearanceFilters}>
            <Filter className="h-4 w-4" />
            Clear all clearance filters
          </Button>
        </div>
      </Drawer>

      <Drawer
        open={paymentFilterDrawerOpen}
        onClose={() => setPaymentFilterDrawerOpen(false)}
        title="Custom payment filters"
        description="Choose any filters here. Changes auto-apply to the payment listing."
      >
        <div className="space-y-5">
          <div>
            <p className="text-sm font-medium text-slate-700">Shortcut filters</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setPaymentFilters((prev) => ({ ...prev, team_approval: "not_approved", head_approval: "" }))}>
                Team not approved
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setPaymentFilters((prev) => ({ ...prev, team_approval: "approved", head_approval: "not_approved" }))}>
                Needs Head approval
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setPaymentFilters((prev) => ({ ...prev, team_approval: "approved", head_approval: "approved" }))}>
                Fully approved
              </Button>
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Date from">
              <Input type="date" value={paymentFilters.date_from} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, date_from: event.target.value }))} />
            </Field>
            <Field label="Date to">
              <Input type="date" value={paymentFilters.date_to} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, date_to: event.target.value }))} />
            </Field>
            <Field label="Reservation ID">
              <Input placeholder="Filter by reservation" value={paymentFilters.reservation_id} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, reservation_id: event.target.value }))} />
            </Field>
            <Field label="Method">
              <Select value={paymentFilters.method} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, method: event.target.value }))}>
                <option value="">All methods</option>
                <option value="Cash">Cash</option>
                <option value="Instapay">Instapay</option>
                <option value="Others">Others</option>
                <option value="Booking.com">Booking.com</option>
              </Select>
            </Field>
            <Field label="Payment status">
              <Select value={paymentFilters.status} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, status: event.target.value }))}>
                <option value="">All statuses</option>
                <option value="completed">Completed</option>
                <option value="pending">Pending</option>
                <option value="failed">Failed</option>
                <option value="cancelled">Cancelled</option>
              </Select>
            </Field>
            <Field label="Team approval">
              <Select value={paymentFilters.team_approval} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, team_approval: event.target.value as ApprovalFilter }))}>
                <option value="">Team: all</option>
                <option value="approved">Team approved</option>
                <option value="not_approved">Team not approved</option>
              </Select>
            </Field>
            <Field label="Head approval">
              <Select value={paymentFilters.head_approval} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, head_approval: event.target.value as ApprovalFilter }))}>
                <option value="">Head: all</option>
                <option value="approved">Head approved</option>
                <option value="not_approved">Head not approved</option>
              </Select>
            </Field>
            <Field label="Approval date from">
              <Input type="date" value={paymentFilters.approval_date_from} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, approval_date_from: event.target.value }))} />
            </Field>
            <Field label="Approval date to">
              <Input type="date" value={paymentFilters.approval_date_to} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, approval_date_to: event.target.value }))} />
            </Field>
            <Field label="Min amount">
              <Input inputMode="decimal" placeholder="0.00" value={paymentFilters.amount_min} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, amount_min: event.target.value }))} />
            </Field>
            <Field label="Max amount">
              <Input inputMode="decimal" placeholder="0.00" value={paymentFilters.amount_max} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, amount_max: event.target.value }))} />
            </Field>
            <Field label="Sort by">
              <Select value={paymentFilters.ordering} onChange={(event) => setPaymentFilters((prev) => ({ ...prev, ordering: event.target.value }))}>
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
          <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={clearPaymentFilters}>
            <Filter className="h-4 w-4" />
            Clear all payment filters
          </Button>
        </div>
      </Drawer>

      <Drawer
        open={currencyDrawerOpen && editingCurrency !== null}
        onClose={() => {
          setCurrencyDrawerOpen(false);
          setEditingCurrency(null);
          setUnitsPerEgpInput("");
        }}
        title={editingCurrency?.id ? "Edit currency" : "Add currency"}
        description="Keep EGP locked at rate 1. For PKR-style quotes (1 EGP = 5.3 PKR), use the helper below or enter the EGP-per-unit rate directly."
      >
        {editingCurrency ? (
          <div className="space-y-4">
            <Field label="English Name for currency">
              <Input
                value={editingCurrency.name}
                placeholder="US Dollar"
                onChange={(event) => setEditingCurrency((prev) => (prev ? { ...prev, name: event.target.value } : prev))}
              />
            </Field>
            <Field label="Arabic Name for Currency">
              <Input
                value={editingCurrency.arabic_name}
                placeholder="دولار أمريكي"
                dir="rtl"
                onChange={(event) => setEditingCurrency((prev) => (prev ? { ...prev, arabic_name: event.target.value } : prev))}
              />
            </Field>
            {(() => {
              const isEgpLocked = editingCurrency.code === "EGP";
              const foreignLabel =
                editingCurrency.code.trim() ||
                editingCurrency.name.trim().slice(0, 3).toUpperCase() ||
                "units";
              const rateNum = parsePositiveNumber(editingCurrency.conversion_rate_to_egp);
              const previewLine =
                rateNum && !isEgpLocked
                  ? `100 ${foreignLabel} ≈ ${foreignToEgp(100, rateNum).toFixed(2)} EGP`
                  : null;

              return (
                <>
                  <Field label="Rate to EGP (EGP per 1 unit of currency)">
                    <Input
                      value={editingCurrency.conversion_rate_to_egp}
                      disabled={isEgpLocked}
                      placeholder="48.0000"
                      onChange={(event) => handleCurrencyRateInput(event.target.value)}
                    />
                    <p className="mt-1 text-xs text-slate-500">
                      Stored multiplier: payment EGP = amount × this rate. USD example: enter 48 if 1 USD = 48 EGP.
                    </p>
                  </Field>
                  {!isEgpLocked ? (
                    <Field label={`1 EGP equals (${foreignLabel})`}>
                      <Input
                        value={unitsPerEgpInput}
                        placeholder="5.3"
                        onChange={(event) => handleUnitsPerEgpInput(event.target.value)}
                      />
                      <p className="mt-1 text-xs text-slate-500">
                        For PKR: if 1 EGP = 5.3 PKR, enter 5.3 here OR enter 0.1887 in Rate to EGP.
                      </p>
                    </Field>
                  ) : null}
                  {previewLine ? (
                    <p className="rounded-xl border border-indigo-100 bg-indigo-50/60 px-4 py-3 text-sm text-indigo-900">
                      {previewLine}
                    </p>
                  ) : null}
                </>
              );
            })()}
            {editingCurrency.id ? (
              <label className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
                <input
                  type="checkbox"
                  checked={editingCurrency.is_active}
                  onChange={(event) => setEditingCurrency((prev) => (prev ? { ...prev, is_active: event.target.checked } : prev))}
                />
                Active currency
              </label>
            ) : null}
            <div className="flex flex-col gap-3 sm:flex-row">
              <Button
                className="w-full"
                loading={createCurrencyMutation.isPending || updateCurrencyMutation.isPending}
                disabled={!editingCurrency.name.trim() || !editingCurrency.arabic_name.trim() || Number(editingCurrency.conversion_rate_to_egp) <= 0}
                onClick={submitCurrency}
              >
                {editingCurrency.id ? "Save changes" : "Create currency"}
              </Button>
              <Button
                variant="ghost"
                className="w-full border border-slate-200 bg-white"
                onClick={() => {
                  setCurrencyDrawerOpen(false);
                  setEditingCurrency(null);
                  setUnitsPerEgpInput("");
                }}
              >
                Cancel
              </Button>
            </div>
          </div>
        ) : null}
      </Drawer>

      <Modal
        open={previewOpen}
        onClose={() => setPreviewOpen(false)}
        title="Report preview"
        description="Review the selected date, visible payment rows, and chosen columns before exporting the PDF."
        maxWidthClass="max-w-6xl"
      >
        <div className="space-y-5">
          <div className="grid gap-4 md:grid-cols-3">
            <Card className="p-5 shadow-none">
              <p className="text-sm text-slate-500">Report date</p>
              <p className="mt-2 text-lg font-semibold text-slate-900">{reportDate}</p>
            </Card>
            <Card className="p-5 shadow-none">
              <p className="text-sm text-slate-500">Selected columns</p>
              <p className="mt-2 text-sm text-slate-700">{selectedColumns.join(", ") || "No columns selected"}</p>
            </Card>
            <Card className="p-5 shadow-none">
              <p className="text-sm text-slate-500">Matching payment rows</p>
              <p className="mt-2 text-lg font-semibold text-slate-900">{previewRows.length}</p>
            </Card>
          </div>

          {reportPreviewQuery.isLoading ? (
            <SkeletonRows rows={6} />
          ) : previewRows.length ? (
            <div>
              <div className="mb-3 text-sm text-slate-500">Previewing the first {Math.min(previewRows.length, 8)} payment row(s) for the selected date.</div>
              <DataTable columns={selectedColumns.map((column) => formatPreviewColumnLabel(column))}>
                {previewRows.slice(0, 8).map((row) => (
                  <tr key={row.id} className="hover:bg-slate-50/80">
                    {selectedColumns.map((column) => (
                      <td key={`${row.id}-${column}`} className="px-4 py-3 text-slate-600">
                        {formatPreviewValue(row, column)}
                      </td>
                    ))}
                  </tr>
                ))}
              </DataTable>
            </div>
          ) : (
            <EmptyState
              title="No payment activity for the selected date"
              description="Choose another report date or capture payments first, then reopen the preview."
            />
          )}

          <div className="flex flex-wrap gap-3">
            <Button className="w-full sm:w-auto" onClick={() => void downloadPdf()}>
              <Download className="h-4 w-4" />
              Download PDF
            </Button>
            <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => setPreviewOpen(false)}>
              Close
            </Button>
          </div>
        </div>
      </Modal>

      <Modal
        open={deleteTarget !== null}
        onClose={() => setDeleteTarget(null)}
        title="Deactivate currency"
        description={deleteTarget ? `This will mark ${deleteTarget.code} as inactive.` : undefined}
      >
        <div className="space-y-4">
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            Historical finance records stay intact, but the currency will no longer be offered to operational users.
          </div>
          <div className="flex flex-col gap-3 sm:flex-row">
            <Button
              variant="danger"
              className="w-full"
              loading={deleteCurrencyMutation.isPending}
              onClick={() => {
                if (!deleteTarget) return;
                deleteCurrencyMutation.mutate(deleteTarget.id, {
                  onSuccess: () => setDeleteTarget(null),
                });
              }}
            >
              Confirm deactivate
            </Button>
            <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
          </div>
        </div>
      </Modal>

      <Modal
        open={bulkHeadOpen}
        onClose={() => setBulkHeadOpen(false)}
        title={bulkHeadAction === "check" ? "Check selected payments" : "Uncheck selected payments"}
        description={
          bulkHeadAction === "check"
            ? "Select the Accounting Team member who handed over these payments to Head."
            : "Provide one audit reason to reverse Head approval for the selected rows."
        }
      >
        <div className="space-y-4">
          <div className="rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm text-indigo-700">
            {bulkHeadAction === "check" ? selectedHeadCheckIds.length : selectedHeadUncheckIds.length} payment(s) ready for this bulk action.
          </div>
          {bulkHeadAction === "check" ? (
            <Field label="Accounting Team Member">
              <Select value={bulkHeadPayeeId} onChange={(event) => setBulkHeadPayeeId(event.target.value)}>
                <option value="">Select accounting team member</option>
                {(accountingUsersQuery.data || []).map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.full_name || user.email}
                  </option>
                ))}
              </Select>
            </Field>
          ) : (
            <Field label="Reason for bulk uncheck">
              <Input
                value={bulkHeadReason}
                onChange={(event) => setBulkHeadReason(event.target.value)}
                placeholder="Explain why these Head approvals are being unchecked"
              />
            </Field>
          )}
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setBulkHeadOpen(false)}>
              Cancel
            </Button>
            <Button
              loading={bulkHeadMutation.isPending}
              disabled={
                bulkHeadAction === "check"
                  ? !bulkHeadPayeeId || !selectedHeadCheckIds.length
                  : bulkHeadReason.trim().length < 10 || !selectedHeadUncheckIds.length
              }
              onClick={() => bulkHeadMutation.mutate()}
            >
              <CheckSquare className="h-4 w-4" />
              {bulkHeadAction === "check" ? "Check selected" : "Uncheck selected"}
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={Boolean(headViewRow)} onClose={() => setHeadViewRow(null)} title="Payment audit view" description="Accounting Head can view payment details and edit/delete reasons.">
        {headViewRow ? (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <Card className="p-4 shadow-none">
                <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Transaction</p>
                <p className="mt-2 font-semibold text-slate-900">#{headViewRow.transaction_id}</p>
              </Card>
              <Card className="p-4 shadow-none">
                <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Amount</p>
                <p className="mt-2 font-semibold text-slate-900">{formatCurrency(headViewRow.amount)}</p>
              </Card>
            </div>
            <ClearanceAuditPreview row={headViewRow} />
          </div>
        ) : null}
      </Modal>

      <Modal open={Boolean(headEditRow)} onClose={() => setHeadEditRow(null)} title="Edit payment" description="Accounting Head edits require an audit reason and reset approval for review.">
        <div className="space-y-4">
          <Field label="Amount">
            <Input value={headPaymentForm.amount} onChange={(event) => setHeadPaymentForm((prev) => ({ ...prev, amount: event.target.value }))} />
          </Field>
          <Field label="Payment method">
            <Select value={headPaymentForm.method} onChange={(event) => setHeadPaymentForm((prev) => ({ ...prev, method: event.target.value }))}>
              <option value="Cash">Cash</option>
              <option value="Instapay">Instapay</option>
              <option value="Others">Others</option>
              <option value="Booking.com">Booking.com</option>
            </Select>
          </Field>
          <Field label="Notes">
            <Input value={headPaymentForm.notes} onChange={(event) => setHeadPaymentForm((prev) => ({ ...prev, notes: event.target.value }))} />
          </Field>
          <Field label="Reason for edit">
            <Input value={headPaymentForm.reason} onChange={(event) => setHeadPaymentForm((prev) => ({ ...prev, reason: event.target.value }))} placeholder="Explain why this payment is being edited" />
          </Field>
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setHeadEditRow(null)}>
              Cancel
            </Button>
            <Button loading={headPaymentEditMutation.isPending} disabled={headPaymentForm.reason.trim().length < 10 || !headPaymentForm.amount} onClick={() => headPaymentEditMutation.mutate()}>
              Save edit
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={Boolean(headDeleteRow)} onClose={() => setHeadDeleteRow(null)} title="Delete payment" description="Accounting Head delete is soft-delete and requires an audit reason.">
        <div className="space-y-4">
          <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
            This will mark transaction #{headDeleteRow?.id} as deleted and keep the audit trail.
          </div>
          <Field label="Reason for delete">
            <Input value={headPaymentForm.reason} onChange={(event) => setHeadPaymentForm((prev) => ({ ...prev, reason: event.target.value }))} placeholder="Explain why this payment is being deleted" />
          </Field>
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setHeadDeleteRow(null)}>
              Cancel
            </Button>
            <Button variant="danger" loading={headPaymentDeleteMutation.isPending} disabled={headPaymentForm.reason.trim().length < 10} onClick={() => headPaymentDeleteMutation.mutate()}>
              Delete payment
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={headCreateOpen} onClose={() => setHeadCreateOpen(false)} title="Create payment" description="Accounting Head can create a payment with a mandatory audit reason.">
        <div className="space-y-4">
          <Field label="Reservation ID">
            <Input inputMode="numeric" value={headPaymentForm.reservation_id} onChange={(event) => setHeadPaymentForm((prev) => ({ ...prev, reservation_id: event.target.value.replace(/\D/g, "") }))} />
          </Field>
          <Field label="Amount">
            <Input value={headPaymentForm.amount} onChange={(event) => setHeadPaymentForm((prev) => ({ ...prev, amount: event.target.value }))} />
          </Field>
          <Field label="Payment method">
            <Select value={headPaymentForm.method} onChange={(event) => setHeadPaymentForm((prev) => ({ ...prev, method: event.target.value }))}>
              <option value="Cash">Cash</option>
              <option value="Instapay">Instapay</option>
              <option value="Others">Others</option>
            </Select>
          </Field>
          <Field label="Notes">
            <Input value={headPaymentForm.notes} onChange={(event) => setHeadPaymentForm((prev) => ({ ...prev, notes: event.target.value }))} />
          </Field>
          <Field label="Reason for create">
            <Input value={headPaymentForm.reason} onChange={(event) => setHeadPaymentForm((prev) => ({ ...prev, reason: event.target.value }))} placeholder="Explain why this payment is being created" />
          </Field>
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setHeadCreateOpen(false)}>
              Cancel
            </Button>
            <Button loading={headPaymentCreateMutation.isPending} disabled={!headPaymentForm.reservation_id || !headPaymentForm.amount || headPaymentForm.reason.trim().length < 10} onClick={() => headPaymentCreateMutation.mutate()}>
              Create payment
            </Button>
          </div>
        </div>
      </Modal>

      <ClearanceCheckModal
        open={Boolean(headCheckRow)}
        row={headCheckRow}
        title="Approve Payment Clearance"
        description="Select the Accounting Team member who handed over the payment to confirm Head receipt."
        receptionists={receptionistsQuery.data || []}
        accountingUsers={accountingUsersQuery.data || []}
        mode="head"
        loading={clearanceMutation.isPending}
        onClose={() => setHeadCheckRow(null)}
        onSubmit={(payload) => headCheckRow && clearanceMutation.mutate({ row: headCheckRow, payload })}
      />
      <ClearanceUncheckModal
        open={Boolean(headUncheckRow)}
        row={headUncheckRow}
        title="Reverse Head Approval"
        description="This removes Head approval only. The Accounting Team clearance remains checked."
        loading={clearanceMutation.isPending}
        onClose={() => setHeadUncheckRow(null)}
        onSubmit={(payload) => headUncheckRow && clearanceMutation.mutate({ row: headUncheckRow, payload })}
      />

      <Modal open={Boolean(resubmitRow)} onClose={() => setResubmitRow(null)} title="Resubmit to CEO" description="Send this report back to the CEO review queue after addressing feedback.">
        <div className="space-y-4">
          {resubmitRow ? <CeoFeedbackBanner row={resubmitRow} /> : null}
          <Field label="Resubmission note (optional)">
            <Input value={resubmitNote} onChange={(event) => setResubmitNote(event.target.value)} placeholder="Summarize fixes made before CEO re-review" />
          </Field>
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setResubmitRow(null)}>
              Cancel
            </Button>
            <Button loading={resubmitToCeoMutation.isPending} onClick={() => resubmitToCeoMutation.mutate()}>
              Resubmit to CEO
            </Button>
          </div>
        </div>
      </Modal>
    </DashboardLayout>
  );
}
