import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { fetchCustomerDropdown } from "../../lib/accountingDocs";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { QbSearchableSelect, type QbSelectOption } from "../expenses/qb/QbShell";

type Props = {
  label?: string;
  value: number | "";
  onChange: (customerId: number | "") => void;
  disabled?: boolean;
  placeholder?: string;
  onAddNew?: () => void;
};

export function CustomerSearchSelect({
  label = "Customer",
  value,
  onChange,
  disabled,
  placeholder,
  onAddNew,
}: Props) {
  const [search, setSearch] = useState("");
  const debounced = useDebouncedValue(search, 300);

  const query = useQuery({
    queryKey: ["customers-dropdown", debounced],
    queryFn: () => fetchCustomerDropdown(debounced, 50),
    staleTime: 30_000,
  });

  const options: QbSelectOption[] = useMemo(() => {
    return (query.data?.results ?? []).map((c) => {
      const labelText = c.company_name ? `${c.display_name} — ${c.company_name}` : c.display_name;
      return {
        value: String(c.id),
        label: labelText,
        subLabel: c.currency_code ? `Customer · ${c.currency_code}` : "Customer",
      };
    });
  }, [query.data?.results]);

  return (
    <QbSearchableSelect
      label={label}
      value={value ? String(value) : ""}
      options={options}
      onChange={(next) => onChange(next ? Number(next) : "")}
      onAddNew={onAddNew}
      disabled={disabled}
      placeholder={placeholder ?? "Who's the project for?"}
      onSearchChange={setSearch}
      isLoading={query.isFetching}
      isError={query.isError}
      emptyMessage="No customers found"
    />
  );
}
