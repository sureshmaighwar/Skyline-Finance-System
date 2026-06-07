/** Compact single-line date, e.g. Jun 7, 2026 */
export function formatStayDate(iso: string): string {
  const date = new Date(`${iso.slice(0, 10)}T12:00:00`);
  if (Number.isNaN(date.getTime())) return iso.slice(0, 10);
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(date);
}

/** Single-line stay range for table cells. */
export function formatStayRange(checkIn: string, checkOut: string): string {
  return `${formatStayDate(checkIn)} → ${formatStayDate(checkOut)}`;
}

/** Single-line datetime for payment tables (avoids AM/PM line break). */
export function formatDateTimeCompact(value?: string | null): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value.slice(0, 16);
  return new Intl.DateTimeFormat("en-US", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}
