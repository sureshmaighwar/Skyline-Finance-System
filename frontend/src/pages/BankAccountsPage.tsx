import { DashboardLayout } from "../components/dashboard-layout";
import { BankAccountsTableShell } from "../components/bank/BankAccountsTableShell";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

export default function BankAccountsPage() {
  return (
    <DashboardLayout
      role="accounting_team"
      contentWidth="wide"
      title="Bank Accounts"
      subtitle="Cash and cash equivalents — registers and balances."
    >
      <QbBackButton fallbackPath="/dashboard/accounting-team" label="Back to dashboard" />

      <QbPageShell title="Bank Accounts" className="qb-page-compact">
        <QbCard className="overflow-hidden">
          <BankAccountsTableShell fixedAccountType="cash_and_equivalents" hideAccountTypeFilter />
        </QbCard>
      </QbPageShell>
    </DashboardLayout>
  );
}
