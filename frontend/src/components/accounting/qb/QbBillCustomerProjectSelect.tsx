import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { fetchCustomers } from "../../../lib/accountingDocs";
import { buildBillProjectOptions, fetchProjectsDropdown } from "../../../lib/customerProjects";
import { QbGroupedUnitSelect } from "./QbGroupedUnitSelect";

type QbBillCustomerProjectSelectProps = {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  placeholder?: string;
};

export function QbBillCustomerProjectSelect({
  label = "Customer/Project",
  value,
  onChange,
  disabled,
  placeholder,
}: QbBillCustomerProjectSelectProps) {
  const [search, setSearch] = useState("");

  const projectsQuery = useQuery({
    queryKey: ["projects-dropdown", search],
    queryFn: () => fetchProjectsDropdown(search),
    staleTime: 30_000,
  });

  const customersQuery = useQuery({
    queryKey: ["customers-all"],
    queryFn: fetchCustomers,
    staleTime: 60_000,
  });

  const groups = useMemo(
    () => [
      { title: "Projects", options: buildBillProjectOptions(projectsQuery.data ?? []) },
      {
        title: "Customers",
        options: (customersQuery.data ?? []).map((c) => ({
          value: `c:${c.id}`,
          label: c.display_name || c.name,
          subLabel: "Customer",
        })),
      },
    ],
    [projectsQuery.data, customersQuery.data],
  );

  return (
    <QbGroupedUnitSelect
      label={label}
      value={value}
      groups={groups}
      placeholder={placeholder ?? "Select project or customer…"}
      searchPlaceholder="Search projects or customers…"
      onChange={onChange}
      onSearchChange={setSearch}
      disabled={disabled}
      isLoading={projectsQuery.isLoading || customersQuery.isLoading}
      isError={projectsQuery.isError || customersQuery.isError}
    />
  );
}
