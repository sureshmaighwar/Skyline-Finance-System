import { formatExpenseMoney } from "../../../lib/expenses";
import type { DocumentTaxTotals } from "../../../lib/taxTotals";

type QbDocumentTaxSummaryProps = DocumentTaxTotals & {
  currencyCode: string;
  variant?: "footer" | "sidebar";
  balanceLabel?: string;
};

export function QbDocumentTaxSummary({
  subtotal,
  taxTotal,
  total,
  totalEgp,
  currencyCode,
  variant = "footer",
  balanceLabel = "Balance due",
}: QbDocumentTaxSummaryProps) {
  if (variant === "sidebar") {
    return (
      <div className="space-y-3">
        <div>
          <p className="text-xs uppercase text-slate-500">{balanceLabel}</p>
          <p className="mt-2 text-3xl font-semibold tabular-nums text-slate-900">{formatExpenseMoney(total, currencyCode)}</p>
        </div>
        <div className="space-y-1 border-t border-[var(--qb-border)] pt-3 text-sm">
          <div className="flex justify-between gap-4">
            <span className="text-slate-600">Subtotal</span>
            <strong className="tabular-nums">{formatExpenseMoney(subtotal, currencyCode)}</strong>
          </div>
          <div className="flex justify-between gap-4">
            <span className="text-slate-600">Sales tax</span>
            <strong className="tabular-nums">{formatExpenseMoney(taxTotal, currencyCode)}</strong>
          </div>
          {currencyCode !== "EGP" ? (
            <div className="flex justify-between gap-4 text-slate-600">
              <span>Total EGP</span>
              <strong className="tabular-nums">{formatExpenseMoney(totalEgp, "EGP")}</strong>
            </div>
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div className="mt-4 rounded border border-[var(--qb-border)] bg-slate-50 px-4 py-3 text-sm">
      <div className="flex flex-wrap justify-end gap-x-8 gap-y-1">
        <span>
          Subtotal: <strong>{formatExpenseMoney(subtotal, currencyCode)}</strong>
        </span>
        <span>
          Sales tax: <strong>{formatExpenseMoney(taxTotal, currencyCode)}</strong>
        </span>
        <span>
          Total: <strong>{formatExpenseMoney(total, currencyCode)}</strong>
        </span>
        <span className="text-slate-600">
          Total EGP: <strong>{formatExpenseMoney(totalEgp, "EGP")}</strong>
        </span>
      </div>
    </div>
  );
}
