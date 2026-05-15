import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import {
  CheckCircle2,
  CheckSquare,
  Download,
  Eye,
  MessageSquare,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { toast } from "sonner";

import api from "../api";
import { apiData } from "../envelope";
import { DashboardLayout } from "../components/dashboard-layout";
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
  Pagination,
  SectionHeader,
  Select,
  SkeletonRows,
  SortHeader,
  Textarea,
} from "../components/ui";
import {
  ClearanceAuditPreview,
  ClearanceBadge,
  formatDateTime,
  type PaymentClearanceRow,
} from "../components/payment-clearance";
import { downloadBlob, formatCurrency } from "../lib/utils";

type TabKey = "review" | "history";
type CeoAction = "approve" | "reject" | "comment";

type ClearanceResponse = {
  count: number;
  page: number;
  limit: number;
  total_pages: number;
  results: PaymentClearanceRow[];
};

const exportColumns = [
  { key: "transaction", label: "Transaction" },
  { key: "reservation", label: "Reservation" },
  { key: "method", label: "Method" },
  { key: "amount", label: "Amount" },
  { key: "clearance", label: "Status" },
  { key: "processed", label: "Processed" },
] as const;

function getApiErrorMessage(error: unknown, fallback: string): string {
  const data = (error as { response?: { data?: { error?: unknown; message?: unknown } } }).response?.data;
  return (typeof data?.error === "string" && data.error) || (typeof data?.message === "string" && data.message) || (error instanceof Error ? error.message : fallback);
}

export default function CEODashboard() {
  const [activeTab, setActiveTab] = useState<TabKey>("review");
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState({
    search: "",
    date_from: "",
    date_to: "",
    reservation_id: "",
    method: "",
    clearance_status: "",
    ordering: "processed_desc",
  });
  const [filterDrawerOpen, setFilterDrawerOpen] = useState(false);
  const [selectionMode, setSelectionMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [viewRow, setViewRow] = useState<PaymentClearanceRow | null>(null);
  const [actionRow, setActionRow] = useState<PaymentClearanceRow | null>(null);
  const [bulkAction, setBulkAction] = useState<CeoAction | null>(null);
  const [reasonText, setReasonText] = useState("");
  const [exportOpen, setExportOpen] = useState(false);
  const [exportColumnsSelected, setExportColumnsSelected] = useState<string[]>(exportColumns.map((c) => c.key));

  useEffect(() => {
    setPage(1);
    setSelectedIds([]);
  }, [activeTab, filters]);

  const listQuery = useQuery({
    queryKey: ["ceo-list", activeTab, filters, page],
    placeholderData: keepPreviousData,
    queryFn: async () =>
      apiData<ClearanceResponse>(
        await api.get(activeTab === "review" ? "/api/reports/ceo-review/" : "/api/reports/ceo-history/", {
          params: {
            q: filters.search || undefined,
            date_from: filters.date_from || undefined,
            date_to: filters.date_to || undefined,
            reservation_id: filters.reservation_id || undefined,
            method: filters.method || undefined,
            clearance_status: activeTab === "history" ? filters.clearance_status || undefined : undefined,
            ordering: filters.ordering,
            page,
            limit: 20,
          },
        }),
      ),
  });

  const rows = listQuery.data?.results || [];
  const selectedRows = rows.filter((row) => selectedIds.includes(row.id));
  const selectableReviewIds = selectedRows.filter((row) => row.clearance.clearance_status === "approved_head").map((row) => row.id);

  const ceoActionMutation = useMutation({
    mutationFn: async ({ ids, action, reason, comment }: { ids: number[]; action: CeoAction; reason?: string; comment?: string }) => {
      if (ids.length === 1) {
        return apiData(
          await api.patch(`/api/reports/ceo-action/${ids[0]}/`, {
            action,
            reason,
            comment,
          }),
        );
      }
      return apiData(
        await api.patch("/api/reports/ceo-action/bulk/", {
          action,
          clearance_ids: ids,
          reason,
          comment,
        }),
      );
    },
    onSuccess: () => {
      toast.success("CEO action saved.");
      setActionRow(null);
      setBulkAction(null);
      setReasonText("");
      setSelectedIds([]);
      setSelectionMode(false);
      void listQuery.refetch();
    },
    onError: (error) => toast.error(getApiErrorMessage(error, "CEO action failed.")),
  });

  const activeFilterCount = [
    filters.date_from,
    filters.date_to,
    filters.reservation_id,
    filters.method,
    filters.clearance_status,
    filters.ordering !== "processed_desc" ? filters.ordering : "",
  ].filter(Boolean).length;

  function toggleSelection(id: number, checked: boolean) {
    setSelectedIds((previous) => (checked ? [...new Set([...previous, id])] : previous.filter((item) => item !== id)));
  }

  function toggleSelectionMode() {
    setSelectionMode((previous) => {
      const next = !previous;
      if (!next) setSelectedIds([]);
      return next;
    });
  }

  function clearFilters() {
    setFilters({
      search: "",
      date_from: "",
      date_to: "",
      reservation_id: "",
      method: "",
      clearance_status: "",
      ordering: "processed_desc",
    });
  }

  async function exportCsv() {
    try {
      const res = await api.get("/api/reports/ceo-review/export.csv", {
        params: {
          mode: activeTab,
          q: filters.search || undefined,
          date_from: filters.date_from || undefined,
          date_to: filters.date_to || undefined,
          reservation_id: filters.reservation_id || undefined,
          method: filters.method || undefined,
          clearance_status: activeTab === "history" ? filters.clearance_status || undefined : undefined,
          columns: exportColumnsSelected.join(","),
        },
        responseType: "blob",
      });
      downloadBlob(res.data, `ceo-${activeTab}-report.csv`);
      toast.success("Export downloaded.");
      setExportOpen(false);
    } catch (error) {
      toast.error(getApiErrorMessage(error, "Export failed."));
    }
  }

  const summary = useMemo(
    () => ({
      count: rows.length,
      total: rows.reduce((sum, row) => sum + Number(row.amount || 0), 0),
    }),
    [rows],
  );

  function renderRowActions(row: PaymentClearanceRow) {
    if (activeTab === "history") {
      return (
        <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => setViewRow(row)}>
          <Eye className="h-3.5 w-3.5" />
          View
        </Button>
      );
    }
    return (
      <div className="flex flex-wrap gap-2">
        <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" onClick={() => setViewRow(row)}>
          <Eye className="h-3.5 w-3.5" />
        </Button>
        <Button variant="secondary" className="w-auto px-2 py-1 text-xs" disabled={selectionMode} onClick={() => setActionRow(row)}>
          <CheckCircle2 className="h-3.5 w-3.5" />
        </Button>
        <Button variant="danger" className="w-auto px-2 py-1 text-xs" disabled={selectionMode} onClick={() => { setActionRow(row); setBulkAction("reject"); }}>
          <XCircle className="h-3.5 w-3.5" />
        </Button>
        <Button variant="ghost" className="w-auto border border-slate-200 bg-white px-2 py-1 text-xs" disabled={selectionMode} onClick={() => { setActionRow(row); setBulkAction("comment"); }}>
          <MessageSquare className="h-3.5 w-3.5" />
        </Button>
      </div>
    );
  }

  return (
    <DashboardLayout
      role="ceo"
      title="CEO Executive Review"
      subtitle="Approve Head-cleared financial reports, return items for revision, or maintain a full audit history."
    >
      <div className="flex flex-wrap gap-2">
        <Button variant={activeTab === "review" ? "secondary" : "ghost"} className="w-auto border border-slate-200" onClick={() => setActiveTab("review")}>
          Pending Review
        </Button>
        <Button variant={activeTab === "history" ? "secondary" : "ghost"} className="w-auto border border-slate-200" onClick={() => setActiveTab("history")}>
          Approved History
        </Button>
      </div>

      <Card>
        <CompactFilterBar
          searchValue={filters.search}
          searchPlaceholder="Search transaction, reservation, payer, payee..."
          onSearchChange={(value) => setFilters((prev) => ({ ...prev, search: value }))}
          onClear={clearFilters}
          onOpenFilters={() => setFilterDrawerOpen(true)}
          activeFilterCount={activeFilterCount}
        />
      </Card>

      <Card>
        <SectionHeader
          title={activeTab === "review" ? "CEO Review Queue" : "CEO Action History"}
          description={
            activeTab === "review"
              ? "Head-approved reports awaiting CEO signature."
              : "Reports already approved, rejected, or returned by CEO."
          }
          action={
            <>
              <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">{listQuery.data?.count ?? 0} row(s)</Badge>
              <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => void listQuery.refetch()}>
                <RefreshCw className="h-4 w-4" />
                Refresh listing
              </Button>
              <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => setExportOpen(true)}>
                <Download className="h-4 w-4" />
                Export
              </Button>
              {activeTab === "review" ? (
                <>
                  <Button variant={selectionMode ? "secondary" : "ghost"} className="w-full border border-slate-200 sm:w-auto" onClick={toggleSelectionMode}>
                    <CheckSquare className="h-4 w-4" />
                    {selectionMode ? "Exit selection" : "Multiple selection"}
                  </Button>
                  {selectionMode ? (
                    <>
                      <Button variant="secondary" className="w-full sm:w-auto" disabled={!selectableReviewIds.length} onClick={() => setBulkAction("approve")}>
                        Approve selected ({selectableReviewIds.length})
                      </Button>
                      <Button variant="danger" className="w-full sm:w-auto" disabled={!selectableReviewIds.length} onClick={() => setBulkAction("reject")}>
                        Reject selected ({selectableReviewIds.length})
                      </Button>
                      <Button variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" disabled={!selectableReviewIds.length} onClick={() => setBulkAction("comment")}>
                        Comment selected ({selectableReviewIds.length})
                      </Button>
                    </>
                  ) : null}
                </>
              ) : null}
            </>
          }
        />

        <div className="grid gap-4 px-4 pb-4 sm:grid-cols-2 sm:px-6">
          <Card className="p-4 shadow-none">
            <p className="text-sm text-slate-500">Visible rows</p>
            <p className="mt-2 text-2xl font-semibold text-slate-900">{summary.count}</p>
          </Card>
          <Card className="p-4 shadow-none">
            <p className="text-sm text-slate-500">Visible amount</p>
            <p className="mt-2 text-2xl font-semibold text-slate-900">{formatCurrency(summary.total)}</p>
          </Card>
        </div>

        <div className="px-4 pb-4 sm:px-6 sm:pb-6">
          {listQuery.isLoading ? (
            <SkeletonRows rows={8} />
          ) : rows.length ? (
            <>
              <div className="space-y-3 md:hidden">
                {rows.map((row) => (
                  <Card key={row.id} className="p-4 shadow-none">
                    <div className="flex items-start justify-between gap-3">
                      {selectionMode && activeTab === "review" ? (
                        <input
                          type="checkbox"
                          className="mt-1"
                          disabled={row.clearance.clearance_status !== "approved_head"}
                          checked={selectedIds.includes(row.id)}
                          onChange={(event) => toggleSelection(row.id, event.target.checked)}
                        />
                      ) : null}
                      <div>
                        <p className="font-semibold text-slate-900">#{row.transaction_id}</p>
                        <p className="text-sm text-slate-500">Reservation {row.reservation_id}</p>
                      </div>
                      <ClearanceBadge status={row.clearance.clearance_status} />
                    </div>
                    <p className="mt-3 text-sm font-medium text-slate-900">{formatCurrency(row.amount)}</p>
                    <p className="text-xs text-slate-500">{formatDateTime(row.processed_at)}</p>
                    <div className="mt-4">{renderRowActions(row)}</div>
                  </Card>
                ))}
              </div>

              <div className="hidden min-w-0 md:block">
                <DataTable
                  columns={[
                    ...(selectionMode && activeTab === "review" ? ["Select"] : []),
                    <SortHeader key="txn" label="Transaction" active={filters.ordering.startsWith("processed")} direction={filters.ordering.endsWith("asc") ? "asc" : "desc"} onClick={() => setFilters((p) => ({ ...p, ordering: p.ordering === "processed_asc" ? "processed_desc" : "processed_asc" }))} />,
                    "Reservation",
                    "Method",
                    <SortHeader key="amount" label="Amount" active={filters.ordering.startsWith("amount")} direction={filters.ordering.endsWith("asc") ? "asc" : "desc"} onClick={() => setFilters((p) => ({ ...p, ordering: p.ordering === "amount_asc" ? "amount_desc" : "amount_asc" }))} />,
                    "Status",
                    "Processed",
                    "Actions",
                  ]}
                  scrollClassName="max-h-[62vh] overflow-auto"
                  stickyHeader
                >
                  {rows.map((row) => (
                    <tr key={row.id} className="hover:bg-slate-50/80">
                      {selectionMode && activeTab === "review" ? (
                        <td className="px-4 py-3">
                          <input
                            type="checkbox"
                            disabled={row.clearance.clearance_status !== "approved_head"}
                            checked={selectedIds.includes(row.id)}
                            onChange={(event) => toggleSelection(row.id, event.target.checked)}
                          />
                        </td>
                      ) : null}
                      <td className="px-4 py-3 font-medium text-slate-900">#{row.transaction_id}</td>
                      <td className="px-4 py-3 text-slate-600">{row.reservation_id}</td>
                      <td className="px-4 py-3 text-slate-600">{row.payment_method || "—"}</td>
                      <td className="px-4 py-3 font-semibold text-slate-900">{formatCurrency(row.amount)}</td>
                      <td className="px-4 py-3">
                        <ClearanceBadge status={row.clearance.clearance_status} />
                      </td>
                      <td className="px-4 py-3 text-slate-500">{formatDateTime(row.processed_at)}</td>
                      <td className="px-4 py-3">{renderRowActions(row)}</td>
                    </tr>
                  ))}
                </DataTable>
              </div>
            </>
          ) : (
            <EmptyState
              title={activeTab === "review" ? "No reports awaiting CEO review" : "No CEO history yet"}
              description="Adjust filters or wait for Accounting Head approvals."
              action={<ShieldCheck className="h-5 w-5 text-indigo-500" />}
            />
          )}
          <Pagination page={page} totalPages={listQuery.data?.total_pages || 1} onPageChange={setPage} />
        </div>
      </Card>

      <Drawer open={filterDrawerOpen} onClose={() => setFilterDrawerOpen(false)} title="Custom CEO filters" description="Filters apply automatically.">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Date from">
            <Input type="date" value={filters.date_from} onChange={(e) => setFilters((p) => ({ ...p, date_from: e.target.value }))} />
          </Field>
          <Field label="Date to">
            <Input type="date" value={filters.date_to} onChange={(e) => setFilters((p) => ({ ...p, date_to: e.target.value }))} />
          </Field>
          <Field label="Reservation ID">
            <Input value={filters.reservation_id} onChange={(e) => setFilters((p) => ({ ...p, reservation_id: e.target.value.replace(/\D/g, "") }))} />
          </Field>
          <Field label="Method">
            <Input value={filters.method} onChange={(e) => setFilters((p) => ({ ...p, method: e.target.value }))} />
          </Field>
          {activeTab === "history" ? (
            <Field label="CEO status">
              <Select value={filters.clearance_status} onChange={(e) => setFilters((p) => ({ ...p, clearance_status: e.target.value }))}>
                <option value="">All</option>
                <option value="ceo_approved">CEO approved</option>
                <option value="ceo_rejected">CEO rejected</option>
                <option value="returned_to_head">Returned to Head</option>
              </Select>
            </Field>
          ) : null}
        </div>
      </Drawer>

      <Modal open={Boolean(viewRow)} onClose={() => setViewRow(null)} title="Report audit view" description="Full clearance and CEO audit trail.">
        {viewRow ? (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <Card className="p-4 shadow-none">
                <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Transaction</p>
                <p className="mt-2 font-semibold text-slate-900">#{viewRow.transaction_id}</p>
              </Card>
              <Card className="p-4 shadow-none">
                <p className="text-xs uppercase tracking-[0.2em] text-slate-400">Amount</p>
                <p className="mt-2 font-semibold text-slate-900">{formatCurrency(viewRow.amount)}</p>
              </Card>
            </div>
            {viewRow.clearance.ceo_comment ? (
              <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">CEO comment: {viewRow.clearance.ceo_comment}</div>
            ) : null}
            {viewRow.clearance.ceo_rejection_reason ? (
              <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">CEO rejection: {viewRow.clearance.ceo_rejection_reason}</div>
            ) : null}
            <ClearanceAuditPreview row={viewRow} />
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(actionRow) || Boolean(bulkAction)}
        onClose={() => {
          setActionRow(null);
          setBulkAction(null);
          setReasonText("");
        }}
        title={
          bulkAction === "approve" || (!bulkAction && actionRow)
            ? "Approve report"
            : bulkAction === "reject"
              ? "Reject report"
              : "Return report to Head"
        }
        description={
          bulkAction === "approve" || (!bulkAction && actionRow)
            ? "Are you sure you want to approve this report?"
            : bulkAction === "reject"
              ? "Provide a mandatory rejection reason (min 10 characters)."
              : "Add a comment for Accounting Head to address before resubmission."
        }
      >
        <div className="space-y-4">
          {bulkAction === "reject" || bulkAction === "comment" ? (
            <Field label={bulkAction === "reject" ? "Rejection reason" : "CEO comment"}>
              <Textarea value={reasonText} onChange={(e) => setReasonText(e.target.value)} placeholder="Enter audit reason..." />
            </Field>
          ) : null}
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button
              variant="ghost"
              className="border border-slate-200 bg-white"
              onClick={() => {
                setActionRow(null);
                setBulkAction(null);
                setReasonText("");
              }}
            >
              Cancel
            </Button>
            <Button
              loading={ceoActionMutation.isPending}
              variant={bulkAction === "reject" ? "danger" : "secondary"}
              disabled={(bulkAction === "reject" || bulkAction === "comment") && reasonText.trim().length < 10}
              onClick={() => {
                const ids = actionRow ? [actionRow.id] : selectableReviewIds;
                const action: CeoAction = bulkAction || "approve";
                ceoActionMutation.mutate({
                  ids,
                  action,
                  reason: action === "reject" ? reasonText : undefined,
                  comment: action === "comment" ? reasonText : undefined,
                });
              }}
            >
              Confirm
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={exportOpen} onClose={() => setExportOpen(false)} title="Export preview" description="Choose columns before downloading the CEO report CSV.">
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            {exportColumns.map((column) => (
              <label key={column.key} className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm">
                <input
                  type="checkbox"
                  checked={exportColumnsSelected.includes(column.key)}
                  onChange={() =>
                    setExportColumnsSelected((previous) =>
                      previous.includes(column.key) ? previous.filter((item) => item !== column.key) : [...previous, column.key],
                    )
                  }
                />
                {column.label}
              </label>
            ))}
          </div>
          <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
            <Button variant="ghost" className="border border-slate-200 bg-white" onClick={() => setExportOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => void exportCsv()} disabled={!exportColumnsSelected.length}>
              <Download className="h-4 w-4" />
              Download CSV
            </Button>
          </div>
        </div>
      </Modal>
    </DashboardLayout>
  );
}
