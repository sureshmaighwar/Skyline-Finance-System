import { Search, X } from "lucide-react";

type StatusFilter = "" | "true" | "false";

type QbMasterToolbarProps = {
  search: string;
  onSearchChange: (value: string) => void;
  statusFilter: StatusFilter;
  onStatusFilterChange: (value: StatusFilter) => void;
  recordCount: number;
  loading?: boolean;
};

const STATUS_OPTIONS: { value: StatusFilter; label: string; pillKind: "all" | "active" | "inactive" }[] = [
  { value: "", label: "All", pillKind: "all" },
  { value: "true", label: "Active", pillKind: "active" },
  { value: "false", label: "Inactive", pillKind: "inactive" },
];

function pillClass(value: StatusFilter, current: StatusFilter, pillKind: string): string {
  const base = "qb-master-filter-pill";
  if (current !== value) return base;
  if (pillKind === "all") return `${base} qb-master-filter-pill--all qb-master-filter-pill--active`;
  if (pillKind === "active") return `${base} qb-master-filter-pill--active qb-master-filter-pill--active-green`;
  return `${base} qb-master-filter-pill--active qb-master-filter-pill--active-red`;
}

export function QbMasterToolbar({
  search,
  onSearchChange,
  statusFilter,
  onStatusFilterChange,
  recordCount,
  loading,
}: QbMasterToolbarProps) {
  const hasFilters = Boolean(search || statusFilter);

  return (
    <div className="border-b border-[var(--qb-border)] bg-gradient-to-r from-sky-50/80 to-amber-50/40 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative min-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-sky-500" />
          <input
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search records…"
            className="qb-input w-full rounded-lg border border-slate-200 bg-white py-2.5 pl-10 pr-3 text-sm shadow-sm transition focus:border-sky-400 focus:ring-2 focus:ring-sky-200"
          />
        </div>
        <div
          className="qb-master-filter-pills"
          style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}
        >
          {STATUS_OPTIONS.map((opt) => (
            <button
              key={opt.value || "all"}
              type="button"
              onClick={() => onStatusFilterChange(opt.value)}
              className={pillClass(opt.value, statusFilter, opt.pillKind)}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
        <span>{loading ? "Loading…" : `${recordCount} record${recordCount === 1 ? "" : "s"}`}</span>
        {hasFilters ? (
          <button
            type="button"
            onClick={() => {
              onSearchChange("");
              onStatusFilterChange("");
            }}
            className="inline-flex items-center gap-1 font-medium text-sky-600 hover:text-sky-800"
          >
            <X className="h-3 w-3" />
            Clear filters
          </button>
        ) : null}
      </div>
    </div>
  );
}
