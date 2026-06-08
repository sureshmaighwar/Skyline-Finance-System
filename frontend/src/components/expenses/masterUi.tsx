export function MasterStatusBadge({ active }: { active: boolean }) {
  return (
    <span
      className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${
        active
          ? "border border-emerald-200 bg-emerald-50 text-emerald-700"
          : "border border-red-200 bg-red-50 text-red-700"
      }`}
    >
      {active ? "Active" : "Inactive"}
    </span>
  );
}

export function compareMasterRows(a: Record<string, unknown>, b: Record<string, unknown>, key: string): number {
  const av = a[key];
  const bv = b[key];
  if (av == null && bv == null) return 0;
  if (av == null) return 1;
  if (bv == null) return -1;
  if (typeof av === "boolean" && typeof bv === "boolean") {
    return Number(av) - Number(bv);
  }
  const an = Number(av);
  const bn = Number(bv);
  if (!Number.isNaN(an) && !Number.isNaN(bn)) return an - bn;
  return String(av).localeCompare(String(bv), undefined, { numeric: true, sensitivity: "base" });
}
