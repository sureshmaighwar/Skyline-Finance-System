import { useEffect, useState } from "react";
import { CheckCircle2, Eye, RotateCcw, SlidersHorizontal, XCircle } from "lucide-react";

import { Badge, Button, Card, Field, Input, Modal, Select, Textarea } from "./ui";
import { formatCurrency } from "../lib/utils";

export type ClearanceStatus =
  | "pending_team"
  | "approved_team"
  | "pending_head"
  | "approved_head"
  | "rejected"
  | "ceo_approved"
  | "ceo_rejected"
  | "returned_to_head";

export type DropdownUser = {
  id: number;
  firstname: string;
  lastname: string;
  email: string;
  full_name: string;
};

export type PaymentClearanceRow = {
  id: number;
  transaction_id: number;
  reservation_id: number;
  amount: string;
  payment_method?: string | null;
  transaction_type?: string | null;
  transaction_status: string;
  currency_code?: string | null;
  currency_rate?: string | null;
  processed_at?: string | null;
  clearance: {
    id: number;
    is_cleared: boolean;
    clearance_status: ClearanceStatus;
    payer_name: string;
    payee_name: string;
    cleared_at?: string | null;
    uncheck_reason?: string | null;
    cleared_by_team_id?: number | null;
    cleared_by_head_id?: number | null;
    head_received_from_name?: string;
    head_received_at?: string | null;
    ceo_comment?: string | null;
    ceo_rejection_reason?: string | null;
    ceo_approved_at?: string | null;
    ceo_approved_by_id?: number | null;
    head_resubmission_count?: number;
    history?: Array<Record<string, unknown>>;
  };
};

export type PaymentTotals = {
  daily_total: string;
  weekly_total: string;
  monthly_total: string;
  yearly_total: string;
  custom_total: string;
  pending_amount: string;
  cleared_amount: string;
  range_type: string;
  start_date: string;
  end_date: string;
};

export type ClearanceTogglePayload = {
  action: "check" | "uncheck";
  payer_id?: number;
  payee_id?: number;
  reason?: string;
};

export function TeamClearanceReadOnly({ row }: { row: PaymentClearanceRow }) {
  const teamChecked = row.clearance.clearance_status === "approved_team" || row.clearance.clearance_status === "approved_head";
  return (
    <div className="flex min-w-[180px] flex-col gap-2">
      <div
        className={`inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-sm font-medium ${
          teamChecked ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-amber-200 bg-amber-50 text-amber-700"
        }`}
      >
        {teamChecked ? <CheckCircle2 className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}
        {teamChecked ? "Team checked" : "Team not checked"}
      </div>
      <ClearanceBadge status={row.clearance.clearance_status} />
      <p className="text-xs text-slate-500">Accounting Team controls this check.</p>
    </div>
  );
}

export const clearanceStatusLabels: Record<ClearanceStatus, string> = {
  pending_team: "Pending Team",
  approved_team: "Team Cleared",
  pending_head: "Awaiting Head Review",
  approved_head: "Head Approved (CEO Pending)",
  rejected: "Returned",
  ceo_approved: "CEO Approved",
  ceo_rejected: "CEO Rejected",
  returned_to_head: "Returned to Head",
};

export function formatDateTime(value?: string | null): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value.slice(0, 16);
  return new Intl.DateTimeFormat("en-US", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function ClearanceBadge({ status }: { status: ClearanceStatus }) {
  const classes: Record<ClearanceStatus, string> = {
    pending_team: "border-amber-200 bg-amber-50 text-amber-700",
    approved_team: "border-emerald-200 bg-emerald-50 text-emerald-700",
    pending_head: "border-indigo-200 bg-indigo-50 text-indigo-700",
    approved_head: "border-teal-200 bg-teal-50 text-teal-700",
    rejected: "border-rose-200 bg-rose-50 text-rose-700",
    ceo_approved: "border-emerald-300 bg-emerald-100 text-emerald-800",
    ceo_rejected: "border-rose-300 bg-rose-100 text-rose-800",
    returned_to_head: "border-amber-300 bg-amber-100 text-amber-800",
  };
  return <Badge className={classes[status]}>{clearanceStatusLabels[status]}</Badge>;
}

export function ColumnVisibilityToggle<T extends string>({
  columns,
  visibleColumns,
  onToggle,
  onReset,
}: {
  columns: Record<T, string>;
  visibleColumns: T[];
  onToggle: (column: T) => void;
  onReset: () => void;
}) {
  const [open, setOpen] = useState(false);
  const keys = Object.keys(columns) as T[];

  return (
    <div className="relative">
      <Button type="button" variant="ghost" className="w-full border border-slate-200 bg-white sm:w-auto" onClick={() => setOpen((prev) => !prev)}>
        <SlidersHorizontal className="h-4 w-4" />
        Columns
      </Button>
      {open ? (
        <Card className="absolute right-0 z-30 mt-2 w-72 p-3 shadow-xl">
          <div className="mb-3 flex items-center justify-between gap-3">
            <p className="text-sm font-semibold text-slate-900">Visible columns</p>
            <button type="button" className="text-xs font-medium text-indigo-600 hover:text-indigo-700" onClick={onReset}>
              Reset
            </button>
          </div>
          <div className="space-y-2">
            {keys.map((column) => (
              <label key={column} className="flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
                <input type="checkbox" checked={visibleColumns.includes(column)} onChange={() => onToggle(column)} />
                {columns[column]}
              </label>
            ))}
          </div>
        </Card>
      ) : null}
    </div>
  );
}

export function ClearanceToggleCell({
  row,
  role,
  onCheck,
  onUncheck,
}: {
  row: PaymentClearanceRow;
  role: "team" | "head";
  onCheck: (row: PaymentClearanceRow) => void;
  onUncheck: (row: PaymentClearanceRow) => void;
}) {
  const status = row.clearance.clearance_status;
  const checked = role === "head" ? status === "approved_head" : row.clearance.is_cleared || status === "approved_team" || status === "approved_head";
  const canCheck = role === "team" ? status === "pending_team" || status === "rejected" : status === "approved_team";
  const canUncheck = role === "team" ? status === "approved_team" : status === "approved_head";
  const label = role === "head" ? (checked ? "Head received" : "Confirm receipt") : checked ? "Checked" : "Check";

  return (
    <div className="flex min-w-[180px] flex-col gap-2">
      <button
        type="button"
        className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700 transition hover:border-indigo-200 hover:bg-indigo-50 disabled:cursor-not-allowed disabled:opacity-60"
        onClick={() => (checked ? onUncheck(row) : onCheck(row))}
        disabled={checked ? !canUncheck : !canCheck}
      >
        {checked ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <XCircle className="h-4 w-4 text-amber-500" />}
        {label}
      </button>
      <ClearanceBadge status={status} />
    </div>
  );
}

export function PaymentSummaryCards({ totals }: { totals?: PaymentTotals }) {
  const cards = [
    { title: "Daily Cleared", value: totals?.daily_total, tone: "emerald" },
    { title: "Weekly Cleared", value: totals?.weekly_total, tone: "indigo" },
    { title: "Monthly Cleared", value: totals?.monthly_total, tone: "slate" },
    { title: "Yearly Cleared", value: totals?.yearly_total, tone: "teal" },
    { title: "Pending Clearance", value: totals?.pending_amount, tone: "amber" },
    { title: "Custom Range", value: totals?.custom_total, tone: "rose" },
  ];

  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
      {cards.map((card) => (
        <Card key={card.title} className="overflow-hidden">
          <div className="space-y-2 p-4">
            <p className="text-xs uppercase tracking-[0.2em] text-slate-400">{card.title}</p>
            <p className="text-xl font-semibold text-slate-900">{formatCurrency(card.value || 0)}</p>
            <Badge className={card.tone === "amber" ? "border-amber-200 bg-amber-50 text-amber-700" : "border-slate-200 bg-slate-50 text-slate-600"}>
              EGP
            </Badge>
          </div>
        </Card>
      ))}
    </div>
  );
}

export function ClearanceCheckModal({
  open,
  row,
  title,
  description,
  receptionists,
  accountingUsers,
  mode = "team",
  loading,
  onClose,
  onSubmit,
}: {
  open: boolean;
  row: PaymentClearanceRow | null;
  title: string;
  description: string;
  receptionists: DropdownUser[];
  accountingUsers: DropdownUser[];
  mode?: "team" | "head";
  loading: boolean;
  onClose: () => void;
  onSubmit: (payload: ClearanceTogglePayload) => void;
}) {
  const [payerId, setPayerId] = useState("");
  const [payeeId, setPayeeId] = useState("");

  useEffect(() => {
    if (!open) return;
    setPayerId("");
    setPayeeId("");
  }, [open, row?.id]);

  return (
    <Modal open={open} title={title} description={description} onClose={onClose}>
      <div className="space-y-4">
        <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
          Transaction <strong>#{row?.transaction_id}</strong> for reservation <strong>{row?.reservation_id}</strong>, amount{" "}
          <strong>{formatCurrency(row?.amount || 0)}</strong>.
        </div>
        {mode === "team" ? (
          <Field label="Payer (Who paid?)">
            <Select value={payerId} onChange={(event) => setPayerId(event.target.value)}>
              <option value="">Select receptionist</option>
              {receptionists.map((user) => (
                <option key={user.id} value={user.id}>
                  {user.full_name || user.email}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        <Field label={mode === "head" ? "Accounting Team Member (Who handed over payment?)" : "Payee (Who received / cleared?)"}>
          <Select value={payeeId} onChange={(event) => setPayeeId(event.target.value)}>
            <option value="">Select accounting team member</option>
            {accountingUsers.map((user) => (
              <option key={user.id} value={user.id}>
                {user.full_name || user.email}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Date & Time">
          <Input value={new Date().toLocaleString()} readOnly />
        </Field>
        <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
          <Button type="button" variant="ghost" className="border border-slate-200 bg-white" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            loading={loading}
            disabled={(mode === "team" && !payerId) || !payeeId}
            onClick={() =>
              onSubmit({
                action: "check",
                ...(mode === "team" ? { payer_id: Number(payerId) } : {}),
                payee_id: Number(payeeId),
              })
            }
          >
            <CheckCircle2 className="h-4 w-4" />
            {mode === "head" ? "Confirm receipt" : "Submit clearance"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

export function ClearanceUncheckModal({
  open,
  row,
  title,
  description,
  loading,
  onClose,
  onSubmit,
}: {
  open: boolean;
  row: PaymentClearanceRow | null;
  title: string;
  description: string;
  loading: boolean;
  onClose: () => void;
  onSubmit: (payload: ClearanceTogglePayload) => void;
}) {
  const [reason, setReason] = useState("");

  useEffect(() => {
    if (!open) return;
    setReason("");
  }, [open, row?.id]);

  return (
    <Modal open={open} title={title} description={description} onClose={onClose}>
      <div className="space-y-4">
        <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          Reversal is audit-sensitive. A clear reason is required before this row can move backward in the workflow.
        </div>
        <Field label="Reason for reversal">
          <Textarea value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Explain why this clearance is being reversed..." />
        </Field>
        <p className={reason.trim().length >= 10 ? "text-xs text-emerald-600" : "text-xs text-amber-600"}>
          Minimum 10 characters required. Current: {reason.trim().length}
        </p>
        <div className="flex flex-col gap-3 sm:flex-row sm:justify-end">
          <Button type="button" variant="ghost" className="border border-slate-200 bg-white" onClick={onClose}>
            Cancel
          </Button>
          <Button type="button" variant="danger" loading={loading} disabled={reason.trim().length < 10} onClick={() => onSubmit({ action: "uncheck", reason })}>
            <RotateCcw className="h-4 w-4" />
            Reverse clearance
          </Button>
        </div>
      </div>
    </Modal>
  );
}

export function CeoFeedbackBanner({ row }: { row: PaymentClearanceRow }) {
  const status = row.clearance.clearance_status;
  if (status !== "returned_to_head" && status !== "ceo_rejected") {
    return null;
  }
  return (
    <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
      <p className="font-semibold">CEO feedback requires action</p>
      {row.clearance.ceo_comment ? <p className="mt-2">Comment: {row.clearance.ceo_comment}</p> : null}
      {row.clearance.ceo_rejection_reason ? <p className="mt-2">Rejection: {row.clearance.ceo_rejection_reason}</p> : null}
      {row.clearance.head_resubmission_count ? (
        <p className="mt-2 text-xs text-amber-700">Resubmissions: {row.clearance.head_resubmission_count}</p>
      ) : null}
    </div>
  );
}

export function ClearanceAuditPreview({ row }: { row: PaymentClearanceRow }) {
  const history = row.clearance.history || [];
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 text-sm font-medium text-slate-700">
        <Eye className="h-4 w-4 text-slate-400" />
        Audit history
      </div>
      <div className="max-h-40 space-y-2 overflow-y-auto rounded-2xl border border-slate-200 bg-slate-50 p-3">
        {history.length ? (
          history.slice().reverse().map((item, index) => (
            <div key={index} className="rounded-xl bg-white px-3 py-2 text-xs text-slate-600">
              <span className="font-semibold text-slate-900">{String(item.action || "event")}</span> from {String(item.previous_status || "-")} to{" "}
              {String(item.next_status || "-")} by {String(item.actor_name || "-")}
            </div>
          ))
        ) : (
          <p className="text-xs text-slate-500">No clearance changes have been logged yet.</p>
        )}
      </div>
    </div>
  );
}
