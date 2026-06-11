import { DashboardLayout } from "../components/dashboard-layout";
import { BankAccountsTableShell } from "../components/bank/BankAccountsTableShell";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

export default function ChartOfAccountsPage() {
  return (
    <DashboardLayout
      role="accounting_team"
      contentWidth="wide"
      title="Chart of Account"
      subtitle="Full chart of accounts — all account types."
    >
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" label="Back to bank accounts" />

      <QbPageShell title="Chart of Account" className="qb-page-compact">
        <QbCard className="overflow-hidden">
          <BankAccountsTableShell newAccountPath="/dashboard/accounting-team/bank-accounts/new" />
        </QbCard>
      </QbPageShell>
    </DashboardLayout>
  );
}
