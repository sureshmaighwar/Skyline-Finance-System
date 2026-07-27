import { useQuery } from "@tanstack/react-query";

import api from "../../../api";
import { apiData } from "../../../envelope";
import type { InvoiceLine } from "../../../lib/invoices";
import { QbTaxSelect } from "./QbTaxSelect";
import { QbEditableLineTable } from "./QbEditableLineTable";
import { QbTaxModeSelect } from "./QbTaxModeSelect";
import { QbAmountInput, QbDatePicker, QbLineActions, QbSearchableSelect } from "../../expenses/qb/QbShell";
import { parseAmount, type ExpenseTaxMode } from "../../../lib/expenses";

type InvoiceLineGridProps = {
  lines: InvoiceLine[];
  currencyCode: string;
  amountsAre: ExpenseTaxMode;
  onAmountsAreChange: (mode: ExpenseTaxMode) => void;
  showServiceDate?: boolean;
  showProductService?: boolean;
  onUpdateLine: (index: number, patch: Partial<InvoiceLine>) => void;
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

function InvoiceLineFields({
  line,
  index,
  currencyCode,
  showServiceDate,
  showProductService,
  productOptions,
  taxDisabled,
  onUpdateLine,
  onCopyLine,
  onRemoveLine,
  layout,
}: {
  line: InvoiceLine;
  index: number;
  currencyCode: string;
  showServiceDate: boolean;
  showProductService: boolean;
  productOptions: { value: string; label: string }[];
  taxDisabled: boolean;
  onUpdateLine: (index: number, patch: Partial<InvoiceLine>) => void;
  onCopyLine: (index: number) => void;
  onRemoveLine: (index: number) => void;
  layout: "table" | "card";
}) {
  const cellClass = layout === "table" ? "px-2 py-2" : "";
  const inputClass = "qb-input w-full min-w-0 rounded border border-[var(--qb-border)] px-2 py-1.5";

  const serviceDateField = showServiceDate ? (
    layout === "table" ? (
      <td className={cellClass}>
        <QbDatePicker value={line.service_date ?? ""} onChange={(v) => onUpdateLine(index, { service_date: v || null })} />
      </td>
    ) : (
      <QbDatePicker label="Service date" value={line.service_date ?? ""} onChange={(v) => onUpdateLine(index, { service_date: v || null })} />
    )
  ) : null;

  const productField = showProductService ? (
    layout === "table" ? (
      <td className={cellClass}>
        <QbSearchableSelect
          value={line.product_service_id ? String(line.product_service_id) : ""}
          options={productOptions}
          placeholder="Select a product"
          onChange={(v) => onUpdateLine(index, { product_service_id: v ? Number(v) : null })}
        />
      </td>
    ) : (
      <QbSearchableSelect
        label="Product/service"
        value={line.product_service_id ? String(line.product_service_id) : ""}
        options={productOptions}
        placeholder="Select a product"
        onChange={(v) => onUpdateLine(index, { product_service_id: v ? Number(v) : null })}
      />
    )
  ) : null;

  const descriptionField =
    layout === "table" ? (
      <td className={cellClass}>
        <input
          value={line.description}
          onChange={(e) => onUpdateLine(index, { description: e.target.value })}
          dir="auto"
          className={inputClass}
        />
      </td>
    ) : (
      <div>
        <label className="mb-1 block text-xs font-medium text-slate-600">Description</label>
        <input
          value={line.description}
          onChange={(e) => onUpdateLine(index, { description: e.target.value })}
          dir="auto"
          className={inputClass}
        />
      </div>
    );

  const qtyField =
    layout === "table" ? (
      <td className={cellClass}>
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
      </td>
    ) : (
      <div>
        <label className="mb-1 block text-xs font-medium text-slate-600">Qty</label>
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
      </div>
    );

  const rateField =
    layout === "table" ? (
      <td className={cellClass}>
        <QbAmountInput
          value={line.rate}
          currencyCode={currencyCode}
          onChange={(v) => {
            const rate = v;
            onUpdateLine(index, { rate, amount: calculatedLineAmount(line.qty, rate) });
          }}
        />
      </td>
    ) : (
      <div>
        <label className="mb-1 block text-xs font-medium text-slate-600">Rate ({currencyCode})</label>
        <QbAmountInput
          value={line.rate}
          currencyCode={currencyCode}
          onChange={(v) => {
            const rate = v;
            onUpdateLine(index, { rate, amount: calculatedLineAmount(line.qty, rate) });
          }}
        />
      </div>
    );

  const amountField =
    layout === "table" ? (
      <td className={cellClass}>
        <QbAmountInput
          value={line.amount}
          currencyCode={currencyCode}
          onChange={(amount) => {
            const rate = rateFromAmount(line.qty, amount);
            onUpdateLine(index, rate === undefined ? { amount } : { amount, rate });
          }}
        />
      </td>
    ) : (
      <div>
        <label className="mb-1 block text-xs font-medium text-slate-600">Amount ({currencyCode})</label>
        <QbAmountInput
          value={line.amount}
          currencyCode={currencyCode}
          onChange={(amount) => {
            const rate = rateFromAmount(line.qty, amount);
            onUpdateLine(index, rate === undefined ? { amount } : { amount, rate });
          }}
        />
      </div>
    );

  const taxField =
    layout === "table" ? (
      <td className={cellClass}>
        <QbTaxSelect
          label=""
          value={line.tax_rate_id ? String(line.tax_rate_id) : ""}
          onChange={(v) => onUpdateLine(index, { tax_rate_id: v ? Number(v) : null })}
          disabled={taxDisabled}
        />
      </td>
    ) : (
      <QbTaxSelect
        label="Tax"
        value={line.tax_rate_id ? String(line.tax_rate_id) : ""}
        onChange={(v) => onUpdateLine(index, { tax_rate_id: v ? Number(v) : null })}
        disabled={taxDisabled}
      />
    );

  const actionsField =
    layout === "table" ? (
      <td className="px-2 py-2 pt-3">
        <QbLineActions onCopy={() => onCopyLine(index)} onDelete={() => onRemoveLine(index)} />
      </td>
    ) : (
      <div className="flex justify-end border-t border-slate-200 pt-2">
        <QbLineActions onCopy={() => onCopyLine(index)} onDelete={() => onRemoveLine(index)} />
      </div>
    );

  if (layout === "table") {
    return (
      <>
        {serviceDateField}
        {productField}
        {descriptionField}
        {qtyField}
        {rateField}
        {amountField}
        {taxField}
        {actionsField}
      </>
    );
  }

  return (
    <div className="space-y-3">
      {serviceDateField}
      {productField}
      {descriptionField}
      <div className="grid grid-cols-2 gap-3">
        {qtyField}
        {rateField}
      </div>
      <div className="grid grid-cols-2 gap-3">
        {amountField}
        {taxField}
      </div>
      {actionsField}
    </div>
  );
}

export function InvoiceLineGrid({
  lines,
  currencyCode,
  amountsAre,
  onAmountsAreChange,
  showServiceDate = true,
  showProductService = true,
  onUpdateLine,
  onAddLine,
  onCopyLine,
  onRemoveLine,
}: InvoiceLineGridProps) {
  const productsQuery = useQuery({
    queryKey: ["bank-products"],
    queryFn: async () => apiData<{ id: number; name: string }[]>(await api.get("/api/bank-register/product-services/?is_active=true")),
    staleTime: 30_000,
  });
  const productOptions = (productsQuery.data ?? []).map((p) => ({ value: String(p.id), label: p.name }));
  const taxDisabled = amountsAre === "out_of_scope";
  const columns = [
    ...(showServiceDate ? ["Service date"] : []),
    ...(showProductService ? ["Product/service"] : []),
    "Description",
    "Qty",
    "Rate",
    "Amount",
    "Tax",
  ];

  return (
    <div className="min-w-0">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <h3 className="qb-invoice-section-title mb-0 border-0 pb-0">Product or service</h3>
        <QbTaxModeSelect value={amountsAre} onChange={onAmountsAreChange} />
      </div>

      <div className="qb-line-grid-desktop">
        <QbEditableLineTable title="" columns={columns} onAddLine={onAddLine} addLabel="Add product or service">
          {lines.map((line, index) => (
            <tr key={index} className="border-b border-slate-100 align-top">
              <td className="px-2 py-2 pt-3">{index + 1}</td>
              <InvoiceLineFields
                line={line}
                index={index}
                currencyCode={currencyCode}
                showServiceDate={showServiceDate}
                showProductService={showProductService}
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
            <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Line {index + 1}</p>
            <InvoiceLineFields
              line={line}
              index={index}
              currencyCode={currencyCode}
              showServiceDate={showServiceDate}
              showProductService={showProductService}
              productOptions={productOptions}
              taxDisabled={taxDisabled}
              onUpdateLine={onUpdateLine}
              onCopyLine={onCopyLine}
              onRemoveLine={onRemoveLine}
              layout="card"
            />
          </div>
        ))}
        <button type="button" onClick={onAddLine} className="w-full rounded border border-[var(--qb-border)] px-3 py-2 text-sm hover:bg-slate-50 sm:w-auto">
          Add product or service
        </button>
      </div>
    </div>
  );
}
