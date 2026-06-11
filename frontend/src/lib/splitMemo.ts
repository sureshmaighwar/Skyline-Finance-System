function formatMemoDate(isoDate: string): string {
  if (!isoDate) return "—";
  const d = new Date(isoDate.slice(0, 10) + "T12:00:00");
  if (Number.isNaN(d.getTime())) return isoDate;
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const yyyy = d.getFullYear();
  return `${dd}/${mm}/${yyyy}`;
}

function addOneDay(isoDate: string): string {
  if (!isoDate) return "";
  const d = new Date(isoDate.slice(0, 10) + "T12:00:00");
  if (Number.isNaN(d.getTime())) return isoDate;
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 10);
}

function formatAmount(value: string | number): string {
  const n = Number(value);
  if (!Number.isFinite(n)) return "0.00";
  return n.toFixed(2);
}

export type SplitMemoInput = {
  nightDate: string;
  roomLabel?: string;
  lineAmountEgp: string | number;
  remainingNights?: number;
  remainingAmountEgp?: string | number;
  locale?: "ar" | "en";
};

export function buildSplitLineMemo({
  nightDate,
  roomLabel = "",
  lineAmountEgp,
  remainingNights = 0,
  remainingAmountEgp = 0,
  locale = "ar",
}: SplitMemoInput): string {
  const from = formatMemoDate(nightDate);
  const to = formatMemoDate(addOneDay(nightDate));
  const amount = formatAmount(lineAmountEgp);
  const remaining = formatAmount(remainingAmountEgp);
  const unit = roomLabel.trim() || "—";

  if (locale === "en") {
    return `Reserved ${from} To ${to}, Unit ${unit}, Amount ${amount} EGP, Remaining ${remainingNights} night(s) / ${remaining} EGP`;
  }

  return `محجوز من ${from} إلى ${to} — الوحدة ${unit} — المبلغ ${amount} جنيه — المتبقي: ${remainingNights} ليلة / ${remaining} جنيه`;
}

export function nightDatePlusOne(isoDate: string): string {
  return addOneDay(isoDate);
}
