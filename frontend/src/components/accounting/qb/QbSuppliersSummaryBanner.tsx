import type { SuppliersSummary, SuppliersSummaryBucket } from "../../../lib/accountingDocs";
import { formatAccountingMoneyMulti } from "../../../lib/utils";

type QbSuppliersSummaryBannerProps = {
  summary: SuppliersSummary | undefined;
  isLoading?: boolean;
};

function bucketAmount(bucket: SuppliersSummaryBucket | undefined): string {
  if (!bucket) return formatAccountingMoneyMulti({}, "0");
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
      <div className="mb-4 grid grid-cols-1 gap-0 overflow-hidden rounded-lg border border-slate-200 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((idx) => (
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
      <div className="grid grid-cols-1 divide-y divide-slate-200 sm:grid-cols-2 sm:divide-y-0 xl:grid-cols-4 xl:divide-x">
        <BannerSegment
          label="Unbilled last 365 days"
          amount={bucketAmount(summary.unbilled)}
          sublabel={summary.unbilled.label ?? "0 purchase orders"}
          className="bg-sky-700"
        />
        <BannerSegment
          label="Unpaid last 365 days"
          amount={bucketAmount(overdue)}
          sublabel={`${overdue.count} overdue`}
          className="bg-amber-500"
        />
        <BannerSegment
          label="Open bills"
          amount={bucketAmount(openBills)}
          sublabel={`${openBills.count} open bills`}
          className="bg-slate-500"
        />
        <BannerSegment
          label="Paid"
          amount={bucketAmount(paid)}
          sublabel={`${paid.count} paid last 30 days`}
          className="bg-emerald-600"
        />
      </div>
    </div>
  );
}
