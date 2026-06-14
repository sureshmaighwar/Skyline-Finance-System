import { formatExpenseMoney } from "../../../lib/expenses";
import type { SuppliersSummary } from "../../../lib/accountingDocs";

type QbSuppliersSummaryBannerProps = {
  summary: SuppliersSummary | undefined;
  isLoading?: boolean;
};

function formatEgpTotal(egpTotal: string | undefined): string {
  return formatExpenseMoney(egpTotal ?? "0", "EGP");
}

export function QbSuppliersSummaryBanner({ summary, isLoading }: QbSuppliersSummaryBannerProps) {
  if (isLoading && !summary) {
    return (
      <div className="mb-4 grid gap-0 overflow-hidden rounded-lg border border-slate-200 md:grid-cols-3">
        {[0, 1, 2].map((idx) => (
          <div key={idx} className="h-24 animate-pulse bg-slate-100" />
        ))}
      </div>
    );
  }
  if (!summary) return null;

  const overdue = summary.unpaid.overdue;
  const openBills = summary.unpaid.open_bills;
  const paid = summary.paid_last_30;

  return (
    <div className="mb-4 overflow-hidden rounded-lg border border-slate-200 shadow-sm">
      <div className="grid md:grid-cols-3">
        <section className="border-b border-slate-200 bg-sky-700 px-5 py-4 text-white md:border-b-0 md:border-r">
          <p className="text-xs font-semibold uppercase tracking-wide text-sky-100">Unbilled last 365 days</p>
          <p className="mt-2 text-2xl font-semibold tabular-nums">{formatEgpTotal(summary.unbilled.egp_total)}</p>
          <p className="mt-1 text-xs uppercase tracking-wide text-sky-100">{summary.unbilled.label}</p>
        </section>

        <section className="border-b border-slate-200 md:border-b-0 md:border-r">
          <div className="grid h-full sm:grid-cols-2">
            <div className="border-b border-slate-200 bg-amber-500 px-5 py-4 text-white sm:border-b-0 sm:border-r">
              <p className="text-xs font-semibold uppercase tracking-wide text-amber-50">Unpaid last 365 days</p>
              <p className="mt-2 text-xl font-semibold tabular-nums">{formatEgpTotal(overdue.egp_total)}</p>
              <p className="mt-1 text-xs uppercase tracking-wide text-amber-50">
                {overdue.count} overdue
              </p>
            </div>
            <div className="bg-slate-500 px-5 py-4 text-white">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-100">&nbsp;</p>
              <p className="mt-2 text-xl font-semibold tabular-nums">{formatEgpTotal(openBills.egp_total)}</p>
              <p className="mt-1 text-xs uppercase tracking-wide text-slate-100">
                {openBills.count} open bills
              </p>
            </div>
          </div>
        </section>

        <section className="bg-emerald-600 px-5 py-4 text-white">
          <p className="text-xs font-semibold uppercase tracking-wide text-emerald-50">Paid</p>
          <p className="mt-2 text-2xl font-semibold tabular-nums">{formatEgpTotal(paid.egp_total)}</p>
          <p className="mt-1 text-xs uppercase tracking-wide text-emerald-50">
            {paid.count} paid last 30 days
          </p>
        </section>
      </div>
    </div>
  );
}
