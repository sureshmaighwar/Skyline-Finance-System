import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { fetchSupplierDropdown } from "../../../lib/accountingDocs";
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

  const options: QbSelectOption[] = (query.data ?? []).map((s) => ({
    value: String(s.id),
    label: `${s.display_name} - ${s.currency_code}`,
    subLabel: "Supplier",
  }));

  return (
    <QbSearchableSelect
      label={label}
      value={value}
      options={options}
      onChange={onChange}
      disabled={disabled}
      error={error}
      placeholder="Select supplier…"
      onAddNew={onAddNew ?? (() => navigate("/dashboard/accounting-team/suppliers/new"))}
      addNewLabel="+ Add new"
    />
  );
}
