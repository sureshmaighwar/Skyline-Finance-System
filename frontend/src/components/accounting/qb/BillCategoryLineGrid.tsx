import type { BillCategoryLine } from "../../../lib/accountingDocs";
import type { ExpenseTaxMode } from "../../../lib/expenses";
import { QbChartAccountSelect } from "../../bank/QbChartAccountSelect";
import { formatNameSelection, parseNameSelection } from "./QbNameSelect";
import { QbBillCustomerProjectSelect } from "./QbBillCustomerProjectSelect";
import { QbTaxModeSelect } from "./QbTaxModeSelect";
import { QbEditableLineTable } from "./QbEditableLineTable";
import { QbTaxSelect } from "./QbTaxSelect";
import { QbAmountInput, QbLineActions } from "../../expenses/qb/QbShell";

type BillCategoryLineGridProps = {
  lines: BillCategoryLine[];
  currencyCode: string;
  amountsAre: ExpenseTaxMode;
  onAmountsAreChange: (mode: ExpenseTaxMode) => void;
  taxDisabled?: boolean;
  showHeader?: boolean;
  onUpdateLine: (index: number, patch: Partial<BillCategoryLine>) => void;
  onAddLine: () => void;
  onCopyLine: (index: number) => void;
  onRemoveLine: (index: number) => void;
};

function BillCategoryLineFields({
  line,
  index,
  currencyCode,
  taxDisabled,
  onUpdateLine,
  onCopyLine,
  onRemoveLine,
  layout,
}: {
  line: BillCategoryLine;
  index: number;
  currencyCode: string;
  taxDisabled: boolean;
  onUpdateLine: (index: number, patch: Partial<BillCategoryLine>) => void;
  onCopyLine: (index: number) => void;
  onRemoveLine: (index: number) => void;
  layout: "table" | "card";
}) {
  const inputClass = "qb-input w-full min-w-0 rounded border border-[var(--qb-border)] px-2 py-1.5";

  const categoryField = (
    <QbChartAccountSelect
      label={layout === "card" ? undefined : ""}
      value={line.chart_account_id ? String(line.chart_account_id) : line.category_id ? String(line.category_id) : ""}
      pickerContext="bill_line"
      onChange={(v) =>
        onUpdateLine(index, {
          chart_account_id: v ? Number(v) : null,
          category_id: null,
        })
      }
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

  const amountField = (
    <QbAmountInput value={line.amount} currencyCode={currencyCode} onChange={(v) => onUpdateLine(index, { amount: v })} />
  );

  const taxField = (
    <QbTaxSelect
      label={layout === "card" ? "Tax" : ""}
      value={line.tax_rate_id ? String(line.tax_rate_id) : ""}
      onChange={(v) => onUpdateLine(index, { tax_rate_id: v ? Number(v) : null })}
      disabled={taxDisabled}
      showManageLink={layout === "card"}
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
      label={layout === "card" ? undefined : ""}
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
        <td className="min-w-[260px] px-2 py-2">{categoryField}</td>
        <td className="px-2 py-2">{descriptionField}</td>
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
        <label className="mb-1 block text-xs font-medium text-slate-600">Category</label>
        {categoryField}
      </div>
      <div>
        <label className="mb-1 block text-xs font-medium text-slate-600">Description</label>
        {descriptionField}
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

export function BillCategoryLineGrid({
  lines,
  currencyCode,
  amountsAre,
  onAmountsAreChange,
  taxDisabled = false,
  showHeader = true,
  onUpdateLine,
  onAddLine,
  onCopyLine,
  onRemoveLine,
}: BillCategoryLineGridProps) {
  return (
    <div className="min-w-0">
      {showHeader ? (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2 border-b border-[var(--qb-border)] pb-3">
          <h3 className="text-sm font-semibold text-slate-800">Category details</h3>
          <QbTaxModeSelect
            value={amountsAre}
            onChange={onAmountsAreChange}
          />
        </div>
      ) : null}

      <div className="qb-line-grid-desktop">
        <QbEditableLineTable
          title=""
          columns={[
            "Category",
            "Description",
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
              <BillCategoryLineFields
                line={line}
                index={index}
                currencyCode={currencyCode}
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
            <BillCategoryLineFields
              line={line}
              index={index}
              currencyCode={currencyCode}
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
          Add line
        </button>
      </div>
    </div>
  );
}
