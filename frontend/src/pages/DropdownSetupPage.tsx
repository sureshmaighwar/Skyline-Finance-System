import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { DashboardLayout } from "../components/dashboard-layout";
import { ExpenseMasterPanel, MasterStatusBadge } from "../components/expenses/ExpenseMasterPanel";
import { CurrencyManagementPanel } from "../components/accounting/CurrencyManagementPanel";
import { CustomerMasterPanel } from "../components/customers/CustomerMasterPanel";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import ExpenseTaxRatesPage from "./ExpenseTaxRatesPage";
import ExpensePaymentMethodsPage from "./ExpensePaymentMethodsPage";
import { roleCanAccess, readSessionRole } from "../lib/roleAccess";
import { cn, type AppRole } from "../lib/utils";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

type TabId = "transaction-type" | "product-service" | "tax-rates" | "payment-methods" | "payment-terms" | "currencies" | "customers-projects";

const TABS: { id: TabId; label: string }[] = [
  { id: "transaction-type", label: "Transaction Type" },
  { id: "product-service", label: "Product/Service" },
  { id: "tax-rates", label: "Tax Rates" },
  { id: "payment-methods", label: "Payment Methods" },
  { id: "payment-terms", label: "Payment Terms" },
  { id: "currencies", label: "Currencies" },
  { id: "customers-projects", label: "Customers & Projects" },
];

export default function DropdownSetupPage() {
  const [searchParams] = useSearchParams();
  const sessionRole = readSessionRole() ?? "accounting_team";
  const canManageAllSetup = roleCanAccess(sessionRole, "accounting_team");
  const accessibleTabs = useMemo(
    () => (canManageAllSetup ? TABS : TABS.filter((item) => item.id === "customers-projects")),
    [canManageAllSetup],
  );
  const requestedTab = searchParams.get("tab") as TabId | null;
  const initialTab =
    requestedTab && accessibleTabs.some((item) => item.id === requestedTab)
      ? requestedTab
      : canManageAllSetup
        ? "transaction-type"
        : "customers-projects";
  const [tab, setTab] = useState<TabId>(initialTab);
  const layoutRole: AppRole = sessionRole;
  const fallbackPath =
    layoutRole === "receptionist"
      ? "/dashboard/receptionist"
      : layoutRole === "accounting_head"
        ? "/dashboard/accounting-head"
        : layoutRole === "ceo"
          ? "/dashboard/ceo"
          : layoutRole === "admin"
            ? "/dashboard/admin"
            : "/dashboard/accounting-team/bank-accounts";
  const pageTitle = canManageAllSetup ? "Dropdown Setup" : "Clients";

  return (
    <DashboardLayout
      role={layoutRole}
      contentWidth="wide"
      title={pageTitle}
      subtitle={canManageAllSetup ? "Transaction types, products, tax rates, methods, payment terms, and currencies." : "Customers and project files."}
    >
      <QbBackButton fallbackPath={fallbackPath} />

      <QbPageShell title={pageTitle} className="qb-page-compact">
        <div className="mb-4 flex flex-wrap gap-1 border-b border-[var(--qb-border)]">
          {accessibleTabs.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={cn(
                "border-b-[3px] px-4 py-3 text-sm font-medium transition",
                tab === t.id ? "qb-tab-active border-sky-500 text-slate-800" : "border-transparent text-slate-600 hover:text-slate-900",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>

        <QbCard className="p-2 sm:p-4">
          {tab === "transaction-type" ? (
            <ExpenseMasterPanel
              embedded
              title="Transaction Type"
              subtitle="Register entry transaction types."
              apiBase="/api/bank-register"
              apiPath="transaction-types"
              defaultRow={{ name: "", kind: "other", is_active: true }}
              fields={[
                { key: "name", label: "Name", type: "text", required: true },
                {
                  key: "kind",
                  label: "Kind",
                  type: "select",
                  selectOptions: [
                    { value: "payment", label: "Payment (auto debit)" },
                    { value: "expense", label: "Expense (auto credit)" },
                    { value: "other", label: "Other" },
                  ],
                },
                { key: "is_active", label: "Active", type: "checkbox" },
              ]}
              columns={[
                { key: "name", label: "NAME" },
                { key: "kind", label: "KIND" },
                {
                  key: "is_active",
                  label: "STATUS",
                  render: (row) => <MasterStatusBadge active={Boolean(row.is_active)} />,
                },
                { key: "updated_by_name", label: "UPDATED BY", sortable: false },
              ]}
              deletePreviewKeys={[{ key: "name", label: "Name" }]}
            />
          ) : null}

          {tab === "product-service" ? (
            <ExpenseMasterPanel
              embedded
              title="Product/Service"
              subtitle="Products and services on register entries."
              apiBase="/api/bank-register"
              apiPath="product-services"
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
          ) : null}

          {tab === "tax-rates" ? <ExpenseTaxRatesPage embedded /> : null}
          {tab === "payment-methods" ? <ExpensePaymentMethodsPage embedded /> : null}
          {tab === "payment-terms" ? (
            <ExpenseMasterPanel
              embedded
              title="Payment Terms"
              subtitle="Bill payment terms (Net 15, Net 30, etc.)."
              apiBase="/api"
              apiPath="bill-payment-terms"
              defaultRow={{ name: "", days: 0, is_active: true }}
              fields={[
                { key: "name", label: "Name", type: "text", required: true },
                { key: "days", label: "Days until due", type: "number" },
                { key: "is_active", label: "Active", type: "checkbox" },
              ]}
              columns={[
                { key: "name", label: "NAME" },
                { key: "days", label: "DAYS" },
                {
                  key: "is_active",
                  label: "STATUS",
                  render: (row) => <MasterStatusBadge active={Boolean(row.is_active)} />,
                },
              ]}
              deletePreviewKeys={[{ key: "name", label: "Name" }]}
            />
          ) : null}
          {tab === "currencies" ? <CurrencyManagementPanel /> : null}
          {tab === "customers-projects" ? <CustomerMasterPanel /> : null}
        </QbCard>
      </QbPageShell>
    </DashboardLayout>
  );
}
