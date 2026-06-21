import { type ExpenseDetail, type ExpenseLine } from "../../lib/expenses";
import { QbChartAccountSelect } from "../bank/QbChartAccountSelect";
import { QbTaxModeSelect } from "../accounting/qb/QbTaxModeSelect";
import { formatNameSelection, parseNameSelection, QbNameSelect } from "../accounting/qb/QbNameSelect";
import {
  QbAmountInput,
  QbLineActions,
  QbSearchableSelect,
  type QbSelectOption,
} from "./qb/QbShell";

type ExpenseLineGridProps = {
  lines: ExpenseLine[];
  currencyCode: string;
  taxMode: ExpenseDetail["tax_mode"];
  onTaxModeChange: (mode: ExpenseDetail["tax_mode"]) => void;
  taxOptions: QbSelectOption[];
  categoryOptions?: QbSelectOption[];
  categoryOptionsLoading?: boolean;
  categoryOptionsError?: boolean;
  onUpdateLine: (index: number, patch: Partial<ExpenseLine>) => void;
  onAddLine: () => void;
  onCopyLine: (index: number) => void;
  onRemoveLine: (index: number) => void;
  onClearLines: () => void;
  categoryLineErrors?: number[];
};

export function ExpenseLineGrid({
  lines,
  currencyCode,
  taxMode,
  onTaxModeChange,
  taxOptions,
  categoryOptions,
  categoryOptionsLoading,
  categoryOptionsError,
  onUpdateLine,
  onAddLine,
  onCopyLine,
  onRemoveLine,
  onClearLines,
  categoryLineErrors = [],
}: ExpenseLineGridProps) {
  const taxDisabled = taxMode === "out_of_scope";

  const accountValue = (line: ExpenseLine) => {
    if (line.chart_account_id) return String(line.chart_account_id);
    if (line.category_id) return String(line.category_id);
    return "";
  };

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2 border-b border-[var(--qb-border)] pb-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-800">Category details</h3>
          <p className="mt-1 max-w-xl text-xs text-slate-500">
            Mark lines as <strong>Billable</strong> when the cost should be recovered from a guest or project room later.
          </p>
        </div>
        <QbTaxModeSelect value={taxMode} onChange={onTaxModeChange} />
      </div>

      <div className="qb-line-grid-desktop -mx-2 hidden overflow-x-auto px-2 lg:block">
        <table className="w-full min-w-[1180px] text-sm">
          <thead className="sticky top-0 z-10 border-b bg-white text-[11px] uppercase text-slate-500">
            <tr>
              <th className="w-10 min-w-[40px] px-2 py-2 text-left">#</th>
              <th className="min-w-[280px] px-2 py-2 text-left">Category</th>
              <th className="min-w-[280px] px-2 py-2 text-left">Description</th>
              <th className="min-w-[130px] px-2 py-2 text-left">Amount ({currencyCode})</th>
              <th className="min-w-[180px] px-2 py-2 text-left">Tax</th>
              <th className="min-w-[72px] px-2 py-2 text-center" title="Recover this cost from a guest/project later">
                Billable
              </th>
              <th className="min-w-[200px] px-2 py-2 text-left">Customer / Project</th>
              <th className="min-w-[72px] px-2 py-2" />
            </tr>
          </thead>
          <tbody>
            {lines.map((line, index) => (
              <tr key={index} className="border-b border-slate-100 align-top">
                <td className="px-2 py-2 pt-3">{index + 1}</td>
                <td className="min-w-[280px] px-2 py-2">
                  <QbChartAccountSelect
                    value={accountValue(line)}
                    pickerContext="expense_line"
                    options={categoryOptions}
                    isLoading={categoryOptionsLoading}
                    isError={categoryOptionsError}
                    onChange={(v) =>
                      onUpdateLine(index, {
                        chart_account_id: v ? Number(v) : null,
                        category_id: v ? Number(v) : null,
                      })
                    }
                    error={categoryLineErrors.includes(index)}
                  />
                </td>
                <td className="px-2 py-2">
                  <input
                    value={line.description}
                    onChange={(e) => onUpdateLine(index, { description: e.target.value })}
                    className="qb-input w-full rounded border border-[var(--qb-border)] px-2 py-1.5"
                  />
                </td>
                <td className="px-2 py-2">
                  <QbAmountInput value={line.amount} currencyCode={currencyCode} onChange={(v) => onUpdateLine(index, { amount: v })} />
                </td>
                <td className="px-2 py-2">
                  <QbSearchableSelect
                    value={line.tax_rate_id ? String(line.tax_rate_id) : ""}
                    options={taxOptions}
                    onChange={(v) => onUpdateLine(index, { tax_rate_id: v ? Number(v) : null })}
                    disabled={taxDisabled}
                    placeholder={taxDisabled ? "N/A" : undefined}
                  />
                </td>
                <td className="px-2 py-2 pt-3 text-center">
                  <input
                    type="checkbox"
                    checked={line.billable}
                    title="Billable — charge back to project/guest later"
                    onChange={(e) => onUpdateLine(index, { billable: e.target.checked })}
                  />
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
          </tbody>
        </table>
      </div>

      <div className="qb-line-grid-mobile space-y-3 lg:hidden">
        {lines.map((line, index) => (
          <div key={index} className="rounded border border-[var(--qb-border)] bg-slate-50/50 p-3">
            <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Line {index + 1}</p>
            <div className="space-y-3">
              <QbChartAccountSelect
                label="Category *"
                value={accountValue(line)}
                pickerContext="expense_line"
                options={categoryOptions}
                isLoading={categoryOptionsLoading}
                isError={categoryOptionsError}
                onChange={(v) =>
                  onUpdateLine(index, {
                    chart_account_id: v ? Number(v) : null,
                    category_id: v ? Number(v) : null,
                  })
                }
                error={categoryLineErrors.includes(index)}
              />
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">Description</label>
                <input
                  value={line.description}
                  onChange={(e) => onUpdateLine(index, { description: e.target.value })}
                  className="qb-input w-full rounded border border-[var(--qb-border)] px-2 py-1.5 text-sm"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-600">Amount ({currencyCode})</label>
                  <QbAmountInput value={line.amount} currencyCode={currencyCode} onChange={(v) => onUpdateLine(index, { amount: v })} />
                </div>
                <QbSearchableSelect
                  label="Tax"
                  value={line.tax_rate_id ? String(line.tax_rate_id) : ""}
                  options={taxOptions}
                  onChange={(v) => onUpdateLine(index, { tax_rate_id: v ? Number(v) : null })}
                  disabled={taxDisabled}
                  placeholder={taxDisabled ? "N/A" : undefined}
                />
              </div>
              <div className="space-y-3">
                <label className="flex items-center gap-2 text-sm text-slate-700">
                  <input type="checkbox" checked={line.billable} onChange={(e) => onUpdateLine(index, { billable: e.target.checked })} />
                  Billable
                </label>
                <QbNameSelect
                  label="Customer / Project"
                  value={formatNameSelection(line.customer_id, line.project_id)}
                  onChange={(v) => {
                    const parsed = parseNameSelection(v);
                    onUpdateLine(index, {
                      customer_id: parsed.customer_id,
                      project_id: parsed.project_id,
                    });
                  }}
                />
              </div>
              <div className="flex justify-end border-t border-slate-200 pt-2">
                <QbLineActions onCopy={() => onCopyLine(index)} onDelete={() => onRemoveLine(index)} />
              </div>
            </div>
          </div>
        ))}
      </div>

      <div className="mt-3 flex flex-wrap gap-3">
        <button type="button" onClick={onAddLine} className="rounded border border-[var(--qb-border)] px-3 py-1.5 text-sm hover:bg-slate-50">
          Add lines
        </button>
        <button type="button" onClick={onClearLines} className="rounded border border-[var(--qb-border)] px-3 py-1.5 text-sm hover:bg-slate-50">
          Clear all lines
        </button>
      </div>
    </div>
  );
}
