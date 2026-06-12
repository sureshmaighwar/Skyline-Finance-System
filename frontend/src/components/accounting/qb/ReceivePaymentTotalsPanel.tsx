import { formatExpenseMoney } from "../../../lib/expenses";

type ReceivePaymentTotalsPanelProps = {
  amountApplied: number;
  amountCredit: number;
  currencyCode: string;
  onClearPayment: () => void;
};

export function ReceivePaymentTotalsPanel({
  amountApplied,
  amountCredit,
  currencyCode,
  onClearPayment,
}: ReceivePaymentTotalsPanelProps) {
  return (
    <div className="space-y-3 text-sm">
      <div className="flex justify-between gap-4">
        <span className="text-slate-600">Amount to apply</span>
        <strong className="tabular-nums">{formatExpenseMoney(amountApplied, currencyCode)}</strong>
      </div>
      <div className="flex justify-between gap-4">
        <span className="text-slate-600">Amount to credit</span>
        <strong className="tabular-nums">{formatExpenseMoney(amountCredit, currencyCode)}</strong>
      </div>
      <button type="button" className="rounded border border-emerald-600 px-4 py-2 text-sm font-medium text-emerald-700" onClick={onClearPayment}>
        Clear payment
      </button>
      {amountCredit > 0 ? (
        <p className="text-xs text-slate-600">
          This transaction will create an additional credit in the amount of {formatExpenseMoney(amountCredit, currencyCode)}.
        </p>
      ) : null}
    </div>
  );
}
