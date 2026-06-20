import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import { QbDocumentListShell } from "../components/accounting/qb/QbDocumentListShell";
import { QbListFooterMeta, sortHintFromOrdering } from "../components/accounting/qb/QbListFooterMeta";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell, QbSplitButton } from "../components/expenses/qb/QbShell";
import { QbSortableHeader } from "../components/expenses/qb/QbSortableHeader";
import { ExportMenuButton } from "../components/export/ExportMenuButton";
import { deleteJournalEntry, exportJournalEntries, fetchJournalEntries, unvoidJournalEntry, voidJournalEntry, type JournalEntryListRow } from "../lib/accountingDocs";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { getApiErrorMessage } from "../lib/apiErrors";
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
  const [statusFilter, setStatusFilter] = useState<"" | "draft" | "posted" | "voided">("");
  const [importOpen, setImportOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<JournalEntryListRow | null>(null);
  const [voidTarget, setVoidTarget] = useState<JournalEntryListRow | null>(null);
  const [unvoidTarget, setUnvoidTarget] = useState<JournalEntryListRow | null>(null);

  const debouncedSearch = useDebouncedValue(search, 350);
  const listLimit = 20;

  const listQuery = useQuery({
    queryKey: ["journal-entries", debouncedSearch, dateFrom, dateTo, page, ordering, statusFilter],
    queryFn: () =>
      fetchJournalEntries({
        search: debouncedSearch,
        date_from: dateFrom,
        date_to: dateTo,
        page,
        limit: listLimit,
        ordering,
        status: statusFilter || undefined,
      }),
    placeholderData: keepPreviousData,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteJournalEntry,
    onSuccess: () => {
      toast.success("Journal entry deleted.");
      setDeleteTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["journal-entries"] });
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Delete failed.")),
  });

  const voidMutation = useMutation({
    mutationFn: voidJournalEntry,
    onSuccess: () => {
      toast.success("Journal entry voided. Register amounts were reversed.");
      setVoidTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["journal-entries"] });
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Void failed.")),
  });

  const unvoidMutation = useMutation({
    mutationFn: unvoidJournalEntry,
    onSuccess: () => {
      toast.success("Journal entry unvoided and re-posted to the register.");
      setUnvoidTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["journal-entries"] });
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Unvoid failed.")),
  });

  const rows = listQuery.data?.results ?? [];
  const sortDir = ordering.startsWith("-") ? "desc" : "asc";
  const activeSortKey = ordering.startsWith("-") ? ordering.slice(1) : ordering;

  const toggleSort = (key: string) => {
    setOrdering((prev) => (prev === key ? `-${key}` : prev === `-${key}` ? key : `-${key}`));
    setPage(1);
  };

  const handleDelete = (row: JournalEntryListRow) => {
    if (row.is_voided) {
      toast.error("Voided journal entries cannot be deleted.");
      return;
    }
    if (row.is_posted) {
      toast.error("Posted journal entries cannot be deleted. Use Void instead.");
      return;
    }
    setDeleteTarget(row);
  };

  const statusBadge = (row: JournalEntryListRow) => {
    if (row.is_voided) return { label: "Voided", className: "bg-slate-200 text-slate-700" };
    if (row.is_posted) return { label: "Posted", className: "bg-emerald-100 text-emerald-800" };
    return { label: "Draft", className: "bg-amber-100 text-amber-900" };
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
            footerExtra={
              <QbListFooterMeta
                page={page}
                limit={listLimit}
                totalCount={listQuery.data?.count ?? 0}
                itemLabel="journal entry"
                itemLabelPlural="journal entries"
                sortHint={sortHintFromOrdering(ordering)}
              />
            }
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
                <div className="flex flex-wrap gap-1">
                  {([
                    ["", "All"],
                    ["draft", "Draft"],
                    ["posted", "Posted"],
                    ["voided", "Voided"],
                  ] as const).map(([value, label]) => (
                    <button
                      key={value || "all"}
                      type="button"
                      className={`rounded-full px-3 py-1 text-xs font-semibold ${
                        statusFilter === value ? "bg-sky-600 text-white" : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                      }`}
                      onClick={() => {
                        setStatusFilter(value);
                        setPage(1);
                      }}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <ExportMenuButton
                  onExport={(format) => exportJournalEntries(format, { search: debouncedSearch, date_from: dateFrom, date_to: dateTo, status: statusFilter || undefined })}
                />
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
                {rows.map((row) => {
                  const badge = statusBadge(row);
                  return (
                  <tr key={row.id} className="cursor-pointer border-b border-slate-100 hover:bg-sky-50/60" onClick={() => navigate(`/dashboard/accounting-team/journal-entries/${row.id}`)}>
                    <td className="px-4 py-3 font-medium">{row.journal_no}</td>
                    <td className="px-4 py-3">{row.journal_date}</td>
                    <td className="px-4 py-3">{row.currency_code}</td>
                    <td className="max-w-[240px] truncate px-4 py-3" dir="auto">
                      {row.memo || "—"}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">{row.total_debit}</td>
                    <td className="px-4 py-3">
                      <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${badge.className}`}>
                        {badge.label}
                      </span>
                    </td>
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      <div className="flex flex-wrap gap-2">
                        <button type="button" className="text-sky-600 text-xs font-semibold" onClick={() => navigate(`/dashboard/accounting-team/journal-entries/${row.id}`)}>
                          {row.is_posted || row.is_voided ? "View" : "Edit"}
                        </button>
                        {!row.is_posted && !row.is_voided ? (
                          <button type="button" className="text-rose-600 text-xs font-semibold" onClick={() => handleDelete(row)}>
                            Delete
                          </button>
                        ) : null}
                        {row.is_posted && !row.is_voided ? (
                          <button type="button" className="text-amber-700 text-xs font-semibold" onClick={() => setVoidTarget(row)}>
                            Void
                          </button>
                        ) : null}
                        {row.is_voided ? (
                          <button type="button" className="text-emerald-700 text-xs font-semibold" onClick={() => setUnvoidTarget(row)}>
                            Unvoid
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                  );
                })}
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
      <ConfirmDialog
        open={deleteTarget !== null}
        title={deleteTarget ? `Delete journal #${deleteTarget.journal_no}?` : "Delete journal?"}
        loading={deleteMutation.isPending}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
      />
      <ConfirmDialog
        open={voidTarget !== null}
        title={voidTarget ? `Void journal #${voidTarget.journal_no}?` : "Void journal?"}
        description="This reverses register impact from the original post. The journal record is kept for audit."
        confirmLabel="Void"
        loading={voidMutation.isPending}
        onClose={() => setVoidTarget(null)}
        onConfirm={() => voidTarget && voidMutation.mutate(voidTarget.id)}
      />
      <ConfirmDialog
        open={unvoidTarget !== null}
        title={unvoidTarget ? `Unvoid journal #${unvoidTarget.journal_no}?` : "Unvoid journal?"}
        description="Re-posts to the register by removing void reversal entries."
        confirmLabel="Unvoid"
        loading={unvoidMutation.isPending}
        onClose={() => setUnvoidTarget(null)}
        onConfirm={() => unvoidTarget && unvoidMutation.mutate(unvoidTarget.id)}
      />
    </DashboardLayout>
  );
}
