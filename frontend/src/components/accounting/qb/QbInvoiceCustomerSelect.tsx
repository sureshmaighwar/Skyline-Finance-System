import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import api from "../../../api";
import { apiData } from "../../../envelope";
import {
  buildProjectOptions,
  buildRoomOptions,
  fetchProjectsDropdown,
} from "../../../lib/customerProjects";
import { QbGroupedUnitSelect } from "./QbGroupedUnitSelect";

type QbInvoiceCustomerSelectProps = {
  value: string;
  onChange: (value: string) => void;
  label?: string;
  placeholder?: string;
};

export function QbInvoiceCustomerSelect({
  value,
  onChange,
  label = "Customer",
  placeholder = "Choose a customer",
}: QbInvoiceCustomerSelectProps) {
  const [search, setSearch] = useState("");

  const projectsQuery = useQuery({
    queryKey: ["projects-dropdown", search],
    queryFn: () => fetchProjectsDropdown(search),
    staleTime: 30_000,
  });

  const roomsQuery = useQuery({
    queryKey: ["rooms-dropdown", search],
    queryFn: async () =>
      apiData<{ id: number; label: string }[]>(
        await api.get(`/api/rooms/dropdown/${search ? `?search=${encodeURIComponent(search)}` : ""}`),
      ),
    staleTime: 30_000,
  });

  const groups = useMemo(
    () => [
      { title: "Projects", options: buildProjectOptions(projectsQuery.data ?? []) },
      { title: "Rooms", options: buildRoomOptions(roomsQuery.data ?? []) },
    ],
    [projectsQuery.data, roomsQuery.data],
  );

  return (
    <QbGroupedUnitSelect
      label={label}
      value={value}
      groups={groups}
      placeholder={placeholder}
      searchPlaceholder="Search projects or rooms…"
      onChange={onChange}
      onSearchChange={setSearch}
      isLoading={projectsQuery.isLoading || roomsQuery.isLoading}
      isError={projectsQuery.isError || roomsQuery.isError}
    />
  );
}
