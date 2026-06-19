import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { fetchSupplierDropdown } from "../../../lib/accountingDocs";
import { formatAccountingMoney } from "../../../lib/utils";
import { QbSearchableSelect, type QbSelectOption } from "../../expenses/qb/QbShell";

type QbSupplierSelectProps = {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  error?: boolean;
  onAddNew?: () => void;
};

export function QbSupplierSelect({
  label = "Supplier",
  value,
  onChange,
  disabled,
  error,
  onAddNew,
}: QbSupplierSelectProps) {
  const navigate = useNavigate();

  const query = useQuery({
    queryKey: ["suppliers-dropdown"],
    queryFn: fetchSupplierDropdown,
    staleTime: 30_000,
  });

  const options: QbSelectOption[] = (query.data ?? []).map((s) => {
    const code = s.currency_code || "EGP";
    const balance = s.open_balance ?? "0";
    const balanceLabel = formatAccountingMoney(balance, code);
    return {
      value: String(s.id),
      label: s.display_name,
      subLabel: `${code} · Open ${balanceLabel}`,
    };
  });

  return (
    <QbSearchableSelect
      label={label}
      value={value}
      options={options}
      onChange={onChange}
      disabled={disabled}
      error={error}
      isLoading={query.isLoading}
      isError={query.isError}
      placeholder="Select supplier…"
      emptyMessage="No suppliers match your search."
      panelMinWidth={420}
      onAddNew={onAddNew ?? (() => navigate("/dashboard/accounting-team/suppliers/new"))}
      addNewLabel="+ Add new supplier"
    />
  );
}
