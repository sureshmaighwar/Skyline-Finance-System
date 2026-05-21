import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { CalendarRange, Target } from "lucide-react";

import api from "../api";
import { bootstrapSession } from "../authSession";
import { apiData } from "../envelope";
import { deskTodayIso } from "../lib/dateRange";
import { Badge, Button, Card, DataTable, Field, Input, SectionHeader, Select, SkeletonRows } from "./ui";
import { formatCurrency } from "../lib/utils";

type CollectionStats = {
  range_type: string;
  start_date: string;
  end_date: string;
  target_amount: string;
  invoiced_amount_egp?: string;
  collected_amount_egp: string;
  progress_percent: number;
  cash_breakdown: string[];
  cash_by_currency: Record<string, string>;
  cash_egp_total: string;
  instapay_egp: string;
  visa_egp: string;
  other_egp_total: string;
  other_rows: { currency: string; amount: string; notes: string; amount_egp: string }[];
  transaction_count: number;
  active_reservation_count: number;
  desk_date?: string;
};

type RangeType = "daily" | "weekly" | "monthly" | "yearly" | "custom";
type OtherPaymentRow = CollectionStats["other_rows"][number];

function OtherPaymentsCell({ rows }: { rows: OtherPaymentRow[] | undefined }) {
  if (!rows?.length) {
    return <span className="text-slate-400">—</span>;
  }

  return (
    <ul className="min-w-48 max-w-md space-y-2">
      {rows.map((row, index) => {
        const note = (row.notes || "").trim().replace(/\s+/g, " ");
        return (
          <li
            key={`other-${index}-${row.amount_egp}`}
            className="rounded-lg border border-slate-200 bg-white px-3 py-2.5 shadow-sm"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex rounded-md bg-amber-50 px-2 py-0.5 text-xs font-semibold text-amber-900 ring-1 ring-amber-200/80">
                EGP {row.amount_egp}
              </span>
              {row.currency && row.currency.toUpperCase() !== "EGP" ? (
                <span className="text-xs text-slate-500">
                  {row.currency} {row.amount}
                </span>
              ) : null}
            </div>
            {note ? (
              <p className="mt-2 line-clamp-3 text-xs leading-relaxed text-slate-600" title={note}>
                <span className="font-medium text-slate-500">Reason: </span>
                {note}
              </p>
            ) : (
              <p className="mt-2 text-xs italic text-slate-400">No reason provided</p>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function PaymentCollectionTable() {
  const [rangeType, setRangeType] = useState<RangeType>("daily");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [sessionReady, setSessionReady] = useState(false);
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
  const cashDisplay = useMemo(() => {
    if (!stats) return "—";
    if (stats.cash_breakdown?.length) return stats.cash_breakdown.join(", ");
    return Object.entries(stats.cash_by_currency || {})
      .map(([code, amount]) => `${code} ${amount}`)
      .join(", ") || "—";
  }, [stats]);

  const totalCollected = stats ? formatCurrency(stats.collected_amount_egp) : "—";
  const target = stats ? formatCurrency(stats.target_amount) : "—";
  const invoiced = stats?.invoiced_amount_egp ? formatCurrency(stats.invoiced_amount_egp) : null;

  return (
    <Card className="min-w-0 overflow-hidden">
      <SectionHeader
        title="Payment Collection"
        description="Revenue breakdown by method with today's reservation target vs collected (EGP-normalized)."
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
                <p className="text-xs uppercase tracking-[0.2em] text-indigo-700">Outstanding vs collected (EGP)</p>
                <p className="mt-1 text-sm text-slate-700">
                  Still due <strong>{target}</strong> · Collected this period <strong>{totalCollected}</strong>
                </p>
              </div>
            </div>
            <Badge className="border-indigo-200 bg-white text-indigo-800">{progress.toFixed(1)}%</Badge>
          </div>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-white">
            <div className="h-full rounded-full bg-indigo-500 transition-all" style={{ width: `${progress}%` }} />
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Still due = remaining EGP across {stats?.active_reservation_count ?? 0} in-house stay(s) (invoice total
            {invoiced ? ` ${invoiced}` : ""}, minus payments normalized by currency rate). Collected = cash/instapay/visa/other
            received in this period, converted to EGP.
          </p>
        </Card>

        {statsQuery.isError ? (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            Payment collection stats could not be loaded. Refresh the page or use the Refresh button above.
          </div>
        ) : !sessionReady || statsQuery.isLoading ? (
          <SkeletonRows rows={4} />
        ) : (
          <div className="hidden min-w-0 md:block">
            <DataTable columns={["Date", "Cash", "Instapay", "Visa", "Other", "Total Collected"]}>
              <tr>
                <td className="px-4 py-3 text-slate-700">
                  {stats?.start_date === stats?.end_date ? stats?.start_date : `${stats?.start_date} – ${stats?.end_date}`}
                </td>
                <td className="max-w-xs px-4 py-3 text-sm text-slate-700">{cashDisplay}</td>
                <td className="px-4 py-3 text-slate-700">EGP {stats?.instapay_egp ?? "0"}</td>
                <td className="px-4 py-3 text-slate-700">EGP {stats?.visa_egp ?? "0"}</td>
                <td className="align-top px-4 py-3 text-sm text-slate-700">
                  <OtherPaymentsCell rows={stats?.other_rows} />
                </td>
                <td className="px-4 py-3 font-semibold text-slate-900">{totalCollected}</td>
              </tr>
              <tr className="border-t-2 border-indigo-200 bg-indigo-50/40 font-semibold">
                <td className="px-4 py-3 text-indigo-900">Total collection</td>
                <td className="max-w-xs px-4 py-3 text-sm text-indigo-900">
                  {cashDisplay}
                  {stats?.cash_egp_total ? (
                    <span className="mt-1 block text-xs font-normal text-slate-600">≈ EGP {stats.cash_egp_total} normalized</span>
                  ) : null}
                </td>
                <td className="px-4 py-3 text-indigo-900">EGP {stats?.instapay_egp ?? "0"}</td>
                <td className="px-4 py-3 text-indigo-900">EGP {stats?.visa_egp ?? "0"}</td>
                <td className="align-top px-4 py-3 text-sm text-indigo-900">
                  <p className="font-semibold">EGP {stats?.other_egp_total ?? "0"}</p>
                  {stats?.other_rows?.length ? (
                    <p className="mt-1 text-xs font-normal text-slate-600">
                      {stats.other_rows.length} Other payment{stats.other_rows.length === 1 ? "" : "s"} in period
                    </p>
                  ) : null}
                </td>
                <td className="px-4 py-3 text-lg text-indigo-950">{totalCollected}</td>
              </tr>
            </DataTable>
          </div>
        )}

        <div className="grid gap-3 md:hidden">
          <Card className="p-4 shadow-none">
            <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Cash</p>
            <p className="mt-2 text-sm text-slate-800">{cashDisplay}</p>
          </Card>
          <Card className="p-4 shadow-none">
            <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Instapay / Visa</p>
            <p className="mt-2 text-sm text-slate-800">
              Instapay EGP {stats?.instapay_egp ?? "0"} · Visa EGP {stats?.visa_egp ?? "0"}
            </p>
          </Card>
          <Card className="p-4 shadow-none">
            <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Other</p>
            <div className="mt-3">
              <OtherPaymentsCell rows={stats?.other_rows} />
            </div>
          </Card>
          <Card className="p-4 shadow-none">
            <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Total collected</p>
            <p className="mt-2 text-lg font-semibold text-slate-900">{totalCollected}</p>
          </Card>
        </div>
      </div>
    </Card>
  );
}
