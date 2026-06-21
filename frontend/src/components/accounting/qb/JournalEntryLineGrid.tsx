import type { JournalEntryLine } from "../../../lib/accountingDocs";
import { sumJournalLines } from "../../../lib/accountingDocs";
import type { ExpenseTaxMode } from "../../../lib/expenses";
import { QbAccountSelect } from "./QbAccountSelect";
import { QbEditableLineTable } from "./QbEditableLineTable";
import { QbNameSelect, parseNameSelection } from "./QbNameSelect";
import { QbTaxModeSelect } from "./QbTaxModeSelect";
import { QbTaxSelect } from "./QbTaxSelect";
import { QbAmountInput, QbLineActions } from "../../expenses/qb/QbShell";

type JournalEntryLineGridProps = {
  lines: JournalEntryLine[];
  currencyCode: string;
  taxMode: ExpenseTaxMode;
  onTaxModeChange: (mode: ExpenseTaxMode) => void;
  onUpdateLine: (index: number, patch: Partial<JournalEntryLine>) => void;
  onAddLine: () => void;
  onCopyLine: (index: number) => void;
  onRemoveLine: (index: number) => void;
  readOnly?: boolean;
};

export function JournalEntryLineGrid({
  lines,
  currencyCode,
  taxMode,
  onTaxModeChange,
  onUpdateLine,
  onAddLine,
  onCopyLine,
  onRemoveLine,
  readOnly,
}: JournalEntryLineGridProps) {
  const totals = sumJournalLines(lines);
  const balanced = totals.debit === totals.credit && totals.debit > 0;
  const taxDisabled = taxMode === "out_of_scope" || readOnly;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2 border-b border-[var(--qb-border)] pb-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-800">Journal lines</h3>
          <p className="mt-1 max-w-xl text-xs text-slate-500">
            Debits must equal credits. Tax summary below is informational and does not change journal balance.
          </p>
        </div>
        {!readOnly ? (
          <QbTaxModeSelect value={taxMode} onChange={onTaxModeChange} />
        ) : null}
      </div>
      <QbEditableLineTable
        title=""
        columns={["Account", "Debits", "Credits", "Description", "Name", "Tax"]}
        onAddLine={readOnly ? undefined : onAddLine}
        footer={
        <tr>
          <td colSpan={2} className="px-2 py-2 text-right text-xs uppercase text-slate-500">
            Totals
          </td>
          <td className="px-2 py-2 text-right tabular-nums">{totals.debit.toFixed(2)}</td>
          <td className="px-2 py-2 text-right tabular-nums">{totals.credit.toFixed(2)}</td>
          <td colSpan={3} className={`px-2 py-2 text-xs ${balanced ? "text-emerald-700" : "text-rose-600"}`}>
            {balanced ? "Balanced" : `Out of balance by ${Math.abs(totals.debit - totals.credit).toFixed(2)}`}
          </td>
        </tr>
      }
    >
      {lines.map((line, index) => (
        <tr key={index} className="border-b border-slate-100 align-top">
          <td className="px-2 py-2 pt-3">{index + 1}</td>
          <td className="min-w-[280px] px-2 py-2">
            <QbAccountSelect
              value={line.bank_account_id ? String(line.bank_account_id) : ""}
              pickerContext="journal_line"
              onChange={(v) => onUpdateLine(index, { bank_account_id: v ? Number(v) : null })}
              disabled={readOnly}
            />
          </td>
          <td className="px-2 py-2">
            <QbAmountInput
              value={line.debit}
              currencyCode={currencyCode}
              onChange={(v) => onUpdateLine(index, { debit: v, credit: v && Number(v) > 0 ? "0" : line.credit })}
              disabled={readOnly}
            />
          </td>
          <td className="px-2 py-2">
            <QbAmountInput
              value={line.credit}
              currencyCode={currencyCode}
              onChange={(v) => onUpdateLine(index, { credit: v, debit: v && Number(v) > 0 ? "0" : line.debit })}
              disabled={readOnly}
            />
          </td>
          <td className="px-2 py-2">
            <input
              value={line.description}
              onChange={(e) => onUpdateLine(index, { description: e.target.value })}
              disabled={readOnly}
              dir="auto"
              className="qb-input w-full rounded border border-[var(--qb-border)] px-2 py-1.5"
            />
          </td>
          <td className="px-2 py-2">
            <QbNameSelect
              value={
                line.project_id
                  ? `p:${line.project_id}`
                  : line.customer_id
                    ? `c:${line.customer_id}`
                    : ""
              }
              onChange={(v) => {
                const parsed = parseNameSelection(v);
                onUpdateLine(index, { customer_id: parsed.customer_id, project_id: parsed.project_id });
              }}
              disabled={readOnly}
            />
          </td>
          <td className="px-2 py-2">
            <QbTaxSelect
              value={line.tax_rate_id ? String(line.tax_rate_id) : ""}
              onChange={(v) => onUpdateLine(index, { tax_rate_id: v ? Number(v) : null })}
              disabled={taxDisabled}
            />
          </td>
          <td className="px-2 py-2 pt-2">
            {!readOnly ? <QbLineActions onCopy={() => onCopyLine(index)} onDelete={() => onRemoveLine(index)} /> : null}
          </td>
        </tr>
      ))}
      </QbEditableLineTable>
    </div>
  );
}
