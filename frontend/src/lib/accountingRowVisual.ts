import type { PaymentClearanceRow } from "../components/payment-clearance";

export type AccountingRowVisual = "default" | "clearance-pending" | "split-required" | "split-approved" | "split-partial" | "subs-selected";

/** Row background / border for accounting clearance table. */
export function accountingClearanceRowClass(
  row: PaymentClearanceRow,
  options: { selectedParentId: number | null; rowIndex: number },
): string {
  const { selectedParentId, rowIndex } = options;
  const base = "border-b border-slate-200 transition-colors";

  if (selectedParentId === row.transaction_id) {
    return `${base} bg-violet-100/95 ring-2 ring-inset ring-violet-500`;
  }

  const status = row.clearance.clearance_status;
  const approved = status === "approved_team" || status === "approved_head";
  const clearancePending = status === "pending_team" || status === "rejected";
  const needsSplit = Boolean(row.requires_split && row.needs_split_attention);
  const unsettled = Number(row.unsettled_egp || 0);
  const partialSplit = Boolean(row.requires_split && row.has_sub_transactions && unsettled > 0.01);

  if (needsSplit && !approved) {
    return `${base} border-l-4 border-l-amber-400 bg-amber-50/95 hover:bg-amber-100/80`;
  }
  if (needsSplit && approved) {
    return `${base} border-l-4 border-l-orange-400 bg-orange-50/90 hover:bg-orange-100/75`;
  }
  if (partialSplit) {
    return `${base} border-l-4 border-l-sky-400 bg-sky-50/90 hover:bg-sky-100/70`;
  }
  if (clearancePending) {
    return `${base} border-l-4 border-l-rose-300 bg-rose-50/40 hover:bg-rose-50/70`;
  }

  return rowIndex % 2 === 0
    ? `${base} bg-white hover:bg-slate-50/80`
    : `${base} bg-slate-50/70 hover:bg-slate-50/90`;
}

export function countSplitAttentionRows(rows: PaymentClearanceRow[]): number {
  return rows.filter((row) => row.needs_split_attention || Number(row.unsettled_egp || 0) > 0.01).length;
}

export function accountingClearanceMobileCardClass(
  row: PaymentClearanceRow,
  selectedParentId: number | null,
): string {
  if (selectedParentId === row.transaction_id) {
    return "border-violet-400 bg-violet-50/90 ring-2 ring-violet-300";
  }
  const status = row.clearance.clearance_status;
  const approved = status === "approved_team" || status === "approved_head";
  const clearancePending = status === "pending_team" || status === "rejected";
  const needsSplit = Boolean(row.requires_split && row.needs_split_attention);
  const partialSplit = Boolean(row.requires_split && row.has_sub_transactions && Number(row.unsettled_egp || 0) > 0.01);
  if (needsSplit && !approved) return "border-amber-300 bg-amber-50/90";
  if (needsSplit && approved) return "border-orange-300 bg-orange-50/90";
  if (partialSplit) return "border-sky-300 bg-sky-50/90";
  if (clearancePending) return "border-rose-200 bg-rose-50/50";
  return "";
}
