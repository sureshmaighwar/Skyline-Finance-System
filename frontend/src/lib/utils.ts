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

export function formatCurrency(value: string | number | null | undefined): string {
  const numeric = Number(String(value ?? 0).replace(/,/g, ""));
  if (!Number.isFinite(numeric)) {
    return String(value ?? "0");
  }

  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(numeric);
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = window.URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  window.URL.revokeObjectURL(url);
}
