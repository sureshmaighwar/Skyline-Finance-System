import type { ReportDatePreset } from "./reports";

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

function isoDate(d: Date): string {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

function weekStart(anchor: Date): Date {
  const d = new Date(anchor);
  const day = d.getDay();
  const diff = day === 0 ? 6 : day - 1;
  d.setDate(d.getDate() - diff);
  return d;
}

function quarterStart(anchor: Date): Date {
  const month = Math.floor(anchor.getMonth() / 3) * 3;
  return new Date(anchor.getFullYear(), month, 1);
}

function quarterEnd(anchor: Date): Date {
  const start = quarterStart(anchor);
  if (start.getMonth() === 9) {
    return new Date(start.getFullYear(), 11, 31);
  }
  return new Date(start.getFullYear(), start.getMonth() + 3, 0);
}

/** Mirror backend resolve_date_preset for UI date display. */
export function resolveDatePreset(
  preset: ReportDatePreset,
  customFrom?: string,
  customTo?: string,
  anchor: Date = new Date(),
): { fromDate: string; toDate: string } {
  if (preset === "custom") {
    if (!customFrom || !customTo) {
      throw new Error("Custom preset requires from and to dates.");
    }
    return { fromDate: customFrom, toDate: customTo };
  }

  const toDate = isoDate(anchor);

  switch (preset) {
    case "today":
      return { fromDate: toDate, toDate };
    case "this_week":
      return { fromDate: isoDate(weekStart(anchor)), toDate };
    case "this_month":
      return { fromDate: isoDate(new Date(anchor.getFullYear(), anchor.getMonth(), 1)), toDate };
    case "last_month": {
      const firstThis = new Date(anchor.getFullYear(), anchor.getMonth(), 1);
      const lastPrev = new Date(firstThis.getTime() - 86400000);
      return {
        fromDate: isoDate(new Date(lastPrev.getFullYear(), lastPrev.getMonth(), 1)),
        toDate: isoDate(lastPrev),
      };
    }
    case "this_quarter":
      return { fromDate: isoDate(quarterStart(anchor)), toDate };
    case "last_quarter": {
      const thisQStart = quarterStart(anchor);
      const lastQEnd = new Date(thisQStart.getTime() - 86400000);
      return { fromDate: isoDate(quarterStart(lastQEnd)), toDate: isoDate(lastQEnd) };
    }
    case "this_year":
      return {
        fromDate: isoDate(new Date(anchor.getFullYear(), 0, 1)),
        toDate: isoDate(new Date(anchor.getFullYear(), 11, 31)),
      };
    case "this_year_to_date":
      return { fromDate: isoDate(new Date(anchor.getFullYear(), 0, 1)), toDate };
    case "last_year":
      return {
        fromDate: isoDate(new Date(anchor.getFullYear() - 1, 0, 1)),
        toDate: isoDate(new Date(anchor.getFullYear() - 1, 11, 31)),
      };
    case "all_dates":
      return { fromDate: "2024-01-01", toDate };
    default:
      return { fromDate: isoDate(new Date(anchor.getFullYear(), anchor.getMonth(), 1)), toDate };
  }
}

export function companySlug(name: string): string {
  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return slug || "company";
}

export function buildExportFilename(
  companyName: string,
  reportId: string,
  fromDate: string | null | undefined,
  toDate: string | null | undefined,
  format: string,
): string {
  let stamp: string;
  if (fromDate && toDate && fromDate !== toDate) {
    stamp = `${fromDate}_to_${toDate}`;
  } else if (toDate) {
    stamp = toDate;
  } else if (fromDate) {
    stamp = fromDate;
  } else {
    stamp = isoDate(new Date());
  }
  const ext = format.toLowerCase().replace(/^\./, "");
  return `${companySlug(companyName)}-${reportId}-${stamp}.${ext}`;
}
