import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, ChevronDown, ChevronRight, FileSpreadsheet, Landmark, ReceiptText, Users } from "lucide-react";

import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import { fetchReportCatalog, type ReportCatalogItem } from "../lib/reports";
import "../styles/quickbooks-expenses.css";

const REPORT_ICONS: Record<string, typeof BarChart3> = {
  balance_sheet: Landmark,
  profit_loss: ReceiptText,
  general_ledger: FileSpreadsheet,
  trial_balance: FileSpreadsheet,
  account_balances: FileSpreadsheet,
  vendor_balances: Users,
  open_invoices: ReceiptText,
  unpaid_bills: ReceiptText,
  project_profitability: BarChart3,
};

const CATEGORY_ORDER = [
  "business_overview",
  "for_accountant",
  "sales",
  "expenses",
  "payables",
  "projects",
  "management",
];

function ReportCard({ report }: { report: ReportCatalogItem }) {
  const Icon = REPORT_ICONS[report.id] ?? BarChart3;
  const unavailable = report.available === false;

  const inner = (
    <>
      <div className="mb-3 flex items-start justify-between gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-emerald-50 text-emerald-700">
          <Icon className="h-5 w-5" />
        </div>
        <div className="flex flex-col items-end gap-1">
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600">
            {report.category_label ?? report.category ?? "Report"}
          </span>
          {unavailable ? (
            <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold uppercase text-amber-800">
              Coming soon
            </span>
          ) : null}
        </div>
      </div>
      <h3 className="text-base font-semibold text-slate-900 group-hover:text-emerald-800">{report.title}</h3>
      {report.description ? (
        <p className="mt-1 line-clamp-2 text-sm text-slate-500">{report.description}</p>
      ) : null}
    </>
  );

  if (unavailable) {
    return (
      <div className="block cursor-not-allowed rounded-lg border border-slate-200 bg-slate-50 p-5 opacity-70">{inner}</div>
    );
  }

  return (
    <Link
      to={`/dashboard/accounting-team/reports/${report.id}`}
      className="group block rounded-lg border border-slate-200 bg-white p-5 shadow-sm transition hover:border-emerald-200 hover:shadow-md"
    >
      {inner}
    </Link>
  );
}

export default function ReportsPage() {
  const [search, setSearch] = useState("");
  const [openCategories, setOpenCategories] = useState<Record<string, boolean>>({});
  const catalogQuery = useQuery({ queryKey: ["financial-reports-catalog"], queryFn: fetchReportCatalog });

  const reports = catalogQuery.data?.reports ?? [];
  const needle = search.trim().toLowerCase();

  const filtered = useMemo(
    () => reports.filter((r) => !needle || r.title.toLowerCase().includes(needle) || (r.description ?? "").toLowerCase().includes(needle)),
    [reports, needle],
  );

  const featured = useMemo(() => filtered.filter((r) => r.featured !== false), [filtered]);

  const byCategory = useMemo(() => {
    const map = new Map<string, ReportCatalogItem[]>();
    for (const report of filtered) {
      const cat = report.category ?? "business_overview";
      if (!map.has(cat)) map.set(cat, []);
      map.get(cat)!.push(report);
    }
    return map;
  }, [filtered]);

  const toggleCategory = (cat: string) => {
    setOpenCategories((prev) => ({ ...prev, [cat]: !prev[cat] }));
  };

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Reports" subtitle="Financial reporting workspace">
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />
      <QbPageShell title="Reports" subtitle="Standard financial reports for your business." className="qb-page-compact">
        <div className="mb-6">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search reports…"
            className="qb-input w-full max-w-lg rounded border border-slate-200 px-4 py-2.5 text-sm shadow-sm"
          />
        </div>

        {catalogQuery.isLoading ? (
          <p className="text-sm text-slate-500">Loading reports…</p>
        ) : (
          <>
            <div className="mb-8 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {featured.map((report) => (
                <ReportCard key={report.id} report={report} />
              ))}
            </div>

            {CATEGORY_ORDER.map((cat) => {
              const items = byCategory.get(cat) ?? [];
              if (!items.length) return null;
              const label = items[0]?.category_label ?? cat;
              const isOpen = openCategories[cat] ?? cat === "business_overview";
              return (
                <QbCard key={cat} className="mb-4 overflow-hidden">
                  <button
                    type="button"
                    className="flex w-full items-center gap-2 border-b border-slate-100 bg-slate-50 px-4 py-3 text-left text-sm font-semibold text-slate-700"
                    onClick={() => toggleCategory(cat)}
                  >
                    {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                    {label} ({items.length})
                  </button>
                  {isOpen ? (
                    <ul className="divide-y divide-slate-100">
                      {items.map((report) => (
                        <li key={report.id}>
                          {report.available === false ? (
                            <div className="flex items-center gap-3 px-4 py-3 text-sm text-slate-500">
                              <BarChart3 className="h-4 w-4 text-slate-300" />
                              <span>{report.title}</span>
                              <span className="ml-auto text-xs text-amber-700">Coming soon</span>
                            </div>
                          ) : (
                            <Link
                              to={`/dashboard/accounting-team/reports/${report.id}`}
                              className="flex items-center gap-3 px-4 py-3 text-sm text-slate-800 hover:bg-slate-50"
                            >
                              <BarChart3 className="h-4 w-4 text-slate-400" />
                              <span className="font-medium">{report.title}</span>
                              {report.description ? (
                                <span className="ml-auto hidden text-xs text-slate-500 sm:inline">{report.description}</span>
                              ) : null}
                            </Link>
                          )}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </QbCard>
              );
            })}
          </>
        )}
      </QbPageShell>
    </DashboardLayout>
  );
}
