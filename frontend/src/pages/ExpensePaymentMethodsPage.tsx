import { ExpenseMasterPanel, MasterStatusBadge } from "../components/expenses/ExpenseMasterPanel";

export default function ExpensePaymentMethodsPage({ embedded = false }: { embedded?: boolean }) {
  return (
    <ExpenseMasterPanel
      embedded={embedded}
      title="Payment Methods"
      subtitle="How expenses were paid — cash, card, cheque, etc."
      apiPath="payment-methods"
      defaultRow={{ name: "", is_active: true }}
      fields={[
        { key: "name", label: "Name", type: "text", required: true },
        { key: "is_active", label: "Active", type: "checkbox" },
      ]}
      columns={[
        { key: "name", label: "NAME" },
        {
          key: "is_active",
          label: "STATUS",
          render: (row) => <MasterStatusBadge active={Boolean(row.is_active)} />,
        },
        { key: "updated_by_name", label: "UPDATED BY", sortable: false },
      ]}
      deletePreviewKeys={[{ key: "name", label: "Name" }]}
    />
  );
}
