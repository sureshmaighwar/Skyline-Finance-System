import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";

import { QbDocumentListShell } from "../components/accounting/qb/QbDocumentListShell";
import { QbSuppliersSummaryBanner } from "../components/accounting/qb/QbSuppliersSummaryBanner";
import { DashboardLayout } from "../components/dashboard-layout";
import { QbBackButton } from "../components/expenses/qb/QbBackButton";
import { QbCard, QbPageShell } from "../components/expenses/qb/QbShell";
import { QbSortableHeader } from "../components/expenses/qb/QbSortableHeader";
import { deleteSupplier, exportSuppliersCsv, fetchSuppliers, fetchSuppliersSummary, type SupplierListRow } from "../lib/accountingDocs";
import { formatAccountingMoney } from "../lib/utils";
import { ImportToolbarButton } from "../components/import/ImportToolbarButton";
import { useDebouncedValue } from "../lib/useDebouncedValue";
import "../styles/quickbooks-expenses.css";
import "../styles/quickbooks-bank.css";

export default function SuppliersPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("display_name");
  const [statusFilter, setStatusFilter] = useState<"" | "true" | "false">("");

  const debouncedSearch = useDebouncedValue(search, 350);

  const listQuery = useQuery({
    queryKey: ["suppliers", debouncedSearch, page, ordering, statusFilter],
    queryFn: () =>
      fetchSuppliers({
        search: debouncedSearch,
        page,
        limit: 20,
        ordering,
        is_active: statusFilter || undefined,
      }),
    placeholderData: keepPreviousData,
  });

  const summaryQuery = useQuery({
    queryKey: ["suppliers-summary"],
    queryFn: fetchSuppliersSummary,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteSupplier,
    onSuccess: () => {
      toast.success("Supplier deleted.");
      void queryClient.invalidateQueries({ queryKey: ["suppliers"] });
      void queryClient.invalidateQueries({ queryKey: ["suppliers-summary"] });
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

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title="Suppliers" subtitle="Vendor master for bills and payables.">
      <QbBackButton fallbackPath="/dashboard/accounting-team/bank-accounts" />
      <QbPageShell
        title="Suppliers"
        className="qb-page-compact"
        actions={
          <button type="button" onClick={() => navigate("/dashboard/accounting-team/suppliers/new")} className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold">
            New supplier
          </button>
        }
      >
        <QbSuppliersSummaryBanner summary={summaryQuery.data} isLoading={summaryQuery.isLoading} />
        <QbCard className="overflow-hidden">
          <QbDocumentListShell
            colSpan={7}
            isLoading={listQuery.isLoading && !listQuery.data}
            isError={listQuery.isError}
            isEmpty={!listQuery.isLoading && rows.length === 0}
            emptyTitle="No suppliers yet"
            onRetry={() => void listQuery.refetch()}
            emptyAction={
              <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold" onClick={() => navigate("/dashboard/accounting-team/suppliers/new")}>
                New supplier
              </button>
            }
            page={page}
            totalPages={listQuery.data?.total_pages ?? 1}
            onPageChange={setPage}
            toolbar={
              <>
                <div className="qb-list-toolbar-filters">
                  <input
                    value={search}
                    onChange={(e) => {
                      setSearch(e.target.value);
                      setPage(1);
                    }}
                    placeholder="Search suppliers…"
                    className="qb-input min-w-[200px] flex-1 rounded-lg border px-3 py-2.5 text-sm"
                  />
                  <div className="flex flex-wrap gap-2">
                    {(["", "true", "false"] as const).map((val) => (
                      <button
                        key={val || "all"}
                        type="button"
                        onClick={() => {
                          setStatusFilter(val);
                          setPage(1);
                        }}
                        className={`rounded-full px-3 py-1.5 text-xs font-semibold ${statusFilter === val ? "bg-slate-800 text-white" : "border border-slate-200 bg-white text-slate-600"}`}
                      >
                        {val === "" ? "All" : val === "true" ? "Active" : "Inactive"}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="qb-list-toolbar-actions">
                  <ImportToolbarButton
                    entity="suppliers"
                    onComplete={() => {
                      void queryClient.invalidateQueries({ queryKey: ["suppliers"] });
                      void queryClient.invalidateQueries({ queryKey: ["suppliers-summary"] });
                    }}
                  />
                  <ImportToolbarButton
                    entity="supplier_transactions"
                    label="Import transactions"
                    onComplete={() => {
                      void queryClient.invalidateQueries({ queryKey: ["suppliers"] });
                      void queryClient.invalidateQueries({ queryKey: ["suppliers-summary"] });
                      void queryClient.invalidateQueries({ queryKey: ["bills"] });
                      void queryClient.invalidateQueries({ queryKey: ["expenses"] });
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => void exportSuppliersCsv({ search: debouncedSearch, is_active: statusFilter || undefined })}
                    className="rounded-lg border px-3 py-2 text-sm hover:bg-slate-50"
                  >
                    Export CSV
                  </button>
                </div>
              </>
            }
            header={
              <thead className="border-b text-[11px] uppercase text-slate-500">
                <tr>
                  <QbSortableHeader label="Display name" sortKey="display_name" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <QbSortableHeader label="Company" sortKey="company_name" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <QbSortableHeader label="Currency" sortKey="currency_code" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
                  <th className="px-4 py-3 text-left font-semibold">Email</th>
                  <th className="px-4 py-3 text-left font-semibold">Phone</th>
                  <QbSortableHeader label="Open balance" sortKey="open_balance" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} align="right" />
                  <th className="px-4 py-3 text-left font-semibold">Actions</th>
                </tr>
              </thead>
            }
            rows={
              <>
                {rows.map((row: SupplierListRow) => (
                  <tr key={row.id} className="cursor-pointer border-b hover:bg-sky-50/60" onClick={() => navigate(`/dashboard/accounting-team/suppliers/${row.id}`)}>
                    <td className="px-4 py-3 font-medium">{row.display_name}</td>
                    <td className="px-4 py-3">{row.company_name || "—"}</td>
                    <td className="px-4 py-3">{row.currency_code}</td>
                    <td className="px-4 py-3">{row.email || "—"}</td>
                    <td className="px-4 py-3">{row.phone || "—"}</td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      {formatAccountingMoney(row.open_balance, row.currency_code || "EGP")}
                    </td>
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      <button type="button" className="mr-2 text-sky-600 text-xs font-semibold" onClick={() => navigate(`/dashboard/accounting-team/suppliers/${row.id}`)}>
                        Edit
                      </button>
                      <button type="button" className="text-rose-600 text-xs font-semibold" onClick={() => window.confirm("Delete supplier?") && deleteMutation.mutate(row.id)}>
                        Delete
                      </button>
                    </td>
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
