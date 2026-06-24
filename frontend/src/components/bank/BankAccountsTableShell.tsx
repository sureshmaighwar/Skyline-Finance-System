import { useEffect, useMemo, useState, type ReactNode } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Download, Eye, Pencil, Plus, Settings, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { BankAccountChoiceModal } from "./BankAccountChoiceModal";
import { QbBatchBar } from "../expenses/qb/QbBatchBar";
import { QbSortableHeader } from "../expenses/qb/QbSortableHeader";
import { QbSplitButton } from "../expenses/qb/QbShell";
import { BulkImportModal } from "../import/BulkImportModal";
import { GlAllAccountsImportModal } from "../import/GlAllAccountsImportModal";
import { QbListFooterMeta, sortHintFromOrdering } from "../accounting/qb/QbListFooterMeta";
import type { ImportEntity } from "../../lib/imports";
import { Modal, Pagination } from "../ui";
import {
  deleteBankAccount,
  exportBankAccountsCsv,
  fetchBankAccounts,
  formatBankMoney,
  type BankAccountRow,
} from "../../lib/bankAccounts";
import { accountTypeLabel, ACCOUNT_TYPE_GROUPS } from "../../lib/bankAccountTypes";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { readSessionRole } from "../../lib/roleAccess";

export type BankAccountColumnId =
  | "code"
  | "name"
  | "account_type"
  | "currency"
  | "quickbooks_balance"
  | "bank_balance"
  | "description"
  | "is_active";

export const BANK_ACCOUNT_COLUMNS: { id: BankAccountColumnId; label: string; default: boolean; sortKey?: string }[] = [
  { id: "code", label: "Number", default: true, sortKey: "code" },
  { id: "name", label: "Name", default: true, sortKey: "name" },
  { id: "account_type", label: "Account Type", default: true, sortKey: "account_type" },
  { id: "currency", label: "Currency", default: true, sortKey: "currency_code" },
  { id: "quickbooks_balance", label: "QuickBooks Balance", default: false, sortKey: "starting_balance" },
  { id: "bank_balance", label: "Bank Balance", default: true, sortKey: "bank_balance" },
  { id: "description", label: "Description", default: false },
  { id: "is_active", label: "Status", default: false, sortKey: "is_active" },
];

const COLUMN_STORAGE_KEY = "skyline_bank_accounts_columns_v3";
const LEGACY_COLUMN_STORAGE_KEYS = ["skyline_bank_accounts_columns_v2", "skyline_bank_accounts_columns_v1"];
const PAGE_SIZE_STORAGE_KEY = "skyline_bank_accounts_page_size";

const PAGE_SIZE_OPTIONS = [10, 20, 50, 100] as const;

function defaultVisibleColumns(): BankAccountColumnId[] {
  return BANK_ACCOUNT_COLUMNS.filter((c) => c.default).map((c) => c.id);
}

function readColumns(hideQuickBooksBalance = true): BankAccountColumnId[] {
  try {
    const raw = sessionStorage.getItem(COLUMN_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as BankAccountColumnId[];
      if (hideQuickBooksBalance) {
        return parsed.filter((id) => id !== "quickbooks_balance");
      }
      return parsed;
    }
    for (const legacyKey of LEGACY_COLUMN_STORAGE_KEYS) {
      const legacyRaw = sessionStorage.getItem(legacyKey);
      if (legacyRaw) {
        const parsed = JSON.parse(legacyRaw) as BankAccountColumnId[];
        return hideQuickBooksBalance ? parsed.filter((id) => id !== "quickbooks_balance") : parsed;
      }
    }
  } catch {
    /* ignore */
  }
  return defaultVisibleColumns();
}

function readPageSize(): number {
  try {
    const raw = sessionStorage.getItem(PAGE_SIZE_STORAGE_KEY);
    const n = Number(raw);
    if (PAGE_SIZE_OPTIONS.includes(n as (typeof PAGE_SIZE_OPTIONS)[number])) return n;
  } catch {
    /* ignore */
  }
  return 20;
}

export type BankAccountsTableShellProps = {
  fixedAccountType?: string;
  hideAccountTypeFilter?: boolean;
  hideQuickBooksBalanceColumn?: boolean;
  newAccountPath?: string;
  toolbarExtra?: ReactNode;
};

export function BankAccountsTableShell({
  fixedAccountType,
  hideAccountTypeFilter = Boolean(fixedAccountType),
  hideQuickBooksBalanceColumn = false,
  newAccountPath = "/dashboard/accounting-team/bank-accounts/new",
  toolbarExtra,
}: BankAccountsTableShellProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [accountType, setAccountType] = useState(fixedAccountType ?? "");
  const [statusFilter, setStatusFilter] = useState<"" | "true" | "false">("");
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(readPageSize);
  const [ordering, setOrdering] = useState("code");
  const [visibleColumns, setVisibleColumns] = useState<BankAccountColumnId[]>(() =>
    readColumns(hideQuickBooksBalanceColumn),
  );
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [choiceAccount, setChoiceAccount] = useState<BankAccountRow | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [deleteTarget, setDeleteTarget] = useState<BankAccountRow | null>(null);
  const [importEntity, setImportEntity] = useState<ImportEntity | null>(null);
  const [glImportOpen, setGlImportOpen] = useState(false);
  const sessionRole = readSessionRole();
  const canUseMigrationMode = sessionRole === "accounting_head" || sessionRole === "admin";

  const debouncedSearch = useDebouncedValue(search, 350);
  const effectiveAccountType = fixedAccountType ?? accountType;

  useEffect(() => {
    sessionStorage.setItem(COLUMN_STORAGE_KEY, JSON.stringify(visibleColumns));
  }, [visibleColumns]);

  useEffect(() => {
    sessionStorage.setItem(PAGE_SIZE_STORAGE_KEY, String(limit));
  }, [limit]);

  const needsBalances = visibleColumns.includes("quickbooks_balance") || visibleColumns.includes("bank_balance");

  const listQuery = useQuery({
    queryKey: ["bank-accounts", debouncedSearch, effectiveAccountType, statusFilter, page, limit, ordering, "fast"],
    queryFn: () =>
      fetchBankAccounts({
        search: debouncedSearch,
        account_type: effectiveAccountType || undefined,
        is_active: statusFilter || undefined,
        page,
        limit,
        ordering,
        include_balance: "false",
      }),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });

  const balanceQuery = useQuery({
    queryKey: ["bank-accounts", debouncedSearch, effectiveAccountType, statusFilter, page, limit, ordering, "balances"],
    queryFn: () =>
      fetchBankAccounts({
        search: debouncedSearch,
        account_type: effectiveAccountType || undefined,
        is_active: statusFilter || undefined,
        page,
        limit,
        ordering,
        include_balance: "true",
      }),
    enabled: needsBalances && Boolean(listQuery.data),
    staleTime: 30_000,
  });

  const balanceById = useMemo(() => {
    const map = new Map<number, BankAccountRow>();
    for (const row of balanceQuery.data?.results ?? []) {
      map.set(row.id, row);
    }
    return map;
  }, [balanceQuery.data]);

  const rows = listQuery.data?.results ?? [];
  const totalCount = listQuery.data?.count ?? 0;
  const totalPages = Math.max(1, listQuery.data?.total_pages ?? 1);

  const deleteMutation = useMutation({
    mutationFn: (accountId: number) => deleteBankAccount(accountId),
    onSuccess: () => {
      toast.success("Account deleted.");
      setDeleteTarget(null);
      setSelectedIds(new Set());
      void queryClient.invalidateQueries({ queryKey: ["bank-accounts"] });
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Delete failed."),
  });

  const accountTypeOptions = useMemo(() => ACCOUNT_TYPE_GROUPS.flatMap((g) => g.options), []);

  const toggleSort = (key: string) => {
    setOrdering((prev) => (prev === key ? `-${key}` : prev === `-${key}` ? key : key));
    setPage(1);
  };

  const sortDir = ordering.startsWith("-") ? "desc" : "asc";
  const activeSortKey = ordering.startsWith("-") ? ordering.slice(1) : ordering;

  const toggleColumn = (id: BankAccountColumnId) => {
    setVisibleColumns((prev) => (prev.includes(id) ? prev.filter((c) => c !== id) : [...prev, id]));
  };

  const colVisible = (id: BankAccountColumnId) => visibleColumns.includes(id);

  const handleRowClick = (row: BankAccountRow) => {
    if (row.receptionist_register) {
      setChoiceAccount(row);
      return;
    }
    navigate(`/dashboard/accounting-team/bank-accounts/${row.id}/register`);
  };

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleSelectAll = () => {
    const ids = rows.map((r) => r.id);
    setSelectedIds((prev) => {
      const all = ids.every((i) => prev.has(i));
      if (all) return new Set();
      return new Set(ids);
    });
  };

  const handleBulkDelete = () => {
    const first = [...selectedIds][0];
    const row = rows.find((r) => r.id === first);
    if (row) setDeleteTarget(row);
  };

  const handleExport = async () => {
    try {
      await exportBankAccountsCsv({
        search: debouncedSearch,
        account_type: effectiveAccountType || undefined,
        is_active: statusFilter || undefined,
        ordering,
      });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Export failed.");
    }
  };

  return (
    <>
      <div className="qb-list-toolbar">
        <div className="qb-list-toolbar-filters">
          <input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Filter by name or number…"
            className="qb-input min-w-[200px] flex-1 rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm"
          />
          {!hideAccountTypeFilter ? (
            <select
              value={accountType}
              onChange={(e) => {
                setAccountType(e.target.value);
                setPage(1);
              }}
              className="rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm"
            >
              <option value="">All types</option>
              {accountTypeOptions.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          ) : null}
          <div className="flex flex-wrap gap-2">
            {(["", "true", "false"] as const).map((val) => (
              <button
                key={val || "all"}
                type="button"
                onClick={() => {
                  setStatusFilter(val);
                  setPage(1);
                }}
                className={`rounded-full px-3 py-1.5 text-xs font-semibold ${
                  statusFilter === val ? "bg-slate-800 text-white" : "border border-slate-200 bg-white text-slate-600"
                }`}
              >
                {val === "" ? "All" : val === "true" ? "Active" : "Inactive"}
              </button>
            ))}
          </div>
          <select
            value={limit}
            onChange={(e) => {
              setLimit(Number(e.target.value));
              setPage(1);
            }}
            className="rounded-lg border border-slate-200 bg-white px-2 py-2 text-sm"
            title="Rows per page"
          >
            {PAGE_SIZE_OPTIONS.map((n) => (
              <option key={n} value={n}>
                {n} / page
              </option>
            ))}
          </select>
        </div>
        <div className="qb-list-toolbar-actions">
          <div className="relative">
            <button
              type="button"
              onClick={() => setColumnsOpen((v) => !v)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
            >
              <Settings className="h-4 w-4" />
              Columns
            </button>
            {columnsOpen ? (
              <div className="absolute right-0 top-full z-50 mt-1 min-w-[200px] rounded-lg border border-slate-200 bg-white py-2 shadow-lg">
                {BANK_ACCOUNT_COLUMNS.map((col) => (
                  <label key={col.id} className="flex cursor-pointer items-center gap-2 px-3 py-1.5 text-sm hover:bg-slate-50">
                    <input type="checkbox" checked={visibleColumns.includes(col.id)} onChange={() => toggleColumn(col.id)} />
                    {col.label}
                  </label>
                ))}
              </div>
            ) : null}
          </div>
          <button
            type="button"
            onClick={() => void handleExport()}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-4 w-4" />
            Export
          </button>
          <QbSplitButton
            label="Import accounts (Account List)"
            onPrimary={() => setImportEntity("chart_of_accounts")}
            options={[
              { label: "Import GL All Accounts", onClick: () => setGlImportOpen(true) },
              { label: "Import account history (register)", onClick: () => setImportEntity("account_history") },
            ]}
          />
          {toolbarExtra}
          <button
            type="button"
            onClick={() => navigate(newAccountPath)}
            className="qb-btn-primary inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-sm font-semibold shadow-sm"
          >
            <Plus className="h-4 w-4" />
            New account
          </button>
        </div>
      </div>

      {selectedIds.size > 0 ? (
        <QbBatchBar
          label={`${selectedIds.size} selected`}
          onDelete={handleBulkDelete}
          onClearSelection={() => setSelectedIds(new Set())}
          deleting={deleteMutation.isPending}
        />
      ) : null}

      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead className="sticky top-0 z-10 border-b border-[var(--qb-border)] bg-white text-[11px] uppercase tracking-wide text-slate-500">
            <tr>
              <th className="w-10 px-4 py-3">
                <input type="checkbox" checked={rows.length > 0 && rows.every((r) => selectedIds.has(r.id))} onChange={toggleSelectAll} />
              </th>
              {colVisible("code") ? (
                <QbSortableHeader label="Number" sortKey="code" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
              ) : null}
              {colVisible("name") ? (
                <QbSortableHeader label="Name" sortKey="name" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
              ) : null}
              {colVisible("account_type") ? (
                <QbSortableHeader
                  label="Account Type"
                  sortKey="account_type"
                  activeSortKey={activeSortKey}
                  sortDir={sortDir}
                  onSort={toggleSort}
                />
              ) : null}
              {colVisible("currency") ? (
                <QbSortableHeader
                  label="Currency"
                  sortKey="currency_code"
                  activeSortKey={activeSortKey}
                  sortDir={sortDir}
                  onSort={toggleSort}
                />
              ) : null}
              {colVisible("quickbooks_balance") ? (
                <QbSortableHeader
                  label="QuickBooks Balance"
                  sortKey="quickbooks_balance"
                  activeSortKey={activeSortKey}
                  sortDir={sortDir}
                  onSort={toggleSort}
                  align="right"
                  title="Reference balance from QuickBooks Account List (static)"
                />
              ) : null}
              {colVisible("bank_balance") ? (
                <QbSortableHeader
                  label="Bank Balance"
                  sortKey="bank_balance"
                  activeSortKey={activeSortKey}
                  sortDir={sortDir}
                  onSort={toggleSort}
                  align="right"
                  title="Live register balance (GL cumulative Amount); QuickBooks reference is separate"
                />
              ) : null}
              {colVisible("description") ? <th className="px-4 py-3 text-left font-semibold">Description</th> : null}
              {colVisible("is_active") ? (
                <QbSortableHeader label="Status" sortKey="is_active" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
              ) : null}
              <th className="px-4 py-3 text-left font-semibold">Actions</th>
            </tr>
          </thead>
          <tbody>
            {listQuery.isError ? (
              <tr>
                <td colSpan={12} className="px-4 py-10 text-center">
                  <p className="text-rose-600">Failed to load accounts.</p>
                  <button type="button" className="mt-2 text-sm text-sky-600 hover:underline" onClick={() => void listQuery.refetch()}>
                    Retry
                  </button>
                </td>
              </tr>
            ) : listQuery.isLoading && !listQuery.data ? (
              <tr>
                <td colSpan={12} className="px-4 py-10 text-center text-slate-400">
                  Loading…
                </td>
              </tr>
            ) : rows.length === 0 ? (
              <tr>
                <td colSpan={12} className="px-4 py-10 text-center">
                  <p className="text-slate-500">No records yet.</p>
                  <button
                    type="button"
                    className="mt-3 inline-flex items-center gap-1 rounded-lg bg-[var(--qb-green)] px-4 py-2 text-sm font-medium text-white hover:opacity-90"
                    onClick={() => navigate(newAccountPath)}
                  >
                    <Plus className="h-4 w-4" />
                    New account
                  </button>
                </td>
              </tr>
            ) : (
              rows.map((row, i) => (
                <tr
                  key={row.id}
                  className={`cursor-pointer border-b border-slate-100 transition hover:bg-sky-50/60 ${i % 2 ? "bg-slate-50/40" : ""} ${listQuery.isFetching ? "opacity-70" : ""}`}
                  onClick={() => handleRowClick(row)}
                >
                  <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" checked={selectedIds.has(row.id)} onChange={() => toggleSelect(row.id)} />
                  </td>
                  {colVisible("code") ? <td className="px-4 py-3 font-medium text-slate-800">{row.code}</td> : null}
                  {colVisible("name") ? <td className="px-4 py-3 text-slate-700">{row.name}</td> : null}
                  {colVisible("account_type") ? (
                    <td className="px-4 py-3 text-slate-600">{row.account_type_label || accountTypeLabel(row.account_type)}</td>
                  ) : null}
                  {colVisible("currency") ? <td className="px-4 py-3">{row.currency_code}</td> : null}
                  {colVisible("quickbooks_balance") ? (
                    <td className="px-4 py-3 text-right tabular-nums">
                      {balanceQuery.isLoading && !balanceById.has(row.id) ? (
                        <span className="text-slate-400">…</span>
                      ) : (
                        formatBankMoney(
                          balanceById.get(row.id)?.quickbooks_balance ?? row.quickbooks_balance ?? "0",
                          row.currency_code,
                        )
                      )}
                    </td>
                  ) : null}
                  {colVisible("bank_balance") ? (
                    <td className="px-4 py-3 text-right tabular-nums">
                      {balanceQuery.isLoading && !balanceById.has(row.id) ? (
                        <span className="text-slate-400">…</span>
                      ) : (
                        formatBankMoney(balanceById.get(row.id)?.bank_balance ?? row.bank_balance, row.currency_code)
                      )}
                    </td>
                  ) : null}
                  {colVisible("description") ? (
                    <td className="max-w-[200px] truncate px-4 py-3 text-slate-600" title={row.description}>
                      {row.description || "—"}
                    </td>
                  ) : null}
                  {colVisible("is_active") ? (
                    <td className="px-4 py-3">
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs font-medium ${row.is_active ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-600"}`}
                      >
                        {row.is_active ? "Active" : "Inactive"}
                      </span>
                    </td>
                  ) : null}
                  <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                    <div className="flex items-center gap-1">
                      <button type="button" className="rounded p-1 text-slate-500 hover:bg-slate-100" title="View" onClick={() => handleRowClick(row)}>
                        <Eye className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        className="rounded p-1 text-sky-600 hover:bg-sky-50"
                        title="Edit"
                        onClick={() => navigate(`/dashboard/accounting-team/bank-accounts/${row.id}/edit`)}
                      >
                        <Pencil className="h-4 w-4" />
                      </button>
                      <button type="button" className="rounded p-1 text-rose-600 hover:bg-rose-50" title="Delete" onClick={() => setDeleteTarget(row)}>
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="flex flex-col gap-2 border-t border-slate-100 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <QbListFooterMeta
          page={page}
          limit={limit}
          totalCount={totalCount}
          itemLabel="account"
          sortHint={sortHintFromOrdering(ordering)}
        />
        <Pagination page={page} totalPages={totalPages} onPageChange={setPage} />
      </div>

      <BankAccountChoiceModal
        account={choiceAccount}
        open={choiceAccount !== null}
        onClose={() => setChoiceAccount(null)}
        onReceptionist={(a) => {
          setChoiceAccount(null);
          navigate(`/dashboard/accounting-team/bank-accounts/${a.id}/receptionist`);
        }}
        onRegister={(a) => {
          setChoiceAccount(null);
          navigate(`/dashboard/accounting-team/bank-accounts/${a.id}/register`);
        }}
      />

      <Modal open={deleteTarget !== null} onClose={() => setDeleteTarget(null)} title="Delete account?" maxWidthClass="max-w-md">
        <p className="text-sm text-slate-600">
          Delete <strong>{deleteTarget?.code}</strong> — {deleteTarget?.name}? This fails if the account has register entries.
        </p>
        <div className="mt-6 flex justify-end gap-2">
          <button type="button" onClick={() => setDeleteTarget(null)} className="rounded-lg border px-4 py-2 text-sm">
            Cancel
          </button>
          <button
            type="button"
            disabled={deleteMutation.isPending}
            onClick={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
            className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60"
          >
            Delete
          </button>
        </div>
      </Modal>

      {importEntity ? (
        <BulkImportModal
          open
          entity={importEntity}
          onClose={() => setImportEntity(null)}
          onSwitchEntity={(next) => setImportEntity(next)}
          onComplete={() => {
            void queryClient.invalidateQueries({ queryKey: ["bank-accounts"] });
            setImportEntity(null);
          }}
        />
      ) : null}

      <GlAllAccountsImportModal
        open={glImportOpen}
        onClose={() => setGlImportOpen(false)}
        organizationId={1}
        canUseMigrationMode={canUseMigrationMode}
      />
    </>
  );
}
