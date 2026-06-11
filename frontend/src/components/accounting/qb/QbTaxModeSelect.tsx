import { Link } from "react-router-dom";

import { TAX_MODE_HELP, TAX_MODE_LABELS, type ExpenseTaxMode } from "../../../lib/expenses";

type QbTaxModeSelectProps = {
  value: ExpenseTaxMode;
  onChange: (mode: ExpenseTaxMode) => void;
  modes?: ExpenseTaxMode[];
  showManageLink?: boolean;
  className?: string;
};

const DEFAULT_MODES: ExpenseTaxMode[] = ["exclusive", "inclusive", "out_of_scope"];

export function QbTaxModeSelect({
  value,
  onChange,
  modes = DEFAULT_MODES,
  showManageLink = true,
  className = "",
}: QbTaxModeSelectProps) {
  return (
    <div className={`flex min-w-[240px] flex-col items-end gap-1 ${className}`}>
      <div className="flex flex-wrap items-center gap-3">
        {showManageLink ? (
          <Link to="/dashboard/accounting-team/dropdown-setup" className="qb-link text-xs">
            Manage tax rates
          </Link>
        ) : null}
        <select
          value={value}
          onChange={(e) => onChange(e.target.value as ExpenseTaxMode)}
          className="rounded border border-[var(--qb-border)] px-3 py-1.5 text-sm"
        >
          {modes.map((mode) => (
            <option key={mode} value={mode}>
              {TAX_MODE_LABELS[mode]}
            </option>
          ))}
        </select>
      </div>
      <p className="text-right text-xs text-slate-500">{TAX_MODE_HELP[value]}</p>
    </div>
  );
}
