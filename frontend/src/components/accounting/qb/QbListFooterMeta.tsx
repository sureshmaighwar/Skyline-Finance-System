/** Shared list footer text: "Showing 1–50 of 162 suppliers · sorted by Name (A–Z)". */

export type QbListFooterMetaProps = {
  page: number;
  limit: number;
  totalCount: number;
  itemLabel: string;
  itemLabelPlural?: string;
  sortHint?: string;
};

export function formatListFooterMeta({
  page,
  limit,
  totalCount,
  itemLabel,
  itemLabelPlural,
  sortHint,
}: QbListFooterMetaProps): string {
  const plural = totalCount === 1 ? itemLabel : (itemLabelPlural ?? `${itemLabel}s`);
  if (totalCount === 0) {
    return `0 ${plural}`;
  }
  const start = (page - 1) * limit + 1;
  const end = Math.min(page * limit, totalCount);
  let text = `Showing ${start}–${end} of ${totalCount} ${plural}`;
  if (sortHint) {
    text += ` · ${sortHint}`;
  }
  return text;
}

export function QbListFooterMeta(props: QbListFooterMetaProps) {
  return <p className="text-xs text-slate-500">{formatListFooterMeta(props)}</p>;
}

const SORT_LABELS: Record<string, string> = {
  display_name: "Name (A–Z)",
  "-display_name": "Name (Z–A)",
  name: "Name (A–Z)",
  "-name": "Name (Z–A)",
  open_balance: "Open balance (low–high)",
  "-open_balance": "Open balance (high–low)",
  bill_date: "Date",
  "-bill_date": "Date (newest)",
  bill_no: "Bill no.",
  "-bill_no": "Bill no.",
  payment_date: "Date",
  "-payment_date": "Date (newest)",
  invoice_date: "Date",
  "-invoice_date": "Date (newest)",
  journal_date: "Date",
  "-journal_date": "Date (newest)",
  transfer_date: "Date",
  "-transfer_date": "Date (newest)",
  code: "Code",
  "-code": "Code",
};

export function sortHintFromOrdering(ordering: string): string | undefined {
  return SORT_LABELS[ordering] ? `sorted by ${SORT_LABELS[ordering]}` : undefined;
}
