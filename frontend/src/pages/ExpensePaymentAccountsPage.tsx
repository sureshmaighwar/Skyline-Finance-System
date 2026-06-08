import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import api from "../api";
import { apiData } from "../envelope";
import { ExpenseMasterPanel, MasterStatusBadge } from "../components/expenses/ExpenseMasterPanel";

type Currency = { id: number; code: string; name: string };

function ExpensePaymentAccountsPageInner() {
  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () => apiData<Currency[]>(await api.get("/api/config/currencies/")),
  });
  const currencyOptions = useMemo(
    () => (currenciesQuery.data ?? []).map((c) => ({ value: String(c.id), label: `${c.code} — ${c.name}` })),
    [currenciesQuery.data],
  );

  return (
    <ExpenseMasterPanel
      title="Payment Accounts"
      subtitle="Chart accounts used when recording expenses."
      apiPath="payment-accounts"
      defaultRow={{ code: "", name: "", currency_id: currencyOptions[0]?.value ? Number(currencyOptions[0].value) : null, is_active: true }}
      fields={[
        { key: "code", label: "Code", type: "text", required: true },
        { key: "name", label: "Name", type: "text", required: true },
        { key: "currency_id", label: "Currency", type: "select", selectOptions: currencyOptions },
        { key: "is_active", label: "Active", type: "checkbox" },
      ]}
      columns={[
        { key: "code", label: "CODE" },
        { key: "name", label: "NAME" },
        { key: "currency_code", label: "CURRENCY" },
        {
          key: "is_active",
          label: "STATUS",
          render: (row) => <MasterStatusBadge active={Boolean(row.is_active)} />,
        },
        { key: "updated_by_name", label: "UPDATED BY", sortable: false },
      ]}
      deletePreviewKeys={[
        { key: "code", label: "Code" },
        { key: "name", label: "Name" },
      ]}
    />
  );
}

export default function ExpensePaymentAccountsPage() {
  return <ExpensePaymentAccountsPageInner />;
}
