import type { ReactNode } from "react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import LoginPage from "./pages/LoginPage";
import ExpenseCategoriesPage from "./pages/ExpenseCategoriesPage";
import ExpensePaymentAccountsPage from "./pages/ExpensePaymentAccountsPage";
import ExpenseTaxRatesPage from "./pages/ExpenseTaxRatesPage";
import ExpensePaymentMethodsPage from "./pages/ExpensePaymentMethodsPage";
// Eager-import expense master pages so routes register reliably (no lazy chunk 404 in dev).
import { bootstrapSession } from "./authSession";
import { type AppRole, normalizeRole } from "./lib/utils";

const AdminDashboard = lazy(() => import("./pages/AdminDashboard"));
const HeadDashboard = lazy(() => import("./pages/HeadDashboard"));
const CEODashboard = lazy(() => import("./pages/CEODashboard"));
const ReceptionistDashboard = lazy(() => import("./pages/ReceptionistDashboard"));
const ReceptionistPaymentsPage = lazy(() => import("./pages/ReceptionistPaymentsPage"));
const TeamDashboard = lazy(() => import("./pages/TeamDashboard"));
const TeamCurrenciesPage = lazy(() => import("./pages/TeamCurrenciesPage"));
const ExpensesPage = lazy(() => import("./pages/ExpensesPage"));
const ExpenseFormPage = lazy(() => import("./pages/ExpenseFormPage"));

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
  if (currentRole !== role) {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}

function RoleHome() {
  const role = readRole();
  if (role === "receptionist") return <Navigate to="/dashboard/receptionist" replace />;
  if (role === "accounting_team") return <Navigate to="/dashboard/accounting-team" replace />;
  if (role === "accounting_head") return <Navigate to="/dashboard/accounting-head" replace />;
  if (role === "ceo") return <Navigate to="/dashboard/ceo" replace />;
  if (role === "admin") return <Navigate to="/dashboard/admin/users" replace />;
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
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <TeamDashboard />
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
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ExpenseCategoriesPage />
            </RequireRole>
          </RequireAuth>
        }
      />
      <Route
        path="/dashboard/accounting-team/expense-payment-accounts"
        element={
          <RequireAuth>
            <RequireRole role="accounting_team">
              <ExpensePaymentAccountsPage />
            </RequireRole>
          </RequireAuth>
        }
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
      <Route path="/accounting" element={<Navigate to="/dashboard/accounting-team" replace />} />
      <Route path="/head" element={<Navigate to="/dashboard/accounting-head" replace />} />
      <Route path="/admin" element={<Navigate to="/dashboard/admin/users" replace />} />
      <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  );
}
