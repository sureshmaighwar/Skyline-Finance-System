import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";

import api from "../../api";
import { apiData } from "../../envelope";
import { appToast } from "../../lib/appToast";
import { formatRateToEgp } from "../../lib/currencyRate";
import { reservationStayNights } from "../../lib/dateRange";
import type { PaymentClearanceRow } from "../payment-clearance";
import { Badge, Button, Card, Field, Input, Modal, Select } from "../ui";
import { formatCurrency } from "../../lib/utils";
import { buildSplitLineMemo } from "../../lib/splitMemo";
import { BankRegisterAutoFillPanel } from "../bank/BankRegisterAutoFillPanel";

type SubTxnInput = { date: string; amount: string };

type ExistingSubLine = {
  id: number;
  split_date: string;
  night_label: string;
  amount_egp: string;
  status: string;
};

type SplitContext = {
  payment_total_egp: string;
  allocated_egp: string;
  unsettled_egp: string;
  nights_total: number;
  nights_created: number;
  nights_remaining: number;
  existing_sub_transactions: ExistingSubLine[];
  pickable_dates: string[];
  auto_split_dates: string[];
  allow_auto_split: boolean;
  auto_full_stay?: boolean;
  auto_split_count?: number;
  auto_split_total_egp?: string;
  auto_amount_per_night_egp?: string;
  paid_status: string;
  duplicate_night_warning?: boolean;
  total_per_night_egp: string;
  check_in?: string;
  check_out?: string;
  stay_nights?: number;
  room_name?: string;
  room_website_rate_usd?: string;
  website_base_usd?: string;
  website_tax_usd?: string;
  website_total_usd?: string;
  service_fee_percent?: string;
  usd_catalog_rate_to_egp?: string;
  website_total_egp_per_night?: string;
  payment_currency_code?: string;
  payment_amount?: string;
  payment_rate_to_egp?: string;
  payment_amount_egp?: string;
  catalog_rate_to_egp?: string;
  min_per_night_egp?: string;
  min_per_night_payment_currency?: string;
  display_pricing_currency?: string;
};

type SplitResponse = {
  sub_transactions: Array<{ id: number; amount_egp: string; split_date: string }>;
  unsettled_egp: string;
};

function nextDefaultRow(pickableDates: string[], minPerNight: number): SubTxnInput[] {
  return [{ date: pickableDates[0] || "", amount: minPerNight > 0 ? String(minPerNight) : "" }];
}

export function SplitTransactionModal({
  open,
  row,
  loading,
  onClose,
  onSuccess,
  bankReceptionist = false,
}: {
  open: boolean;
  row: PaymentClearanceRow | null;
  loading: boolean;
  onClose: () => void;
  onSuccess: () => void;
  /** When opened from bank account 11107 receptionist route */
  bankReceptionist?: boolean;
}) {
  const [splitMode, setSplitMode] = useState<"auto" | "manual">("manual");
  const [manualRows, setManualRows] = useState<SubTxnInput[]>([{ date: "", amount: "" }]);
  const [submitting, setSubmitting] = useState(false);

  const contextQuery = useQuery({
    queryKey: ["split-context", row?.transaction_id],
    enabled: open && Boolean(row?.transaction_id),
    queryFn: async () =>
      apiData<SplitContext>(await api.get(`/api/transactions/${row!.transaction_id}/split/`)),
  });

  const ctx = contextQuery.data;
  const totalNights = ctx?.nights_total ?? row?.nights ?? 1;
  const nightsCreated = ctx?.nights_created ?? 0;
  const nightsRemaining = ctx?.nights_remaining ?? Math.max(0, totalNights - nightsCreated);
  const totalEgp = Number(ctx?.payment_total_egp ?? row?.amount_egp ?? 0);
  const allocatedEgp = Number(ctx?.allocated_egp ?? 0);
  const remainingEgp = Number(ctx?.unsettled_egp ?? row?.unsettled_egp ?? 0);
  const pickableDates = ctx?.pickable_dates ?? [];
  const autoSplitDates = ctx?.auto_split_dates ?? [];
  const allowAutoSplit = Boolean(ctx?.allow_auto_split);
  const autoFullStay = Boolean(ctx?.auto_full_stay);
  const autoSplitCount = ctx?.auto_split_count ?? autoSplitDates.length;
  const autoAmountPerNight = Number(ctx?.auto_amount_per_night_egp ?? 0);
  const autoSplitTotal = Number(ctx?.auto_split_total_egp ?? totalEgp);
  const isPartialPaid = (ctx?.paid_status ?? row?.paid_status) === "partial_paid";
  const showModeChoice = !isPartialPaid && allowAutoSplit;
  const existingLines = ctx?.existing_sub_transactions ?? [];
  const minPerNightEgp = Number(
    ctx?.min_per_night_egp ?? ctx?.website_total_egp_per_night ?? row?.total_per_night_egp ?? 0,
  );
  const displayCurrency = (ctx?.display_pricing_currency || ctx?.payment_currency_code || row?.currency_code || "EGP").toUpperCase();
  const minPerNightDisplay = Number(ctx?.min_per_night_payment_currency ?? 0);

  const checkIn = row?.check_in?.slice(0, 10) || ctx?.check_in?.slice(0, 10) || "";
  const checkOut = row?.check_out?.slice(0, 10) || ctx?.check_out?.slice(0, 10) || "";
  const roomName = ctx?.room_name || row?.room_name || "—";
  const websiteBaseUsd = Number(ctx?.website_base_usd ?? ctx?.room_website_rate_usd ?? 0);
  const websiteTaxUsd = Number(ctx?.website_tax_usd ?? 0);
  const websiteTotalUsd = Number(ctx?.website_total_usd ?? 0);
  const serviceFeePercent = ctx?.service_fee_percent || "10";
  const usdCatalogRate = ctx?.usd_catalog_rate_to_egp || "—";
  const websiteTotalEgpPerNight = ctx?.website_total_egp_per_night;
  const paymentCode = (ctx?.payment_currency_code || row?.currency_code || "EGP").toUpperCase();
  const paymentAmount = ctx?.payment_amount || row?.amount || "";
  const paymentRate = ctx?.payment_rate_to_egp || row?.currency_rate || "1";
  const paymentEgp = ctx?.payment_amount_egp || row?.amount_egp || row?.converted_amount_egp || "";
  const nights =
    totalNights || reservationStayNights(row?.check_in, row?.check_out, row?.nights) || 1;
  const takenDates = useMemo(
    () => new Set(existingLines.map((line) => line.split_date.slice(0, 10))),
    [existingLines],
  );

  const newRowsSum = useMemo(
    () =>
      manualRows.reduce((sum, item) => {
        const v = Number(item.amount);
        return sum + (Number.isFinite(v) ? v : 0);
      }, 0),
    [manualRows],
  );

  const afterNewRows = Math.max(0, Math.round((remainingEgp - newRowsSum) * 100) / 100);

  const previewLines = useMemo(
    () =>
      manualRows
        .filter((r) => r.date && r.amount)
        .map((r, i) => {
          const d = new Date(r.date);
          const nightNum =
            checkIn && !Number.isNaN(d.getTime())
              ? Math.floor((d.getTime() - new Date(checkIn).getTime()) / 86400000) + 1
              : i + 1;
          return {
            night_label: `Night ${nightNum} of ${nights}`,
            split_date: r.date,
            amount_egp: Number(r.amount),
          };
        }),
    [manualRows, checkIn, nights],
  );

  const manualRowIssues = useMemo(() => {
    return manualRows.map((item) => {
      const value = Number(item.amount);
      if (!item.date && !item.amount) return null;
      if (!item.date || !item.amount) return "Date and amount are required.";
      if (!Number.isFinite(value) || value <= 0) return "Enter a valid amount.";
      if (takenDates.has(item.date)) return "This date already has a sub-line (see list above).";
      return null;
    });
  }, [manualRows, takenDates]);

  const duplicateDatesInForm = useMemo(() => {
    const seen = new Set<string>();
    for (const item of manualRows) {
      if (!item.date) continue;
      if (seen.has(item.date)) return true;
      seen.add(item.date);
    }
    return false;
  }, [manualRows]);

  const manualInvalid = manualRowIssues.some(Boolean) || duplicateDatesInForm;
  const manualIncomplete = manualRows.some((r) => !r.date || !r.amount);
  const manualOverRemaining = newRowsSum > remainingEgp + 0.01;
  const tooManyRows = manualRows.filter((r) => r.date && r.amount).length > nightsRemaining;
  const noRemaining = remainingEgp <= 0.01 || nightsRemaining <= 0;

  const canSaveAuto =
    !submitting &&
    !loading &&
    !contextQuery.isLoading &&
    !noRemaining &&
    nights > 1 &&
    splitMode === "auto" &&
    allowAutoSplit &&
    autoSplitCount > 0;

  const canSaveManual =
    !submitting &&
    !loading &&
    !contextQuery.isLoading &&
    !noRemaining &&
    nights > 1 &&
    splitMode === "manual" &&
    !manualInvalid &&
    !manualIncomplete &&
    !manualOverRemaining &&
    !tooManyRows &&
    newRowsSum > 0;

  const canSave = canSaveAuto || canSaveManual;

  const autoSplitMemos = useMemo(() => {
    const dates = autoSplitDates.length ? autoSplitDates : [];
    return dates.map((d, i) => {
      const remNights = Math.max(0, autoSplitCount - i - 1);
      const remAmount = Math.max(0, Math.round((autoSplitTotal - autoAmountPerNight * (i + 1)) * 100) / 100);
      return {
        date: d,
        amount: autoAmountPerNight,
        memo: buildSplitLineMemo({
          nightDate: d,
          roomLabel: roomName,
          lineAmountEgp: autoAmountPerNight,
          remainingNights: remNights,
          remainingAmountEgp: remAmount,
        }),
      };
    });
  }, [autoSplitDates, autoSplitCount, autoSplitTotal, autoAmountPerNight, roomName]);

  function memoForManualRow(index: number): string {
    const item = manualRows[index];
    if (!item.date) return "";
    const sumThrough = manualRows.slice(0, index + 1).reduce((sum, r) => {
      const v = Number(r.amount);
      return sum + (Number.isFinite(v) ? v : 0);
    }, 0);
    const remAmount = Math.max(0, Math.round((remainingEgp - sumThrough) * 100) / 100);
    const datedRows = manualRows.slice(0, index + 1).filter((r) => r.date).length;
    const remNights = Math.max(0, nightsRemaining - datedRows);
    const amount = item.amount || minPerNightEgp || 0;
    return buildSplitLineMemo({
      nightDate: item.date,
      roomLabel: roomName,
      lineAmountEgp: amount,
      remainingNights: remNights,
      remainingAmountEgp: remAmount,
    });
  }

  useEffect(() => {
    if (!open || !row || contextQuery.isLoading) return;
    if (!isPartialPaid && allowAutoSplit && nightsCreated === 0) {
      setSplitMode("auto");
    } else {
      setSplitMode("manual");
    }
    setManualRows(nextDefaultRow(pickableDates, minPerNightEgp));
  }, [
    open,
    row?.transaction_id,
    contextQuery.dataUpdatedAt,
    pickableDates.join(","),
    minPerNightEgp,
    isPartialPaid,
    allowAutoSplit,
    nightsCreated,
  ]);

  function removeManualRow(index: number) {
    setManualRows((prev) => (prev.length <= 1 ? prev : prev.filter((_, i) => i !== index)));
  }

  function pickNextDate(excludeIndex?: number): string {
    const used = new Set(manualRows.map((r, i) => (i === excludeIndex ? "" : r.date)).filter(Boolean));
    return pickableDates.find((d) => !used.has(d)) || pickableDates[0] || checkIn;
  }

  async function handleSubmit() {
    if (!row || !canSave) return;
    setSubmitting(true);
    try {
      if (splitMode === "auto") {
        await apiData<SplitResponse>(
          await api.post(`/api/transactions/${row.transaction_id}/split/`, { mode: "auto" }),
        );
        appToast(
          autoFullStay
            ? `Created ${autoSplitCount} night lines (${formatCurrency(autoAmountPerNight)} EGP each) for the full payment.`
            : `Auto-created ${autoSplitCount} more night line(s).`,
          "success",
        );
      } else {
        await apiData<SplitResponse>(
          await api.post(`/api/transactions/${row.transaction_id}/split/`, {
            mode: "manual",
            splits: manualRows
              .filter((r) => r.date && r.amount)
              .map((r) => ({ date: r.date, amount: Number(r.amount) })),
          }),
        );
        appToast(
          `Added ${previewLines.length} night line(s). ${formatCurrency(afterNewRows)} EGP left on this payment.`,
          "success",
        );
      }
      onSuccess();
      onClose();
    } catch (error: unknown) {
      const data = (error as { response?: { data?: { message?: string; error?: string } } }).response?.data;
      appToast(
        (typeof data?.message === "string" && data.message) ||
          (typeof data?.error === "string" && data.error) ||
          "Could not save.",
        "error",
      );
    } finally {
      setSubmitting(false);
    }
  }

  if (!row) return null;

  if (nights <= 1) {
    return (
      <Modal open={open} onClose={onClose} title="Night lines" maxWidthClass="max-w-lg">
        <p className="text-sm text-slate-600">Single-night stay — approve the full payment on the parent row.</p>
        <div className="mt-6 flex justify-end">
          <Button onClick={onClose}>Close</Button>
        </div>
      </Modal>
    );
  }

  const progressPct = totalNights > 0 ? Math.min(100, Math.round((nightsCreated / totalNights) * 100)) : 0;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={nightsCreated > 0 ? "Add more night lines" : "Split payment by night"}
      maxWidthClass={bankReceptionist ? "max-w-2xl" : "max-w-lg"}
    >
      {contextQuery.isLoading ? (
        <p className="text-sm text-slate-500">Loading…</p>
      ) : (
        <div className="space-y-4 text-sm">
          {bankReceptionist && row ? (
            <BankRegisterAutoFillPanel
              row={row}
              lineDate={manualRows[0]?.date || autoSplitDates[0]}
              lineAmount={manualRows[0]?.amount || autoAmountPerNight}
              remainingNights={nightsRemaining}
              remainingAmountEgp={remainingEgp}
            />
          ) : null}

          <Card className="space-y-2 border-indigo-100 bg-indigo-50/40 p-4 shadow-none">
            <p className="font-semibold text-indigo-950">Stay &amp; room reference</p>
            <p className="text-slate-700">
              <strong>Room:</strong> {roomName}
            </p>
            <p className="text-slate-700">
              <strong>Stay:</strong> {checkIn || "—"} → {checkOut || "—"} ({nights} night{nights === 1 ? "" : "s"})
            </p>
            {websiteBaseUsd > 0 || minPerNightDisplay > 0 || minPerNightEgp > 0 ? (
              <div className="rounded-lg border border-indigo-100 bg-white px-3 py-2 text-slate-700">
                {minPerNightDisplay > 0 ? (
                  <p className="font-medium text-slate-900">
                    Per-night reference:{" "}
                    <strong>
                      {formatCurrency(minPerNightDisplay)} {displayCurrency}/night
                    </strong>
                  </p>
                ) : minPerNightEgp > 0 ? (
                  <p className="font-medium text-slate-900">
                    Per-night reference: <strong>{formatCurrency(minPerNightEgp)} EGP/night</strong>
                  </p>
                ) : null}
                {websiteBaseUsd > 0 ? (
                  <p className="mt-1 text-xs text-slate-500">
                    Website {formatCurrency(websiteBaseUsd)} USD/night + {serviceFeePercent}% ={" "}
                    {formatCurrency(websiteTotalUsd || websiteBaseUsd + websiteTaxUsd)} USD/night
                    {minPerNightEgp > 0 && displayCurrency !== "EGP" ? (
                      <> · reference {formatCurrency(minPerNightEgp)} EGP</>
                    ) : null}
                    {displayCurrency === "EGP" && websiteTotalEgpPerNight ? (
                      <> · @ 1 USD = {formatRateToEgp(Number(usdCatalogRate) || 0)} EGP</>
                    ) : null}
                  </p>
                ) : minPerNightEgp > 0 ? (
                  <p className="mt-1 text-xs text-slate-500">Reference {formatCurrency(minPerNightEgp)} EGP/night</p>
                ) : null}
              </div>
            ) : (
              <p className="text-xs text-amber-800">No website nightly rate on file for this room.</p>
            )}
            {paymentAmount ? (
              <p className="text-slate-700">
                <strong>This payment:</strong> {formatCurrency(paymentAmount)} {paymentCode}
                {paymentCode !== "EGP" ? (
                  <>
                    {" "}
                    @ {formatRateToEgp(Number(paymentRate) || 0)} ={" "}
                    <strong>{formatCurrency(paymentEgp)} EGP</strong>
                  </>
                ) : null}
              </p>
            ) : null}
          </Card>

          {/* Step 1 — Progress */}
          <Card className="space-y-3 border-slate-200 bg-slate-50 p-4 shadow-none">
            <p className="font-semibold text-slate-900">1. Stay progress</p>
            <div className="h-2 overflow-hidden rounded-full bg-slate-200">
              <div className="h-full rounded-full bg-indigo-500 transition-all" style={{ width: `${progressPct}%` }} />
            </div>
            <p className="text-slate-700">
              <strong>{nightsCreated}</strong> of <strong>{totalNights}</strong> night lines created ·{" "}
              <strong>{nightsRemaining}</strong> still to add
            </p>
            <ul className="space-y-1 text-slate-600">
              <li>
                Payment (this row): <strong>{formatCurrency(totalEgp)} EGP</strong>
              </li>
              <li>
                On sub-lines already: <strong>{formatCurrency(allocatedEgp)} EGP</strong>
              </li>
              <li>
                Still to put on new lines: <strong className="text-amber-800">{formatCurrency(remainingEgp)} EGP</strong>
              </li>
            </ul>
            {isPartialPaid ? (
              <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                Reservation is <strong>partially paid</strong> — use manual lines only (auto split is off).
              </p>
            ) : null}
            {ctx?.duplicate_night_warning ? (
              <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                Two lines share the same night date. You can still add up to <strong>{nightsRemaining}</strong> more lines
                for the remaining amount.
              </p>
            ) : null}
          </Card>

          {/* Step 2 — Already created */}
          {existingLines.length > 0 ? (
            <Card className="space-y-2 border-emerald-200 bg-emerald-50/50 p-4 shadow-none">
              <p className="font-semibold text-emerald-950">2. Already created (not editable here)</p>
              <ul className="max-h-36 space-y-2 overflow-y-auto">
                {existingLines.map((line) => (
                  <li
                    key={line.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-100 bg-white px-3 py-2"
                  >
                    <span className="font-medium text-slate-800">{line.night_label}</span>
                    <span className="text-slate-500">{line.split_date}</span>
                    <span className="font-semibold text-slate-900">{formatCurrency(line.amount_egp)} EGP</span>
                    <Badge
                      className={
                        line.status === "cleared"
                          ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                          : "border-amber-200 bg-amber-50 text-amber-800"
                      }
                    >
                      {line.status === "cleared" ? "Cleared" : "Pending"}
                    </Badge>
                  </li>
                ))}
              </ul>
              <p className="text-xs text-emerald-800">Edit or delete these in the <strong>Subs</strong> panel below the table.</p>
            </Card>
          ) : (
            <p className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-slate-600">
              <strong>2.</strong> No night lines yet — add them in step 3.
            </p>
          )}

          {/* Step 3 — New lines */}
          {noRemaining ? (
            <p className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-slate-700">
              This payment is fully split. Open <strong>Subs</strong> to review lines.
            </p>
          ) : (
            <Card className="space-y-3 border-indigo-100 bg-white p-4 shadow-none">
              <p className="font-semibold text-indigo-950">3. How to add night lines</p>

              {showModeChoice ? (
                <Field label="Mode">
                  <Select value={splitMode} onChange={(e) => setSplitMode(e.target.value as "auto" | "manual")}>
                    <option value="auto">
                      Automatically — divide payment equally across{" "}
                      {autoFullStay ? `all ${totalNights} stay nights` : `${autoSplitCount} remaining night(s)`}
                    </option>
                    <option value="manual">Manually — pick dates and amounts yourself</option>
                  </Select>
                </Field>
              ) : (
                <p className="text-xs text-slate-500">
                  Partially paid — manual only. Per-night reference {formatCurrency(minPerNightEgp)} EGP
                  {minPerNightDisplay > 0 && displayCurrency !== "EGP" ? (
                    <> ({formatCurrency(minPerNightDisplay)} {displayCurrency})</>
                  ) : null}
                  {" "}
                  auto-fills below — edit any amount. Up to <strong>{nightsRemaining}</strong> line(s).
                </p>
              )}

              {splitMode === "auto" && showModeChoice ? (
                <div className="rounded-lg border border-indigo-200 bg-indigo-50/70 p-4 text-sm text-indigo-950">
                  <p className="font-semibold">Will create on save</p>
                  <ul className="mt-2 space-y-1">
                    <li>
                      <strong>{autoSplitCount}</strong> sub-transactions (one per stay night
                      {autoFullStay ? "" : " still open"})
                    </li>
                    <li>
                      {autoFullStay ? "Full payment" : "Remaining"}:{" "}
                      <strong>{formatCurrency(autoSplitTotal)} EGP</strong> ÷ {autoSplitCount} nights
                    </li>
                    <li>
                      Each line: <strong>{formatCurrency(autoAmountPerNight)} EGP</strong>
                      {minPerNightDisplay > 0 ? (
                        <span className="text-indigo-700">
                          {" "}
                          (room reference {formatCurrency(minPerNightDisplay)} {displayCurrency}/night)
                        </span>
                      ) : minPerNightEgp > 0 ? (
                        <span className="text-indigo-700">
                          {" "}
                          (room reference {formatCurrency(minPerNightEgp)} EGP/night)
                        </span>
                      ) : null}
                    </li>
                  </ul>
                  {autoFullStay ? (
                    <p className="mt-2 text-xs text-indigo-800">
                      Covers check-in → check-out: {checkIn} to {checkOut} ({totalNights} nights).
                    </p>
                  ) : (
                    <p className="mt-2 text-xs text-indigo-800">
                      Adds lines only for nights not already in step 2.
                    </p>
                  )}
                  {autoSplitMemos.length > 0 ? (
                    <ul className="mt-3 max-h-40 space-y-2 overflow-y-auto border-t border-indigo-200/80 pt-2 text-xs">
                      {autoSplitMemos.map((line) => (
                        <li key={line.date} className="rounded border border-indigo-100 bg-white px-2 py-1.5">
                          <div className="flex justify-between font-medium">
                            <span>{line.date}</span>
                            <span>{formatCurrency(line.amount)} EGP</span>
                          </div>
                          <p className="mt-1 text-indigo-900" dir="auto" title={line.memo}>
                            {line.memo}
                          </p>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              ) : null}

              {splitMode === "manual" ? (
                <>
              <p className="text-xs text-slate-500">
                Add one or many rows. Each row = one new sub-transaction (max <strong>{nightsRemaining}</strong>).
              </p>

              {manualRows.map((item, index) => (
                <div key={index} className="space-y-1 rounded-lg border border-slate-100 p-3">
                  <p className="text-xs font-medium text-slate-500">New line {index + 1}</p>
                  <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
                    <Field label="Stay night">
                      <Select
                        value={item.date}
                        onChange={(e) =>
                          setManualRows((prev) => prev.map((r, i) => (i === index ? { ...r, date: e.target.value } : r)))
                        }
                      >
                        <option value="">Pick a night…</option>
                        {pickableDates.map((d) => (
                          <option key={d} value={d} disabled={takenDates.has(d) && d !== item.date}>
                            {d}
                            {takenDates.has(d) ? " (has line)" : ""}
                          </option>
                        ))}
                      </Select>
                    </Field>
                    <Field label="Amount (EGP)">
                      <Input
                        inputMode="decimal"
                        value={item.amount}
                        onChange={(e) =>
                          setManualRows((prev) => prev.map((r, i) => (i === index ? { ...r, amount: e.target.value } : r)))
                        }
                      />
                    </Field>
                    <Button
                      type="button"
                      variant="ghost"
                      className="border border-rose-200 text-rose-700"
                      disabled={manualRows.length <= 1}
                      onClick={() => removeManualRow(index)}
                      aria-label="Remove"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                  {manualRowIssues[index] ? (
                    <p className="text-xs text-rose-600">{manualRowIssues[index]}</p>
                  ) : null}
                  {item.date ? (
                    <div className="rounded border border-slate-100 bg-slate-50 px-2 py-1.5">
                      <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Memo (auto)</p>
                      <p className="truncate text-xs text-slate-800" dir="auto" title={memoForManualRow(index)}>
                        {memoForManualRow(index)}
                      </p>
                    </div>
                  ) : null}
                </div>
              ))}

              {duplicateDatesInForm ? (
                <p className="text-xs text-rose-600">Each new line needs a different night.</p>
              ) : null}
              {tooManyRows ? (
                <p className="text-xs text-rose-600">You can add at most {nightsRemaining} more night line(s).</p>
              ) : null}
              {manualOverRemaining ? (
                <p className="text-xs text-rose-600">
                  Total of new lines ({formatCurrency(newRowsSum)}) is more than remaining ({formatCurrency(remainingEgp)}).
                </p>
              ) : null}

              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  className="border border-slate-200"
                  disabled={manualRows.length >= nightsRemaining}
                  onClick={() =>
                    setManualRows((prev) => [
                      ...prev,
                      { date: pickNextDate(), amount: minPerNightEgp > 0 ? String(minPerNightEgp) : "" },
                    ])
                  }
                >
                  + Add another night line
                </Button>
              </div>

              {previewLines.length > 0 ? (
                <div className="rounded-lg border border-indigo-200 bg-indigo-50/60 p-3">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-indigo-800">Will create on save</p>
                  <ul className="space-y-1">
                    {previewLines.map((line, i) => {
                      const rowIndex = manualRows.findIndex((r) => r.date === line.split_date && Number(r.amount) === line.amount_egp);
                      const memo = rowIndex >= 0 ? memoForManualRow(rowIndex) : buildSplitLineMemo({
                        nightDate: line.split_date,
                        roomLabel: roomName,
                        lineAmountEgp: line.amount_egp,
                        remainingNights: Math.max(0, nightsRemaining - i - 1),
                        remainingAmountEgp: afterNewRows,
                      });
                      return (
                        <li key={i} className="text-indigo-950">
                          <div className="flex justify-between">
                            <span>
                              {line.night_label} · {line.split_date}
                            </span>
                            <span className="font-semibold">{formatCurrency(line.amount_egp)} EGP</span>
                          </div>
                          <p className="mt-0.5 truncate text-xs" dir="auto" title={memo}>
                            {memo}
                          </p>
                        </li>
                      );
                    })}
                  </ul>
                  <p className="mt-2 border-t border-indigo-200/80 pt-2 text-indigo-900">
                    New total: <strong>{formatCurrency(newRowsSum)} EGP</strong> · After save, left on payment:{" "}
                    <strong>{formatCurrency(afterNewRows)} EGP</strong>
                  </p>
                </div>
              ) : null}
                </>
              ) : null}
            </Card>
          )}
        </div>
      )}

      <div className="mt-6 flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button loading={submitting || loading} disabled={!canSave} onClick={() => void handleSubmit()}>
          {splitMode === "auto"
            ? `Create ${autoSplitCount} night lines (auto)`
            : `Create ${previewLines.length || ""} night line${previewLines.length === 1 ? "" : "s"}`}
        </Button>
      </div>
    </Modal>
  );
}
