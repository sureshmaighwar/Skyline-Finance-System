import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, ChevronRight, DoorOpen, Loader2, Tag, X } from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData, apiDataWithMessage } from "../envelope";
import { CountryCodeSelect } from "./CountryCodeSelect";
import { RECEPTION_DEFAULT_DIAL } from "../data/countries";
import { formatRoomLabel } from "../lib/roomDisplay";
import { convertWebsiteUsdTotal, findUsdCurrency, formatRateToEgp, rateLabel } from "../lib/currencyRate";
import { formatAmountDisplay } from "../lib/numberFormat";
import { cn } from "../lib/utils";
import { AmountInput } from "./AmountInput";
import { Button, Field, Input, Modal, Select, Textarea } from "./ui";

const ROOM_PRICE_CURRENCY = "USD";

type RoomOption = {
  id: number;
  room_name: string | null;
  room_number: string | null;
  label: string;
  websites_price_per_night?: string | null;
  price_per_night?: string | null;
};

const BOOKING_TAX_RATE = 0.1;

type PlatformOption = {
  id: number;
  name: string;
};

type Currency = {
  id: number;
  code: string;
  name: string;
  conversion_rate_to_egp: string;
};

function formatUsd(amount: number): string {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(amount);
}

export type CreatedReservation = {
  id: number;
  reservation_id_display: string;
  room_name: string;
  room_number: string;
  room_display?: string;
  check_in: string;
  check_out: string;
  total_payment: string;
  actually_paid: string;
  platform_name: string;
  user_email: string;
  user_phone: string;
  user_name: string;
  canceled: boolean;
};

const schema = z
  .object({
    full_name: z.string().min(2, "Enter guest full name."),
    phone_country_code: z.string().optional(),
    phone_number: z.string().optional(),
    guest_email: z
      .string()
      .optional()
      .refine((value) => !value?.trim() || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim()), "Enter a valid email."),
    room_id: z.number().positive("Select a room."),
    platform_id: z.number().optional(),
    check_in: z.string().min(1, "Check-in date is required."),
    check_out: z.string().min(1, "Check-out date is required."),
    currency: z.string().min(1, "Select currency."),
    total_amount: z.string().min(1, "Enter total amount."),
    notes: z.string().optional(),
  })
  .refine((data) => data.check_out > data.check_in, {
    message: "Check-out must be after check-in.",
    path: ["check_out"],
  });

type FormValues = z.infer<typeof schema>;

function toIsoDate(date: Date) {
  return date.toISOString().slice(0, 10);
}

function todayIso() {
  return toIsoDate(new Date());
}

function tomorrowIso() {
  const next = new Date();
  next.setDate(next.getDate() + 1);
  return toIsoDate(next);
}

function addDaysIso(iso: string, days: number) {
  const base = new Date(`${iso}T12:00:00`);
  base.setDate(base.getDate() + days);
  return toIsoDate(base);
}

type Props = {
  open: boolean;
  onClose: () => void;
  onCreated: (reservation: CreatedReservation) => void;
};

export function NewReservationModal({ open, onClose, onCreated }: Props) {
  const [roomPickerOpen, setRoomPickerOpen] = useState(false);
  const [roomLabel, setRoomLabel] = useState("");
  const [roomSearch, setRoomSearch] = useState("");
  const [debouncedRoomSearch, setDebouncedRoomSearch] = useState("");
  const [walkInPlatformId, setWalkInPlatformId] = useState<number | null>(null);
  const [phoneCountryIso, setPhoneCountryIso] = useState("EG");
  const [selectedRoom, setSelectedRoom] = useState<RoomOption | null>(null);
  const [amountTouched, setAmountTouched] = useState(false);

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      full_name: "",
      phone_country_code: RECEPTION_DEFAULT_DIAL,
      phone_number: "",
      guest_email: "",
      room_id: 0,
      platform_id: 0,
      check_in: todayIso(),
      check_out: tomorrowIso(),
      currency: "EGP",
      total_amount: "",
      notes: "",
    },
  });

  useEffect(() => {
    const timeout = window.setTimeout(() => setDebouncedRoomSearch(roomSearch.trim()), 300);
    return () => window.clearTimeout(timeout);
  }, [roomSearch]);

  useEffect(() => {
    if (!open) {
      form.reset({
        full_name: "",
        phone_country_code: RECEPTION_DEFAULT_DIAL,
        phone_number: "",
        guest_email: "",
        room_id: 0,
        platform_id: 0,
        check_in: todayIso(),
        check_out: tomorrowIso(),
        currency: "EGP",
        total_amount: "",
        notes: "",
      });
      setRoomSearch("");
      setRoomLabel("");
      setWalkInPlatformId(null);
      setPhoneCountryIso("EG");
      setSelectedRoom(null);
      setRoomPickerOpen(false);
      setAmountTouched(false);
    }
  }, [open, form]);

  const checkIn = form.watch("check_in");
  const checkOut = form.watch("check_out");
  const currencyCode = form.watch("currency");

  useEffect(() => {
    if (!checkIn || !open) return;
    const out = form.getValues("check_out");
    if (!out || out <= checkIn) {
      form.setValue("check_out", addDaysIso(checkIn, 1), { shouldValidate: true });
    }
  }, [checkIn, form, open]);

  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () => apiData<Currency[]>(await api.get("/api/config/currencies/")),
    enabled: open,
    staleTime: 60_000,
  });

  const platformsQuery = useQuery({
    queryKey: ["platforms-dropdown"],
    queryFn: async () => apiData<PlatformOption[]>(await api.get("/api/platforms/dropdown/")),
    enabled: open,
  });

  const roomsQuery = useQuery({
    queryKey: ["rooms-dropdown", debouncedRoomSearch],
    enabled: open,
    queryFn: async () =>
      apiData<RoomOption[]>(
        await api.get("/api/rooms/dropdown/", {
          params: { search: debouncedRoomSearch || undefined },
        }),
      ),
  });

  useEffect(() => {
    if (!open || !platformsQuery.data?.length) return;
    const walkIn =
      platformsQuery.data.find((p) => p.name.toLowerCase().replace(/\s/g, "-") === "walk-in") ||
      platformsQuery.data.find((p) => p.name.toLowerCase().includes("walk-in")) ||
      platformsQuery.data.find((p) => p.name.toLowerCase().includes("walk"));
    if (walkIn) {
      setWalkInPlatformId(walkIn.id);
      form.setValue("platform_id", walkIn.id, { shouldValidate: true });
    }
  }, [open, platformsQuery.data, form]);

  const createMutation = useMutation({
    mutationFn: async (values: FormValues) => {
      const parts = values.full_name.trim().split(/\s+/);
      const firstname = parts[0] || "";
      const lastname = parts.slice(1).join(" ") || firstname;
      return apiDataWithMessage<CreatedReservation>(
        await api.post("/api/reservations/create/", {
          firstname,
          lastname,
          phone_country_code: values.phone_country_code?.trim() || "",
          phone_number: values.phone_number?.trim() || "",
          guest_email: values.guest_email?.trim() || "",
          platform_id: values.platform_id || walkInPlatformId || undefined,
          room_id: values.room_id,
          check_in: values.check_in,
          check_out: values.check_out,
          currency: values.currency,
          total_amount: values.total_amount.replace(/,/g, ""),
          notes: values.notes?.trim() || "",
        }),
      );
    },
    onSuccess: ({ data, message }) => {
      toast.success(message || "Reservation created.");
      onCreated(data);
      onClose();
    },
    onError: (error: unknown) => {
      const data =
        typeof error === "object" && error !== null && "response" in error
          ? (error as { response?: { data?: { message?: string; error?: string; data?: { details?: unknown } } } }).response?.data
          : undefined;
      const msg = data?.message || data?.error || "Failed to create reservation.";
      toast.error(String(msg));
    },
  });

  function pickRoom(room: RoomOption) {
    const label = formatRoomLabel(room);
    form.setValue("room_id", room.id, { shouldValidate: true, shouldDirty: true });
    setRoomLabel(label);
    setSelectedRoom(room);
    setAmountTouched(false);
    setRoomPickerOpen(false);
  }

  const pricingPreview = useMemo(() => {
    if (!selectedRoom || !checkIn || !checkOut || checkOut <= checkIn) return null;
    const nights = Math.max(1, Math.round((new Date(`${checkOut}T12:00:00`).getTime() - new Date(`${checkIn}T12:00:00`).getTime()) / 86400000));
    const raw = selectedRoom.websites_price_per_night;
    const rate = raw != null && String(raw).trim() !== "" ? Number(raw) : NaN;
    if (!Number.isFinite(rate) || rate <= 0) {
      return { nights, rate: null as number | null, subtotal: null, tax: null, suggestedTotal: null };
    }
    const subtotal = rate * nights;
    const tax = Math.round(subtotal * BOOKING_TAX_RATE * 100) / 100;
    const suggestedTotal = Math.round((subtotal + tax) * 100) / 100;
    return { nights, rate, subtotal, tax, suggestedTotal };
  }, [selectedRoom, checkIn, checkOut]);

  const currencies = currenciesQuery.data || [];

  const usdCurrency = useMemo(() => findUsdCurrency(currencies), [currencies]);

  const selectedCurrency = useMemo(
    () => currencies.find((c) => c.code.toUpperCase() === currencyCode.toUpperCase()),
    [currencies, currencyCode],
  );

  const convertedSuggestedTotal = useMemo(() => {
    if (pricingPreview?.suggestedTotal == null) return null;
    return convertWebsiteUsdTotal(pricingPreview.suggestedTotal, selectedCurrency, usdCurrency);
  }, [pricingPreview?.suggestedTotal, selectedCurrency, usdCurrency]);

  useEffect(() => {
    if (!open || amountTouched || convertedSuggestedTotal == null) return;
    form.setValue("total_amount", convertedSuggestedTotal.toFixed(2), { shouldValidate: true, shouldDirty: true });
  }, [open, amountTouched, convertedSuggestedTotal, form]);

  useEffect(() => {
    setAmountTouched(false);
  }, [currencyCode, checkIn, checkOut, selectedRoom?.id]);

  function applySuggestedTotal() {
    const next =
      convertedSuggestedTotal ??
      (currencyCode.toUpperCase() === ROOM_PRICE_CURRENCY ? pricingPreview?.suggestedTotal ?? null : null);
    if (next != null) {
      setAmountTouched(false);
      form.setValue("total_amount", next.toFixed(2), { shouldValidate: true, shouldDirty: true });
    }
  }

  function onSubmit(values: FormValues) {
    createMutation.mutate(values);
  }

  const roomId = form.watch("room_id");

  return (
    <>
      <Modal open={open} onClose={onClose} maxWidthClass="max-w-3xl" title="" showHeader={false}>
        <div className="-mx-4 -mt-4 mb-6 rounded-t-3xl bg-linear-to-br from-indigo-950 via-indigo-900 to-indigo-800 px-5 py-5 text-white sm:-mx-6 sm:-mt-6 sm:px-6">
          <p className="text-[11px] font-semibold uppercase tracking-[0.28em] text-indigo-200">New reservation</p>
          <h2 className="mt-1 text-2xl font-semibold tracking-tight">Create reservation</h2>
          <p className="mt-2 max-w-xl text-sm text-indigo-100">
            Walk-in or phone — guest details, stay, and payment in one place. Missing optional fields are stored as empty in the database.
          </p>
        </div>

        <form className="space-y-8" onSubmit={form.handleSubmit(onSubmit)}>
          <section className="space-y-4">
            <h3 className="text-sm font-semibold text-slate-900">Guest</h3>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <Field label="Full name" error={form.formState.errors.full_name?.message}>
                  <Input placeholder="Guest full name" {...form.register("full_name")} />
                </Field>
              </div>
              <div className="grid gap-4 sm:col-span-2 sm:grid-cols-[minmax(0,12.5rem)_minmax(0,1fr)]">
                <Field label="Country" error={form.formState.errors.phone_country_code?.message}>
                  <Controller
                    name="phone_country_code"
                    control={form.control}
                    render={({ field }) => (
                      <CountryCodeSelect
                        value={field.value || RECEPTION_DEFAULT_DIAL}
                        countryCode={phoneCountryIso}
                        onChange={field.onChange}
                        onCountryCodeChange={setPhoneCountryIso}
                      />
                    )}
                  />
                </Field>
                <Field
                  label="Phone number"
                  hint="Optional. Use full number with country code (e.g. +201234567890), or leave empty."
                  error={form.formState.errors.phone_number?.message}
                >
                  <Input inputMode="tel" placeholder="e.g. 1234567890" className="h-[42px]" {...form.register("phone_number")} />
                </Field>
              </div>
              <div className="sm:col-span-2">
                <Field label="Email (optional)" error={form.formState.errors.guest_email?.message}>
                  <Input type="email" placeholder="Leave blank to auto-generate" {...form.register("guest_email")} />
                </Field>
              </div>
            </div>
          </section>

          <section className="space-y-4">
            <h3 className="text-sm font-semibold text-slate-900">Stay</h3>

            <Field label="Room" error={form.formState.errors.room_id?.message}>
              <button
                type="button"
                onClick={() => setRoomPickerOpen(true)}
                className={cn(
                  "flex w-full items-center gap-3 rounded-xl border px-4 py-3 text-left shadow-sm transition",
                  roomId
                    ? "border-indigo-200 bg-indigo-50/60 text-slate-900"
                    : "border-slate-300 bg-white text-slate-500 hover:border-indigo-300 hover:bg-slate-50",
                )}
              >
                <DoorOpen className={cn("h-5 w-5 shrink-0", roomId ? "text-indigo-600" : "text-slate-400")} />
                <span className="min-w-0 flex-1 text-sm font-medium">{roomLabel || "Choose a room"}</span>
                <ChevronRight className="h-5 w-5 shrink-0 text-slate-400" />
              </button>
              {selectedRoom && pricingPreview?.rate != null ? (
                <p className="mt-2 text-sm text-slate-600">
                  Main website rate: <strong>{formatUsd(pricingPreview.rate)}</strong> per night ({ROOM_PRICE_CURRENCY})
                </p>
              ) : selectedRoom ? (
                <p className="mt-2 text-sm text-amber-700">No nightly rate on file for this room — enter total manually.</p>
              ) : null}
            </Field>

            <Field label="Reservation source">
              <div className="flex items-center gap-3 rounded-xl border border-indigo-200 bg-indigo-50/60 px-4 py-3">
                <Tag className="h-5 w-5 shrink-0 text-indigo-600" />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-slate-900">Walk-in</p>
                  <p className="text-xs text-slate-500">Fixed for all reception desk reservations.</p>
                </div>
                {platformsQuery.isLoading ? <Loader2 className="h-4 w-4 animate-spin text-indigo-600" /> : null}
              </div>
            </Field>

            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Check-in date" error={form.formState.errors.check_in?.message}>
                <Input type="date" {...form.register("check_in")} />
              </Field>
              <Field label="Check-out date" error={form.formState.errors.check_out?.message}>
                <Input type="date" min={checkIn ? addDaysIso(checkIn, 1) : undefined} {...form.register("check_out")} />
              </Field>
            </div>

            <Field label="Stay notes (optional)" error={form.formState.errors.notes?.message}>
              <Textarea placeholder="Special requests or internal notes" {...form.register("notes")} />
            </Field>
          </section>

          <section className="space-y-4">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">Stay total (guest invoice)</h3>
              <p className="mt-1 text-sm text-slate-500">
                This is the full amount charged for the stay (not a payment collected now). Record cash/card collections later on the
                reception payment form.
              </p>
            </div>
            {pricingPreview && selectedRoom ? (
              <div className="rounded-xl border border-indigo-100 bg-indigo-50/50 px-4 py-3 text-sm text-slate-700">
                <p className="mb-2 text-xs font-medium uppercase tracking-wide text-indigo-700">Website pricing (USD)</p>
                <div className="flex flex-wrap gap-x-4 gap-y-1">
                  <span>
                    <span className="text-slate-500">Nights:</span> {pricingPreview.nights}
                  </span>
                  {pricingPreview.rate != null ? (
                    <>
                      <span>
                        <span className="text-slate-500">Subtotal:</span> {formatUsd(pricingPreview.subtotal!)}
                      </span>
                      <span>
                        <span className="text-slate-500">Tax (10%):</span> {formatUsd(pricingPreview.tax!)}
                      </span>
                      <span className="font-semibold text-indigo-900">
                        Suggested total: {formatUsd(pricingPreview.suggestedTotal!)}
                      </span>
                    </>
                  ) : null}
                </div>
                {convertedSuggestedTotal != null && currencyCode.toUpperCase() !== ROOM_PRICE_CURRENCY ? (
                  <p className="mt-2 text-sm text-indigo-900">
                    Guest invoice ({currencyCode}):{" "}
                    <strong>
                      {formatAmountDisplay(convertedSuggestedTotal)} {currencyCode}
                    </strong>
                  </p>
                ) : null}
                {pricingPreview.suggestedTotal != null && convertedSuggestedTotal == null && currencyCode.toUpperCase() !== ROOM_PRICE_CURRENCY ? (
                  <p className="mt-2 text-xs text-amber-700">
                    {currenciesQuery.isLoading
                      ? "Loading currency rates…"
                      : "Add a USD/Dollar rate in Accounting Head → Currencies to auto-convert the stay total."}
                  </p>
                ) : null}
                {convertedSuggestedTotal != null || pricingPreview.suggestedTotal != null ? (
                  <Button
                    type="button"
                    variant="ghost"
                    className="mt-2 h-8 border border-indigo-200 bg-white px-3 text-xs text-indigo-700"
                    onClick={applySuggestedTotal}
                    disabled={convertedSuggestedTotal == null && currencyCode.toUpperCase() !== ROOM_PRICE_CURRENCY}
                  >
                    Use suggested total
                  </Button>
                ) : null}
              </div>
            ) : null}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Currency" error={form.formState.errors.currency?.message}>
                <Select {...form.register("currency")}>
                  {currencies.map((currency) => (
                    <option key={currency.id} value={currency.code}>
                      {currency.code} — {currency.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field
                label="Total stay amount"
                hint={
                  convertedSuggestedTotal != null
                    ? `Suggested: ${formatAmountDisplay(convertedSuggestedTotal)} ${currencyCode} (converted from ${formatUsd(pricingPreview?.suggestedTotal ?? 0)})`
                    : "Enter the full stay charge for this reservation"
                }
                error={form.formState.errors.total_amount?.message}
              >
                <Controller
                  name="total_amount"
                  control={form.control}
                  render={({ field }) => (
                    <AmountInput
                      value={field.value}
                      onChange={(parsed) => {
                        setAmountTouched(true);
                        field.onChange(parsed);
                      }}
                    />
                  )}
                />
              </Field>
            </div>
            {usdCurrency && selectedCurrency && currencyCode.toUpperCase() !== ROOM_PRICE_CURRENCY && convertedSuggestedTotal != null ? (
              <p className="text-xs text-slate-500">
                {rateLabel(
                  ROOM_PRICE_CURRENCY,
                  Number(usdCurrency.conversion_rate_to_egp),
                  currencyCode,
                  Number(selectedCurrency.conversion_rate_to_egp),
                )}
                {" · "}
                1 {currencyCode} = {formatRateToEgp(Number(selectedCurrency.conversion_rate_to_egp))} EGP (accounting-head rate)
              </p>
            ) : selectedCurrency && currencyCode.toUpperCase() === "EGP" ? (
              <p className="text-xs text-slate-500">
                {usdCurrency
                  ? `Rate: 1 USD = ${formatRateToEgp(Number(usdCurrency.conversion_rate_to_egp))} EGP (accounting-head rate)`
                  : "Configure USD/Dollar in Accounting Head to convert website prices to EGP."}
              </p>
            ) : null}
          </section>

          <div className="flex flex-col gap-2 border-t border-slate-200 pt-4 sm:flex-row sm:justify-end">
            <Button type="button" variant="ghost" className="border border-slate-200 bg-white" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" loading={createMutation.isPending}>
              Save reservation
            </Button>
          </div>
        </form>
      </Modal>

      <AnimatePresence>
        {roomPickerOpen ? (
          <motion.div
            className="fixed inset-0 z-60 flex items-center justify-center bg-slate-950/50 p-4 backdrop-blur-sm"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setRoomPickerOpen(false)}
          >
            <motion.div
              className="flex max-h-[min(520px,85vh)] w-full max-w-md flex-col overflow-hidden rounded-2xl bg-white shadow-2xl"
              initial={{ opacity: 0, scale: 0.96, y: 8 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.98, y: 4 }}
              onClick={(event) => event.stopPropagation()}
            >
              <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                <h3 className="text-base font-semibold text-slate-900">Choose a room</h3>
                <button
                  type="button"
                  className="rounded-full p-2 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                  onClick={() => setRoomPickerOpen(false)}
                  aria-label="Close room picker"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="border-b border-slate-100 px-4 py-3">
                <Input
                  placeholder="Number or name"
                  value={roomSearch}
                  onChange={(event) => setRoomSearch(event.target.value)}
                  autoFocus
                />
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto">
                {roomsQuery.isFetching ? (
                  <div className="flex justify-center py-10">
                    <Loader2 className="h-6 w-6 animate-spin text-indigo-600" />
                  </div>
                ) : (roomsQuery.data || []).length === 0 ? (
                  <p className="px-4 py-8 text-center text-sm text-slate-500">No rooms match your search.</p>
                ) : (
                  <ul className="divide-y divide-slate-100">
                    {(roomsQuery.data || []).map((room) => {
                      const active = roomId === room.id;
                      const label = formatRoomLabel(room);
                      return (
                        <li key={room.id}>
                          <button
                            type="button"
                            onClick={() => pickRoom(room)}
                            className={cn(
                              "flex w-full items-center gap-3 px-4 py-3 text-left text-sm transition",
                              active ? "bg-indigo-50 text-indigo-900" : "hover:bg-slate-50",
                            )}
                          >
                            <DoorOpen className={cn("h-4 w-4 shrink-0", active ? "text-indigo-600" : "text-slate-500")} />
                            <span className="min-w-0 flex-1 font-medium">{label}</span>
                            {active ? <CheckCircle2 className="h-5 w-5 shrink-0 text-indigo-600" /> : null}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </motion.div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </>
  );
}
