import { ExpenseMasterPanel, MasterStatusBadge } from "../components/expenses/ExpenseMasterPanel";

export default function ExpenseCategoriesPage() {
  return (
    <ExpenseMasterPanel
      title="Expense Categories"
      subtitle="Manage expense category accounts for line items."
      apiPath="categories"
      defaultRow={{ code: "", name: "", parent_id: null, is_active: true }}
      fields={[
        { key: "code", label: "Code", type: "text", required: true },
        { key: "name", label: "Name", type: "text", required: true },
        {
          key: "parent_id",
          label: "Parent category",
          type: "select",
          selectFromList: true,
          listOptionLabel: (row) => `${row.code} ${row.name}`,
        },
        { key: "is_active", label: "Active", type: "checkbox" },
      ]}
      columns={[
        { key: "code", label: "CODE" },
        { key: "name", label: "NAME" },
        { key: "parent_label", label: "PARENT", sortable: false },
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
