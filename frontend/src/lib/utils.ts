import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export type AppRole = "admin" | "receptionist" | "accounting_team" | "accounting_head" | "ceo";

export function normalizeRole(role: string | null | undefined): AppRole | null {
  if (
    role === "admin" ||
    role === "receptionist" ||
    role === "accounting_team" ||
    role === "accounting_head" ||
    role === "ceo"
  ) {
    return role;
  }
  return null;
}

export function formatRoleLabel(role: string | null | undefined): string {
  if (!role) return "Unknown";
  return role
    .replace(/_/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

export function parseMoneyAmount(value: string | number | null | undefined): number {
  const raw = String(value ?? "0")
    .trim()
    .replace(/^[A-Z£$€]+\s*/i, "")
    .replace(/E£/gi, "")
    .replace(/,/g, "");
  const numeric = Number(raw);
  return Number.isFinite(numeric) ? numeric : 0;
}

export function formatCurrency(value: string | number | null | undefined): string {
  const numeric = typeof value === "number" ? value : parseMoneyAmount(value);
  if (!Number.isFinite(numeric)) {
    return String(value ?? "0");
  }

  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(numeric);
}

const CURRENCY_CODE_MAP: Record<string, string> = {
  EGP: "EGP",
  USD: "USD",
  EUR: "EUR",
  SAR: "SAR",
  AED: "AED",
};

export function formatAccountingMoney(value: string | number | null | undefined, currencyCode = "EGP"): string {
  const code = CURRENCY_CODE_MAP[currencyCode.toUpperCase()] ?? currencyCode.toUpperCase();
  const numeric = typeof value === "number" ? value : parseMoneyAmount(value);
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: code,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(numeric);
  } catch {
    return `${code} ${formatCurrency(numeric)}`;
  }
}

export function formatAccountingMoneyMulti(byCurrency: Record<string, string> | undefined, egpTotal?: string): string {
  const entries = Object.entries(byCurrency ?? {}).filter(([, amt]) => parseMoneyAmount(amt) !== 0);
  if (entries.length === 0) {
    return formatAccountingMoney(egpTotal ?? "0", "EGP");
  }
  if (entries.length === 1) {
    const [code, amt] = entries[0];
    return formatAccountingMoney(amt, code);
  }
  return entries.map(([code, amt]) => formatAccountingMoney(amt, code)).join(" · ");
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = window.URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  window.URL.revokeObjectURL(url);
}
