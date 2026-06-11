import { ExpenseMasterPanel, MasterStatusBadge } from "../components/expenses/ExpenseMasterPanel";

export default function ExpenseTaxRatesPage({ embedded = false }: { embedded?: boolean }) {
  return (
    <ExpenseMasterPanel
      embedded={embedded}
      title="Tax Rates"
      subtitle="Sales tax rates for expense line items."
      apiPath="tax-rates"
      defaultRow={{ name: "", rate_percent: "0", is_active: true }}
      fields={[
        { key: "name", label: "Name", type: "text", required: true },
        { key: "rate_percent", label: "Rate %", type: "number", required: true },
        { key: "is_active", label: "Active", type: "checkbox" },
      ]}
      columns={[
        { key: "name", label: "NAME" },
        { key: "rate_percent", label: "RATE %", align: "right" },
        {
          key: "is_active",
          label: "STATUS",
          render: (row) => <MasterStatusBadge active={Boolean(row.is_active)} />,
        },
      ]}
      deletePreviewKeys={[{ key: "name", label: "Name" }]}
    />
  );
}
