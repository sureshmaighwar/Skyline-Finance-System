import type { SuppliersSummary, SuppliersSummaryBucket } from "../../../lib/accountingDocs";
import { formatAccountingMoney, formatAccountingMoneyMulti } from "../../../lib/utils";

type QbSuppliersSummaryBannerProps = {
  summary: SuppliersSummary | undefined;
  isLoading?: boolean;
};

function bucketAmount(bucket: SuppliersSummaryBucket | undefined, displayCurrency = "EGP"): string {
  if (!bucket) return formatAccountingMoney("0", displayCurrency);
  if (bucket.egp_total) return formatAccountingMoney(bucket.egp_total, displayCurrency);
  return formatAccountingMoneyMulti(bucket.by_currency, bucket.egp_total);
}

type BannerSegmentProps = {
  label: string;
  amount: string;
  sublabel: string;
  className: string;
};

function BannerSegment({ label, amount, sublabel, className }: BannerSegmentProps) {
  return (
    <section className={`min-w-0 px-4 py-4 text-white sm:px-5 ${className}`}>
      <p className="text-[11px] font-semibold uppercase tracking-wide opacity-90">{label}</p>
      <p className="mt-2 break-words text-lg font-semibold tabular-nums sm:text-xl xl:text-2xl">{amount}</p>
      <p className="mt-1 text-[11px] uppercase tracking-wide opacity-90">{sublabel}</p>
    </section>
  );
}

export function QbSuppliersSummaryBanner({ summary, isLoading }: QbSuppliersSummaryBannerProps) {
  if (isLoading && !summary) {
    return (
      <div className="mb-4 grid grid-cols-1 gap-0 overflow-hidden rounded-lg border border-slate-200 sm:grid-cols-3">
        {[0, 1, 2].map((idx) => (
          <div key={idx} className="h-24 animate-pulse bg-slate-100" />
        ))}
      </div>
    );
  }
  if (!summary) return null;

  const displayCurrency = summary.display_currency ?? "EGP";
  const overdue = summary.unpaid.overdue;
  const openBills = summary.unpaid.open_bills;
  const paid = summary.paid_last_30;
  const unpaidCombined =
    summary.unpaid.combined_egp_total ??
    summary.reconciliation?.bills_owed_egp ??
    summary.open_balance_total?.egp_total ??
    "0";
  const unpaidSublabel =
    summary.vendors_with_open_balance != null && summary.vendors_with_open_balance > 0
      ? `${overdue.count} overdue · ${openBills.count} open bills · ${summary.vendors_with_open_balance} vendors with balance`
      : `${overdue.count} overdue · ${openBills.count} open bills`;

  return (
    <div className="mb-4 overflow-hidden rounded-lg border border-slate-200 shadow-sm">
      <div className="grid grid-cols-1 divide-y divide-slate-200 sm:grid-cols-3 sm:divide-y-0 sm:divide-x">
        <BannerSegment
          label="Unbilled last 365 days"
          amount={bucketAmount(summary.unbilled, displayCurrency)}
          sublabel={summary.unbilled.label ?? "0 purchase orders"}
          className="bg-sky-700"
        />
        <BannerSegment
          label="Unpaid last 365 days"
          amount={formatAccountingMoney(unpaidCombined, displayCurrency)}
          sublabel={unpaidSublabel}
          className="bg-amber-500"
        />
        <BannerSegment
          label="Paid last 30 days"
          amount={bucketAmount(paid, displayCurrency)}
          sublabel={`${paid.count} paid last 30 days`}
          className="bg-emerald-600"
        />
      </div>
      {summary.import_surplus_warning ? (
        <div className="border-t border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">
          Likely import surplus vendor credits detected. Run{" "}
          <code className="rounded bg-amber-100 px-1">reset_qb_supplier_data --confirm</code> then re-import the
          Transaction List with linked documents enabled.
        </div>
      ) : null}
    </div>
  );
}
