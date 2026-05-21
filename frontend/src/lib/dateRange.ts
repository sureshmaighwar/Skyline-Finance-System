export type PeriodPreset = "daily" | "weekly" | "monthly" | "yearly" | "custom";

/** Reception desk "today" in the user's local calendar (not UTC). */
export function deskTodayIso(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

/** @deprecated Prefer deskTodayIso for reception desk filters */
export function todayIso(): string {
  return deskTodayIso();
}

function toIsoDate(date: Date): string {
  return date.toISOString().slice(0, 10);
}

/** Compute inclusive date_from / date_to for payment filters (local calendar). */
export function periodToDateRange(preset: PeriodPreset, customFrom = "", customTo = ""): { date_from: string; date_to: string } {
  const today = new Date();
  const y = today.getFullYear();
  const m = today.getMonth();
  const d = today.getDate();

  if (preset === "custom" && customFrom && customTo) {
    return { date_from: customFrom, date_to: customTo };
  }
  if (preset === "weekly") {
    const day = today.getDay();
    const diffToMonday = day === 0 ? 6 : day - 1;
    const monday = new Date(y, m, d - diffToMonday);
    const sunday = new Date(monday);
    sunday.setDate(monday.getDate() + 6);
    return { date_from: toIsoDate(monday), date_to: toIsoDate(sunday) };
  }
  if (preset === "monthly") {
    const first = new Date(y, m, 1);
    const last = new Date(y, m + 1, 0);
    return { date_from: toIsoDate(first), date_to: toIsoDate(last) };
  }
  if (preset === "yearly") {
    return { date_from: `${y}-01-01`, date_to: `${y}-12-31` };
  }
  const iso = toIsoDate(today);
  return { date_from: iso, date_to: iso };
}

export function defaultPaymentFilters() {
  const { date_from, date_to } = periodToDateRange("daily");
  return {
    period: "daily" as PeriodPreset,
    date_from,
    date_to,
    reservation_id: "",
    method: "",
    status: "",
    ordering: "processed_desc",
  };
}
