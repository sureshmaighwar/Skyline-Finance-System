import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { fetchBankAccounts } from "../lib/bankAccounts";
import { buildChartAccountTreeOptions } from "../lib/chartAccountTree";
import { ExportMenuButton } from "../components/export/ExportMenuButton";
import {
  EXPENSE_COLUMNS,
  type ExpenseColumnId,
  type ExpenseListRow,
  exportExpenses,
  fetchExpenses,
  formatExpenseMoney,
  last12MonthsRange,
} from "../lib/expenses";
import { DashboardLayout } from "../components/dashboard-layout";
import { ExpenseRowActionMenu } from "../components/expenses/ExpenseRowActionMenu";
import { ExpenseBulkDeleteConfirmBody, ExpenseDeleteConfirmBody } from "../components/expenses/ExpenseDeleteConfirmBody";
import { QbBatchBar } from "../components/expenses/qb/QbBatchBar";
import {
  QbCard,
  QbDrawer,
  QbFilterBar,
  QbPageShell,
  QbSearchableSelect,
  QbSplitButton,
  QbSubTabs,
} from "../components/expenses/qb/QbShell";
import { Button, Modal } from "../components/ui";
import { ImportToolbarButton } from "../components/import/ImportToolbarButton";
import { QbListFooterMeta, sortHintFromOrdering } from "../components/accounting/qb/QbListFooterMeta";
import { useListSearchFilters } from "../lib/useListSearchFilters";
import "../styles/quickbooks-expenses.css";

const COLUMN_STORAGE_KEY = "skyline_expenses_columns";

type ConfirmState =
  | { kind: "single"; row: ExpenseListRow }
  | { kind: "bulk"; ids: number[]; rows: ExpenseListRow[]; totalLabel: string }
  | null;

const DATE_PRESETS = [
  { label: "Last 12 months", ...last12MonthsRange() },
  {
    label: "This month",
    from: new Date(new Date().getFullYear(), new Date().getMonth(), 1).toISOString().slice(0, 10),
    to: new Date().toISOString().slice(0, 10),
  },
  {
    label: "Last 30 days",
    from: new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10),
    to: new Date().toISOString().slice(0, 10),
  },
  {
    label: "This year",
    from: new Date(new Date().getFullYear(), 0, 1).toISOString().slice(0, 10),
    to: new Date().toISOString().slice(0, 10),
  },
] as const;

function sortFieldForColumn(colId: ExpenseColumnId): string | null {
  if (colId === "payee_label") return "payee_room__room_number";
  if (colId === "action" || colId === "category_summary") return null;
  return colId;
}

function readColumns(): ExpenseColumnId[] {
  try {
    const raw = sessionStorage.getItem(COLUMN_STORAGE_KEY);
    if (raw) return JSON.parse(raw) as ExpenseColumnId[];
  } catch {
    /* ignore */
  }
  return EXPENSE_COLUMNS.filter((c) => c.default).map((c) => c.id);
}

export default function ExpensesPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const defaultRange = last12MonthsRange();

  const { search, debouncedSearch, onSearchChange, page, setPage } = useListSearchFilters();
  const [dateFrom, setDateFrom] = useState(defaultRange.from);
  const [dateTo, setDateTo] = useState(defaultRange.to);
  const [dateLabel, setDateLabel] = useState("Last 12 months");
  const [ordering, setOrdering] = useState("-payment_date");
  const [filterOpen, setFilterOpen] = useState(false);
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [visibleColumns, setVisibleColumns] = useState<ExpenseColumnId[]>(readColumns);
  const [selected, setSelected] = useState<number[]>([]);
  const [confirmState, setConfirmState] = useState<ConfirmState>(null);
  const [advanced, setAdvanced] = useState({
    payee_room_id: "",
    category_id: "",
    payment_account_id: "",
    currency: "",
    billable: "",
  });
  const [roomSearch, setRoomSearch] = useState("");

  useEffect(() => {
    sessionStorage.setItem(COLUMN_STORAGE_KEY, JSON.stringify(visibleColumns));
  }, [visibleColumns]);

  const categoriesQuery = useQuery({
    queryKey: ["chart-accounts-expense-list"],
    queryFn: async () =>
      (
        await fetchBankAccounts({
          is_active: "true",
          limit: 500,
          ordering: "code",
          include_balance: "false",
        })
      ).results,
  });

  const roomsQuery = useQuery({
    queryKey: ["rooms-dropdown-expenses", roomSearch],
    queryFn: async () => {
      const q = roomSearch ? `?search=${encodeURIComponent(roomSearch)}` : "";
      return apiData<{ id: number; label: string }[]>(await api.get(`/api/rooms/dropdown/${q}`));
    },
  });

  const categoryOptions = useMemo(
    () => buildChartAccountTreeOptions(categoriesQuery.data ?? [], "filter_expense"),
    [categoriesQuery.data],
  );

  const accountOptions = categoryOptions;

  const roomOptions = useMemo(
    () => (roomsQuery.data ?? []).map((r) => ({ value: String(r.id), label: r.label })),
    [roomsQuery.data],
  );

  const listLimit = 20;

  const listQuery = useQuery({
    queryKey: ["expenses", debouncedSearch, dateFrom, dateTo, page, ordering, advanced],
    queryFn: () =>
      fetchExpenses({
        search: debouncedSearch,
        date_from: dateFrom,
        date_to: dateTo,
        page,
        limit: listLimit,
        ordering,
        payee_room_id: advanced.payee_room_id || undefined,
        category_id: advanced.category_id || undefined,
        payment_account_id: advanced.payment_account_id || undefined,
        currency: advanced.currency || undefined,
        billable: advanced.billable || undefined,
      }),
    placeholderData: (prev) => prev,
  });

  const deleteMutation = useMutation({
    mutationFn: async (id: number) => apiData(await api.delete(`/api/expenses/${id}/`)),
    onSuccess: () => {
      toast.success("Expense deleted.");
      setConfirmState(null);
      void queryClient.invalidateQueries({ queryKey: ["expenses"] });
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Delete failed."),
  });

  const bulkDeleteMutation = useMutation({
    mutationFn: async (ids: number[]) => apiData(await api.post("/api/expenses/bulk-delete/", { ids })),
    onSuccess: () => {
      toast.success("Deleted selected expenses.");
      setSelected([]);
      setConfirmState(null);
      void queryClient.invalidateQueries({ queryKey: ["expenses"] });
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Delete failed."),
  });

  const categoryPatchMutation = useMutation({
    mutationFn: async ({ id, category_id }: { id: number; category_id: number | null }) =>
      apiData(await api.patch(`/api/expenses/${id}/listing-category/`, { category_id })),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["expenses"] }),
  });

  const rows = listQuery.data?.results ?? [];
  const filterCount = Object.values(advanced).filter(Boolean).length;

  const selectedRows = useMemo(() => rows.filter((r) => selected.includes(r.id)), [rows, selected]);

  const selectedTotalEgp = useMemo(() => {
    return selectedRows.reduce((sum, row) => sum + (Number.parseFloat(row.total_egp) || 0), 0);
  }, [selectedRows]);

  const toggleColumn = (id: ExpenseColumnId) => {
    setVisibleColumns((prev) => (prev.includes(id) ? prev.filter((c) => c !== id) : [...prev, id]));
  };

  const toggleSort = (field: string) => {
    setOrdering((prev) => (prev === field ? `-${field}` : prev === `-${field}` ? field : `-${field}`));
  };

  const applyDatePreset = (preset: (typeof DATE_PRESETS)[number]) => {
    setDateFrom(preset.from);
    setDateTo(preset.to);
    setDateLabel(preset.label);
    setPage(1);
  };

  const applyFilters = () => {
    setFilterOpen(false);
    setPage(1);
  };

  const clearAdvancedFilters = () => {
    setAdvanced({ payee_room_id: "", category_id: "", payment_account_id: "", currency: "", billable: "" });
    setPage(1);
  };

  const openBulkDeleteConfirm = () => {
    setConfirmState({
      kind: "bulk",
      ids: selected,
      rows: selectedRows,
      totalLabel: formatExpenseMoney(selectedTotalEgp, "EGP"),
    });
  };

  const handleConfirmDelete = () => {
    if (!confirmState) return;
    if (confirmState.kind === "single") {
      deleteMutation.mutate(confirmState.row.id);
    } else {
      bulkDeleteMutation.mutate(confirmState.ids);
    }
  };

  const renderCell = (row: ExpenseListRow, col: ExpenseColumnId) => {
    switch (col) {
      case "payment_date":
        return new Date(`${row.payment_date}T12:00:00`).toLocaleDateString("en-US");
      case "type":
        return row.type;
      case "ref_no":
        return row.ref_no;
      case "payee_label":
        return row.payee_label || "—";
      case "category_summary":
        return (
          <div onClick={(e) => e.stopPropagation()} className="min-w-[160px]">
            <QbSearchableSelect
              value={row.category_id ? String(row.category_id) : ""}
              placeholder={row.category_summary || "Choose category"}
              options={categoryOptions}
              treeMode
              onChange={(v) =>
                categoryPatchMutation.mutate({ id: row.id, category_id: v ? Number(v) : null })
              }
            />
          </div>
        );
      case "subtotal":
        return formatExpenseMoney(row.subtotal, row.currency_code);
      case "tax_total":
        return formatExpenseMoney(row.tax_total, row.currency_code);
      case "total":
        return formatExpenseMoney(row.total, row.currency_code);
      case "action":
        return (
          <div className="min-w-[7.5rem] whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
            <ExpenseRowActionMenu
              onViewEdit={() => navigate(`/dashboard/accounting-team/expenses/${row.id}`)}
              onDuplicate={() => navigate(`/dashboard/accounting-team/expenses/new?duplicate=${row.id}`)}
              onDelete={() => setConfirmState({ kind: "single", row })}
            />
          </div>
        );
      default:
        return null;
    }
  };

  const deleting = deleteMutation.isPending || bulkDeleteMutation.isPending;

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Expenses" subtitle="QuickBooks-style expense transactions">
      <QbPageShell
        title="Expenses"
        actions={
          <>
            <a href="#" className="qb-no-print hidden text-sm text-slate-500 sm:inline">
              Give feedback
            </a>
            <QbSplitButton
              label="New transaction"
              onPrimary={() => navigate("/dashboard/accounting-team/expenses/new")}
              options={[{ label: "Expense", onClick: () => navigate("/dashboard/accounting-team/expenses/new") }]}
            />
            <ImportToolbarButton
              entity="expenses"
              onComplete={() => void queryClient.invalidateQueries({ queryKey: ["expenses"] })}
            />
          </>
        }
      >
        <QbSubTabs />
        <QbCard className={selected.length > 0 ? "overflow-visible" : "overflow-hidden"}>
          <QbFilterBar
            search={search}
            onSearchChange={onSearchChange}
            dateLabel={dateLabel}
            onDateClick={() => setFilterOpen(true)}
            onFilterClick={() => setFilterOpen(true)}
            filterCount={filterCount}
            exportSlot={
              <ExportMenuButton
                label="📤"
                onExport={(format) =>
                  exportExpenses(format, {
                    search: debouncedSearch,
                    date_from: dateFrom,
                    date_to: dateTo,
                    ...advanced,
                  })
                }
              />
            }
            onPrint={() => window.print()}
            onColumnsClick={() => setColumnsOpen(true)}
            transactionType="all"
            onTransactionTypeChange={() => undefined}
          />

          {selected.length > 0 ? (
            <QbBatchBar
              label={`${selected.length} transaction${selected.length === 1 ? "" : "s"}: ${formatExpenseMoney(selectedTotalEgp, "EGP")}`}
              onDelete={openBulkDeleteConfirm}
              onClearSelection={() => setSelected([])}
              deleting={deleting}
            />
          ) : null}

          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="border-b border-[var(--qb-border)] text-[11px] uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-3 py-3">
                    <input
                      type="checkbox"
                      checked={rows.length > 0 && selected.length === rows.length}
                      onChange={(e) => setSelected(e.target.checked ? rows.map((r) => r.id) : [])}
                    />
                  </th>
                  {EXPENSE_COLUMNS.filter((c) => visibleColumns.includes(c.id)).map((col) => {
                    const sortField = sortFieldForColumn(col.id);
                    return (
                    <th
                      key={col.id}
                      className={`px-3 py-3 font-medium ${sortField ? "cursor-pointer" : ""}`}
                      onClick={() => sortField && toggleSort(sortField)}
                    >
                      {col.label}
                    </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {listQuery.isLoading ? (
                  <tr>
                    <td colSpan={12} className="px-4 py-8 text-center text-slate-400">
                      Loading…
                    </td>
                  </tr>
                ) : rows.length === 0 ? (
                  <tr>
                    <td colSpan={12} className="px-4 py-8 text-center text-slate-400">
                      No expenses found.
                    </td>
                  </tr>
                ) : (
                  rows.map((row) => (
                    <tr
                      key={row.id}
                      className="cursor-pointer border-b border-slate-100 hover:bg-[#f0f1f3]"
                      onClick={() => navigate(`/dashboard/accounting-team/expenses/${row.id}`)}
                    >
                      <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          checked={selected.includes(row.id)}
                          onChange={(e) =>
                            setSelected((prev) => (e.target.checked ? [...prev, row.id] : prev.filter((id) => id !== row.id)))
                          }
                        />
                      </td>
                      {EXPENSE_COLUMNS.filter((c) => visibleColumns.includes(c.id)).map((col) => (
                        <td key={col.id} className="px-3 py-2 align-top">
                          {renderCell(row, col.id)}
                        </td>
                      ))}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="qb-no-print flex items-center justify-between border-t px-4 py-3 text-sm text-slate-600">
            <QbListFooterMeta
              page={page}
              limit={listLimit}
              totalCount={listQuery.data?.count ?? 0}
              itemLabel="expense"
              sortHint={sortHintFromOrdering(ordering)}
            />
            <div className="flex gap-2">
              <button type="button" disabled={page <= 1} className="rounded border px-3 py-1 disabled:opacity-40" onClick={() => setPage((p) => p - 1)}>
                Prev
              </button>
              <button
                type="button"
                disabled={page >= (listQuery.data?.total_pages ?? 1)}
                className="rounded border px-3 py-1 disabled:opacity-40"
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          </div>
        </QbCard>
      </QbPageShell>

      <Modal
        open={confirmState !== null}
        onClose={() => setConfirmState(null)}
        title={
          confirmState?.kind === "bulk"
            ? `Delete ${confirmState.rows.length} expenses?`
            : confirmState?.kind === "single"
              ? `Delete expense #${confirmState.row.ref_no}?`
              : "Delete expense?"
        }
        description="This can't be undone."
        maxWidthClass="max-w-lg"
      >
        {confirmState?.kind === "single" ? <ExpenseDeleteConfirmBody row={confirmState.row} /> : null}
        {confirmState?.kind === "bulk" ? (
          <ExpenseBulkDeleteConfirmBody rows={confirmState.rows} totalLabel={confirmState.totalLabel} />
        ) : null}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirmState(null)} disabled={deleting}>
            Cancel
          </Button>
          <Button variant="danger" onClick={handleConfirmDelete} disabled={deleting}>
            {deleting ? "Deleting…" : "Delete"}
          </Button>
        </div>
      </Modal>

      <QbDrawer open={filterOpen} title="Filters" subtitle={dateLabel} onClose={() => setFilterOpen(false)}>
        <div className="space-y-4 text-sm">
          <div>
            <label className="mb-2 block text-xs font-medium text-slate-500">Date range</label>
            <div className="flex flex-wrap gap-2">
              {DATE_PRESETS.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  className={`rounded border px-2 py-1 text-xs ${dateLabel === preset.label ? "border-[var(--qb-green)] bg-[var(--qb-green-light)]" : "border-slate-200"}`}
                  onClick={() => applyDatePreset(preset)}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-500">Date from</label>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => {
                setDateFrom(e.target.value);
                setDateLabel("Custom");
              }}
              className="w-full rounded border px-3 py-2"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-500">Date to</label>
            <input
              type="date"
              value={dateTo}
              onChange={(e) => {
                setDateTo(e.target.value);
                setDateLabel("Custom");
              }}
              className="w-full rounded border px-3 py-2"
            />
          </div>
          <QbSearchableSelect
            label="Payee"
            value={advanced.payee_room_id}
            options={roomOptions}
            onSearchChange={setRoomSearch}
            onChange={(v) => setAdvanced((a) => ({ ...a, payee_room_id: v }))}
          />
          <QbSearchableSelect
            label="Category"
            value={advanced.category_id}
            options={categoryOptions}
            treeMode
            onChange={(v) => setAdvanced((a) => ({ ...a, category_id: v }))}
          />
          <QbSearchableSelect
            label="Payment account"
            value={advanced.payment_account_id}
            options={accountOptions}
            treeMode
            onChange={(v) => setAdvanced((a) => ({ ...a, payment_account_id: v }))}
          />
          <div>
            <label className="mb-1 block text-xs text-slate-500">Currency</label>
            <input value={advanced.currency} onChange={(e) => setAdvanced((a) => ({ ...a, currency: e.target.value }))} className="w-full rounded border px-3 py-2" placeholder="EGP, USD…" />
          </div>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={advanced.billable === "true"} onChange={(e) => setAdvanced((a) => ({ ...a, billable: e.target.checked ? "true" : "" }))} />
            Billable only
          </label>
          <div className="flex gap-2">
            <button type="button" className="flex-1 rounded border py-2 text-sm" onClick={clearAdvancedFilters}>
              Clear
            </button>
            <button type="button" className="qb-btn-primary flex-1 rounded py-2" onClick={applyFilters}>
              Apply
            </button>
          </div>
        </div>
      </QbDrawer>

      <QbDrawer open={columnsOpen} title="Customize columns" onClose={() => setColumnsOpen(false)}>
        <div className="space-y-2">
          {EXPENSE_COLUMNS.map((col) => (
            <label key={col.id} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={visibleColumns.includes(col.id)} onChange={() => toggleColumn(col.id)} />
              {col.label}
            </label>
          ))}
        </div>
      </QbDrawer>
    </DashboardLayout>
  );
}
