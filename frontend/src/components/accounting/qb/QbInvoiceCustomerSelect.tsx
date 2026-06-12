import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import api from "../../../api";
import { apiData } from "../../../envelope";
import { mergeRegisterUnitOptions } from "../../../lib/rentalUnits";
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

  const roomsQuery = useQuery({
    queryKey: ["rooms-dropdown", search],
    queryFn: async () =>
      apiData<{ id: number; label: string }[]>(
        await api.get(`/api/rooms/dropdown/${search ? `?search=${encodeURIComponent(search)}` : ""}`),
      ),
    staleTime: 30_000,
  });

  const options = useMemo(
    () => mergeRegisterUnitOptions(roomsQuery.data ?? []),
    [roomsQuery.data],
  );

  return (
    <div>
      <QbGroupedUnitSelect
        label={label}
        value={value}
        options={options}
        placeholder={placeholder}
        onChange={onChange}
        onSearchChange={setSearch}
        isLoading={roomsQuery.isLoading}
        isError={roomsQuery.isError}
      />
      <Link to="/dashboard/accounting-team/dropdown-setup" className="qb-link mt-1 inline-block text-xs">
        + Add new
      </Link>
    </div>
  );
}
