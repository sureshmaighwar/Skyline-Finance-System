import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";

import { fetchCustomers } from "../../../lib/accountingDocs";
import { QbSearchableSelect, type QbSelectOption } from "../../expenses/qb/QbShell";

type QbNameSelectProps = {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  placeholder?: string;
};

export function QbNameSelect({ label = "Name", value, onChange, disabled, placeholder }: QbNameSelectProps) {
  const query = useQuery({
    queryKey: ["customers-projects"],
    queryFn: fetchCustomers,
    staleTime: 60_000,
  });

  const options: QbSelectOption[] = useMemo(() => {
    const rows: QbSelectOption[] = [];
    for (const c of query.data ?? []) {
      rows.push({ value: `c:${c.id}`, label: c.name, subLabel: "Customer" });
      for (const p of c.projects ?? []) {
        const ref = (p as { external_ref?: string }).external_ref;
        rows.push({
          value: `p:${p.id}`,
          label: p.name,
          subLabel: ref ? `Project · ${c.name} · ${ref}` : `Project of ${c.name}`,
        });
      }
    }
    return rows;
  }, [query.data]);

  return (
    <QbSearchableSelect
      label={label}
      value={value}
      options={options}
      onChange={onChange}
      disabled={disabled}
      placeholder={placeholder ?? "Select customer or project…"}
    />
  );
}

export function parseNameSelection(value: string): { customer_id: number | null; project_id: number | null } {
  if (!value) return { customer_id: null, project_id: null };
  if (value.startsWith("c:")) return { customer_id: Number(value.slice(2)), project_id: null };
  if (value.startsWith("p:")) return { customer_id: null, project_id: Number(value.slice(2)) };
  return { customer_id: null, project_id: null };
}

export function formatNameSelection(
  customerId: number | null | undefined,
  projectId: number | null | undefined,
): string {
  if (projectId) return `p:${projectId}`;
  if (customerId) return `c:${customerId}`;
  return "";
}
