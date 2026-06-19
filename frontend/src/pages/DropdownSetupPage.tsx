import { Link } from "react-router-dom";
import { useState } from "react";

import { DashboardLayout } from "../components/dashboard-layout";
import { ExpenseMasterPanel, MasterStatusBadge } from "../components/expenses/ExpenseMasterPanel";
import { CurrencyManagementPanel } from "../components/accounting/CurrencyManagementPanel";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import ExpenseTaxRatesPage from "./ExpenseTaxRatesPage";
import ExpensePaymentMethodsPage from "./ExpensePaymentMethodsPage";
import { cn } from "../lib/utils";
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
  const [tab, setTab] = useState<TabId>("transaction-type");

  return (
    <DashboardLayout
      role="accounting_team"
      contentWidth="wide"
      title="Dropdown Setup"
      subtitle="Transaction types, products, tax rates, methods, payment terms, and currencies."
    >
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />

      <QbPageShell title="Dropdown Setup" className="qb-page-compact">
        <div className="mb-4 flex flex-wrap gap-1 border-b border-[var(--qb-border)]">
          {TABS.map((t) => (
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
          {tab === "customers-projects" ? (
            <div className="space-y-4 p-4">
              <p className="text-sm text-slate-600">
                Manage customers and projects from the Projects workspace. Import project master data from QuickBooks Projects Excel exports.
              </p>
              <Link to="/dashboard/accounting-team/projects" className="qb-link text-sm font-semibold">
                Open Projects →
              </Link>
            </div>
          ) : null}
        </QbCard>
      </QbPageShell>
    </DashboardLayout>
  );
}
