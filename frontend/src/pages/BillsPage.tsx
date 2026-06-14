import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Plus } from "lucide-react";

import { QbDocumentListShell } from "../components/accounting/qb/QbDocumentListShell";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import { QbSortableHeader } from "../components/expenses/qb/QbSortableHeader";
import { fetchBills } from "../lib/accountingDocs";
import { ImportToolbarButton } from "../components/import/ImportToolbarButton";
import { last12MonthsRange } from "../lib/expenses";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

export default function BillsPage() {
  const navigate = useNavigate();
  const defaultRange = last12MonthsRange();

  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState(defaultRange.from);
  const [dateTo, setDateTo] = useState(defaultRange.to);
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("-bill_date");

  const debouncedSearch = useDebouncedValue(search, 350);

  const listQuery = useQuery({
    queryKey: ["bills", debouncedSearch, dateFrom, dateTo, page, ordering],
    queryFn: () =>
      fetchBills({
        search: debouncedSearch,
        date_from: dateFrom,
        date_to: dateTo,
        page,
        limit: 20,
        ordering,
      }),
    placeholderData: keepPreviousData,
  });

  const rows = listQuery.data?.results ?? [];
  const sortDir = ordering.startsWith("-") ? "desc" : "asc";
  const activeSortKey = ordering.startsWith("-") ? ordering.slice(1) : ordering;

  const toggleSort = (key: string) => {
    setOrdering((prev) => (prev === key ? `-${key}` : prev === `-${key}` ? key : `-${key}`));
    setPage(1);
  };

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Bills" subtitle="Accounts payable bills.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/pay-bills" />
      <QbPageShell
        title="Bills"
        className="qb-page-compact"
        actions={
          <>
            <ImportToolbarButton entity="bills" onComplete={() => void listQuery.refetch()} />
            <button type="button" onClick={() => navigate("/dashboard/accounting-team/bills/new")} className="qb-btn-primary inline-flex items-center gap-1 rounded px-4 py-2 text-sm font-semibold">
              <Plus className="h-4 w-4" />
              New bill
            </button>
          </>
        }
      >
        <QbCard className="overflow-hidden">
          <QbDocumentListShell
            colSpan={7}
            isLoading={listQuery.isLoading && !listQuery.data}
            isError={listQuery.isError}
            isEmpty={!listQuery.isLoading && rows.length === 0}
            emptyTitle="No bills yet"
            onRetry={() => void listQuery.refetch()}
            emptyAction={
              <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold" onClick={() => navigate("/dashboard/accounting-team/bills/new")}>
                New bill
              </button>
            }
            page={page}
            totalPages={listQuery.data?.total_pages ?? 1}
            onPageChange={setPage}
            toolbar={
              <>
                <input
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                  placeholder="Search bills…"
                  className="qb-input min-w-[220px] flex-1 rounded-lg border px-3 py-2.5 text-sm"
                />
                <input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
                <input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
              </>
            }
            header={
              <thead className="border-b text-[11px] uppercase text-slate-500">
                <tr>
                  <QbSortableHeader label="Bill no." sortKey="bill_no" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <th className="px-4 py-3 text-left font-semibold">Supplier</th>
                  <QbSortableHeader label="Date" sortKey="bill_date" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <QbSortableHeader label="Due" sortKey="due_date" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <th className="px-4 py-3 text-left font-semibold">Status</th>
                  <QbSortableHeader label="Total" sortKey="total" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} align="right" />
                  <QbSortableHeader label="Balance" sortKey="balance_due" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} align="right" />
                </tr>
              </thead>
            }
            rows={
              <>
                {rows.map((row) => (
                  <tr key={row.id} className="cursor-pointer border-b hover:bg-sky-50/60" onClick={() => navigate(`/dashboard/accounting-team/bills/${row.id}`)}>
                    <td className="px-4 py-3 font-medium">{row.bill_no || row.id}</td>
                    <td className="px-4 py-3">{row.supplier_name}</td>
                    <td className="px-4 py-3">{row.bill_date}</td>
                    <td className="px-4 py-3">{row.due_date ?? "—"}</td>
                    <td className="px-4 py-3 capitalize">{row.status}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{row.total}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{row.balance_due}</td>
                  </tr>
                ))}
              </>
            }
          />
        </QbCard>
      </QbPageShell>
    </DashboardLayout>
  );
}
