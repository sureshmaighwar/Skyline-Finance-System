import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import api from "../../../api";
import { apiData } from "../../../envelope";
import { QbSearchableSelect, type QbSelectOption } from "../../expenses/qb/QbShell";

type QbTaxSelectProps = {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  placeholder?: string;
  showManageLink?: boolean;
};

export function QbTaxSelect({ label = "Tax", value, onChange, disabled, placeholder, showManageLink = true }: QbTaxSelectProps) {
  const query = useQuery({
    queryKey: ["expense-tax-rates", "active"],
    queryFn: async () =>
      apiData<{ id: number; name: string; rate_percent: string }[]>(
        await api.get("/api/expenses/tax-rates/?is_active=true"),
      ),
    staleTime: 60_000,
  });

  const options: QbSelectOption[] = (query.data ?? []).map((t) => ({
    value: String(t.id),
    label: `${t.name} (${t.rate_percent}%)`,
  }));

  return (
    <div>
      {label || showManageLink ? (
      <div className="mb-1 flex items-center justify-between gap-2">
        {label ? <span className="text-xs font-medium text-slate-600">{label}</span> : null}
        {showManageLink ? (
          <Link to="/dashboard/accounting-team/dropdown-setup" className="qb-link text-xs">
            Manage rates
          </Link>
        ) : null}
      </div>
      ) : null}
      <QbSearchableSelect
        value={value}
        options={options}
        onChange={onChange}
        disabled={disabled}
        placeholder={placeholder ?? (disabled ? "N/A" : "Select tax…")}
        isLoading={query.isLoading}
        isError={query.isError}
        emptyMessage="No tax rates — add in Dropdown Setup"
      />
    </div>
  );
}
