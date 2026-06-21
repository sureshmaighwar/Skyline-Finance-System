type ReportDateMeta = {
  from_date?: string | null;
  to_date?: string | null;
  resolved_from_date?: string | null;
  resolved_to_date?: string | null;
};

/** Build register drill-down URL for report balance cells. */
export function buildAccountRegisterHref(
  accountId: number | string | null | undefined,
  meta: ReportDateMeta,
): string | null {
  if (accountId == null || accountId === "") return null;
  const params = new URLSearchParams();
  const from = meta.resolved_from_date ?? meta.from_date;
  const to = meta.resolved_to_date ?? meta.to_date;
  if (from) params.set("date_from", from);
  if (to) params.set("date_to", to);
  const q = params.toString();
  return `/dashboard/accounting-team/bank-accounts/${accountId}/register${q ? `?${q}` : ""}`;
}

export function parseAccountId(raw: unknown): number | null {
  if (raw == null || raw === "") return null;
  const id = Number(raw);
  return Number.isFinite(id) && id > 0 ? id : null;
}
