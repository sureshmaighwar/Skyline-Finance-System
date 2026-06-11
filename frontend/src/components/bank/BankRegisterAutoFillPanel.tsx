import type { PaymentClearanceRow } from "../payment-clearance";
import { buildSplitLineMemo } from "../../lib/splitMemo";
import { formatCurrency } from "../../lib/utils";

type BankRegisterAutoFillPanelProps = {
  row: PaymentClearanceRow;
  lineDate?: string;
  lineAmount?: string | number;
  remainingNights?: number;
  remainingAmountEgp?: string | number;
};

export function BankRegisterAutoFillPanel({
  row,
  lineDate,
  lineAmount,
  remainingNights = 0,
  remainingAmountEgp = 0,
}: BankRegisterAutoFillPanelProps) {
  const serviceDate = lineDate || row.processed_at?.slice(0, 10) || row.check_in?.slice(0, 10) || "";
  const amount = lineAmount ?? row.unsettled_egp ?? row.amount_egp ?? row.converted_amount_egp ?? "";
  const memo = buildSplitLineMemo({
    nightDate: serviceDate,
    roomLabel: row.room_name || "",
    lineAmountEgp: amount,
    remainingNights,
    remainingAmountEgp,
  });

  const fields: { label: string; value: string }[] = [
    { label: "Date", value: serviceDate || "—" },
    { label: "Transaction type", value: row.payment_method || row.transaction_type || "Payment" },
    { label: "Unit", value: row.room_name || "—" },
    { label: "Memo", value: memo },
    { label: "Debit/Credit", value: "Debit" },
    { label: "Amount", value: amount ? `${formatCurrency(Number(amount))} EGP` : "—" },
    { label: "Product/Service", value: row.transaction_type || "—" },
  ];

  return (
    <div className="rounded-lg border border-sky-200 bg-sky-50/50 p-4 text-sm">
      <p className="mb-3 font-semibold text-sky-950">Register auto-fill (11107)</p>
      <dl className="grid gap-2 sm:grid-cols-2">
        {fields.map((f) => (
          <div key={f.label} className={f.label === "Memo" ? "sm:col-span-2" : ""}>
            <dt className="text-xs font-semibold uppercase text-slate-500">{f.label}</dt>
            <dd className="text-slate-800" dir={f.label === "Memo" ? "auto" : undefined}>
              {f.value}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
