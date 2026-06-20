import { ChevronDown, ChevronUp } from "lucide-react";

type QbSortableHeaderProps = {
  label: string;
  sortKey?: string;
  activeSortKey: string | null;
  sortDir: "asc" | "desc";
  onSort: (key: string) => void;
  align?: "left" | "right";
  title?: string;
};

export function QbSortableHeader({
  label,
  sortKey,
  activeSortKey,
  sortDir,
  onSort,
  align = "left",
  title,
}: QbSortableHeaderProps) {
  if (!sortKey) {
    return (
      <th className={`px-4 py-3 font-semibold ${align === "right" ? "text-right" : "text-left"}`}>
        {label}
      </th>
    );
  }

  const active = activeSortKey === sortKey;
  const Icon = active && sortDir === "asc" ? ChevronUp : ChevronDown;

  return (
    <th className={`px-4 py-3 ${align === "right" ? "text-right" : "text-left"}`}>
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        title={title}
        className={`inline-flex items-center gap-1 font-semibold transition ${
          active ? "text-sky-700" : "text-slate-500 hover:text-sky-600"
        } ${align === "right" ? "ml-auto" : ""}`}
      >
        {label}
        <Icon className={`h-3.5 w-3.5 ${active ? "opacity-100" : "opacity-40"}`} />
      </button>
    </th>
  );
}
