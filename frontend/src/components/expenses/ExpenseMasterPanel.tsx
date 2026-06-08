import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { FolderOpen, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";

import api from "../../api";
import { apiData } from "../../envelope";
import { DashboardLayout } from "../dashboard-layout";
import { Button } from "../ui";
import { compareMasterRows, MasterStatusBadge } from "./masterUi";
import { ExpenseMasterDeleteModal } from "./ExpenseMasterDeleteModal";
import { QbBatchBar } from "./qb/QbBatchBar";
import { QbCard, QbDrawer, QbPageShell, QbSearchableSelect } from "./qb/QbShell";
import { QbMasterToolbar } from "./qb/QbMasterToolbar";
import { QbSortableHeader } from "./qb/QbSortableHeader";
import "../../styles/quickbooks-expenses.css";

type FieldDef = {
  key: string;
  label: string;
  required?: boolean;
  type: "text" | "number" | "checkbox" | "select";
  selectOptions?: { value: string; label: string }[];
  selectFromList?: boolean;
  listOptionLabel?: (row: Record<string, unknown>) => string;
};

type ColumnDef = {
  key: string;
  label: string;
  sortable?: boolean;
  align?: "left" | "right";
  render?: (row: Record<string, unknown>) => ReactNode;
};

type ExpenseMasterPanelProps = {
  title: string;
  subtitle: string;
  apiPath: string;
  fields: FieldDef[];
  columns: ColumnDef[];
  defaultRow: Record<string, unknown>;
  deletePreviewKeys?: { key: string; label: string }[];
};

type DeleteState = { rows: Record<string, unknown>[] } | null;

export function ExpenseMasterPanel({
  title,
  subtitle,
  apiPath,
  fields,
  columns,
  defaultRow,
  deletePreviewKeys,
}: ExpenseMasterPanelProps) {
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"" | "true" | "false">("");
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editing, setEditing] = useState<Record<string, unknown> | null>(null);
  const [form, setForm] = useState<Record<string, unknown>>(defaultRow);
  const [selected, setSelected] = useState<number[]>([]);
  const [deleteState, setDeleteState] = useState<DeleteState>(null);

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedSearch(search), 350);
    return () => window.clearTimeout(t);
  }, [search]);

  const listQuery = useQuery({
    queryKey: [apiPath, debouncedSearch, statusFilter],
    queryFn: async () => {
      const params = new URLSearchParams();
      if (debouncedSearch) params.set("search", debouncedSearch);
      if (statusFilter) params.set("is_active", statusFilter);
      const q = params.toString();
      const url = q ? `/api/expenses/${apiPath}/?${q}` : `/api/expenses/${apiPath}/`;
      return apiData<Record<string, unknown>[]>(await api.get(url));
    },
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = { ...form };
      if (editing?.id) {
        return apiData(await api.put(`/api/expenses/${apiPath}/${editing.id}/`, payload));
      }
      return apiData(await api.post(`/api/expenses/${apiPath}/`, payload));
    },
    onSuccess: () => {
      toast.success(editing ? "Updated." : "Created.");
      setDrawerOpen(false);
      setEditing(null);
      setForm(defaultRow);
      void listQuery.refetch();
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Save failed."),
  });

  const deleteMutation = useMutation({
    mutationFn: async (ids: number[]) => {
      await Promise.all(ids.map((id) => api.delete(`/api/expenses/${apiPath}/${id}/`)));
    },
    onSuccess: (_data, ids) => {
      toast.success(ids.length === 1 ? "Deleted." : `Deleted ${ids.length} records.`);
      setDeleteState(null);
      setSelected((prev) => prev.filter((id) => !ids.includes(id)));
      void listQuery.refetch();
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Delete failed."),
  });

  const rows = listQuery.data ?? [];

  const sortedRows = useMemo(() => {
    if (!sortKey) return rows;
    const copy = [...rows];
    copy.sort((a, b) => {
      const cmp = compareMasterRows(a, b, sortKey);
      return sortDir === "asc" ? cmp : -cmp;
    });
    return copy;
  }, [rows, sortKey, sortDir]);

  const listSelectOptions = useMemo(() => {
    const editingId = editing?.id ? Number(editing.id) : null;
    return rows
      .filter((row) => Number(row.id) !== editingId)
      .map((row) => ({
        value: String(row.id),
        label: fields.find((f) => f.selectFromList)?.listOptionLabel?.(row) ?? String(row.name ?? row.id),
      }));
  }, [rows, editing, fields]);

  const selectedRows = useMemo(() => rows.filter((r) => selected.includes(Number(r.id))), [rows, selected]);

  const openCreate = () => {
    setEditing(null);
    setForm({ ...defaultRow });
    setDrawerOpen(true);
  };

  const openEdit = (row: Record<string, unknown>) => {
    setEditing(row);
    setForm({ ...defaultRow, ...row });
    setDrawerOpen(true);
  };

  const toggleSelectAll = (checked: boolean) => {
    setSelected(checked ? sortedRows.map((r) => Number(r.id)) : []);
  };

  const toggleRow = (id: number, checked: boolean) => {
    setSelected((prev) => (checked ? [...prev, id] : prev.filter((x) => x !== id)));
  };

  const handleSort = (key: string) => {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("asc");
    }
  };

  const resolveSelectOptions = (field: FieldDef) => {
    if (field.selectFromList) {
      return [{ value: "", label: "None" }, ...listSelectOptions];
    }
    return field.selectOptions ?? [];
  };

  const renderField = (field: FieldDef) => {
    const label = `${field.label}${field.required ? " *" : ""}`;
    if (field.type === "checkbox") {
      return (
        <label
          key={field.key}
          className="flex cursor-pointer items-center justify-between rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm shadow-sm"
        >
          <span className="font-medium text-slate-700">{field.label}</span>
          <input
            type="checkbox"
            checked={Boolean(form[field.key])}
            onChange={(e) => setForm((f) => ({ ...f, [field.key]: e.target.checked }))}
            className="h-4 w-4 rounded border-slate-300 text-sky-600 focus:ring-sky-500"
          />
        </label>
      );
    }
    if (field.type === "select") {
      const options = resolveSelectOptions(field);
      const raw = form[field.key];
      const value = raw === null || raw === undefined ? "" : String(raw);
      return (
        <QbSearchableSelect
          key={field.key}
          label={label}
          value={value}
          options={options}
          onChange={(v) =>
            setForm((f) => ({
              ...f,
              [field.key]: field.key.endsWith("_id") ? (v ? Number(v) : null) : v,
            }))
          }
        />
      );
    }
    return (
      <div key={field.key}>
        <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</label>
        <input
          type={field.type === "number" ? "number" : "text"}
          value={String(form[field.key] ?? "")}
          onChange={(e) =>
            setForm((f) => ({
              ...f,
              [field.key]: field.type === "number" ? (e.target.value === "" ? null : Number(e.target.value)) : e.target.value,
            }))
          }
          className="qb-input w-full rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm shadow-sm transition focus:border-sky-400 focus:ring-2 focus:ring-sky-200"
        />
      </div>
    );
  };

  const deleting = deleteMutation.isPending;

  return (
    <DashboardLayout role="accounting_team" contentWidth="wide" title={title} subtitle={subtitle}>
      <QbPageShell
        title={title}
        actions={
          <button
            type="button"
            onClick={openCreate}
            className="qb-btn-primary inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-sm font-semibold shadow-sm transition hover:shadow-md"
          >
            <Plus className="h-4 w-4" />
            New
          </button>
        }
      >
        <QbCard className={selected.length > 0 ? "overflow-visible" : "overflow-hidden"}>
          <QbMasterToolbar
            search={search}
            onSearchChange={setSearch}
            statusFilter={statusFilter}
            onStatusFilterChange={setStatusFilter}
            recordCount={rows.length}
            loading={listQuery.isLoading}
          />

          {selected.length > 0 ? (
            <QbBatchBar
              label={`${selected.length} selected`}
              onDelete={() => setDeleteState({ rows: selectedRows })}
              onClearSelection={() => setSelected([])}
              deleting={deleting}
            />
          ) : null}

          <div className="overflow-x-auto">
            <table className="qb-master-table min-w-full text-left text-sm">
              <thead className="text-[11px] uppercase tracking-wide">
                <tr>
                  <th className="w-10 px-3 py-3">
                    <input
                      type="checkbox"
                      className="rounded border-slate-300 text-sky-600 focus:ring-sky-500"
                      checked={sortedRows.length > 0 && selected.length === sortedRows.length}
                      onChange={(e) => toggleSelectAll(e.target.checked)}
                    />
                  </th>
                  {columns.map((col) => (
                    <QbSortableHeader
                      key={col.key}
                      label={col.label}
                      sortKey={col.sortable !== false ? col.key : undefined}
                      activeSortKey={sortKey}
                      sortDir={sortDir}
                      onSort={handleSort}
                      align={col.align}
                    />
                  ))}
                  <th className="px-4 py-3 font-semibold text-slate-500">ACTION</th>
                </tr>
              </thead>
              <tbody>
                {listQuery.isLoading ? (
                  Array.from({ length: 4 }).map((_, i) => (
                    <tr key={i} className="border-b border-slate-100">
                      <td colSpan={columns.length + 2} className="px-4 py-4">
                        <div className="h-4 animate-pulse rounded bg-slate-100" />
                      </td>
                    </tr>
                  ))
                ) : sortedRows.length === 0 ? (
                  <tr>
                    <td colSpan={columns.length + 2} className="px-4 py-16 text-center">
                      <FolderOpen className="mx-auto h-10 w-10 text-sky-300" />
                      <p className="mt-3 text-base font-medium text-slate-700">No records found</p>
                      <p className="mt-1 text-sm text-slate-500">Try adjusting filters or create your first record.</p>
                      <button
                        type="button"
                        onClick={openCreate}
                        className="qb-btn-primary mt-4 inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold"
                      >
                        <Plus className="h-4 w-4" />
                        Create first record
                      </button>
                    </td>
                  </tr>
                ) : (
                  sortedRows.map((row, index) => (
                    <tr
                      key={String(row.id)}
                      className={`border-b border-slate-100 transition hover:bg-sky-50/60 ${index % 2 === 1 ? "bg-slate-50/40" : "bg-white"}`}
                    >
                      <td className="px-3 py-3">
                        <input
                          type="checkbox"
                          className="rounded border-slate-300 text-sky-600 focus:ring-sky-500"
                          checked={selected.includes(Number(row.id))}
                          onChange={(e) => toggleRow(Number(row.id), e.target.checked)}
                        />
                      </td>
                      {columns.map((col) => (
                        <td
                          key={col.key}
                          className={`px-4 py-3 text-slate-700 ${col.align === "right" ? "text-right tabular-nums" : ""}`}
                        >
                          {col.render ? col.render(row) : String(row[col.key] ?? "—")}
                        </td>
                      ))}
                      <td className="px-4 py-3 whitespace-nowrap">
                        <div className="qb-master-row-actions">
                          <button
                            type="button"
                            title="Edit"
                            onClick={() => openEdit(row)}
                            className="qb-master-btn-edit"
                          >
                            <Pencil className="h-3.5 w-3.5 shrink-0" />
                            <span>Edit</span>
                          </button>
                          <button
                            type="button"
                            title="Delete"
                            onClick={() => setDeleteState({ rows: [row] })}
                            className="qb-master-btn-delete"
                          >
                            <Trash2 className="h-3.5 w-3.5 shrink-0" />
                            <span>Delete</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </QbCard>
      </QbPageShell>

      <QbDrawer
        open={drawerOpen}
        title={editing ? "Edit record" : "Create record"}
        subtitle={title}
        onClose={() => setDrawerOpen(false)}
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDrawerOpen(false)} disabled={saveMutation.isPending}>
              Cancel
            </Button>
            <button
              type="button"
              onClick={() => saveMutation.mutate()}
              disabled={saveMutation.isPending}
              className="qb-btn-primary rounded-lg px-4 py-2 text-sm font-semibold disabled:opacity-60"
            >
              {saveMutation.isPending ? "Saving…" : "Save"}
            </button>
          </div>
        }
      >
        <div className="qb-master-drawer-header -mx-4 -mt-4 mb-4 px-4 py-3">
          <p className="text-xs font-semibold uppercase tracking-wide text-sky-700">{editing ? "Editing" : "New record"}</p>
          <p className="text-sm text-slate-600">{subtitle}</p>
        </div>
        <div className="space-y-4">{fields.map(renderField)}</div>
      </QbDrawer>

      <ExpenseMasterDeleteModal
        open={deleteState !== null}
        rows={deleteState?.rows ?? []}
        title={
          deleteState && deleteState.rows.length > 1
            ? `Delete ${deleteState.rows.length} records?`
            : "Delete this record?"
        }
        onClose={() => setDeleteState(null)}
        onConfirm={() => {
          if (!deleteState) return;
          deleteMutation.mutate(deleteState.rows.map((r) => Number(r.id)));
        }}
        deleting={deleting}
        previewKeys={deletePreviewKeys}
      />
    </DashboardLayout>
  );
}

export { MasterStatusBadge };
