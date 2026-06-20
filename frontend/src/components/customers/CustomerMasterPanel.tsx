import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { QbListFooterMeta, sortHintFromOrdering } from "../accounting/qb/QbListFooterMeta";
import { QbSortableHeader } from "../expenses/qb/QbSortableHeader";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import {
  deleteCustomer,
  fetchCustomersPaginated,
  type CustomerListRow,
} from "../../lib/accountingDocs";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { CustomerFormDrawer } from "./CustomerFormDrawer";

export function CustomerMasterPanel() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("display_name");
  const [statusFilter, setStatusFilter] = useState<"" | "true" | "false">("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editId, setEditId] = useState<number | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<CustomerListRow | null>(null);
  const listLimit = 25;
  const debouncedSearch = useDebouncedValue(search, 350);

  const listQuery = useQuery({
    queryKey: ["customers-master", debouncedSearch, page, ordering, statusFilter],
    queryFn: () =>
      fetchCustomersPaginated({
        search: debouncedSearch,
        page,
        limit: listLimit,
        ordering,
        is_active: statusFilter || undefined,
      }),
    placeholderData: keepPreviousData,
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => deleteCustomer(id),
    onSuccess: () => {
      toast.success("Customer removed.");
      void queryClient.invalidateQueries({ queryKey: ["customers-master"] });
      void queryClient.invalidateQueries({ queryKey: ["customers-dropdown"] });
      void queryClient.invalidateQueries({ queryKey: ["customers"] });
      setDeleteTarget(null);
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Delete failed."),
  });

  const results = listQuery.data?.results ?? [];
  const totalCount = listQuery.data?.count ?? 0;
  const totalPages = listQuery.data?.total_pages ?? 1;
  const sortDir = ordering.startsWith("-") ? "desc" : "asc";
  const activeSortKey = ordering.startsWith("-") ? ordering.slice(1) : ordering;

  const toggleSort = (key: string) => {
    setOrdering((prev) => (prev === key ? `-${key}` : prev === `-${key}` ? key : key));
    setPage(1);
  };

  return (
    <div className="space-y-4 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">
          Customer master for projects and reporting.{" "}
          <Link to="/dashboard/accounting-team/projects" className="qb-link font-semibold">
            Open Projects →
          </Link>
        </p>
        <button
          type="button"
          className="qb-btn-primary inline-flex items-center gap-1 rounded px-3 py-2 text-sm"
          onClick={() => {
            setEditId(null);
            setDrawerOpen(true);
          }}
        >
          <Plus className="h-4 w-4" /> New customer
        </button>
      </div>

      <div className="flex flex-wrap gap-2">
        <input
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          placeholder="Search customers…"
          className="qb-input min-w-[220px] flex-1 rounded border border-slate-200 px-3 py-2 text-sm"
        />
        <select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as "" | "true" | "false");
            setPage(1);
          }}
          className="qb-input rounded border border-slate-200 px-3 py-2 text-sm"
        >
          <option value="">All statuses</option>
          <option value="true">Active</option>
          <option value="false">Inactive</option>
        </select>
      </div>

      <div className="overflow-x-auto rounded border border-slate-200 bg-white">
        <table className="min-w-full text-sm">
          <thead className="border-b bg-slate-50 text-left text-xs uppercase text-slate-500">
            <tr>
              <QbSortableHeader
                label="Display name"
                sortKey="display_name"
                activeSortKey={activeSortKey}
                sortDir={sortDir}
                onSort={toggleSort}
              />
              <QbSortableHeader
                label="Company"
                sortKey="company_name"
                activeSortKey={activeSortKey}
                sortDir={sortDir}
                onSort={toggleSort}
              />
              <QbSortableHeader label="Email" sortKey="email" activeSortKey={activeSortKey} sortDir={sortDir} onSort={toggleSort} />
              <th className="px-3 py-2">Currency</th>
              <th className="px-3 py-2">Status</th>
              <th className="px-3 py-2 text-right">Actions</th>
            </tr>
          </thead>
          <tbody>
            {listQuery.isLoading ? (
              <tr>
                <td colSpan={6} className="px-3 py-8 text-center text-slate-500">
                  Loading customers…
                </td>
              </tr>
            ) : results.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-8 text-center text-slate-500">
                  No customers match your filters.
                </td>
              </tr>
            ) : (
              results.map((row) => (
                <tr key={row.id} className="border-b border-slate-100 hover:bg-slate-50/80">
                  <td className="px-3 py-2 font-medium text-slate-800">{row.display_name || row.name}</td>
                  <td className="px-3 py-2 text-slate-600">{row.company_name || "—"}</td>
                  <td className="px-3 py-2 text-slate-600">{row.email || "—"}</td>
                  <td className="px-3 py-2">{row.currency_code || "—"}</td>
                  <td className="px-3 py-2">{row.is_active ? "Active" : "Inactive"}</td>
                  <td className="px-3 py-2 text-right">
                    <button
                      type="button"
                      className="mr-2 inline-flex rounded p-1 text-slate-500 hover:bg-slate-100"
                      onClick={() => {
                        setEditId(row.id);
                        setDrawerOpen(true);
                      }}
                      aria-label="Edit customer"
                    >
                      <Pencil className="h-4 w-4" />
                    </button>
                    <button
                      type="button"
                      className="inline-flex rounded p-1 text-slate-500 hover:bg-red-50 hover:text-red-600"
                      onClick={() => setDeleteTarget(row)}
                      aria-label="Delete customer"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <QbListFooterMeta
        page={page}
        limit={listLimit}
        totalCount={totalCount}
        itemLabel="customer"
        sortHint={sortHintFromOrdering(ordering)}
      />
      {totalPages > 1 ? (
        <div className="flex justify-end gap-2">
          <button type="button" disabled={page <= 1} className="rounded border px-3 py-1 text-sm disabled:opacity-40" onClick={() => setPage((p) => p - 1)}>
            Previous
          </button>
          <button
            type="button"
            disabled={page >= totalPages}
            className="rounded border px-3 py-1 text-sm disabled:opacity-40"
            onClick={() => setPage((p) => p + 1)}
          >
            Next
          </button>
        </div>
      ) : null}

      <CustomerFormDrawer
        open={drawerOpen}
        customerId={editId}
        onClose={() => {
          setDrawerOpen(false);
          setEditId(null);
        }}
        onSaved={() => {
          void queryClient.invalidateQueries({ queryKey: ["customers-master"] });
          void queryClient.invalidateQueries({ queryKey: ["customers-dropdown"] });
          void queryClient.invalidateQueries({ queryKey: ["customers"] });
        }}
      />

      <ConfirmDialog
        open={!!deleteTarget}
        title="Delete customer?"
        description={`Remove ${deleteTarget?.display_name || deleteTarget?.name}? In-use customers are deactivated instead.`}
        confirmLabel="Delete"
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
        onClose={() => setDeleteTarget(null)}
        loading={deleteMutation.isPending}
      />
    </div>
  );
}
