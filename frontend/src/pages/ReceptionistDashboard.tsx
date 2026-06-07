import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Eye, Filter, Plus, RefreshCw, Search, Settings2, Wallet, X } from "lucide-react";
import { NewReservationModal, type CreatedReservation } from "../components/NewReservationModal";
import { toast } from "sonner";

import api from "../api";
import { apiData, apiDataWithMessage } from "../envelope";
import { DashboardLayout, DashboardPageActions } from "../components/dashboard-layout";
import { Badge, Button, Card, CompactFilterBar, DataTable, Drawer, EmptyState, Field, Input, Pagination, SectionHeader, Select, SkeletonRows, Textarea } from "../components/ui";
import { formatRoomLabel } from "../lib/roomDisplay";
import { deskTodayIso } from "../lib/dateRange";
import { formatStayDate, formatStayRange } from "../lib/formatDate";
import { formatAmountDisplay, parseAmountInput } from "../lib/numberFormat";
import {
  isReservationFullyPaid,
  outstandingInPaymentCurrency,
  paymentAmountToEgp,
  reservationInvoiceCurrency,
  reservationRemaining,
  reservationRemainingInvoice,
  type InvoiceBalanceFields,
} from "../lib/reservationBalance";
import { formatRateToEgp } from "../lib/currencyRate";
import { cn, formatCurrency } from "../lib/utils";
import { AmountInput } from "../components/AmountInput";
import { bootstrapSession } from "../authSession";

const LOAD_RESERVATION_TOAST_ID = "receptionist-load-reservation";

type SearchResult = InvoiceBalanceFields & {
  id: number;
  reservation_id_display: string;
  room_name: string;
  room_number: string;
  room_display?: string;
  check_in: string;
  check_out: string;
  platform_name: string;
  user_email: string;
  user_phone: string;
  user_name: string;
  canceled: boolean;
};

type Currency = {
  id: number;
  code: string;
  name: string;
  conversion_rate_to_egp: string;
  is_fixed: boolean;
};

type ReservationSearchResponse = {
  count: number;
  page: number;
  limit: number;
  total_pages: number;
  results: SearchResult[];
  desk_date?: string;
  filter_mode?: "current_stay" | "stay_range";
  stay_date_from?: string;
  stay_date_to?: string;
  balance_due_only?: boolean;
};

function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString().slice(0, 10);
}

type ColumnKey =
  | "reservation"
  | "guest"
  | "room"
  | "stay"
  | "remaining"
  | "status"
  | "platform"
  | "email"
  | "phone"
  | "total_payment"
  | "actually_paid";

const receptionistColumnStorageKey = "skyline_receptionist_visible_columns";
const defaultVisibleColumns: ColumnKey[] = ["reservation", "guest", "room", "stay", "remaining", "status"];

const columnLabels: Record<ColumnKey, string> = {
  reservation: "Reservation",
  guest: "Guest",
  room: "Room",
  stay: "Stay",
  remaining: "Remaining",
  status: "Status",
  platform: "Platform",
  email: "Email",
  phone: "Phone",
  total_payment: "Total Payment",
  actually_paid: "Already Paid",
};

const transactionSchema = z.object({
  reservation_id: z.number().positive("Select a reservation first."),
  transaction_type: z.string().min(1, "Select a transaction type."),
  currency_code: z.string().min(1, "Select a currency."),
  currency_rate: z.string().min(1, "Currency rate is required."),
  amount: z.string().min(1, "Enter an amount."),
  notes: z.string().optional(),
});

type TxForm = z.infer<typeof transactionSchema>;

function formatRate(value: string | number | null | undefined): string {
  const numeric = Number(value ?? 0);
  if (!Number.isFinite(numeric)) {
    return "0.00";
  }
  return numeric.toFixed(2);
}

function renderRemainingBalance(reservation: SearchResult, fullyPaid: boolean) {
  if (fullyPaid) {
    return (
      <div>
        <div className="font-semibold text-emerald-800">{formatAmountDisplay(0)} {reservationInvoiceCurrency(reservation)}</div>
        <div className="text-xs font-medium text-emerald-600">Paid in full</div>
      </div>
    );
  }
  const currency = reservationInvoiceCurrency(reservation);
  const remainingInvoice = reservationRemainingInvoice(reservation);
  const remainingEgp = reservationRemaining(reservation);
  return (
    <div className="text-slate-700">
      <div className="font-medium text-amber-900">
        {formatAmountDisplay(remainingInvoice)} {currency}
      </div>
      {currency !== "EGP" ? (
        <div className="text-xs text-slate-500">Ledger: {formatAmountDisplay(remainingEgp)} EGP</div>
      ) : (
        <div className="text-xs text-amber-700">Pending</div>
      )}
    </div>
  );
}

function getApiErrorMessage(error: unknown, fallback: string): string {
  if (typeof error === "object" && error !== null && "response" in error) {
    const data = (error as { response?: { data?: { error?: unknown; message?: unknown } } }).response?.data;
    if (typeof data?.error === "string" && data.error) return data.error;
    if (typeof data?.message === "string" && data.message) return data.message;
  }
  return error instanceof Error ? error.message : fallback;
}

function isReservationSearchReady(value: string): boolean {
  const q = value.trim();
  if (!q) return true;

  const digits = q.replace(/[^\d]/g, "");
  if (q.includes("@")) return q.length >= 3;
  if (digits.length >= 3) return true;
  return q.length >= 2;
}

function readInitialVisibleColumns(): ColumnKey[] {
  if (typeof window === "undefined") {
    return defaultVisibleColumns;
  }

  try {
    const raw = window.sessionStorage.getItem(receptionistColumnStorageKey);
    if (!raw) return defaultVisibleColumns;
    const parsed = JSON.parse(raw) as string[];
    const valid = parsed.filter((item): item is ColumnKey => item in columnLabels);
    return valid.length ? valid : defaultVisibleColumns;
  } catch {
    return defaultVisibleColumns;
  }
}

export default function ReceptionistDashboard() {
  const queryClient = useQueryClient();
  const [searchTerm, setSearchTerm] = useState("");
  const [debouncedSearchTerm, setDebouncedSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "available" | "canceled">("all");
  const [deskDate, setDeskDate] = useState(() => deskTodayIso());
  const [stayDateFrom, setStayDateFrom] = useState("");
  const [stayDateTo, setStayDateTo] = useState("");
  const [balanceDueOnly, setBalanceDueOnly] = useState(false);
  const [ordering, setOrdering] = useState("latest");
  const [page, setPage] = useState(1);
  const [selectedReservation, setSelectedReservation] = useState<SearchResult | null>(null);
  const [filterDrawerOpen, setFilterDrawerOpen] = useState(false);
  const [showColumnOptions, setShowColumnOptions] = useState(false);
  const [visibleColumns, setVisibleColumns] = useState<ColumnKey[]>(() => readInitialVisibleColumns());
  const [newReservationOpen, setNewReservationOpen] = useState(false);
  const [sessionReady, setSessionReady] = useState(false);
  const [amountTouched, setAmountTouched] = useState(false);

  useEffect(() => {
    let cancelled = false;
    bootstrapSession().then((ok) => {
      if (!cancelled) setSessionReady(ok);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const transactionForm = useForm<TxForm>({
    resolver: zodResolver(transactionSchema),
    defaultValues: {
      reservation_id: 0,
      transaction_type: "Cash",
      currency_code: "EGP",
      currency_rate: "1.00",
      amount: "",
      notes: "",
    },
  });

  useEffect(() => {
    const timeout = window.setTimeout(() => setDebouncedSearchTerm(searchTerm.trim()), 360);
    return () => window.clearTimeout(timeout);
  }, [searchTerm]);

  useEffect(() => {
    setPage(1);
  }, [debouncedSearchTerm, statusFilter, ordering, stayDateFrom, stayDateTo, balanceDueOnly, deskDate]);

  const useStayRange = Boolean(stayDateFrom && stayDateTo);

  useEffect(() => {
    window.sessionStorage.setItem(receptionistColumnStorageKey, JSON.stringify(visibleColumns));
  }, [visibleColumns]);

  const code = transactionForm.watch("currency_code");
  const currencyRate = transactionForm.watch("currency_rate");
  const amount = transactionForm.watch("amount");
  const transactionType = transactionForm.watch("transaction_type");
  const notesValue = transactionForm.watch("notes") || "";
  const currencyLocked = transactionType === "Instapay" || transactionType === "Visa";
  const notesRequired = transactionType === "Other";
  const searchReady = isReservationSearchReady(debouncedSearchTerm);

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () => apiData<Currency[]>(await api.get("/api/config/currencies/")),
  });

  const reservationsQuery = useQuery({
    queryKey: [
      "reservation-current-stay",
      deskDate,
      stayDateFrom,
      stayDateTo,
      balanceDueOnly,
      debouncedSearchTerm,
      statusFilter,
      ordering,
      page,
    ],
    enabled: searchReady && sessionReady,
    placeholderData: keepPreviousData,
    staleTime: 15_000,
    refetchOnWindowFocus: false,
    queryFn: async () =>
      apiData<ReservationSearchResponse>(
        await api.get("/api/reservations/current-stay/", {
          params: {
            desk_date: useStayRange ? undefined : deskDate,
            stay_date_from: useStayRange ? stayDateFrom : undefined,
            stay_date_to: useStayRange ? stayDateTo : undefined,
            balance_due_only: balanceDueOnly || undefined,
            q: debouncedSearchTerm || undefined,
            status: statusFilter,
            ordering,
            page,
            limit: 20,
          },
        }),
      ),
  });

  const saveMutation = useMutation({
    mutationFn: async (values: TxForm) =>
      apiDataWithMessage<{ transaction_id: number }>(
        await api.post("/api/transactions/receptionist/", {
          reservation_id: Number(values.reservation_id),
          transaction_type: values.transaction_type,
          currency_code: values.currency_code,
          currency_rate: parseAmountInput(values.currency_rate),
          amount: parseAmountInput(values.amount),
          notes: values.notes,
        }),
      ),
    onSuccess: async ({ message }) => {
      void queryClient.invalidateQueries({ queryKey: ["collection-stats"] });
      const paidReservationId = selectedReservation?.id;
      toast.success(message || "Transaction recorded.");
      setAmountTouched(false);
      transactionForm.reset({
        reservation_id: selectedReservation?.id || 0,
        transaction_type: "Cash",
        currency_code: transactionForm.getValues("currency_code"),
        currency_rate: transactionForm.getValues("currency_rate"),
        amount: "",
        notes: "",
      });
      const refreshed = await reservationsQuery.refetch();
      const updatedRow = refreshed.data?.results.find((row) => row.id === paidReservationId);
      if (updatedRow && isReservationFullyPaid(updatedRow)) {
        unloadReservation({ silent: true });
        toast.success(`Reservation ${updatedRow.reservation_id_display} is fully paid.`, {
          id: LOAD_RESERVATION_TOAST_ID,
        });
      }
    },
    onError: (error) => {
      toast.error(getApiErrorMessage(error, "Failed to record transaction."));
    },
  });

  const results = searchReady ? reservationsQuery.data?.results || [] : [];
  const activeCurrency = currenciesQuery.data?.find((item) => item.code === code);
  const totalPages = searchReady ? reservationsQuery.data?.total_pages || 1 : 1;
  const rateNumeric = Number(currencyRate || 1);
  const enteredAmount = Number(parseAmountInput(amount || "") || 0);
  const outstandingBalance = useMemo(() => {
    if (!selectedReservation) return 0;
    return reservationRemaining(selectedReservation);
  }, [selectedReservation]);
  const suggestedPaymentAmount = useMemo(() => {
    if (!selectedReservation || outstandingBalance <= 0) return null;
    return outstandingInPaymentCurrency(outstandingBalance, rateNumeric);
  }, [selectedReservation, outstandingBalance, rateNumeric]);
  const enteredAmountEgp = useMemo(
    () => paymentAmountToEgp(enteredAmount, rateNumeric),
    [enteredAmount, rateNumeric],
  );
  const paidLedgerEgp = useMemo(() => Number(selectedReservation?.actually_paid || 0), [selectedReservation]);
  const paymentValidationMessage = useMemo(() => {
    if (!selectedReservation) return "";
    if (notesRequired && !notesValue.trim()) return "Notes are required when payment method is Other.";
    if (enteredAmount === 0 && amount) return "Amount cannot be zero.";
    if (enteredAmount > 0) {
      if (outstandingBalance <= 0) return "This reservation is already fully paid. No additional payment can be captured.";
      if (enteredAmountEgp > outstandingBalance + 0.005) {
        const currencyLabel = code && code !== "EGP" ? ` (${enteredAmount} ${code} ≈ ${formatCurrency(enteredAmountEgp)} EGP)` : "";
        return `Payment cannot exceed the remaining balance of ${formatCurrency(outstandingBalance)} EGP${currencyLabel}.`;
      }
    }
    if (enteredAmount < 0) {
      if (paidLedgerEgp <= 0) return "No payments on this reservation to reverse.";
      if (Math.abs(enteredAmountEgp) > paidLedgerEgp + 0.005) {
        return `Reversal cannot exceed collected total of ${formatCurrency(paidLedgerEgp)} EGP.`;
      }
    }
    return "";
  }, [
    amount,
    code,
    enteredAmount,
    enteredAmountEgp,
    notesRequired,
    notesValue,
    outstandingBalance,
    paidLedgerEgp,
    selectedReservation,
  ]);
  const canSavePayment =
    Boolean(selectedReservation) &&
    enteredAmount !== 0 &&
    !paymentValidationMessage &&
    (enteredAmount < 0
      ? Math.abs(enteredAmountEgp) <= paidLedgerEgp + 0.005
      : outstandingBalance > 0 && enteredAmountEgp <= outstandingBalance + 0.005);

  useEffect(() => {
    if (!activeCurrency) return;
    transactionForm.setValue("currency_rate", formatRate(activeCurrency.conversion_rate_to_egp), { shouldValidate: true });
  }, [activeCurrency, transactionForm]);

  useEffect(() => {
    if (transactionType === "Instapay" || transactionType === "Visa") {
      transactionForm.setValue("currency_code", "EGP", { shouldValidate: true });
      const egp = currenciesQuery.data?.find((item) => item.code === "EGP");
      if (egp) {
        transactionForm.setValue("currency_rate", formatRate(egp.conversion_rate_to_egp), { shouldValidate: true });
      }
    }
  }, [transactionType, currenciesQuery.data, transactionForm]);

  useEffect(() => {
    if (!selectedReservation || amountTouched || suggestedPaymentAmount == null) return;
    transactionForm.setValue("amount", suggestedPaymentAmount.toFixed(2), { shouldValidate: true, shouldDirty: true });
  }, [selectedReservation, amountTouched, suggestedPaymentAmount, transactionForm]);

  useEffect(() => {
    setAmountTouched(false);
  }, [code, selectedReservation?.id]);

  useEffect(() => {
    if (!selectedReservation?.id) return;
    const refreshed = results.find((item) => item.id === selectedReservation.id);
    if (!refreshed) return;
    if (isReservationFullyPaid(refreshed)) {
      unloadReservation({ silent: true });
      return;
    }
    if (refreshed !== selectedReservation) {
      setSelectedReservation(refreshed);
    }
  }, [results, selectedReservation]);

  function canLoadReservation(reservation: SearchResult): boolean {
    return !reservation.canceled && !isReservationFullyPaid(reservation);
  }

  function reservationRowClass(reservation: SearchResult, isSelected: boolean): string {
    if (reservation.canceled) return "bg-rose-50/60";
    if (isReservationFullyPaid(reservation)) {
      return "bg-emerald-50/80 ring-1 ring-inset ring-emerald-200/80";
    }
    if (isSelected) return "bg-indigo-50/70 ring-1 ring-inset ring-indigo-200/80";
    return "hover:bg-slate-50/80";
  }

  function pickRow(reservation: SearchResult) {
    if (reservation.canceled) {
      toast.error("Canceled reservations cannot be used for payment capture.");
      return;
    }
    if (isReservationFullyPaid(reservation)) {
      toast.warning("This reservation has no pending balance. It cannot be loaded for payment capture.", {
        id: LOAD_RESERVATION_TOAST_ID,
      });
      return;
    }
    setSelectedReservation(reservation);
    setAmountTouched(false);
    transactionForm.setValue("reservation_id", reservation.id, { shouldValidate: true });
    toast.success(`Reservation ${reservation.reservation_id_display} loaded into the payment form.`);
  }

  function unloadReservation(options?: { silent?: boolean }) {
    setSelectedReservation(null);
    setAmountTouched(false);
    transactionForm.reset({
      reservation_id: 0,
      transaction_type: "Cash",
      currency_code: "EGP",
      currency_rate: "1.00",
      amount: "",
      notes: "",
    });
    if (!options?.silent) {
      toast.success("Loaded reservation cleared from the payment form.");
    }
  }

  function clearFilters() {
    setSearchTerm("");
    setDebouncedSearchTerm("");
    setStatusFilter("all");
    setOrdering("latest");
    setDeskDate(deskTodayIso());
    setStayDateFrom("");
    setStayDateTo("");
    setBalanceDueOnly(false);
    setPage(1);
  }

  function applyTodayInHouse() {
    setDeskDate(deskTodayIso());
    setStayDateFrom("");
    setStayDateTo("");
    setPage(1);
  }

  function applyLast60Days() {
    const today = deskTodayIso();
    setStayDateFrom(isoDaysAgo(60));
    setStayDateTo(today);
    setPage(1);
  }

  const listingFilterLabel = useMemo(() => {
    if (useStayRange) {
      return `Stays overlapping ${formatStayDate(stayDateFrom)} – ${formatStayDate(stayDateTo)}`;
    }
    return `In-house on ${deskDate}`;
  }, [useStayRange, stayDateFrom, stayDateTo, deskDate]);

  const listingDescription = useMemo(() => {
    const base = useStayRange
      ? `${listingFilterLabel}. Shows reservations whose stay overlaps the selected dates.`
      : `${listingFilterLabel} (check-in ≤ today ≤ check-out).`;
    const balanceHint = balanceDueOnly ? " Only reservations with balance due." : " All statuses shown by default;";
    return `${base}${balanceHint} paid rows are green with Load disabled.`;
  }, [useStayRange, listingFilterLabel, balanceDueOnly]);

  function handleReservationCreated(reservation: CreatedReservation) {
    void reservationsQuery.refetch();
    if (!reservation.canceled) {
      pickRow(reservation);
    }
  }

  const activeFilterCount = [
    statusFilter !== "all" ? statusFilter : "",
    ordering !== "latest" ? ordering : "",
    useStayRange ? "stay_range" : "",
    balanceDueOnly ? "balance_due" : "",
  ].filter(Boolean).length;

  function resetVisibleColumns() {
    setVisibleColumns(defaultVisibleColumns);
  }

  function toggleColumn(column: ColumnKey) {
    setVisibleColumns((previous) => {
      if (previous.includes(column)) {
        const next = previous.filter((item) => item !== column);
        return next.length ? next : previous;
      }
      return [...previous, column];
    });
  }

  function reservationRoomLabel(reservation: SearchResult) {
    return reservation.room_display || formatRoomLabel(reservation);
  }

  function renderColumnValue(reservation: SearchResult, column: ColumnKey) {
    const fullyPaid = isReservationFullyPaid(reservation);
    switch (column) {
      case "reservation":
        return (
          <div>
            <div className="font-semibold text-slate-900">{reservation.reservation_id_display}</div>
            <div className="text-xs text-slate-500">{reservationRoomLabel(reservation)}</div>
          </div>
        );
      case "guest":
        return (
          <div>
            <div className="font-medium text-slate-800">{reservation.user_name || reservation.user_email}</div>
            <div className="text-xs text-slate-500">{reservation.user_phone || reservation.user_email}</div>
          </div>
        );
      case "room":
        return <span className="text-slate-700">{reservationRoomLabel(reservation)}</span>;
      case "stay":
        return (
          <span className="whitespace-nowrap text-slate-700">
            {formatStayRange(reservation.check_in, reservation.check_out)}
          </span>
        );
      case "remaining":
        return renderRemainingBalance(reservation, fullyPaid);
      case "status":
        return (
          <Badge
            className={
              reservation.canceled
                ? "border-rose-200 bg-rose-50 text-rose-700"
                : fullyPaid
                  ? "border-emerald-300 bg-emerald-100 text-emerald-800"
                  : "border-emerald-200 bg-emerald-50 text-emerald-700"
            }
          >
            {reservation.canceled ? "Canceled" : fullyPaid ? "Paid in full" : "Available"}
          </Badge>
        );
      case "platform":
        return <span className="text-slate-700">{reservation.platform_name || "Direct"}</span>;
      case "email":
        return <span className="break-all text-slate-700">{reservation.user_email || "—"}</span>;
      case "phone":
        return <span className="text-slate-700">{reservation.user_phone || "—"}</span>;
      case "total_payment": {
        const invCurrency = reservationInvoiceCurrency(reservation);
        const invTotal = reservation.invoice_amount ?? reservation.total_payment;
        return (
          <div>
            <span className="font-medium text-slate-900">
              {formatAmountDisplay(invTotal)} {invCurrency}
            </span>
            {invCurrency !== "EGP" ? (
              <div className="text-xs text-slate-500">Ledger: {formatAmountDisplay(reservation.total_payment)} EGP</div>
            ) : null}
          </div>
        );
      }
      case "actually_paid": {
        const invCurrency = reservationInvoiceCurrency(reservation);
        const invTotal = Number(reservation.invoice_amount ?? reservation.total_payment);
        const paidInv = Math.max(0, invTotal - reservationRemainingInvoice(reservation));
        return (
          <div>
            <span className="font-medium text-slate-900">
              {formatAmountDisplay(paidInv)} {invCurrency}
            </span>
            <div className="text-xs text-slate-500">Ledger: {formatAmountDisplay(reservation.actually_paid)} EGP</div>
          </div>
        );
      }
      default:
        return "—";
    }
  }

  const desktopColumns = [...visibleColumns.map((column) => columnLabels[column]), "Action"];

  return (
    <DashboardLayout
      role="receptionist"
      title="Reception Desk"
      subtitle="Search reservations in real time, tailor the listing view, and record guest payments with guided finance inputs."
      actions={
        <DashboardPageActions>
          <Badge className="border-amber-200 bg-amber-50 text-amber-700">Payments highlighted for capture</Badge>
        </DashboardPageActions>
      }
    >
      <div className="grid min-w-0 gap-6 2xl:grid-cols-[minmax(0,1fr)_minmax(360px,420px)]">
        <Card className="min-w-0 overflow-hidden">
          <SectionHeader
            title={useStayRange ? "Reservations by stay dates" : "In-House Reservations"}
            description={listingDescription}
            action={
              <div className="flex flex-wrap items-center gap-2">
                <Button className="w-full sm:w-auto" onClick={() => setNewReservationOpen(true)}>
                  <Plus className="h-4 w-4" />
                  New Reservation
                </Button>
                <Badge className="border-slate-200 bg-slate-50 text-slate-600">
                  {!searchReady && debouncedSearchTerm
                    ? "Keep typing..."
                    : reservationsQuery.isFetching
                      ? "Updating..."
                      : `${reservationsQuery.data?.count ?? results.length} result(s)`}
                </Badge>
                <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">{visibleColumns.length} visible column(s)</Badge>
                <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => void reservationsQuery.refetch()}>
                  <RefreshCw className="h-4 w-4" />
                  Refresh listing
                </Button>
              </div>
            }
          />

          <CompactFilterBar
            searchValue={searchTerm}
            searchPlaceholder="Search reservation ID, guest email, phone, room, source, or guest name"
            onSearchChange={setSearchTerm}
            onClear={clearFilters}
            onOpenFilters={() => setFilterDrawerOpen(true)}
            activeFilterCount={activeFilterCount}
          />

          <div className="space-y-4 px-4 pb-4 sm:px-6 sm:pb-6">
            <div className="hidden">
              <div className="relative">
                <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <Input
                  value={searchTerm}
                  onChange={(event) => setSearchTerm(event.target.value)}
                  className="h-12 rounded-2xl border-slate-200 bg-white pl-11 pr-12"
                  placeholder="Search by reservation ID, guest email, phone, room, source, or guest name"
                />
                {searchTerm ? (
                  <button
                    type="button"
                    className="absolute right-3 top-1/2 inline-flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-full text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
                    onClick={() => setSearchTerm("")}
                    aria-label="Clear reservation search"
                  >
                    <X className="h-4 w-4" />
                  </button>
                ) : null}
              </div>

              <div className="mt-4 grid min-w-0 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <Field label="Status">
                  <Select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as "all" | "available" | "canceled")}>
                    <option value="all">All reservations</option>
                    <option value="available">Available only</option>
                    <option value="canceled">Canceled only</option>
                  </Select>
                </Field>

                <Field label="Order by">
                  <Select value={ordering} onChange={(event) => setOrdering(event.target.value)}>
                    <option value="latest">Latest stay first</option>
                    <option value="oldest">Oldest stay first</option>
                    <option value="guest_asc">Guest A-Z</option>
                    <option value="guest_desc">Guest Z-A</option>
                    <option value="reservation_desc">Highest reservation ID</option>
                    <option value="reservation_asc">Lowest reservation ID</option>
                  </Select>
                </Field>

                <div className="flex items-end">
                  <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={() => setShowColumnOptions((prev) => !prev)}>
                    <Settings2 className="h-4 w-4" />
                    {showColumnOptions ? "Hide columns" : "Choose columns"}
                  </Button>
                </div>

                <div className="flex items-end">
                  <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={clearFilters}>
                    <Filter className="h-4 w-4" />
                    Clear filters
                  </Button>
                </div>
              </div>

              <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <span>
                  {debouncedSearchTerm
                    ? searchReady
                      ? `Showing matches for "${debouncedSearchTerm}"`
                      : "Keep typing to trigger live search"
                    : "Showing reservations from the database"}
                </span>
                <span className="rounded-full bg-white px-2 py-1 text-slate-600 shadow-sm">Live search</span>
              </div>
            </div>

            {showColumnOptions ? (
              <Card className="border-dashed p-4 shadow-none">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div>
                    <p className="text-sm font-medium text-slate-900">Listing preview options</p>
                    <p className="mt-1 text-sm text-slate-500">Choose which columns stay visible. Changes apply instantly and remain for this session only.</p>
                  </div>
                  <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={resetVisibleColumns}>
                    <Eye className="h-4 w-4" />
                    Reset columns
                  </Button>
                </div>

                <div className="mt-4 grid min-w-0 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                  {(Object.keys(columnLabels) as ColumnKey[]).map((column) => {
                    const checked = visibleColumns.includes(column);
                    return (
                      <label key={column} className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
                        <input type="checkbox" checked={checked} onChange={() => toggleColumn(column)} />
                        {columnLabels[column]}
                      </label>
                    );
                  })}
                </div>
              </Card>
            ) : null}

            <div>
              {!sessionReady ? (
                <SkeletonRows rows={6} />
              ) : !searchReady && debouncedSearchTerm ? (
                <EmptyState
                  title="Search term is too short"
                  description="Type at least 2 characters for general search, or 3 digits for phone/number-heavy lookups."
                />
              ) : reservationsQuery.isLoading ? (
                <SkeletonRows rows={6} />
              ) : results.length ? (
                <>
                  <div className="md:hidden space-y-3">
                    {results.map((reservation) => {
                      const isSelected = selectedReservation?.id === reservation.id;
                      const fullyPaid = isReservationFullyPaid(reservation);
                      const loadable = canLoadReservation(reservation);
                      const remainingDisplay = renderRemainingBalance(reservation, fullyPaid);
                      return (
                        <Card
                          key={reservation.id}
                          className={cn(
                            reservation.canceled && "border-rose-200 bg-rose-50/40",
                            fullyPaid && "border-emerald-200 bg-emerald-50/60",
                            isSelected && loadable && "border-indigo-200 bg-indigo-50/40",
                          )}
                        >
                          <div className="space-y-4 p-4">
                            <div className="flex flex-wrap items-start justify-between gap-3">
                              <div className="min-w-0">
                                <p className="text-base font-semibold text-slate-900">{reservation.reservation_id_display}</p>
                                <p className="text-sm text-slate-500">{reservationRoomLabel(reservation)}</p>
                              </div>
                              {renderColumnValue(reservation, "status")}
                            </div>

                            <div className="grid gap-3 sm:grid-cols-2">
                              {visibleColumns
                                .filter((column) => !["reservation", "status"].includes(column))
                                .map((column) => (
                                  <div key={column} className="rounded-2xl border border-slate-200 bg-white px-4 py-3">
                                    <p className="text-xs uppercase tracking-[0.2em] text-slate-400">{columnLabels[column]}</p>
                                    <div className="mt-2 text-sm">{renderColumnValue(reservation, column)}</div>
                                  </div>
                                ))}
                            </div>

                            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                              <div className="text-xs text-slate-500">{remainingDisplay}</div>
                              <Button
                                type="button"
                                className="w-full sm:w-auto"
                                variant={isSelected ? "secondary" : "primary"}
                                onClick={() => pickRow(reservation)}
                                disabled={reservation.canceled}
                              >
                                {reservation.canceled ? "Unavailable" : isSelected ? "Selected" : "Load reservation"}
                              </Button>
                            </div>
                          </div>
                        </Card>
                      );
                    })}
                  </div>

                  <div className="hidden min-w-0 md:block">
                    <DataTable columns={desktopColumns} scrollClassName="max-h-[60vh] overflow-auto" stickyHeader>
                      {results.map((reservation) => {
                        const isSelected = selectedReservation?.id === reservation.id;
                        const fullyPaid = isReservationFullyPaid(reservation);
                        const loadable = canLoadReservation(reservation);
                        return (
                          <tr key={reservation.id} className={reservationRowClass(reservation, isSelected)}>
                            {visibleColumns.map((column) => (
                              <td key={`${reservation.id}-${column}`} className="max-w-[220px] px-4 py-3 text-slate-700">
                                {renderColumnValue(reservation, column)}
                              </td>
                            ))}
                            <td className="px-4 py-3">
                              <Button
                                type="button"
                                className={cn(
                                  "w-auto",
                                  fullyPaid && "cursor-not-allowed border border-slate-200 bg-slate-100 text-slate-500 hover:bg-slate-100",
                                )}
                                variant={isSelected && loadable ? "secondary" : fullyPaid ? "ghost" : "primary"}
                                onClick={() => pickRow(reservation)}
                                disabled={!loadable}
                                title={
                                  fullyPaid
                                    ? "No pending balance — payment capture not allowed"
                                    : reservation.canceled
                                      ? "Canceled reservation"
                                      : "Load into payment form"
                                }
                              >
                                {reservation.canceled ? "Unavailable" : fullyPaid ? "Paid" : isSelected ? "Selected" : "Load"}
                              </Button>
                            </td>
                          </tr>
                        );
                      })}
                    </DataTable>
                  </div>

                  <Pagination page={page} totalPages={totalPages} onPageChange={setPage} />
                </>
              ) : (
                <EmptyState
                  title="No reservation matched"
                  description="Try a shorter keyword, email fragment, phone digits, room name, source, or a reservation identifier."
                />
              )}
            </div>
          </div>
        </Card>

        <Card className="min-w-0 overflow-hidden">
          <SectionHeader
            title="Transaction Form"
            description="The highlighted stay details are read-only and come from the selected reservation."
            action={
              selectedReservation ? (
                <div className="flex flex-wrap items-center gap-2">
                  <Badge className="border-emerald-200 bg-emerald-50 text-emerald-700">Reservation linked</Badge>
                  <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => unloadReservation()}>
                    Unload
                  </Button>
                </div>
              ) : null
            }
          />

          <div className="space-y-6 px-4 pb-4 sm:px-6 sm:pb-6">
            <div className="grid min-w-0 gap-4 sm:grid-cols-2 2xl:grid-cols-1">
              <Card className="border-amber-200 bg-amber-50 p-4 shadow-none">
                <div className="flex items-center gap-3">
                  <Wallet className="h-4 w-4 text-amber-600" />
                  <div>
                    <p className="text-xs uppercase tracking-[0.24em] text-amber-700">Room Name</p>
                    <p className="mt-1 text-sm font-semibold text-slate-900">
                      {selectedReservation ? reservationRoomLabel(selectedReservation) : "Waiting for selection"}
                    </p>
                  </div>
                </div>
              </Card>
              <Card className="border-amber-200 bg-amber-50 p-4 shadow-none">
                <div className="flex items-center gap-3">
                  <Search className="h-4 w-4 text-amber-600" />
                  <div>
                    <p className="text-xs uppercase tracking-[0.24em] text-amber-700">Reservation ID</p>
                    <p className="mt-1 text-sm font-semibold text-slate-900">{selectedReservation?.reservation_id_display || "Waiting for selection"}</p>
                  </div>
                </div>
              </Card>
              <Card className="border-amber-200 bg-amber-50 p-4 shadow-none">
                <div className="flex items-center gap-3">
                  <CalendarDays className="h-4 w-4 text-amber-600" />
                  <div>
                    <p className="text-xs uppercase tracking-[0.24em] text-amber-700">Check in</p>
                    <p className="mt-1 text-sm font-semibold text-slate-900">{selectedReservation?.check_in.slice(0, 10) || "—"}</p>
                  </div>
                </div>
              </Card>
              <Card className="border-amber-200 bg-amber-50 p-4 shadow-none">
                <div className="flex items-center gap-3">
                  <CalendarDays className="h-4 w-4 text-amber-600" />
                  <div>
                    <p className="text-xs uppercase tracking-[0.24em] text-amber-700">Check out</p>
                    <p className="mt-1 text-sm font-semibold text-slate-900">{selectedReservation?.check_out.slice(0, 10) || "—"}</p>
                  </div>
                </div>
              </Card>
            </div>

            {selectedReservation ? (
              <div className="grid min-w-0 gap-3 sm:grid-cols-3 2xl:grid-cols-1">
                <Card className="p-4 shadow-none">
                  <p className="text-xs uppercase tracking-[0.24em] text-slate-400">Guest</p>
                  <p className="mt-2 text-sm font-medium text-slate-900">{selectedReservation.user_name || selectedReservation.user_email}</p>
                </Card>
                <Card className="p-4 shadow-none">
                  <p className="text-xs uppercase tracking-[0.24em] text-slate-400">Email</p>
                  <p className="mt-2 break-all text-sm text-slate-700">{selectedReservation.user_email}</p>
                </Card>
                <Card className="p-4 shadow-none">
                  <p className="text-xs uppercase tracking-[0.24em] text-slate-400">Phone</p>
                  <p className="mt-2 text-sm text-slate-700">{selectedReservation.user_phone || "—"}</p>
                </Card>
              </div>
            ) : null}

            <form className="grid min-w-0 gap-4 sm:grid-cols-2 2xl:grid-cols-1" onSubmit={transactionForm.handleSubmit((values) => saveMutation.mutate(values))}>
              <p className="sm:col-span-2 text-xs text-slate-500 2xl:col-span-1">
                <span className="mr-3 inline-flex items-center gap-1.5">
                  <span className="h-3 w-3 rounded border border-amber-300 bg-amber-50" aria-hidden />
                  Reservation details (read-only)
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-3 w-3 rounded border border-slate-200 bg-slate-100" aria-hidden />
                  Fixed system values
                </span>
                <span className="ml-3 inline-flex items-center gap-1.5">
                  <span className="h-3 w-3 rounded border border-slate-300 bg-white" aria-hidden />
                  Editable
                </span>
              </p>

              <Field label="Transaction type" error={transactionForm.formState.errors.transaction_type?.message}>
                <Select {...transactionForm.register("transaction_type")}>
                  <option value="Cash">Cash</option>
                  <option value="Instapay">Instapay</option>
                  <option value="Visa">Visa</option>
                  <option value="Other">Other</option>
                </Select>
              </Field>

              <Field
                label="Currency"
                hint={currencyLocked ? "Locked to EGP for Instapay and Visa." : undefined}
                error={transactionForm.formState.errors.currency_code?.message}
              >
                <Select fixed={currencyLocked} disabled={currencyLocked} {...transactionForm.register("currency_code")}>
                  {(currenciesQuery.data || []).map((currency) => (
                    <option key={currency.id} value={currency.code}>
                      {currency.code} — {currency.name}
                    </option>
                  ))}
                </Select>
              </Field>

              <Field
                label="Currency rate"
                hint="Fixed from finance configuration. Reception staff cannot override this rate."
                error={transactionForm.formState.errors.currency_rate?.message}
              >
                <Input fixed value={currencyRate} readOnly disabled aria-readonly />
              </Field>

              <Field label="Amount" error={transactionForm.formState.errors.amount?.message}>
                <AmountInput
                  value={amount}
                  onChange={(parsed) => {
                    setAmountTouched(true);
                    transactionForm.setValue("amount", parsed, { shouldValidate: true, shouldDirty: true });
                  }}
                />
              </Field>

              <div className="sm:col-span-2 2xl:col-span-1">
                <Field
                  label={notesRequired ? "Notes (required)" : "Internal notes"}
                  error={notesRequired && !notesValue.trim() ? "Notes are required for Other payments." : undefined}
                >
                  <Textarea
                    placeholder={notesRequired ? "Describe the Other payment (required)" : "Optional operational notes for accounting context"}
                    {...transactionForm.register("notes")}
                  />
                </Field>
              </div>

              {selectedReservation ? (
                <>
                  <div className="sm:col-span-2 space-y-2 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600 2xl:col-span-1">
                    {suggestedPaymentAmount != null && outstandingBalance > 0 ? (
                      <p className="font-medium text-indigo-900">
                        Collect now ({code}):{" "}
                        <strong>
                          {formatAmountDisplay(suggestedPaymentAmount)} {code}
                        </strong>
                      </p>
                    ) : null}
                    <p className="text-xs text-slate-500">
                      Rate: 1 {code} = {formatRateToEgp(rateNumeric)} EGP (accounting-head)
                    </p>
                    <p>
                      Guest invoice ({reservationInvoiceCurrency(selectedReservation)}): Total{" "}
                      <strong>
                        {formatAmountDisplay(selectedReservation.invoice_amount ?? selectedReservation.total_payment)}{" "}
                        {reservationInvoiceCurrency(selectedReservation)}
                      </strong>{" "}
                      · Paid{" "}
                      <strong>
                        {formatAmountDisplay(
                          Math.max(
                            0,
                            Number(selectedReservation.invoice_amount ?? selectedReservation.total_payment) -
                              reservationRemainingInvoice(selectedReservation),
                          ),
                        )}{" "}
                        {reservationInvoiceCurrency(selectedReservation)}
                      </strong>{" "}
                      · Remaining{" "}
                      <strong>
                        {formatAmountDisplay(reservationRemainingInvoice(selectedReservation))}{" "}
                        {reservationInvoiceCurrency(selectedReservation)}
                      </strong>
                    </p>
                    <p>
                      Ledger (EGP): Invoice <strong>{formatAmountDisplay(selectedReservation.total_payment)} EGP</strong> · Paid{" "}
                      <strong>{formatAmountDisplay(selectedReservation.actually_paid)} EGP</strong> · Remaining{" "}
                      <strong>{formatAmountDisplay(outstandingBalance)} EGP</strong>
                    </p>
                    {enteredAmount > 0 ? (
                      <p className="text-xs text-slate-500">
                        Your entry: {formatAmountDisplay(enteredAmount)} {code} × {formatRateToEgp(rateNumeric)} ≈{" "}
                        {formatAmountDisplay(enteredAmountEgp)} EGP applied to ledger balance.
                      </p>
                    ) : null}
                    {enteredAmount < 0 ? (
                      <p className="text-xs text-amber-700">
                        Reversal entry: {formatAmountDisplay(enteredAmount)} {code} × {formatRateToEgp(rateNumeric)} ≈{" "}
                        {formatAmountDisplay(enteredAmountEgp)} EGP (use after edit window if an overpayment was recorded).
                      </p>
                    ) : null}
                  </div>
                  {paymentValidationMessage ? (
                    <div className="sm:col-span-2 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800 2xl:col-span-1">
                      {paymentValidationMessage}
                    </div>
                  ) : null}
                </>
              ) : (
                <div className="sm:col-span-2 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 2xl:col-span-1">
                  Select a reservation from the live search list before saving a transaction.
                </div>
              )}

              <div className="sm:col-span-2 2xl:col-span-1">
                <Button type="submit" className="w-full sm:w-auto" loading={saveMutation.isPending} disabled={!canSavePayment}>
                  Save payment
                </Button>
              </div>
            </form>
          </div>
        </Card>
      </div>

      <Drawer
        open={filterDrawerOpen}
        onClose={() => setFilterDrawerOpen(false)}
        title="Custom reservation filters"
        description="Pick only the filters you need. Changes auto-apply to live reservation search."
      >
        <div className="space-y-5">
          <div>
            <p className="text-sm font-medium text-slate-700">Stay date range</p>
            <p className="mt-1 text-xs text-slate-500">
              Leave empty for today in-house. Set both dates to load past stays (e.g. partial payments after checkout).
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={applyTodayInHouse}>
                Today in-house
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={applyLast60Days}>
                Last 60 days
              </Button>
            </div>
            <div className="mt-3 grid gap-4 sm:grid-cols-2">
              <Field label="Stay from">
                <Input
                  type="date"
                  value={stayDateFrom}
                  onChange={(event) => setStayDateFrom(event.target.value)}
                />
              </Field>
              <Field label="Stay to">
                <Input
                  type="date"
                  value={stayDateTo}
                  onChange={(event) => setStayDateTo(event.target.value)}
                />
              </Field>
            </div>
            <label className="mt-3 flex cursor-pointer items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                className="h-4 w-4 rounded border-slate-300"
                checked={balanceDueOnly}
                onChange={(event) => setBalanceDueOnly(event.target.checked)}
              />
              Only with balance due
            </label>
          </div>
          <div>
            <p className="text-sm font-medium text-slate-700">Shortcut filters</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setStatusFilter("available")}>
                Available only
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setStatusFilter("canceled")}>
                Canceled only
              </Button>
              <Button variant="ghost" className="w-auto border border-slate-200 bg-white" onClick={() => setOrdering("latest")}>
                Latest stays
              </Button>
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Status">
              <Select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as "all" | "available" | "canceled")}>
                <option value="all">All reservations</option>
                <option value="available">Available only</option>
                <option value="canceled">Canceled only</option>
              </Select>
            </Field>
            <Field label="Order by">
              <Select value={ordering} onChange={(event) => setOrdering(event.target.value)}>
                <option value="latest">Latest stay first</option>
                <option value="oldest">Oldest stay first</option>
                <option value="guest_asc">Guest A-Z</option>
                <option value="guest_desc">Guest Z-A</option>
                <option value="reservation_desc">Highest reservation ID</option>
                <option value="reservation_asc">Lowest reservation ID</option>
              </Select>
            </Field>
          </div>
          <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={() => setShowColumnOptions((prev) => !prev)}>
            <Settings2 className="h-4 w-4" />
            {showColumnOptions ? "Hide columns" : "Choose visible columns"}
          </Button>
          <Button variant="ghost" className="w-full border border-slate-200 bg-white" onClick={clearFilters}>
            <Filter className="h-4 w-4" />
            Clear all filters
          </Button>
        </div>
      </Drawer>

      <NewReservationModal
        open={newReservationOpen}
        onClose={() => setNewReservationOpen(false)}
        onCreated={handleReservationCreated}
      />
    </DashboardLayout>
  );
}
