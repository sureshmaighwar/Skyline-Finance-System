import type { ReactNode } from "react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import LoginPage from "./pages/LoginPage";
import ExpenseTaxRatesPage from "./pages/ExpenseTaxRatesPage";
import ExpensePaymentMethodsPage from "./pages/ExpensePaymentMethodsPage";
import BankAccountsPage from "./pages/BankAccountsPage";
import BankAccountFormPage from "./pages/BankAccountFormPage";
import BankRegisterEntryPage from "./pages/BankRegisterEntryPage";
import ChartOfAccountsPage from "./pages/ChartOfAccountsPage";
import DropdownSetupPage from "./pages/DropdownSetupPage";
// Eager-import expense master pages so routes register reliably (no lazy chunk 404 in dev).
import { bootstrapSession } from "./authSession";
import { useSessionIdleTimeout } from "./lib/sessionIdle";
import { roleCanAccess } from "./lib/roleAccess";
import { type AppRole, normalizeRole } from "./lib/utils";

const AdminOverviewPage = lazy(() => import("./pages/AdminOverviewPage"));
const AdminSecurityPage = lazy(() => import("./pages/AdminSecurityPage"));
const AdminHistoryDetailPage = lazy(() => import("./pages/AdminHistoryDetailPage"));

const AdminDashboard = lazy(() => import("./pages/AdminDashboard"));
const HeadDashboard = lazy(() => import("./pages/HeadDashboard"));
const CEODashboard = lazy(() => import("./pages/CEODashboard"));
const ReceptionistDashboard = lazy(() => import("./pages/ReceptionistDashboard"));
const ReceptionistPaymentsPage = lazy(() => import("./pages/ReceptionistPaymentsPage"));
const TeamDashboard = lazy(() => import("./pages/TeamDashboard"));
const TeamCurrenciesPage = lazy(() => import("./pages/TeamCurrenciesPage"));
const JournalEntriesPage = lazy(() => import("./pages/JournalEntriesPage"));
const JournalEntryFormPage = lazy(() => import("./pages/JournalEntryFormPage"));
const TransfersPage = lazy(() => import("./pages/TransfersPage"));
const TransferFormPage = lazy(() => import("./pages/TransferFormPage"));
const SuppliersPage = lazy(() => import("./pages/SuppliersPage"));
const ProjectsPage = lazy(() => import("./pages/ProjectsPage"));
const ProjectDetailPage = lazy(() => import("./pages/ProjectDetailPage"));
const SupplierTransactionsPage = lazy(() => import("./pages/SupplierTransactionsPage"));
const SupplierFormPage = lazy(() => import("./pages/SupplierFormPage"));
const BillsPage = lazy(() => import("./pages/BillsPage"));
const BillFormPage = lazy(() => import("./pages/BillFormPage"));
const PayBillsPage = lazy(() => import("./pages/PayBillsPage"));
const InvoicesPage = lazy(() => import("./pages/InvoicesPage"));
const InvoiceFormPage = lazy(() => import("./pages/InvoiceFormPage"));
const ReceivePaymentPage = lazy(() => import("./pages/ReceivePaymentPage"));
const ReceivePaymentsHistoryPage = lazy(() => import("./pages/ReceivePaymentsHistoryPage"));
const BillPaymentsHistoryPage = lazy(() => import("./pages/BillPaymentsHistoryPage"));
const DeletedTransactionsPage = lazy(() => import("./pages/DeletedTransactionsPage"));
const ExpensesPage = lazy(() => import("./pages/ExpensesPage"));
const ExpenseFormPage = lazy(() => import("./pages/ExpenseFormPage"));
const ReportsPage = lazy(() => import("./pages/ReportsPage"));
const ReportViewerPage = lazy(() => import("./pages/ReportViewerPage"));

function RouteFallback() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
      Loading…
    </div>
  );
}

type StoredUser = {
  id?: number;
  email?: string;
  firstname?: string;
  lastname?: string;
  role?: string;
};

function readUser(): StoredUser | null {
  try {
    const raw = sessionStorage.getItem("skyline_user");
    if (!raw) return null;
    return JSON.parse(raw) as StoredUser;
  } catch {
    return null;
  }
}

function readRole(): AppRole | null {
  return normalizeRole(readUser()?.role);
}

function RequireAuth({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [authed, setAuthed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    bootstrapSession().then((ok) => {
      if (!cancelled) {
        setAuthed(ok);
        setReady(true);
      }
    });
    return () => {
      cancelled = true;
    };
  }, []);

  if (!ready) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
        Checking session…
      </div>
    );
  }
  if (!authed) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function RequireRole({ role, children }: { role: AppRole; children: ReactNode }) {
  const currentRole = readRole();
  if (!currentRole) {
    return <Navigate to="/login" replace />;
  }
  if (!roleCanAccess(currentRole, role)) {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}

function RoleHome() {
  const role = readRole();
  if (role === "receptionist") return <Navigate to="/dashboard/receptionist" replace />;
  if (role === "accounting_team") return <Navigate to="/dashboard/accounting-team/bank-accounts" replace />;
  if (role === "accounting_head") return <Navigate to="/dashboard/accounting-head" replace />;
  if (role === "ceo") return <Navigate to="/dashboard/ceo" replace />;
  if (role === "admin") return <Navigate to="/dashboard/admin" replace />;
  return <Navigate to="/login" replace />;
}

function NotFound() {
  return (
    <div className="flex min-h-screen items-center justify-center px-6">
      <div className="max-w-md rounded-3xl border border-slate-200 bg-white p-10 text-center shadow-lg">
        <p className="text-sm font-semibold uppercase tracking-[0.32em] text-indigo-500">404</p>
        <h1 className="mt-3 text-3xl font-semibold text-slate-900">Page not found</h1>
        <p className="mt-3 text-sm text-slate-500">
          The requested route does not exist or your role does not have access to it.
        </p>
      </div>
    </div>
  );
}

export default function App() {
  useSessionIdleTimeout();

  return (
    <Suspense fallback={<RouteFallback />}>
      <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/"
        element={
          <RequireAuth>
            <RoleHome />
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/receptionist"
        element={
          <RequireAuth>
            <RequireRole role="receptionist">
              <ReceptionistDashboard />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/receptionist/payments"
        element={
          <RequireAuth>
            <RequireRole role="receptionist">
              <ReceptionistPaymentsPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team"
        element={<Navigate to="/dashboard/accounting-team/bank-accounts" replace />}
      />
      <Route
        path="/dashboard/accounting-team/chart-of-accounts"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ChartOfAccountsPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/bank-accounts"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <BankAccountsPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/bank-accounts/new"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <BankAccountFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/bank-accounts/:accountId/edit"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <BankAccountFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/bank-accounts/:accountId/receptionist"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <TeamDashboard />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/bank-accounts/:accountId/register"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <BankRegisterEntryPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/journal-entries"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <JournalEntriesPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/journal-entries/new"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <JournalEntryFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/journal-entries/:id"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <JournalEntryFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/transfers"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <TransfersPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/transfers/new"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <TransferFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/transfers/:id"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <TransferFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/suppliers"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <SuppliersPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/projects"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ProjectsPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/projects/:id"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ProjectDetailPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/suppliers/new"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <SupplierFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/suppliers/:id/transactions"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <SupplierTransactionsPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/suppliers/:id"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <SupplierFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/bills"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <BillsPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/bills/new"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <BillFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/bills/:id"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <BillFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/pay-bills"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <PayBillsPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/invoices"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <InvoicesPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/invoices/new"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <InvoiceFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/invoices/:id"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <InvoiceFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/receive-payments"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ReceivePaymentPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/receive-payments/history"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ReceivePaymentsHistoryPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/bill-payments/history"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <BillPaymentsHistoryPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/deleted-transactions"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <DeletedTransactionsPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/reports"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ReportsPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/reports/:reportId"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ReportViewerPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/dropdown-setup"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <DropdownSetupPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/currencies"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <TeamCurrenciesPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/expenses"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ExpensesPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/expenses/new"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ExpenseFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/expenses/:id"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ExpenseFormPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/expense-categories"
        element={<Navigate to="/dashboard/accounting-team/chart-of-accounts" replace />}
      />
      <Route
        path="/dashboard/accounting-team/expense-payment-accounts"
        element={<Navigate to="/dashboard/accounting-team/chart-of-accounts" replace />}
      />
      <Route
        path="/dashboard/accounting-team/expense-tax-rates"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ExpenseTaxRatesPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/payment-methods"
        element={<Navigate to="/dashboard/accounting-team/expense-payment-methods" replace />}
      />
      <Route
        path="/dashboard/accounting-team/expense-payment-method"
        element={<Navigate to="/dashboard/accounting-team/expense-payment-methods" replace />}
      />
      <Route
        path="/dashboard/accounting-team/expense-payment-methods"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ExpensePaymentMethodsPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/ceo"
        element={
          <RequireAuth>
            <RequireRole role="ceo">
              <CEODashboard />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-head"
        element={
          <RequireAuth>
            <RequireRole role="accounting_head">
              <HeadDashboard />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/admin"
        element={
          <RequireAuth>
            <RequireRole role="admin">
              <AdminOverviewPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/admin/security"
        element={
          <RequireAuth>
            <RequireRole role="admin">
              <AdminSecurityPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/admin/security/history/:historyId"
        element={
          <RequireAuth>
            <RequireRole role="admin">
              <AdminHistoryDetailPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/admin/users"
        element={
          <RequireAuth>
            <RequireRole role="admin">
              <AdminDashboard />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route path="/receptionist" element={<Navigate to="/dashboard/receptionist" replace />} />
      <Route path="/accounting" element={<Navigate to="/dashboard/accounting-team/bank-accounts" replace />} />
      <Route path="/head" element={<Navigate to="/dashboard/accounting-head" replace />} />
      <Route path="/admin" element={<Navigate to="/dashboard/admin" replace />} />
      <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  );
}
