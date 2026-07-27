import { type ReactNode, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  ArrowLeftRight,
  BarChart3,
  BookOpen,
  BriefcaseBusiness,
  ChevronLeft,
  CreditCard,
  Crown,
  FileText,
  FolderTree,
  Landmark,
  LayoutDashboard,
  LogOut,
  Menu,
  ReceiptText,
  Shield,
  ShieldUser,
  Trash2,
  Users,
  Wallet,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";

import api from "../api";
import { resetAuthBootstrap } from "../authSession";
import { effectiveNavRole } from "../lib/roleAccess";
import { Badge, Button } from "./ui";
import { type AppRole, cn, formatRoleLabel } from "../lib/utils";

type NavItem = {
  label: string;
  href: string;
  icon: typeof LayoutDashboard;
};

const roleNav: Record<AppRole, NavItem[]> = {
  receptionist: [
    { label: "Reception Desk", href: "/dashboard/receptionist", icon: ReceiptText },
    { label: "Payment Transactions", href: "/dashboard/receptionist/payments", icon: CreditCard },
    { label: "Projects", href: "/dashboard/accounting-team/projects", icon: BriefcaseBusiness },
    { label: "Clients", href: "/dashboard/accounting-team/dropdown-setup?tab=customers-projects", icon: Users },
  ],
  accounting_team: [
    { label: "Chart of Account", href: "/dashboard/accounting-team/chart-of-accounts", icon: BookOpen },
    { label: "Bank Accounts", href: "/dashboard/accounting-team/bank-accounts", icon: Landmark },
    { label: "Expenses", href: "/dashboard/accounting-team/expenses", icon: Wallet },
    { label: "Journal Entry", href: "/dashboard/accounting-team/journal-entries", icon: FileText },
    { label: "Transfer", href: "/dashboard/accounting-team/transfers", icon: ArrowLeftRight },
    { label: "Suppliers", href: "/dashboard/accounting-team/suppliers", icon: Users },
    { label: "Projects", href: "/dashboard/accounting-team/projects", icon: BriefcaseBusiness },
    { label: "Bills", href: "/dashboard/accounting-team/bills", icon: ReceiptText },
    { label: "Pay Bills", href: "/dashboard/accounting-team/pay-bills", icon: Wallet },
    { label: "Invoices", href: "/dashboard/accounting-team/invoices", icon: FileText },
    { label: "Receive Payment", href: "/dashboard/accounting-team/receive-payments", icon: CreditCard },
    { label: "Deleted Transactions", href: "/dashboard/accounting-team/deleted-transactions", icon: Trash2 },
    { label: "Reports", href: "/dashboard/accounting-team/reports", icon: BarChart3 },
    { label: "Dropdown Setup", href: "/dashboard/accounting-team/dropdown-setup", icon: FolderTree },
  ],
  accounting_head: [
    { label: "Finance Control", href: "/dashboard/accounting-head", icon: BriefcaseBusiness },
    { label: "Projects", href: "/dashboard/accounting-team/projects", icon: BriefcaseBusiness },
    { label: "Clients", href: "/dashboard/accounting-team/dropdown-setup?tab=customers-projects", icon: Users },
  ],
  ceo: [
    { label: "Executive Review", href: "/dashboard/ceo", icon: Crown },
    { label: "Projects", href: "/dashboard/accounting-team/projects", icon: BriefcaseBusiness },
    { label: "Clients", href: "/dashboard/accounting-team/dropdown-setup?tab=customers-projects", icon: Users },
  ],
  admin: [
    { label: "Overview", href: "/dashboard/admin", icon: LayoutDashboard },
    { label: "User Management", href: "/dashboard/admin/users", icon: Users },
    { label: "Audit Log", href: "/dashboard/admin/security", icon: Shield },
    { label: "Chart of Account", href: "/dashboard/accounting-team/chart-of-accounts", icon: BookOpen },
    { label: "Bank Accounts", href: "/dashboard/accounting-team/bank-accounts", icon: Landmark },
    { label: "Expenses", href: "/dashboard/accounting-team/expenses", icon: Wallet },
    { label: "Journal Entry", href: "/dashboard/accounting-team/journal-entries", icon: FileText },
    { label: "Transfer", href: "/dashboard/accounting-team/transfers", icon: ArrowLeftRight },
    { label: "Suppliers", href: "/dashboard/accounting-team/suppliers", icon: Users },
    { label: "Projects", href: "/dashboard/accounting-team/projects", icon: BriefcaseBusiness },
    { label: "Bills", href: "/dashboard/accounting-team/bills", icon: ReceiptText },
    { label: "Pay Bills", href: "/dashboard/accounting-team/pay-bills", icon: Wallet },
    { label: "Invoices", href: "/dashboard/accounting-team/invoices", icon: FileText },
    { label: "Receive Payment", href: "/dashboard/accounting-team/receive-payments", icon: CreditCard },
    { label: "Deleted Transactions", href: "/dashboard/accounting-team/deleted-transactions", icon: Trash2 },
    { label: "Reports", href: "/dashboard/accounting-team/reports", icon: BarChart3 },
    { label: "Dropdown Setup", href: "/dashboard/accounting-team/dropdown-setup", icon: FolderTree },
    { label: "Reception Desk", href: "/dashboard/receptionist", icon: ReceiptText },
    { label: "Payment Transactions", href: "/dashboard/receptionist/payments", icon: CreditCard },
    { label: "Finance Control", href: "/dashboard/accounting-head", icon: BriefcaseBusiness },
    { label: "Executive Review", href: "/dashboard/ceo", icon: Crown },
  ],
};

type ContentWidth = "default" | "wide" | "full";

function contentWidthClass(width: ContentWidth): string {
  switch (width) {
    case "wide":
      return "max-w-[1600px]";
    case "full":
      return "max-w-none px-4 lg:px-6";
    default:
      return "max-w-7xl";
  }
}

export function DashboardLayout({
  role,
  title,
  subtitle,
  actions,
  children,
  contentWidth = "default",
}: {
  role: AppRole;
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  contentWidth?: ContentWidth;
}) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const location = useLocation();

  const navRole = effectiveNavRole(role);
  const navItems = useMemo(() => roleNav[navRole], [navRole]);
  const displayRole = navRole;

  const sidebar = (
    <div className="flex h-full flex-col bg-slate-950 text-white">
      <div className="flex items-center justify-between border-b border-white/10 px-5 py-5">
        <div>
          <p className="text-xs uppercase tracking-[0.24em] text-indigo-300">Sky-Line Tours</p>
          <h1 className="mt-1 text-lg font-semibold">Finance System</h1>
        </div>
        <button className="rounded-full p-2 text-slate-400 hover:bg-white/10 lg:hidden" onClick={() => setSidebarOpen(false)}>
          <ChevronLeft className="h-4 w-4" />
        </button>
      </div>

      <div className="border-b border-white/10 px-5 py-4">
        <Badge className="border-indigo-400/30 bg-indigo-500/10 text-indigo-100">{formatRoleLabel(displayRole)}</Badge>
      </div>

      <nav className="flex-1 space-y-2 px-3 py-4">
        {navItems.map((item) => {
          const Icon = item.icon;
          const itemPath = item.href.split("?")[0];
          const active =
            itemPath === "/dashboard/accounting-team"
              ? location.pathname === itemPath
              : location.pathname === itemPath || location.pathname.startsWith(`${itemPath}/`);
          return (
            <Link
              key={item.href}
              to={item.href}
              className={cn(
                "group flex items-center gap-3 rounded-2xl border px-3 py-3 text-sm font-medium transition",
                active
                  ? "border-indigo-400/35 bg-linear-to-r from-indigo-500/20 to-indigo-950/80 text-white shadow-lg shadow-indigo-950/20"
                  : "border-transparent text-slate-300 hover:border-white/10 hover:bg-white/6 hover:text-white",
              )}
            >
              <Icon className={cn("h-4 w-4 shrink-0", active ? "text-indigo-200" : "text-slate-400 transition group-hover:text-white")} />
              <span className="truncate">{item.label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-white/10 px-3 py-4">
        <button
          type="button"
          className="flex w-full items-center gap-3 rounded-2xl px-3 py-3 text-sm font-medium text-slate-300 transition hover:bg-white/10 hover:text-white"
          onClick={async () => {
            try {
              await api.post("/api/auth/logout/");
            } catch {
              /* still clear client state */
            }
            resetAuthBootstrap();
            try {
              sessionStorage.removeItem("skyline_user");
            } catch {
              /* ignore */
            }
            window.location.href = "/login";
          }}
        >
          <LogOut className="h-4 w-4" />
          Log out
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen overflow-x-hidden bg-slate-100">
      <div className="flex min-h-screen w-full overflow-x-hidden">
        <aside className="qb-no-print hidden w-64 shrink-0 xl:w-72 lg:block">{sidebar}</aside>

        <AnimatePresence>
          {sidebarOpen ? (
            <motion.div
              className="fixed inset-0 z-40 bg-slate-950/40 backdrop-blur-sm lg:hidden"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setSidebarOpen(false)}
            >
              <motion.aside
                className="h-full w-72"
                initial={{ x: "-100%" }}
                animate={{ x: 0 }}
                exit={{ x: "-100%" }}
                transition={{ type: "spring", damping: 28, stiffness: 260 }}
                onClick={(event) => event.stopPropagation()}
              >
                {sidebar}
              </motion.aside>
            </motion.div>
          ) : null}
        </AnimatePresence>

        <main className="min-w-0 flex-1 overflow-x-hidden">
          <header className="qb-no-print sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur">
            <div
              className={cn(
                "mx-auto flex w-full flex-col gap-4 px-4 py-4 sm:px-6 lg:flex-row lg:items-center lg:justify-between lg:px-8",
                contentWidthClass(contentWidth),
              )}
            >
              <div className="flex min-w-0 items-start gap-3 sm:items-center">
                <button className="rounded-xl border border-slate-200 p-2 text-slate-600 lg:hidden" onClick={() => setSidebarOpen(true)}>
                  <Menu className="h-5 w-5" />
                </button>
                <div className="rounded-2xl bg-indigo-600 p-2 text-white">
                  {displayRole === "admin" ? <ShieldUser className="h-5 w-5" /> : <LayoutDashboard className="h-5 w-5" />}
                </div>
                <div className="min-w-0">
                  <p className="text-xs uppercase tracking-[0.24em] text-slate-400">Operations Workspace</p>
                  <h2 className="text-lg font-semibold text-slate-900 sm:text-xl">{title}</h2>
                  {subtitle ? <p className="text-sm text-slate-500">{subtitle}</p> : null}
                </div>
              </div>

              <div className="flex min-w-0 w-full flex-wrap items-center gap-2 lg:w-auto lg:justify-end">
                <Badge className="inline-flex">{formatRoleLabel(role)}</Badge>
                {actions}
              </div>
            </div>
          </header>

          <div className={cn("mx-auto w-full min-w-0 px-4 py-4 sm:px-6 sm:py-6 lg:px-8", contentWidthClass(contentWidth))}>{children}</div>
        </main>
      </div>
    </div>
  );
}

export function DashboardPageActions({ children }: { children: ReactNode }) {
  return <div className="flex min-w-0 w-full flex-wrap items-center gap-2 lg:w-auto lg:justify-end">{children}</div>;
}

export function DashboardBackHome() {
  return (
    <Button variant="ghost" className="hidden sm:inline-flex" onClick={() => (window.location.href = "/")}>
      Home
    </Button>
  );
}
