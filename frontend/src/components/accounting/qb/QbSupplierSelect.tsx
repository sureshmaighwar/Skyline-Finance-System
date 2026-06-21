import { useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { fetchSupplierDropdown } from "../../../lib/accountingDocs";
import { formatAccountingMoney } from "../../../lib/utils";
import { QbSearchableSelect, type QbSelectOption } from "../../expenses/qb/QbShell";

type QbSupplierSelectProps = {
  label?: string;
  placeholder?: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  error?: boolean;
  onAddNew?: () => void;
  hideLabel?: boolean;
};

export function QbSupplierSelect({
  label = "Supplier",
  placeholder = "Select supplier…",
  value,
  onChange,
  disabled,
  error,
  onAddNew,
  hideLabel = false,
}: QbSupplierSelectProps) {
  const navigate = useNavigate();

  const query = useQuery({
    queryKey: ["suppliers-dropdown"],
    queryFn: fetchSupplierDropdown,
    staleTime: 30_000,
  });

  const options: QbSelectOption[] = useMemo(() => {
    const sorted = [...(query.data ?? [])].sort((a, b) =>
      a.display_name.localeCompare(b.display_name, undefined, { sensitivity: "base" }),
    );
    return sorted.map((s) => {
      const code = s.currency_code || "EGP";
      const balance = s.open_balance ?? "0";
      const balanceLabel = formatAccountingMoney(balance, code);
      return {
        value: String(s.id),
        label: s.display_name,
        subLabel: `${code} · Open ${balanceLabel}`,
        kind: "account" as const,
      };
    });
  }, [query.data]);

  return (
    <QbSearchableSelect
      label={hideLabel ? undefined : label}
      value={value}
      options={options}
      onChange={onChange}
      disabled={disabled}
      error={error}
      isLoading={query.isLoading}
      isError={query.isError}
      placeholder={placeholder}
      emptyMessage="No suppliers match your search."
      panelMinWidth={420}
      searchHint={`Type to search… (${options.length} suppliers)`}
      onAddNew={onAddNew ?? (() => navigate("/dashboard/accounting-team/suppliers/new"))}
      addNewLabel="+ Add new supplier"
    />
  );
}
