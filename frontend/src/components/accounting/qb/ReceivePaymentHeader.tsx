import { formatExpenseMoney } from "../../../lib/expenses";

type ReceivePaymentHeaderProps = {
  amountReceived: number;
  customerBalance: number;
  currencyCode: string;
};

export function ReceivePaymentHeader({ amountReceived, customerBalance, currencyCode }: ReceivePaymentHeaderProps) {
  return (
    <div className="qb-receive-header flex flex-col items-end gap-1 text-right">
      <p className="text-xs uppercase tracking-wide text-slate-500">Amount received</p>
      <p className="text-3xl font-semibold tabular-nums text-slate-900">{formatExpenseMoney(amountReceived, currencyCode)}</p>
      <p className="text-sm text-slate-600">
        Customer balance <strong className="tabular-nums">{formatExpenseMoney(customerBalance, currencyCode)}</strong>
      </p>
    </div>
  );
}
