import { formatExpenseMoney } from "../../../lib/expenses";
import { QbSegmentedToggle } from "../../expenses/qb/QbSegmentedToggle";

type InvoiceTotalsPanelProps = {
  subtotal: number;
  taxTotal: number;
  discountType: "percent" | "amount";
  discountValue: string;
  discountAmount: number;
  total: number;
  depositAmount: string;
  currencyCode: string;
  onDiscountTypeChange: (type: "percent" | "amount") => void;
  onDiscountValueChange: (value: string) => void;
  onDepositChange: (value: string) => void;
  onEditTotals: () => void;
};

function discountModeHint(type: "percent" | "amount", value: string, currencyCode: string): string {
  const trimmed = value.trim();
  if (!trimmed || trimmed === "0") return "No discount applied";
  if (type === "percent") return `${trimmed}% off subtotal`;
  return `${formatExpenseMoney(Number.parseFloat(trimmed) || 0, currencyCode)} off`;
}

export function InvoiceTotalsPanel({
  subtotal,
  taxTotal,
  discountType,
  discountValue,
  discountAmount,
  total,
  depositAmount,
  currencyCode,
  onDiscountTypeChange,
  onDiscountValueChange,
  onDepositChange,
  onEditTotals,
}: InvoiceTotalsPanelProps) {
  return (
    <div className="qb-invoice-totals ml-auto w-full max-w-sm space-y-2 text-sm">
      <div className="flex justify-between gap-4">
        <span className="text-slate-600">Subtotal</span>
        <strong className="tabular-nums">{formatExpenseMoney(subtotal, currencyCode)}</strong>
      </div>
      <div className="space-y-1">
        <div className="flex items-center justify-between gap-3">
          <span className="text-slate-600">Discount</span>
          <QbSegmentedToggle
            ariaLabel="Discount type"
            value={discountType}
            options={[
              { value: "percent", label: "Percent", shortLabel: "%" },
              { value: "amount", label: "Amount", shortLabel: "$" },
            ]}
            onChange={onDiscountTypeChange}
          />
        </div>
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs text-slate-500">{discountModeHint(discountType, discountValue, currencyCode)}</span>
          <div className="flex items-center gap-2">
            <input
              value={discountValue}
              onChange={(e) => onDiscountValueChange(e.target.value)}
              className="qb-input w-24 rounded border px-2 py-1 text-right text-sm"
              aria-label={discountType === "percent" ? "Discount percent" : "Discount amount"}
            />
            <strong className="min-w-[80px] text-right tabular-nums text-slate-700">
              -{formatExpenseMoney(discountAmount, currencyCode)}
            </strong>
          </div>
        </div>
      </div>
      {taxTotal > 0 ? (
        <div className="flex justify-between gap-4 text-slate-600">
          <span>Sales tax</span>
          <strong className="tabular-nums">{formatExpenseMoney(taxTotal, currencyCode)}</strong>
        </div>
      ) : null}
      <div className="flex justify-between gap-4 border-t border-[var(--qb-border)] pt-2 text-base font-semibold">
        <span>Invoice total</span>
        <strong className="tabular-nums">{formatExpenseMoney(total, currencyCode)}</strong>
      </div>
      <div className="flex items-center justify-between gap-4">
        <span className="text-slate-600">Deposit</span>
        <input
          value={depositAmount}
          onChange={(e) => onDepositChange(e.target.value)}
          className="qb-input w-32 rounded border px-2 py-1 text-right text-sm"
        />
      </div>
      <button type="button" className="qb-link ml-auto block text-sm" onClick={onEditTotals}>
        Edit totals
      </button>
    </div>
  );
}
