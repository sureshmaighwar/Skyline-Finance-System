import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import { QbDocumentListShell } from "../components/accounting/qb/QbDocumentListShell";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell, QbSplitButton } from "../components/expenses/qb/QbShell";
import { QbSortableHeader } from "../components/expenses/qb/QbSortableHeader";
import { deleteJournalEntry, exportJournalEntriesCsv, fetchJournalEntries, type JournalEntryListRow } from "../lib/accountingDocs";
import { BulkImportModal } from "../components/import/BulkImportModal";
import { last12MonthsRange } from "../lib/expenses";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

export default function JournalEntriesPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const defaultRange = last12MonthsRange();

  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState(defaultRange.from);
  const [dateTo, setDateTo] = useState(defaultRange.to);
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("-journal_date");
  const [importOpen, setImportOpen] = useState(false);

  const debouncedSearch = useDebouncedValue(search, 350);

  const listQuery = useQuery({
    queryKey: ["journal-entries", debouncedSearch, dateFrom, dateTo, page, ordering],
    queryFn: () =>
      fetchJournalEntries({
        search: debouncedSearch,
        date_from: dateFrom,
        date_to: dateTo,
        page,
        limit: 20,
        ordering,
      }),
    placeholderData: keepPreviousData,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteJournalEntry,
    onSuccess: () => {
      toast.success("Journal entry deleted.");
      void queryClient.invalidateQueries({ queryKey: ["journal-entries"] });
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Delete failed."),
  });

  const rows = listQuery.data?.results ?? [];
  const sortDir = ordering.startsWith("-") ? "desc" : "asc";
  const activeSortKey = ordering.startsWith("-") ? ordering.slice(1) : ordering;

  const toggleSort = (key: string) => {
    setOrdering((prev) => (prev === key ? `-${key}` : prev === `-${key}` ? key : `-${key}`));
    setPage(1);
  };

  const handleDelete = (row: JournalEntryListRow) => {
    if (row.is_posted) {
      toast.error("Posted journal entries cannot be deleted.");
      return;
    }
    if (window.confirm(`Delete journal #${row.journal_no}?`)) deleteMutation.mutate(row.id);
  };

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Journal Entries" subtitle="Manual journal entries posted to the register.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />
      <QbPageShell
        title="Journal Entries"
        className="qb-page-compact"
        actions={
          <QbSplitButton
            label="New journal entry"
            onPrimary={() => navigate("/dashboard/accounting-team/journal-entries/new")}
            options={[{ label: "Import from file", onClick: () => setImportOpen(true) }]}
          />
        }
      >
        <QbCard className="overflow-hidden">
          <QbDocumentListShell
            colSpan={7}
            isLoading={listQuery.isLoading && !listQuery.data}
            isError={listQuery.isError}
            isEmpty={!listQuery.isLoading && rows.length === 0}
            emptyTitle="No journal entries yet"
            onRetry={() => void listQuery.refetch()}
            emptyAction={
              <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold" onClick={() => navigate("/dashboard/accounting-team/journal-entries/new")}>
                New journal entry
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
                  placeholder="Search journal entries…"
                  className="qb-input min-w-[220px] flex-1 rounded-lg border px-3 py-2.5 text-sm"
                />
                <input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
                <input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="rounded-lg border px-3 py-2 text-sm" />
                <button type="button" onClick={() => void exportJournalEntriesCsv({ search: debouncedSearch, date_from: dateFrom, date_to: dateTo })} className="rounded-lg border px-3 py-2 text-sm hover:bg-slate-50">
                  Export CSV
                </button>
              </>
            }
            header={
              <thead className="border-b text-[11px] uppercase text-slate-500">
                <tr>
                  <QbSortableHeader label="Journal No." sortKey="journal_no" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <QbSortableHeader label="Date" sortKey="journal_date" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <QbSortableHeader label="Currency" sortKey="currency_code" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <th className="px-4 py-3 text-left font-semibold">Memo</th>
                  <QbSortableHeader label="Total" sortKey="total_debit" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} align="right" />
                  <th className="px-4 py-3 text-left font-semibold">Status</th>
                  <th className="px-4 py-3 text-left font-semibold">Actions</th>
                </tr>
              </thead>
            }
            rows={
              <>
                {rows.map((row) => (
                  <tr key={row.id} className="cursor-pointer border-b border-slate-100 hover:bg-sky-50/60" onClick={() => navigate(`/dashboard/accounting-team/journal-entries/${row.id}`)}>
                    <td className="px-4 py-3 font-medium">{row.journal_no}</td>
                    <td className="px-4 py-3">{row.journal_date}</td>
                    <td className="px-4 py-3">{row.currency_code}</td>
                    <td className="max-w-[240px] truncate px-4 py-3" dir="auto">
                      {row.memo || "—"}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">{row.total_debit}</td>
                    <td className="px-4 py-3">
                      <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${row.is_posted ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-900"}`}>
                        {row.is_posted ? "Posted" : "Draft"}
                      </span>
                    </td>
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      <div className="flex gap-2">
                        <button type="button" className="text-sky-600 text-xs font-semibold" onClick={() => navigate(`/dashboard/accounting-team/journal-entries/${row.id}`)}>
                          {row.is_posted ? "View" : "Edit"}
                        </button>
                        {!row.is_posted ? (
                          <button type="button" className="text-rose-600 text-xs font-semibold" onClick={() => handleDelete(row)}>
                            Delete
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </>
            }
          />
        </QbCard>
      </QbPageShell>
      <BulkImportModal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        entity="journal_entries"
        onComplete={() => void queryClient.invalidateQueries({ queryKey: ["journal-entries"] })}
      />
    </DashboardLayout>
  );
}
