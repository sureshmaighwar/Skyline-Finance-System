import { useQuery } from "@tanstack/react-query";

import api from "../../../api";
import { apiData } from "../../../envelope";
import type { BillItemLine } from "../../../lib/accountingDocs";
import { QbEditableLineTable } from "./QbEditableLineTable";
import { formatNameSelection, parseNameSelection, QbNameSelect } from "./QbNameSelect";
import { QbTaxSelect } from "./QbTaxSelect";
import { QbAmountInput, QbLineActions, QbSearchableSelect } from "../../expenses/qb/QbShell";

type BillItemLineGridProps = {
  lines: BillItemLine[];
  currencyCode: string;
  taxDisabled?: boolean;
  onUpdateLine: (index: number, patch: Partial<BillItemLine>) => void;
  onAddLine: () => void;
  onCopyLine: (index: number) => void;
  onRemoveLine: (index: number) => void;
};

export function BillItemLineGrid({
  lines,
  currencyCode,
  taxDisabled,
  onUpdateLine,
  onAddLine,
  onCopyLine,
  onRemoveLine,
}: BillItemLineGridProps) {
  const productsQuery = useQuery({
    queryKey: ["bank-products"],
    queryFn: async () => apiData<{ id: number; name: string }[]>(await api.get("/api/bank-register/product-services/?is_active=true")),
  });

  const productOptions = (productsQuery.data ?? []).map((p) => ({ value: String(p.id), label: p.name }));

  return (
    <QbEditableLineTable
      title="Item details"
      columns={["Product/Service", "Description", "Qty", "Rate", "Amount", "Tax", "Billable", "Customer/Project"]}
      onAddLine={onAddLine}
    >
      {lines.map((line, index) => (
        <tr key={index} className="border-b border-slate-100 align-top">
          <td className="px-2 py-2 pt-3">{index + 1}</td>
          <td className="px-2 py-2">
            <QbSearchableSelect
              value={line.product_service_id ? String(line.product_service_id) : ""}
              options={productOptions}
              onChange={(v) => onUpdateLine(index, { product_service_id: v ? Number(v) : null })}
            />
          </td>
          <td className="px-2 py-2">
            <input
              value={line.description}
              onChange={(e) => onUpdateLine(index, { description: e.target.value })}
              dir="auto"
              className="qb-input w-full rounded border border-[var(--qb-border)] px-2 py-1.5"
            />
          </td>
          <td className="px-2 py-2">
            <input
              type="number"
              step="0.01"
              value={line.qty}
              onChange={(e) => {
                const qty = e.target.value;
                const rate = Number.parseFloat(line.rate) || 0;
                const amount = (Number.parseFloat(qty) || 0) * rate;
                onUpdateLine(index, { qty, amount: amount.toFixed(2) });
              }}
              className="qb-input w-full rounded border border-[var(--qb-border)] px-2 py-1.5 text-right"
            />
          </td>
          <td className="px-2 py-2">
            <QbAmountInput
              value={line.rate}
              currencyCode={currencyCode}
              onChange={(v) => {
                const rate = v;
                const qty = Number.parseFloat(line.qty) || 0;
                onUpdateLine(index, { rate, amount: (qty * (Number.parseFloat(rate) || 0)).toFixed(2) });
              }}
            />
          </td>
          <td className="px-2 py-2">
            <QbAmountInput value={line.amount} currencyCode={currencyCode} onChange={(v) => onUpdateLine(index, { amount: v })} />
          </td>
          <td className="px-2 py-2">
            <QbTaxSelect
              value={line.tax_rate_id ? String(line.tax_rate_id) : ""}
              onChange={(v) => onUpdateLine(index, { tax_rate_id: v ? Number(v) : null })}
              disabled={taxDisabled}
            />
          </td>
          <td className="px-2 py-2 pt-3 text-center">
            <input type="checkbox" checked={line.billable} onChange={(e) => onUpdateLine(index, { billable: e.target.checked })} />
          </td>
          <td className="px-2 py-2">
            <QbNameSelect
              value={formatNameSelection(line.customer_id, line.project_id)}
              onChange={(v) => {
                const parsed = parseNameSelection(v);
                onUpdateLine(index, {
                  customer_id: parsed.customer_id,
                  project_id: parsed.project_id,
                });
              }}
            />
          </td>
          <td className="px-2 py-2 pt-2">
            <QbLineActions onCopy={() => onCopyLine(index)} onDelete={() => onRemoveLine(index)} />
          </td>
        </tr>
      ))}
    </QbEditableLineTable>
  );
}
