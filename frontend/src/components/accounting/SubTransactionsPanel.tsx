import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, RefreshCw, Trash2 } from "lucide-react";

import api from "../../api";
import { apiData } from "../../envelope";
import { ACCOUNTING_EDIT_EXPIRED_MESSAGE, isAccountingEditWindowOpen } from "../../lib/accountingEditWindow";
import { appToast } from "../../lib/appToast";
import type { PaymentClearanceRow } from "../payment-clearance";
import { formatDateTime } from "../payment-clearance";
import { ColumnVisibilityToggle } from "../payment-clearance";
import {
  Badge,
  Button,
  Card,
  CompactFilterBar,
  DataTable,
  Drawer,
  EmptyState,
  Field,
  Input,
  Modal,
  SectionHeader,
  Select,
  SkeletonRows,
  SortHeader,
} from "../ui";
import { formatCurrency } from "../../lib/utils";

export type SubTransactionRow = {
  id: number;
  parent_transaction_log_id: number;
  amount_egp: string;
  split_date: string;
  status: string;
  status_label?: string;
  status_hint?: string;
  stay_date?: string;
  service_date?: string;
  room_name?: string;
  reservation_id?: number;
  reservation_id_display?: string;
  check_in?: string;
  check_out?: string;
  payment_method?: string;
  currency_code?: string;
  currency_rate?: string;
  parent_amount?: string;
  parent_amount_egp?: string;
  completion_status?: string;
  paid_status?: string;
  parent_clearance_status?: string;
  can_edit?: boolean;
  can_delete?: boolean;
  editable_until?: string | null;
  processed_at?: string | null;
};

type SubColumnKey =
  | "transaction"
  | "reservation"
  | "room"
  | "check_in"
  | "check_out"
  | "method"
  | "currency"
  | "rate"
  | "converted"
  | "completion"
  | "paid"
  | "stay_date"
  | "service_date"
  | "status"
  | "actions";

const subColumnLabels: Record<SubColumnKey, string> = {
  transaction: "Parent #",
  reservation: "Reservation ID",
  room: "Room-Name",
  check_in: "Check-in",
  check_out: "Check-out",
  method: "Payment-Method",
  currency: "Currency-Type",
  rate: "Currency-Rate",
  converted: "Amount-in-EGP",
  completion: "Status",
  paid: "Paid",
  stay_date: "Split night",
  service_date: "Service date",
  status: "Clearance",
  actions: "Action",
};

const subTailColumns: SubColumnKey[] = ["completion", "paid", "stay_date", "service_date", "status", "actions"];
const defaultBodyColumns: SubColumnKey[] = [
  "transaction",
  "reservation",
  "room",
  "check_in",
  "check_out",
  "method",
  "currency",
  "rate",
  "converted",
];
const defaultSubColumns: SubColumnKey[] = [...defaultBodyColumns, ...subTailColumns];

const subStorageKey = "skyline_sub_clearance_columns";

function mergeSubColumns(bodyColumns: SubColumnKey[]): SubColumnKey[] {
  const body = orderBodyColumns(bodyColumns);
  return [...body, ...subTailColumns];
}

/** Keep default column order so re-enabled columns reappear in the right place */
function orderBodyColumns(columns: SubColumnKey[]): SubColumnKey[] {
  const selected = new Set(columns.filter((c) => !subTailColumns.includes(c)));
  return defaultBodyColumns.filter((c) => selected.has(c));
}

function readSubBodyColumns(): SubColumnKey[] {
  try {
    const raw = window.sessionStorage.getItem(subStorageKey);
    if (!raw) return defaultBodyColumns;
    const parsed = JSON.parse(raw) as string[];
    const valid = parsed.filter((c): c is SubColumnKey => c in subColumnLabels && !subTailColumns.includes(c as SubColumnKey));
    return valid.length ? valid : defaultBodyColumns;
  } catch {
    return defaultBodyColumns;
  }
}

type SubFilters = {
  clearance_status: string;
  paid_status: string;
  split_date_from: string;
  split_date_to: string;
};

const defaultSubFilters: SubFilters = {
  clearance_status: "",
  paid_status: "",
  split_date_from: "",
  split_date_to: "",
};

type SortField = "stay_date" | "service_date" | "converted" | "reservation" | "status";

export function SubTransactionsPanel({
  parentTransactionId,
  highlightParentId,
  reservationId,
  parentRow,
  onRefreshParent,
}: {
  parentTransactionId: number | null;
  highlightParentId?: number | null;
  reservationId?: number | null;
  parentRow?: PaymentClearanceRow | null;
  onRefreshParent?: () => void;
}) {
  const queryClient = useQueryClient();
  const [bodyColumns, setBodyColumns] = useState<SubColumnKey[]>(readSubBodyColumns);
  const visibleColumns = useMemo(() => mergeSubColumns(bodyColumns), [bodyColumns]);
  const [search, setSearch] = useState("");
  const [subFilters, setSubFilters] = useState<SubFilters>(defaultSubFilters);
  const [filterDrawerOpen, setFilterDrawerOpen] = useState(false);
  const [sortField, setSortField] = useState<SortField>("stay_date");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [editRow, setEditRow] = useState<SubTransactionRow | null>(null);
  const [deleteRow, setDeleteRow] = useState<SubTransactionRow | null>(null);
  const [editForm, setEditForm] = useState({ stay_date: "", amount: "" });

  const subsQuery = useQuery({
    queryKey: ["sub-transactions", reservationId ?? parentTransactionId, highlightParentId ?? parentTransactionId],
    enabled: parentTransactionId != null,
    queryFn: async () =>
      apiData<{
        reservation_id: number | null;
        highlight_parent_id: number;
        parent_id: number;
        parent: PaymentClearanceRow;
        parents: PaymentClearanceRow[];
        sub_transactions: SubTransactionRow[];
      }>(await api.get(`/api/transactions/${parentTransactionId}/sub-transactions/`)),
  });

  const updateMutation = useMutation({
    mutationFn: async () => {
      if (!editRow) throw new Error("No row selected.");
      return apiData(
        await api.patch(`/api/sub-transactions/${editRow.id}/`, {
          split_date: editForm.stay_date,
          amount_egp: Number(editForm.amount),
        }),
      );
    },
    onSuccess: () => {
      appToast("Sub-transaction updated.", "success");
      setEditRow(null);
      void subsQuery.refetch();
      void queryClient.invalidateQueries({ queryKey: ["payment-clearance"] });
      onRefreshParent?.();
    },
    onError: (error: unknown) => {
      const message =
        error && typeof error === "object" && "response" in error
          ? String(
              (error as { response?: { data?: { message?: string; error?: string } } }).response?.data?.message ||
                (error as { response?: { data?: { error?: string } } }).response?.data?.error ||
                "Update failed.",
            )
          : "Update failed.";
      appToast(message, "error");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async () => {
      if (!deleteRow) throw new Error("No row selected.");
      return apiData(await api.delete(`/api/sub-transactions/${deleteRow.id}/`));
    },
    onSuccess: () => {
      appToast("Sub-transaction deleted.", "success");
      setDeleteRow(null);
      void subsQuery.refetch();
      void queryClient.invalidateQueries({ queryKey: ["payment-clearance"] });
      onRefreshParent?.();
    },
    onError: (error: unknown) => {
      const message =
        error && typeof error === "object" && "response" in error
          ? String(
              (error as { response?: { data?: { message?: string; error?: string } } }).response?.data?.message ||
                (error as { response?: { data?: { error?: string } } }).response?.data?.error ||
                "Delete failed.",
            )
          : "Delete failed.";
      appToast(message, "error");
    },
  });

  const rawRows = subsQuery.data?.sub_transactions || [];
  const parentCount = subsQuery.data?.parents?.length ?? (subsQuery.data?.parent ? 1 : 0);
  const activeHighlight = highlightParentId ?? parentTransactionId;
  const parentClearance = parentRow?.clearance?.clearance_status || subsQuery.data?.parent?.clearance?.clearance_status;

  useEffect(() => {
    window.sessionStorage.setItem(subStorageKey, JSON.stringify(visibleColumns));
  }, [visibleColumns]);

  const activeSubFilterCount = [
    subFilters.clearance_status,
    subFilters.paid_status,
    subFilters.split_date_from,
    subFilters.split_date_to,
  ].filter(Boolean).length;

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    let list = rawRows;
    if (q) {
      list = list.filter(
        (row) =>
          row.reservation_id_display?.toLowerCase().includes(q) ||
          row.room_name?.toLowerCase().includes(q) ||
          row.stay_date?.includes(q) ||
          row.split_date?.includes(q) ||
          row.status_label?.toLowerCase().includes(q) ||
          row.payment_method?.toLowerCase().includes(q),
      );
    }
    if (subFilters.clearance_status) {
      list = list.filter((row) => row.status === subFilters.clearance_status);
    }
    if (subFilters.paid_status) {
      list = list.filter((row) => row.paid_status === subFilters.paid_status);
    }
    const from = subFilters.split_date_from;
    const to = subFilters.split_date_to;
    if (from) {
      list = list.filter((row) => (row.stay_date || row.split_date || "").slice(0, 10) >= from);
    }
    if (to) {
      list = list.filter((row) => (row.stay_date || row.split_date || "").slice(0, 10) <= to);
    }
    const sorted = [...list].sort((a, b) => {
      let av: string | number = "";
      let bv: string | number = "";
      switch (sortField) {
        case "stay_date":
          av = a.stay_date || a.split_date || "";
          bv = b.stay_date || b.split_date || "";
          break;
        case "service_date":
          av = a.service_date || "";
          bv = b.service_date || "";
          break;
        case "converted":
          av = Number(a.amount_egp);
          bv = Number(b.amount_egp);
          break;
        case "reservation":
          av = a.reservation_id_display || "";
          bv = b.reservation_id_display || "";
          break;
        case "status":
          av = a.status || "";
          bv = b.status || "";
          break;
        default:
          break;
      }
      if (av < bv) return sortDir === "asc" ? -1 : 1;
      if (av > bv) return sortDir === "asc" ? 1 : -1;
      return 0;
    });
    return sorted;
  }, [rawRows, search, subFilters, sortField, sortDir]);

  function clearAllFilters() {
    setSearch("");
    setSubFilters(defaultSubFilters);
  }

  function toggleSort(field: SortField) {
    if (sortField === field) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortField(field);
      setSortDir("asc");
    }
  }

  function toggleSubColumn(column: SubColumnKey) {
    if (subTailColumns.includes(column)) return;
    setBodyColumns((previous) => {
      const selected = new Set(previous);
      if (selected.has(column)) {
        selected.delete(column);
      } else {
        selected.add(column);
      }
      const ordered = orderBodyColumns([...selected]);
      return ordered.length ? ordered : defaultBodyColumns.filter((c) => c !== column);
    });
  }

  function openEdit(row: SubTransactionRow) {
    if (!isAccountingEditWindowOpen(row)) {
      appToast(ACCOUNTING_EDIT_EXPIRED_MESSAGE, "warning");
      return;
    }
    setEditRow(row);
    setEditForm({
      stay_date: (row.stay_date || row.split_date || "").slice(0, 10),
      amount: String(row.amount_egp),
    });
  }

  function openDelete(row: SubTransactionRow) {
    if (!isAccountingEditWindowOpen(row)) {
      appToast(ACCOUNTING_EDIT_EXPIRED_MESSAGE, "warning");
      return;
    }
    setDeleteRow(row);
  }

  function renderSubCell(row: SubTransactionRow, column: SubColumnKey) {
    const code = (row.currency_code || "EGP").toUpperCase();
    switch (column) {
      case "transaction": {
        const parentAmt = row.parent_amount ? formatCurrency(row.parent_amount) : "";
        const parentCode = (row.currency_code || "EGP").toUpperCase();
        const parentEgp = row.parent_amount_egp ? formatCurrency(row.parent_amount_egp) : "";
        return (
          <div className="space-y-0.5">
            <span className="font-medium text-indigo-800">#{row.parent_transaction_log_id}</span>
            {parentAmt ? (
              <p className="text-xs text-slate-500">
                {parentAmt} {parentCode !== "EGP" ? parentCode : ""}
                {parentEgp && parentCode !== "EGP" ? ` → ${parentEgp} EGP` : parentEgp ? ` (${parentEgp} EGP)` : ""}
              </p>
            ) : null}
          </div>
        );
      }
      case "reservation":
        return <span>{row.reservation_id_display || row.reservation_id}</span>;
      case "room":
        return <span>{row.room_name || "—"}</span>;
      case "check_in":
        return <span>{row.check_in?.slice(0, 10) || "—"}</span>;
      case "check_out":
        return <span>{row.check_out?.slice(0, 10) || "—"}</span>;
      case "method":
        return <span>{row.payment_method || "—"}</span>;
      case "currency":
        return <span>{code}</span>;
      case "rate":
        return code === "EGP" ? <span className="text-slate-400">—</span> : <span>{row.currency_rate}</span>;
      case "converted":
        return <span className="font-semibold text-indigo-800">{formatCurrency(row.amount_egp)} EGP</span>;
      case "completion": {
        const complete = row.completion_status === "complete";
        return (
          <Badge className={complete ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-amber-200 bg-amber-50 text-amber-800"}>
            {complete ? "Complete" : "Incomplete"}
          </Badge>
        );
      }
      case "paid": {
        const full = row.paid_status === "fully_paid";
        return (
          <Badge className={full ? "border-indigo-200 bg-indigo-50 text-indigo-800" : "border-orange-200 bg-orange-50 text-orange-800"}>
            {full ? "Fully-Paid" : "Partial Paid"}
          </Badge>
        );
      }
      case "stay_date":
        return <span className="font-medium">{row.stay_date?.slice(0, 10) || row.split_date?.slice(0, 10)}</span>;
      case "service_date":
        return <span className="text-slate-600">{formatDateTime(row.service_date)}</span>;
      case "status":
        return (
          <div className="space-y-1">
            <Badge
              className={
                row.status === "cleared"
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-amber-200 bg-amber-50 text-amber-800"
              }
            >
              {row.status_label || row.status}
            </Badge>
            {row.status_hint ? <p className="max-w-[200px] text-xs text-slate-500">{row.status_hint}</p> : null}
          </div>
        );
      case "actions":
        return (
          <div className="flex flex-wrap gap-1">
            <Button
              variant="ghost"
              className="border border-slate-200 bg-white px-2 py-1 text-xs"
              onClick={() => openEdit(row)}
            >
              <Pencil className="h-3.5 w-3.5" />
              Edit
            </Button>
            <Button variant="danger" className="px-2 py-1 text-xs" onClick={() => openDelete(row)}>
              <Trash2 className="h-3.5 w-3.5" />
              Delete
            </Button>
          </div>
        );
      default:
        return "—";
    }
  }

  if (parentTransactionId == null) {
    return (
      <Card>
        <EmptyState
          title="Sub-transactions"
          description="Click Subs on a parent payment row to view per-night splits. The parent row will highlight in indigo."
        />
      </Card>
    );
  }

  return (
    <>
      <Card className="border-indigo-200 ring-1 ring-indigo-100">
        <SectionHeader
          title="Sub-transactions"
          description={
            parentRow
              ? `Reservation ${parentRow.reservation_id_display || parentRow.reservation_id} · ${parentCount} payment${parentCount === 1 ? "" : "s"} · ${rawRows.length} sub-line${rawRows.length === 1 ? "" : "s"} · selected parent #${activeHighlight}`
              : `Linked to parent transaction #${parentTransactionId}`
          }
          action={
            <div className="flex flex-wrap gap-2">
              <ColumnVisibilityToggle
                columns={subColumnLabels}
                visibleColumns={visibleColumns}
                lockedColumns={subTailColumns}
                onToggle={toggleSubColumn}
                onReset={() => {
                  setBodyColumns(defaultBodyColumns);
                }}
              />
              <Button
                variant="ghost"
                className="border border-slate-200 bg-white"
                disabled={subsQuery.isFetching}
                onClick={() => {
                  void subsQuery.refetch();
                  onRefreshParent?.();
                }}
              >
                <RefreshCw className={`h-4 w-4 ${subsQuery.isFetching ? "animate-spin" : ""}`} />
                Refresh
              </Button>
            </div>
          }
        />
        <div className="px-4 pb-6 sm:px-6">
          <div className="mb-4 rounded-xl border border-indigo-100 bg-indigo-50/50 px-4 py-3 text-sm text-indigo-900">
            <p>
              <strong>Split night</strong> = the stay night this line covers. <strong>Service date</strong> = when this
              sub-transaction was created. Parent table uses <strong>Total-Stay-Nights</strong> for the full reservation length.
            </p>
            <p className="mt-2">
              <strong>Clearance “Pending”</strong> means this night is not cleared yet. Use <strong>Approve</strong> on the
              parent row above — then all sub-lines move to <strong>Cleared</strong>.
              {parentClearance === "approved_team" || parentClearance === "approved_head" ? (
                <span className="ml-1 text-emerald-700"> (Parent is already approved — refresh if status looks stale.)</span>
              ) : null}
            </p>
          </div>

          <CompactFilterBar
            searchValue={search}
            searchPlaceholder="Search reservation, room, stay-date, status…"
            onSearchChange={setSearch}
            onClear={clearAllFilters}
            onOpenFilters={() => setFilterDrawerOpen(true)}
            activeFilterCount={activeSubFilterCount + (search.trim() ? 1 : 0)}
          />

          {subsQuery.isLoading ? (
            <SkeletonRows rows={4} />
          ) : filteredRows.length ? (
            <DataTable
              columnKeys={visibleColumns}
              columns={visibleColumns.map((column) => {
                const sortable: Partial<Record<SubColumnKey, SortField>> = {
                  reservation: "reservation",
                  converted: "converted",
                  stay_date: "stay_date",
                  service_date: "service_date",
                  status: "status",
                };
                const field = sortable[column];
                if (field) {
                  return (
                    <SortHeader
                      key={column}
                      label={subColumnLabels[column]}
                      active={sortField === field}
                      direction={sortDir}
                      onClick={() => toggleSort(field)}
                    />
                  );
                }
                return <span key={column}>{subColumnLabels[column]}</span>;
              })}
              scrollClassName="max-h-[50vh] overflow-auto"
              stickyHeader
            >
              {filteredRows.map((row, rowIndex) => (
                <tr
                  key={row.id}
                  className={`border-b border-slate-200 ${
                    row.parent_transaction_log_id === activeHighlight
                      ? "bg-indigo-50/90"
                      : rowIndex % 2 === 0
                        ? "bg-white"
                        : "bg-slate-50/80"
                  }`}
                >
                  {visibleColumns.map((column) => (
                    <td key={`${row.id}-${column}`} className="px-4 py-3 align-top text-sm text-slate-700">
                      {renderSubCell(row, column)}
                    </td>
                  ))}
                </tr>
              ))}
            </DataTable>
          ) : (
            <EmptyState
              title={rawRows.length ? "No lines match filters" : parentCount > 0 ? "No sub-transactions yet" : "No sub-transactions"}
              description={
                rawRows.length
                  ? "Clear filters or change search to see sub-transaction lines."
                  : parentCount > 0
                    ? `${parentCount} payment${parentCount === 1 ? "" : "s"} on this reservation — use Split on a multi-night row to create per-night lines.`
                    : "Use Split on the parent row to create per-night lines."
              }
            />
          )}
        </div>
      </Card>

      <Modal open={Boolean(editRow)} onClose={() => setEditRow(null)} title="Edit sub-transaction" maxWidthClass="max-w-md">
        <div className="space-y-4">
          <Field label="Stay-date (night)">
            <Input type="date" value={editForm.stay_date} onChange={(e) => setEditForm((f) => ({ ...f, stay_date: e.target.value }))} />
          </Field>
          <Field label="Amount (EGP)">
            <Input
              inputMode="decimal"
              value={editForm.amount}
              onChange={(e) => setEditForm((f) => ({ ...f, amount: e.target.value }))}
            />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setEditRow(null)}>
              Cancel
            </Button>
            <Button
              loading={updateMutation.isPending}
              disabled={!editForm.stay_date || !editForm.amount}
              onClick={() => updateMutation.mutate()}
            >
              Save
            </Button>
          </div>
        </div>
      </Modal>

      <Drawer
        open={filterDrawerOpen}
        onClose={() => setFilterDrawerOpen(false)}
        title="Sub-transaction filters"
        description="Filter lines in this panel only. Parent table filters are separate."
      >
        <div className="space-y-4">
          <Field label="Clearance">
            <Select
              value={subFilters.clearance_status}
              onChange={(e) => setSubFilters((f) => ({ ...f, clearance_status: e.target.value }))}
            >
              <option value="">All</option>
              <option value="pending">Pending</option>
              <option value="cleared">Cleared</option>
            </Select>
          </Field>
          <Field label="Paid (reservation)">
            <Select
              value={subFilters.paid_status}
              onChange={(e) => setSubFilters((f) => ({ ...f, paid_status: e.target.value }))}
            >
              <option value="">All</option>
              <option value="fully_paid">Fully paid</option>
              <option value="partial_paid">Partial paid</option>
            </Select>
          </Field>
          <Field label="Split night from">
            <Input
              type="date"
              value={subFilters.split_date_from}
              onChange={(e) => setSubFilters((f) => ({ ...f, split_date_from: e.target.value }))}
            />
          </Field>
          <Field label="Split night to">
            <Input
              type="date"
              value={subFilters.split_date_to}
              onChange={(e) => setSubFilters((f) => ({ ...f, split_date_to: e.target.value }))}
            />
          </Field>
          <div className="flex flex-wrap gap-2 pt-2">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={clearAllFilters}>
              Clear all
            </Button>
            <Button onClick={() => setFilterDrawerOpen(false)}>Apply</Button>
          </div>
        </div>
      </Drawer>

      <Modal open={Boolean(deleteRow)} onClose={() => setDeleteRow(null)} title="Delete sub-transaction" maxWidthClass="max-w-md">
        <p className="text-sm text-slate-600">
          Remove the line for stay-date <strong>{deleteRow?.stay_date?.slice(0, 10)}</strong> ({formatCurrency(deleteRow?.amount_egp || 0)}{" "}
          EGP)? Parent split totals will update.
        </p>
        <div className="mt-6 flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setDeleteRow(null)}>
            Cancel
          </Button>
          <Button variant="danger" loading={deleteMutation.isPending} onClick={() => deleteMutation.mutate()}>
            Delete
          </Button>
        </div>
      </Modal>
    </>
  );
}
