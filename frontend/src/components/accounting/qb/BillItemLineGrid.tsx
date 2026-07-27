import { useQuery } from "@tanstack/react-query";

import api from "../../../api";
import { apiData } from "../../../envelope";
import type { BillItemLine } from "../../../lib/accountingDocs";
import { parseAmount } from "../../../lib/expenses";
import { QbEditableLineTable } from "./QbEditableLineTable";
import { formatNameSelection, parseNameSelection } from "./QbNameSelect";
import { QbBillCustomerProjectSelect } from "./QbBillCustomerProjectSelect";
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

function calculatedLineAmount(qty: string, rate: string): string {
  return (parseAmount(qty || "1") * parseAmount(rate)).toFixed(2);
}

function rateFromAmount(qty: string, amount: string): string | undefined {
  const qtyValue = parseAmount(qty || "1");
  if (qtyValue <= 0) return undefined;
  return (parseAmount(amount) / qtyValue).toFixed(2);
}

function BillItemLineFields({
  line,
  index,
  currencyCode,
  productOptions,
  taxDisabled,
  onUpdateLine,
  onCopyLine,
  onRemoveLine,
  layout,
}: {
  line: BillItemLine;
  index: number;
  currencyCode: string;
  productOptions: { value: string; label: string }[];
  taxDisabled: boolean;
  onUpdateLine: (index: number, patch: Partial<BillItemLine>) => void;
  onCopyLine: (index: number) => void;
  onRemoveLine: (index: number) => void;
  layout: "table" | "card";
}) {
  const inputClass = "qb-input w-full min-w-0 rounded border border-[var(--qb-border)] px-2 py-1.5";

  const productField = (
    <QbSearchableSelect
      value={line.product_service_id ? String(line.product_service_id) : ""}
      options={productOptions}
      placeholder="Select a product"
      onChange={(v) => onUpdateLine(index, { product_service_id: v ? Number(v) : null })}
    />
  );

  const descriptionField = (
    <input
      value={line.description}
      onChange={(e) => onUpdateLine(index, { description: e.target.value })}
      dir="auto"
      className={inputClass}
    />
  );

  const qtyField = (
    <input
      type="number"
      step="0.01"
      value={line.qty}
      onChange={(e) => {
        const qty = e.target.value;
        onUpdateLine(index, { qty, amount: calculatedLineAmount(qty, line.rate) });
      }}
      className={`${inputClass} text-right`}
    />
  );

  const rateField = (
    <QbAmountInput
      value={line.rate}
      currencyCode={currencyCode}
      onChange={(v) => {
        const rate = v;
        onUpdateLine(index, { rate, amount: calculatedLineAmount(line.qty, rate) });
      }}
    />
  );

  const amountField = (
    <QbAmountInput
      value={line.amount}
      currencyCode={currencyCode}
      onChange={(amount) => {
        const rate = rateFromAmount(line.qty, amount);
        onUpdateLine(index, rate === undefined ? { amount } : { amount, rate });
      }}
    />
  );

  const taxField = (
    <QbTaxSelect
      label={layout === "card" ? "Tax" : ""}
      value={line.tax_rate_id ? String(line.tax_rate_id) : ""}
      onChange={(v) => onUpdateLine(index, { tax_rate_id: v ? Number(v) : null })}
      disabled={taxDisabled}
    />
  );

  const billableField = (
    <label className="flex items-center gap-2 text-sm text-slate-600">
      <input type="checkbox" checked={line.billable} onChange={(e) => onUpdateLine(index, { billable: e.target.checked })} />
      {layout === "card" ? <span>Billable</span> : null}
    </label>
  );

  const nameField = (
    <QbBillCustomerProjectSelect
      value={formatNameSelection(line.customer_id, line.project_id)}
      onChange={(v) => {
        const parsed = parseNameSelection(v);
        onUpdateLine(index, {
          customer_id: parsed.customer_id,
          project_id: parsed.project_id,
        });
      }}
    />
  );

  if (layout === "table") {
    return (
      <>
        <td className="min-w-[200px] px-2 py-2">{productField}</td>
        <td className="px-2 py-2">{descriptionField}</td>
        <td className="px-2 py-2">{qtyField}</td>
        <td className="px-2 py-2">{rateField}</td>
        <td className="px-2 py-2">{amountField}</td>
        {!taxDisabled ? <td className="px-2 py-2">{taxField}</td> : null}
        <td className="px-2 py-2 pt-3 text-center">{billableField}</td>
        <td className="px-2 py-2">{nameField}</td>
        <td className="px-2 py-2 pt-2">
          <QbLineActions onCopy={() => onCopyLine(index)} onDelete={() => onRemoveLine(index)} />
        </td>
      </>
    );
  }

  return (
    <div className="space-y-3">
      <div>
        <label className="mb-1 block text-xs font-medium text-slate-600">Product/service</label>
        {productField}
      </div>
      <div>
        <label className="mb-1 block text-xs font-medium text-slate-600">Description</label>
        {descriptionField}
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">Qty</label>
          {qtyField}
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">Rate ({currencyCode})</label>
          {rateField}
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">Amount ({currencyCode})</label>
          {amountField}
        </div>
        {!taxDisabled ? taxField : null}
      </div>
      <div>
        <label className="mb-1 block text-xs font-medium text-slate-600">Customer/Project</label>
        {nameField}
      </div>
      <div className="flex items-center justify-between border-t border-slate-200 pt-2">
        {billableField}
        <QbLineActions onCopy={() => onCopyLine(index)} onDelete={() => onRemoveLine(index)} />
      </div>
    </div>
  );
}

export function BillItemLineGrid({
  lines,
  currencyCode,
  taxDisabled = false,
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
    <div className="min-w-0">
      <div className="qb-line-grid-desktop">
        <QbEditableLineTable
          title=""
          columns={[
            "Product/Service",
            "Description",
            "Qty",
            "Rate",
            "Amount",
            ...(!taxDisabled ? ["Tax"] : []),
            "Billable",
            "Customer/Project",
          ]}
          onAddLine={onAddLine}
        >
          {lines.map((line, index) => (
            <tr key={index} className="border-b border-slate-100 align-top">
              <td className="px-2 py-2 pt-3">{index + 1}</td>
              <BillItemLineFields
                line={line}
                index={index}
                currencyCode={currencyCode}
                productOptions={productOptions}
                taxDisabled={taxDisabled}
                onUpdateLine={onUpdateLine}
                onCopyLine={onCopyLine}
                onRemoveLine={onRemoveLine}
                layout="table"
              />
            </tr>
          ))}
        </QbEditableLineTable>
      </div>

      <div className="qb-line-grid-mobile space-y-3">
        {lines.map((line, index) => (
          <div key={index} className="qb-line-card">
            <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Item {index + 1}</p>
            <BillItemLineFields
              line={line}
              index={index}
              currencyCode={currencyCode}
              productOptions={productOptions}
              taxDisabled={taxDisabled}
              onUpdateLine={onUpdateLine}
              onCopyLine={onCopyLine}
              onRemoveLine={onRemoveLine}
              layout="card"
            />
          </div>
        ))}
        <button
          type="button"
          onClick={onAddLine}
          className="w-full rounded border border-[var(--qb-border)] px-3 py-2 text-sm hover:bg-slate-50 sm:w-auto"
        >
          Add item
        </button>
      </div>
    </div>
  );
}
