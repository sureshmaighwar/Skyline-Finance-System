import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";

import { filterGroupedUnitOptions, normalizeSearchText } from "../../../lib/rentalUnits";
import { cn } from "../../../lib/utils";
import { cnQb } from "../../../lib/expenses";
import { QbDropdownPortal } from "../../expenses/qb/QbDropdownPortal";
import { useQbOverlayControl } from "../../expenses/qb/QbOverlayProvider";
import { useCloseOnOutsideClick } from "../../expenses/qb/useCloseOnOutsideClick";
import type { QbSelectOption } from "../../expenses/qb/QbShell";

type QbSelectGroup = { title: string; options: QbSelectOption[] };

type QbGroupedUnitSelectProps = {
  label?: string;
  placeholder?: string;
  value: string;
  options?: QbSelectOption[];
  /** Optional ordered groups; when provided, replaces the default Rooms/Rental-units split. */
  groups?: QbSelectGroup[];
  onChange: (value: string) => void;
  disabled?: boolean;
  error?: boolean;
  isLoading?: boolean;
  isError?: boolean;
  emptyMessage?: string;
  searchPlaceholder?: string;
  onSearchChange?: (query: string) => void;
};

function GroupHeader({ title }: { title: string }) {
  return (
    <div className="sticky top-0 z-10 border-b border-slate-100 bg-slate-50 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
      {title}
    </div>
  );
}

function OptionButton({
  opt,
  onPick,
}: {
  opt: QbSelectOption;
  onPick: (value: string) => void;
}) {
  return (
    <button
      type="button"
      className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm hover:bg-slate-50"
      onClick={() => onPick(opt.value)}
    >
      <span className="truncate">{opt.label}</span>
      {opt.subLabel ? (
        <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-500">
          {opt.subLabel}
        </span>
      ) : null}
    </button>
  );
}

export function QbGroupedUnitSelect({
  label,
  placeholder,
  value,
  options,
  groups,
  onChange,
  disabled,
  error,
  isLoading,
  isError,
  emptyMessage,
  searchPlaceholder,
  onSearchChange,
}: QbGroupedUnitSelectProps) {
  const { open, setOpen } = useQbOverlayControl();
  const [search, setSearch] = useState("");
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const flatOptions = useMemo(
    () => (groups ? groups.flatMap((g) => g.options) : options ?? []),
    [groups, options],
  );
  const selected =
    flatOptions.find((o) => o.value === value) ||
    (value.startsWith("unit:")
      ? { value, label: value.slice(5), subLabel: "Project" }
      : undefined);

  useCloseOnOutsideClick(open, () => setOpen(false), [triggerRef, panelRef]);

  useEffect(() => {
    if (open) searchInputRef.current?.focus({ preventScroll: true });
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, setOpen]);

  const renderGroups = useMemo<QbSelectGroup[]>(() => {
    if (groups) {
      const q = normalizeSearchText(search.trim());
      return groups
        .map((g) => ({
          title: g.title,
          options: q
            ? g.options.filter(
                (o) =>
                  normalizeSearchText(o.label).includes(q) ||
                  normalizeSearchText(o.subLabel ?? "").includes(q),
              )
            : g.options,
        }))
        .filter((g) => g.options.length > 0);
    }
    const split = filterGroupedUnitOptions(options ?? [], search);
    const out: QbSelectGroup[] = [];
    if (split.rooms.length > 0) out.push({ title: "Rooms", options: split.rooms });
    if (split.rentalUnits.length > 0) out.push({ title: "Rental units", options: split.rentalUnits });
    return out;
  }, [groups, options, search]);
  const hasResults = renderGroups.length > 0;

  const pick = (next: string) => {
    onChange(next);
    setOpen(false);
    setSearch("");
    onSearchChange?.("");
  };

  return (
    <div className="relative min-w-0">
      {label ? <label className="mb-1 block text-xs font-medium text-slate-600">{label}</label> : null}
      <button
        ref={triggerRef}
        type="button"
        disabled={disabled}
        onClick={() => setOpen(!open)}
        className={cnQb(
          "qb-select flex w-full items-center justify-between rounded border border-[var(--qb-border)] bg-white px-3 py-2 text-left text-sm",
          open && "border-[var(--qb-green)] ring-2 ring-green-100",
          error && "border-rose-500 ring-2 ring-rose-100",
          disabled && "cursor-not-allowed opacity-60",
        )}
      >
        <span className={cn("flex min-w-0 items-center gap-2 truncate", !selected && "text-slate-400")}>
          {isLoading ? (
            "Loading…"
          ) : selected ? (
            <>
              <span className="truncate">{selected.label}</span>
              {selected.subLabel ? (
                <span className="shrink-0 rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">
                  {selected.subLabel}
                </span>
              ) : null}
            </>
          ) : (
            placeholder || "Select…"
          )}
        </span>
        <ChevronDown className="h-4 w-4 shrink-0 text-slate-500" />
      </button>
      <QbDropdownPortal open={open} triggerRef={triggerRef} panelRef={panelRef} className="max-h-72 overflow-auto" minWidth={280}>
        <div>
          <div className="border-b border-slate-100 p-2">
            <input
              ref={searchInputRef}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                onSearchChange?.(e.target.value);
              }}
              className="qb-input w-full rounded border border-slate-200 px-2 py-1.5 text-sm"
              placeholder={searchPlaceholder ?? "Search rooms or units…"}
            />
          </div>
          {isLoading ? (
            <p className="px-3 py-2 text-sm text-slate-400">Loading options…</p>
          ) : isError ? (
            <p className="px-3 py-2 text-sm text-rose-600">Failed to load options</p>
          ) : !hasResults ? (
            <p className="px-3 py-2 text-sm text-slate-400">{emptyMessage ?? "No matches"}</p>
          ) : (
            <>
              {renderGroups.map((group) => (
                <div key={group.title}>
                  <GroupHeader title={group.title} />
                  {group.options.map((opt) => (
                    <OptionButton key={opt.value} opt={opt} onPick={pick} />
                  ))}
                </div>
              ))}
            </>
          )}
        </div>
      </QbDropdownPortal>
    </div>
  );
}
