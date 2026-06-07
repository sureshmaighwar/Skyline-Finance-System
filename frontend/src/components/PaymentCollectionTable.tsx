import { forwardRef, useEffect, useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { CalendarRange, CreditCard, FileText, Smartphone, Target } from "lucide-react";

import api from "../api";
import { bootstrapSession } from "../authSession";
import { apiData } from "../envelope";
import { deskTodayIso } from "../lib/dateRange";
import {
  buildCurrencyRows,
  buildMethodRows,
  type CollectionStats,
  type CurrencyCollectionRowData,
  type MethodCollectionRowData,
  rawEgpCollected,
} from "../lib/paymentCollectionAggregate";
import { Badge, Button, Card, Field, Input, SectionHeader, Select, SkeletonRows } from "./ui";
import { formatCurrency } from "../lib/utils";

type RangeType = "daily" | "weekly" | "monthly" | "yearly" | "custom";

const rowVariants = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -4 },
};

const CurrencyCollectionRow = forwardRef<
  HTMLLIElement,
  {
    row: CurrencyCollectionRowData;
    flashEgp: boolean;
  }
>(function CurrencyCollectionRow({ row, flashEgp }, ref) {
  const ariaLabel = `Cash ${row.code} collected ${row.total}, ${row.count} transaction${row.count === 1 ? "" : "s"}`;

  return (
    <motion.li
      ref={ref}
      layout
      variants={rowVariants}
      initial="initial"
      animate="animate"
      exit="exit"
      role="listitem"
      aria-label={ariaLabel}
      className={`group grid gap-2 rounded-xl px-4 py-3 transition-shadow hover:shadow-md sm:grid-cols-[1fr_auto] sm:items-center ${row.theme.row} ${
        row.isBase && flashEgp ? "ring-2 ring-emerald-400/60" : ""
      }`}
      style={
        row.isBase && flashEgp
          ? { transition: "background-color 800ms ease", backgroundColor: "rgb(167 243 208 / 0.85)" }
          : undefined
      }
    >
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <span className="font-semibold text-slate-800">{row.code}</span>
        {row.isBase ? (
          <Badge className={`${row.theme.badge} border-0`}>Base</Badge>
        ) : null}
        {row.count > 0 ? (
          <Badge className="border-slate-200/80 bg-white/80 text-slate-600">
            {row.count} txn{row.count === 1 ? "" : "s"}
          </Badge>
        ) : null}
      </div>
      <p className={`text-right text-lg font-semibold tabular-nums sm:text-xl ${row.theme.amount}`}>
        {row.formattedAmount}
      </p>
    </motion.li>
  );
});
CurrencyCollectionRow.displayName = "CurrencyCollectionRow";

const MethodFooterRow = forwardRef<
  HTMLLIElement,
  {
    row: MethodCollectionRowData;
    otherNotes?: CollectionStats["other_rows"];
  }
>(function MethodFooterRow({ row, otherNotes }, ref) {
  const icons = {
    Instapay: Smartphone,
    Visa: CreditCard,
    Other: FileText,
  } as const;
  const Icon = icons[row.method];
  const [expanded, setExpanded] = useState(false);
  const hasNotes = row.method === "Other" && (otherNotes?.length ?? 0) > 0;

  const ariaLabel = `${row.method} collected ${row.total} ${row.currencyCode}, ${row.count} transaction${row.count === 1 ? "" : "s"}`;

  return (
    <motion.li
      ref={ref}
      layout
      variants={rowVariants}
      initial="initial"
      animate="animate"
      exit="exit"
      role="listitem"
      aria-label={ariaLabel}
      className={`rounded-xl px-4 py-3 transition-shadow hover:shadow-md ${row.theme.row}`}
    >
      <div className="grid gap-2 sm:grid-cols-[1fr_auto] sm:items-center">
        <div className="flex min-w-0 items-center gap-2">
          <Icon className={`h-5 w-5 shrink-0 ${row.theme.icon}`} aria-hidden />
          <span className="font-medium text-slate-800">{row.method}</span>
          {row.count > 0 ? (
            <Badge className="border-slate-200/80 bg-white/80 text-slate-600">
              {row.count}
            </Badge>
          ) : null}
          {hasNotes ? (
            <button
              type="button"
              className="text-xs font-medium text-amber-800 underline-offset-2 hover:underline"
              onClick={() => setExpanded((v) => !v)}
            >
              {expanded ? "Hide notes" : "View notes"}
            </button>
          ) : null}
        </div>
        <p className="text-right text-base font-semibold tabular-nums text-slate-900 sm:text-lg">
          {row.formattedAmount}
        </p>
      </div>
      {hasNotes && expanded ? (
        <ul className="mt-3 space-y-2 border-t border-amber-200/60 pt-3">
          {otherNotes!.map((noteRow, index) => {
            const text = (noteRow.notes || "").trim();
            return (
              <li
                key={`other-note-${index}`}
                className="rounded-lg border border-amber-100 bg-white/90 px-3 py-2 text-xs text-slate-600"
              >
                <span className="font-medium text-slate-700">
                  {noteRow.currency} {noteRow.amount}
                </span>
                {text ? <p className="mt-1 leading-relaxed">{text}</p> : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </motion.li>
  );
});
MethodFooterRow.displayName = "MethodFooterRow";

function PaymentCollectionSummary({
  stats,
  flashEgp,
}: {
  stats: CollectionStats;
  flashEgp: boolean;
}) {
  const currencyRows = useMemo(() => buildCurrencyRows(stats), [stats]);
  const methodRows = useMemo(() => buildMethodRows(stats), [stats]);

  return (
    <div className="space-y-6">
      <section>
        <h3 className="mb-3 text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">
          By currency (raw amounts)
        </h3>
        <motion.ul layout role="list" className="space-y-2">
          <AnimatePresence mode="popLayout">
            {currencyRows.length ? (
              currencyRows.map((row) => (
                <CurrencyCollectionRow key={row.code} row={row} flashEgp={flashEgp && row.isBase} />
              ))
            ) : (
              <motion.li
                key="empty-currency"
                role="listitem"
                className="rounded-xl border border-dashed border-slate-200 px-4 py-6 text-center text-sm text-slate-500"
              >
                No payments in this period.
              </motion.li>
            )}
          </AnimatePresence>
        </motion.ul>
      </section>

      <div className="border-t border-slate-200" />

      <section>
        <h3 className="mb-3 text-xs font-semibold uppercase tracking-[0.2em] text-slate-500">
          By method
        </h3>
        <motion.ul layout role="list" className="space-y-2">
          <AnimatePresence mode="popLayout">
            {methodRows.map((row) => (
              <MethodFooterRow
                key={row.method}
                row={row}
                otherNotes={row.method === "Other" ? stats.other_rows : undefined}
              />
            ))}
          </AnimatePresence>
        </motion.ul>
      </section>
    </div>
  );
}

export function PaymentCollectionTable() {
  const [rangeType, setRangeType] = useState<RangeType>("daily");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [sessionReady, setSessionReady] = useState(false);
  const [flashEgp, setFlashEgp] = useState(false);
  const deskDate = deskTodayIso();

  useEffect(() => {
    let cancelled = false;
    bootstrapSession().then((ok) => {
      if (!cancelled) setSessionReady(ok);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const statsQuery = useQuery({
    queryKey: ["collection-stats", deskDate, rangeType, startDate, endDate],
    enabled: sessionReady,
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    queryFn: async () =>
      apiData<CollectionStats>(
        await api.get("/api/transactions/collection-stats/", {
          params: {
            desk_date: deskDate,
            range_type: rangeType,
            start_date: rangeType === "custom" ? startDate || undefined : undefined,
            end_date: rangeType === "custom" ? endDate || undefined : undefined,
          },
        }),
      ),
  });

  const stats = statsQuery.data;
  const periodLabel = stats?.desk_date ?? deskDate;
  const progress = Math.min(Number(stats?.progress_percent || 0), 100);
  const target = stats ? formatCurrency(stats.target_amount) : "—";
  const invoiced = stats?.invoiced_amount_egp ? formatCurrency(stats.invoiced_amount_egp) : null;
  const egpPaidOnStays = useMemo(() => {
    if (!stats) return "—";
    if (stats.egp_paid_on_active_stays) return formatCurrency(stats.egp_paid_on_active_stays);
    if (!stats.invoiced_amount_egp) return "—";
    const invoicedNum = Number.parseFloat(stats.invoiced_amount_egp) || 0;
    const dueNum = Number.parseFloat(stats.target_amount) || 0;
    return formatCurrency(Math.max(invoicedNum - dueNum, 0).toFixed(2));
  }, [stats]);
  const periodEgpCollected = stats ? formatCurrency(rawEgpCollected(stats)) : null;

  useEffect(() => {
    if (!stats?.egp_collected_raw && !stats?.currency_buckets?.length) return;
    setFlashEgp(true);
    const timer = window.setTimeout(() => setFlashEgp(false), 800);
    return () => window.clearTimeout(timer);
  }, [stats?.egp_paid_on_active_stays, stats?.progress_percent, stats?.target_amount]);

  return (
    <Card className="min-w-0 overflow-hidden">
      <SectionHeader
        title="Payment Collection"
        description="Raw totals per currency and fixed payment methods — no FX conversion in this summary."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">
              {stats?.transaction_count ?? 0} transaction(s)
            </Badge>
            <Button
              type="button"
              variant="ghost"
              className="w-auto border border-slate-200 bg-white"
              loading={statsQuery.isFetching && Boolean(statsQuery.data)}
              disabled={statsQuery.isFetching}
              onClick={() => void statsQuery.refetch()}
            >
              Refresh
            </Button>
          </div>
        }
      />

      <div className="space-y-4 px-4 pb-4 sm:px-6 sm:pb-6">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Period">
            <Select
              value={rangeType}
              onChange={(event) => setRangeType(event.target.value as RangeType)}
            >
              <option value="daily">Daily (today)</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
              <option value="yearly">Yearly</option>
              <option value="custom">Custom range</option>
            </Select>
          </Field>
          {rangeType === "custom" ? (
            <>
              <Field label="From">
                <Input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
              </Field>
              <Field label="To">
                <Input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
              </Field>
            </>
          ) : (
            <div className="flex items-end sm:col-span-2">
              <p className="flex items-center gap-2 text-sm text-slate-500">
                <CalendarRange className="h-4 w-4" />
                {statsQuery.isError
                  ? "Could not load period"
                  : stats
                    ? `${stats.start_date} → ${stats.end_date} (desk ${periodLabel})`
                    : sessionReady
                      ? "Loading period…"
                      : "Checking session…"}
              </p>
            </div>
          )}
        </div>

        <Card className="border-indigo-100 bg-indigo-50/50 p-4 shadow-none">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Target className="h-5 w-5 text-indigo-600" />
              <div>
                <p className="text-xs uppercase tracking-[0.2em] text-indigo-700">In-house stay collection</p>
                <p className="mt-1 text-sm text-slate-700">
                  Still due <strong>{target}</strong> · Paid on active stays <strong>{egpPaidOnStays}</strong>
                  {periodEgpCollected ? (
                    <span className="text-slate-500">
                      {" "}
                      · EGP in this period <strong>{periodEgpCollected}</strong>
                    </span>
                  ) : null}
                </p>
              </div>
            </div>
            <Badge className="border-indigo-200 bg-white text-indigo-800">{progress.toFixed(1)}%</Badge>
          </div>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-white">
            <motion.div
              className="h-full rounded-full bg-linear-to-r from-indigo-500 to-indigo-600"
              initial={false}
              animate={{ width: `${progress}%` }}
              transition={{ type: "spring", stiffness: 120, damping: 20 }}
            />
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Progress = EGP paid on active in-house stays ÷ invoiced total (not period collections). Still due = remaining
            EGP across {stats?.active_reservation_count ?? 0} stay(s)
            {invoiced ? ` (invoiced ${invoiced})` : ""}. Period EGP totals are listed in the currency section below.
          </p>
        </Card>

        {statsQuery.isError ? (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            Payment collection stats could not be loaded. Refresh the page or use the Refresh button above.
          </div>
        ) : !sessionReady || statsQuery.isLoading ? (
          <SkeletonRows rows={4} />
        ) : stats ? (
          <PaymentCollectionSummary stats={stats} flashEgp={flashEgp} />
        ) : null}
      </div>
    </Card>
  );
}
