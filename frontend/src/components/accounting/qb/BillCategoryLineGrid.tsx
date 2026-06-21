import type { BillCategoryLine } from "../../../lib/accountingDocs";
import { QbChartAccountSelect } from "../../bank/QbChartAccountSelect";
import { formatNameSelection, parseNameSelection, QbNameSelect } from "./QbNameSelect";
import { QbTaxModeSelect } from "./QbTaxModeSelect";
import { QbEditableLineTable } from "./QbEditableLineTable";
import { QbTaxSelect } from "./QbTaxSelect";
import { QbAmountInput, QbLineActions } from "../../expenses/qb/QbShell";

type BillCategoryLineGridProps = {
  lines: BillCategoryLine[];
  currencyCode: string;
  amountsAre: "exclusive" | "inclusive";
  onAmountsAreChange: (mode: "exclusive" | "inclusive") => void;
  taxDisabled?: boolean;
  onUpdateLine: (index: number, patch: Partial<BillCategoryLine>) => void;
  onAddLine: () => void;
  onCopyLine: (index: number) => void;
  onRemoveLine: (index: number) => void;
};

export function BillCategoryLineGrid({
  lines,
  currencyCode,
  amountsAre,
  onAmountsAreChange,
  taxDisabled,
  onUpdateLine,
  onAddLine,
  onCopyLine,
  onRemoveLine,
}: BillCategoryLineGridProps) {
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2 border-b border-[var(--qb-border)] pb-3">
        <h3 className="text-sm font-semibold text-slate-800">Category details</h3>
        <QbTaxModeSelect
          value={amountsAre}
          onChange={(mode) => {
            if (mode === "exclusive" || mode === "inclusive") onAmountsAreChange(mode);
          }}
          modes={["exclusive", "inclusive"]}
        />
      </div>
      <QbEditableLineTable
        title=""
        columns={["Category", "Description", "Amount", "Tax", "Billable", "Customer/Project"]}
        onAddLine={onAddLine}
      >
      {lines.map((line, index) => (
        <tr key={index} className="border-b border-slate-100 align-top">
          <td className="px-2 py-2 pt-3">{index + 1}</td>
          <td className="min-w-[280px] px-2 py-2">
            <QbChartAccountSelect
              value={line.chart_account_id ? String(line.chart_account_id) : line.category_id ? String(line.category_id) : ""}
              pickerContext="bill_line"
              onChange={(v) =>
                onUpdateLine(index, {
                  chart_account_id: v ? Number(v) : null,
                  category_id: null,
                })
              }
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
    </div>
  );
}
