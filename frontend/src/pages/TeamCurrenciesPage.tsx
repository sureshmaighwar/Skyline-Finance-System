import { DashboardLayout } from "../components/dashboard-layout";
import { CurrencyManagementPanel } from "../components/accounting/CurrencyManagementPanel";

export default function TeamCurrenciesPage() {
  return (
    <DashboardLayout
      role="accounting_team"
      title="Currencies"
      subtitle="Create and maintain FX rates used across reception, clearance, and payment conversion."
    >
      <div className="space-y-6">
        <CurrencyManagementPanel />
      </div>
    </DashboardLayout>
  );
}
