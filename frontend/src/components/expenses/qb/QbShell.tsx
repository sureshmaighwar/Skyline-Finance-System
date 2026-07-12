import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Copy, Filter, Plus, Settings, Trash2, X } from "lucide-react";
import { cn, formatCurrency } from "../../../lib/utils";
import { cnQb, stripAmountCommas } from "../../../lib/expenses";
import {
  CHART_SELECT_PANEL_MAX_HEIGHT_CLASS,
  DEFAULT_SELECT_PANEL_MAX_HEIGHT_CLASS,
  DEFAULT_SELECT_PANEL_MIN_WIDTH,
} from "../../../lib/chartSelectLayout";
import { QbDropdownPortal } from "./QbDropdownPortal";
import { QbOverlayProvider, useQbOverlayControl } from "./QbOverlayProvider";
import { useCloseOnOutsideClick } from "./useCloseOnOutsideClick";

export function QbPageShell({
  title,
  subtitle,
  actions,
  children,
  className,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <QbOverlayProvider>
      <div className={cnQb("qb-expenses-root -mx-4 -mt-2 px-4 py-4 sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8", className)}>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-normal text-slate-800">{title}</h1>
            {subtitle ? <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p> : null}
          </div>
          <div className="flex flex-wrap items-center gap-3">{actions}</div>
        </div>
        {children}
      </div>
    </QbOverlayProvider>
  );
}

export function QbSubTabs() {
  const tabs = [
    { label: "Expenses", active: true },
    { label: "Bills", disabled: true },
    { label: "Purchase orders", disabled: true },
    { label: "Suppliers", disabled: true },
  ];
  return (
    <div className="mb-4 flex gap-6 border-b border-[var(--qb-border)] bg-white px-4">
      {tabs.map((tab) => (
        <button
          key={tab.label}
          type="button"
          disabled={tab.disabled}
          title={tab.disabled ? "Coming soon" : undefined}
          className={cn(
            "border-b-[3px] border-transparent px-1 py-3 text-sm",
            tab.active && "qb-tab-active",
            tab.disabled && "cursor-not-allowed text-slate-400",
            !tab.disabled && !tab.active && "text-slate-600 hover:text-slate-900",
          )}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}

export function QbCard({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cnQb("rounded-sm border border-[var(--qb-border)] bg-white shadow-sm", className)}>{children}</div>;
}

export function QbSplitButton({
  label,
  options,
  onPrimary,
  disabled,
}: {
  label: string;
  options: { label: string; onClick: () => void }[];
  onPrimary: () => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  useCloseOnOutsideClick(open, () => setOpen(false), [triggerRef, panelRef]);
  return (
    <div ref={triggerRef} className="relative inline-flex">
      <button
        type="button"
        disabled={disabled}
        onClick={onPrimary}
        className="qb-btn-primary rounded-l px-4 py-2 text-sm font-medium disabled:opacity-60"
      >
        {label}
      </button>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
        className="qb-btn-primary rounded-r border-l border-green-700 px-2 py-2 disabled:opacity-60"
      >
        <ChevronDown className="h-4 w-4" />
      </button>
      {open ? (
        <div
          ref={panelRef}
          className="absolute right-0 top-full z-[60] mt-1 min-w-[180px] rounded border border-slate-200 bg-white py-1 shadow-lg"
        >
          {options.map((opt) => (
            <button
              key={opt.label}
              type="button"
              disabled={disabled}
              className="block w-full px-4 py-2 text-left text-sm hover:bg-slate-50"
              onClick={() => {
                setOpen(false);
                opt.onClick();
              }}
            >
              {opt.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export type QbSelectOption = {
  value: string;
  label: string;
  subLabel?: string;
  kind?: "group" | "account";
  indentLevel?: number;
};

export function QbSearchableSelect({
  label,
  placeholder,
  value,
  options,
  onChange,
  onAddNew,
  addNewLabel = "+ Add new",
  disabled,
  error,
  isLoading,
  isError,
  emptyMessage,
  onSearchChange,
  panelMinWidth = DEFAULT_SELECT_PANEL_MIN_WIDTH,
  searchHint,
  treeMode = false,
  panelMaxHeightClass,
}: {
  label?: string;
  placeholder?: string;
  value: string;
  options: QbSelectOption[];
  onChange: (value: string) => void;
  onAddNew?: () => void;
  addNewLabel?: string;
  disabled?: boolean;
  error?: boolean;
  isLoading?: boolean;
  isError?: boolean;
  emptyMessage?: string;
  onSearchChange?: (query: string) => void;
  panelMinWidth?: number;
  searchHint?: string;
  treeMode?: boolean;
  panelMaxHeightClass?: string;
}) {
  const { open, setOpen } = useQbOverlayControl();
  const [search, setSearch] = useState("");
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const selected = options.find((o) => o.value === value);

  useCloseOnOutsideClick(open, () => setOpen(false), [triggerRef, panelRef]);

  useEffect(() => {
    if (open) searchInputRef.current?.focus({ preventScroll: true });
  }, [open]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) {
      if (treeMode) return options;
      return options.slice(0, 50);
    }
    const matchingValues = new Set(
      options
        .filter((o) => o.kind !== "group" && (o.label.toLowerCase().includes(q) || (o.subLabel && o.subLabel.toLowerCase().includes(q))))
        .map((o) => o.value),
    );
    if (!treeMode || matchingValues.size === 0) {
      return options.filter(
        (o) => o.kind === "group" || o.label.toLowerCase().includes(q) || (o.subLabel && o.subLabel.toLowerCase().includes(q)),
      );
    }
    const included = new Set<string>();
    for (let i = 0; i < options.length; i += 1) {
      const opt = options[i];
      if (opt.kind !== "group" && matchingValues.has(opt.value)) {
        included.add(opt.value);
        let indent = opt.indentLevel ?? 0;
        for (let j = i - 1; j >= 0 && indent > 0; j -= 1) {
          const prev = options[j];
          if (prev.kind === "group" && (prev.indentLevel ?? 0) < indent) {
            included.add(prev.value);
            indent = prev.indentLevel ?? 0;
          }
        }
      }
    }
    return options.filter((o) => o.kind === "group" && included.has(o.value) || matchingValues.has(o.value));
  }, [options, search, treeMode]);

  const selectableCount = options.filter((o) => o.kind !== "group").length;
  const triggerTitle = selected
    ? [selected.label, selected.subLabel].filter(Boolean).join(" · ")
    : placeholder || "Select…";
  const showTypeToSearchHint = !search.trim() && selectableCount > 50;
  const hintText = searchHint ?? (treeMode ? `Type to search… (${selectableCount} accounts)` : `Type to search… (${selectableCount} accounts)`);
  const resolvedPanelMaxHeight =
    panelMaxHeightClass ?? (treeMode ? CHART_SELECT_PANEL_MAX_HEIGHT_CLASS : DEFAULT_SELECT_PANEL_MAX_HEIGHT_CLASS);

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
        title={triggerTitle}
      >
        <span className={cn("truncate", !selected && "text-slate-400")} dir="auto">
          {isLoading
            ? "Loading…"
            : selected
              ? [selected.label, selected.subLabel].filter(Boolean).join(" · ") || selected.label
              : placeholder || "Select…"}
        </span>
        <ChevronDown className="h-4 w-4 shrink-0 text-slate-500" />
      </button>
      <QbDropdownPortal
        open={open}
        triggerRef={triggerRef}
        panelRef={panelRef}
        minWidth={panelMinWidth}
        className={`${resolvedPanelMaxHeight} overflow-auto`}
      >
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
              placeholder="Search…"
            />
          </div>
          {onAddNew ? (
            <button type="button" className="qb-link flex w-full items-center gap-1 px-3 py-2 text-sm hover:bg-slate-50" onClick={onAddNew}>
              <Plus className="h-3.5 w-3.5" />
              {addNewLabel.replace("+ ", "")}
            </button>
          ) : null}
          {showTypeToSearchHint ? (
            <p className="border-b border-slate-100 px-3 py-1.5 text-xs text-slate-500">{hintText}</p>
          ) : null}
          {isLoading ? (
            <p className="px-3 py-2 text-sm text-slate-400">Loading options…</p>
          ) : isError ? (
            <p className="px-3 py-2 text-sm text-rose-600">Failed to load options</p>
          ) : filtered.length === 0 ? (
            <p className="px-3 py-2 text-sm text-slate-400">{emptyMessage ?? "No matches"}</p>
          ) : null}
          {!isLoading && !isError
            ? filtered.map((opt) =>
                opt.kind === "group" ? (
                  <div
                    key={opt.value}
                    className="sticky top-0 z-10 border-b border-slate-100 bg-slate-50 px-3 py-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500"
                    style={{ paddingLeft: `${(opt.indentLevel ?? 0) * 0.75 + 0.75}rem` }}
                    dir="auto"
                  >
                    {opt.label}
                  </div>
                ) : (
                  <button
                    key={opt.value}
                    type="button"
                    className={cnQb(
                      "flex w-full py-2 text-left text-sm hover:bg-slate-50",
                      treeMode ? "items-center justify-between gap-3" : "flex-col gap-0.5",
                    )}
                    style={{ paddingLeft: `${(opt.indentLevel ?? 0) * 0.75 + 0.75}rem`, paddingRight: "0.75rem" }}
                    onClick={() => {
                      onChange(opt.value);
                      setOpen(false);
                      setSearch("");
                    }}
                  >
                    <span className="min-w-0 flex-1 truncate font-semibold text-slate-900" dir="auto">
                      {opt.label}
                    </span>
                    {opt.subLabel ? (
                      <span
                        className={cnQb(
                          "text-xs text-slate-500",
                          treeMode ? "max-w-[50%] shrink-0 truncate text-right" : "",
                        )}
                        dir="auto"
                      >
                        {opt.subLabel}
                      </span>
                    ) : null}
                  </button>
                ),
              )
            : null}
        </div>
      </QbDropdownPortal>
    </div>
  );
}

export function QbDatePicker({
  label,
  value,
  onChange,
}: {
  label?: string;
  value: string;
  onChange: (iso: string) => void;
}) {
  const { open, setOpen } = useQbOverlayControl();
  const parsed = value ? new Date(`${value}T12:00:00`) : new Date();
  const [viewYear, setViewYear] = useState(parsed.getFullYear());
  const [viewMonth, setViewMonth] = useState(parsed.getMonth());
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useCloseOnOutsideClick(open, () => setOpen(false), [triggerRef, panelRef]);

  useEffect(() => {
    if (value) {
      const d = new Date(`${value}T12:00:00`);
      setViewYear(d.getFullYear());
      setViewMonth(d.getMonth());
    }
  }, [value]);

  const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
  const firstDow = new Date(viewYear, viewMonth, 1).getDay();
  const cells: (number | null)[] = [];
  for (let i = 0; i < firstDow; i++) cells.push(null);
  for (let d = 1; d <= daysInMonth; d++) cells.push(d);

  const pick = (day: number) => {
    const iso = `${viewYear}-${String(viewMonth + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    onChange(iso);
    setOpen(false);
  };

  const display = value
    ? new Date(`${value}T12:00:00`).toLocaleDateString("en-US", { month: "2-digit", day: "2-digit", year: "numeric" })
    : "";

  return (
    <div className="relative">
      {label ? <label className="mb-1 block text-xs font-medium text-slate-600">{label}</label> : null}
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen(!open)}
        className="qb-input flex w-full items-center justify-between rounded border border-[var(--qb-border)] bg-white px-3 py-2 text-sm"
      >
        {display || "Select date"}
        <span className="text-slate-400">📅</span>
      </button>
      <QbDropdownPortal open={open} triggerRef={triggerRef} panelRef={panelRef} minWidth={288}>
        <div className="p-3">
          <div className="mb-2 flex items-center justify-between gap-2">
            <select
              className="rounded border px-2 py-1 text-sm"
              value={viewMonth}
              onChange={(e) => setViewMonth(Number(e.target.value))}
            >
              {Array.from({ length: 12 }, (_, i) => (
                <option key={i} value={i}>
                  {new Date(2000, i, 1).toLocaleString("en", { month: "short" })}
                </option>
              ))}
            </select>
            <select className="rounded border px-2 py-1 text-sm" value={viewYear} onChange={(e) => setViewYear(Number(e.target.value))}>
              {Array.from({ length: 11 }, (_, i) => viewYear - 5 + i).map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-7 gap-1 text-center text-xs text-slate-500">
            {["S", "M", "T", "W", "T", "F", "S"].map((d) => (
              <div key={d}>{d}</div>
            ))}
            {cells.map((day, i) =>
              day ? (
                <button
                  key={i}
                  type="button"
                  onClick={() => pick(day)}
                  className={cn(
                    "rounded-full py-1 text-sm hover:bg-slate-100",
                    value === `${viewYear}-${String(viewMonth + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}` &&
                      "bg-[var(--qb-green)] text-white hover:bg-[var(--qb-green-hover)]",
                  )}
                >
                  {day}
                </button>
              ) : (
                <div key={i} />
              ),
            )}
          </div>
        </div>
      </QbDropdownPortal>
    </div>
  );
}

export function QbFilterBar({
  search,
  onSearchChange,
  dateLabel,
  onDateClick,
  onFilterClick,
  filterCount,
  onExport,
  exportSlot,
  onPrint,
  onColumnsClick,
  transactionType,
  onTransactionTypeChange,
}: {
  search: string;
  onSearchChange: (v: string) => void;
  dateLabel: string;
  onDateClick: () => void;
  onFilterClick: () => void;
  filterCount: number;
  onExport?: () => void;
  exportSlot?: ReactNode;
  onPrint: () => void;
  onColumnsClick: () => void;
  transactionType: string;
  onTransactionTypeChange: (v: string) => void;
}) {
  return (
    <div className="qb-no-print mb-3 flex flex-wrap items-center gap-2 border-b border-[var(--qb-border)] bg-white px-4 py-3">
      <select
        value={transactionType}
        onChange={(e) => onTransactionTypeChange(e.target.value)}
        className="rounded border border-[var(--qb-border)] px-3 py-1.5 text-sm"
      >
        <option value="all">All transactions</option>
        <option value="expense">Expense</option>
      </select>
      <button type="button" onClick={onFilterClick} className="inline-flex items-center gap-1 rounded border border-[var(--qb-border)] px-3 py-1.5 text-sm hover:bg-slate-50">
        <Filter className="h-4 w-4" />
        Filter
        {filterCount > 0 ? <span className="ml-1 rounded-full bg-slate-200 px-1.5 text-xs">{filterCount}</span> : null}
      </button>
      <button type="button" onClick={onDateClick} className="rounded-full border border-[var(--qb-border)] px-3 py-1.5 text-sm hover:bg-slate-50">
        Dates: {dateLabel}
      </button>
      <input
        value={search}
        onChange={(e) => onSearchChange(e.target.value)}
        placeholder="Search payee, ref, memo…"
        className="qb-input ml-auto min-w-[200px] flex-1 rounded border border-[var(--qb-border)] px-3 py-1.5 text-sm sm:max-w-xs"
      />
      {exportSlot ?? (
        onExport ? (
          <button type="button" onClick={onExport} className="rounded p-2 hover:bg-slate-100" title="Export">
            📤
          </button>
        ) : null
      )}
      <button type="button" onClick={onPrint} className="rounded p-2 hover:bg-slate-100" title="Print">
        🖨
      </button>
      <button type="button" onClick={onColumnsClick} className="rounded p-2 hover:bg-slate-100" title="Columns">
        <Settings className="h-4 w-4" />
      </button>
    </div>
  );
}

export function QbAmountInput({
  value,
  onChange,
  currencyCode = "EGP",
  disabled,
}: {
  value: string;
  onChange: (v: string) => void;
  currencyCode?: string;
  disabled?: boolean;
}) {
  const [focused, setFocused] = useState(false);
  const raw = stripAmountCommas(value);
  const display = focused ? raw : raw && raw !== "0" ? formatCurrency(raw) : raw;

  return (
    <input
      type="text"
      inputMode="decimal"
      value={display}
      disabled={disabled}
      onFocus={() => setFocused(true)}
      onChange={(e) => onChange(e.target.value.replace(/[^\d.-]/g, ""))}
      onBlur={() => {
        setFocused(false);
        const n = Number.parseFloat(stripAmountCommas(value));
        if (Number.isFinite(n)) onChange(n.toFixed(2));
      }}
      className="qb-input w-full rounded border border-[var(--qb-border)] px-2 py-1.5 text-right text-sm tabular-nums"
      placeholder={`0.00 ${currencyCode}`}
    />
  );
}

export function QbLineActions({ onCopy, onDelete }: { onCopy: () => void; onDelete: () => void }) {
  return (
    <div className="flex items-center gap-1">
      <button type="button" onClick={onCopy} className="rounded p-1 text-slate-500 hover:bg-slate-100" title="Copy row">
        <Copy className="h-4 w-4" />
      </button>
      <button type="button" onClick={onDelete} className="rounded p-1 text-slate-500 hover:bg-slate-100" title="Delete row">
        <Trash2 className="h-4 w-4" />
      </button>
    </div>
  );
}

export function QbAttachmentZone({
  attachments,
  onUpload,
  onDelete,
  uploading,
}: {
  attachments: { id: number; original_name: string; size_bytes: number; url?: string }[];
  onUpload: (file: File) => void;
  onDelete: (id: number) => void;
  uploading?: boolean;
}) {
  return (
    <div className="rounded border border-dashed border-[var(--qb-border)] p-4 text-sm">
      <p className="font-medium text-slate-700">Attachments</p>
      <label className="qb-link mt-2 inline-block cursor-pointer">
        {uploading ? "Uploading…" : "Add attachment"}
        <input
          type="file"
          className="hidden"
          accept=".pdf,.jpg,.jpeg,.png"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) onUpload(file);
            e.target.value = "";
          }}
        />
      </label>
      <p className="mt-1 text-xs text-slate-400">Max file size: 20 MB</p>
      {attachments.length > 0 ? (
        <ul className="mt-3 space-y-1">
          {attachments.map((att) => (
            <li key={att.id} className="flex items-center justify-between gap-2 rounded bg-slate-50 px-2 py-1">
              {att.url ? (
                <a href={att.url} target="_blank" rel="noopener noreferrer" className="qb-link truncate">
                  {att.original_name}
                </a>
              ) : (
                <span className="truncate">{att.original_name}</span>
              )}
              <button type="button" onClick={() => onDelete(att.id)} className="text-slate-400 hover:text-rose-600">
                <X className="h-4 w-4" />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export function QbStickyFooter({
  onCancel,
  onClear,
  onPrint,
  onSave,
  onSaveAndNew,
  saving,
}: {
  onCancel: () => void;
  onClear: () => void;
  onPrint: () => void;
  onSave: () => void;
  onSaveAndNew: () => void;
  saving?: boolean;
}) {
  return (
    <div className="qb-form-footer qb-no-print fixed bottom-0 left-0 right-0 z-30 border-t border-[var(--qb-border)] bg-white shadow-[0_-2px_8px_rgba(0,0,0,0.06)] lg:left-[var(--qb-sidebar-width,288px)]">
      <div className="mx-auto flex max-w-[1600px] flex-col gap-3 px-4 py-3 sm:px-6 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={onCancel} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
            Cancel
          </button>
          <button type="button" onClick={onClear} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
            Clear
          </button>
        </div>
        <div className="hidden text-sm lg:block">
          <button type="button" onClick={onPrint} className="qb-link">
            Print
          </button>
        </div>
        <div className="flex w-full flex-col gap-2 sm:flex-row sm:justify-end lg:w-auto">
          <button type="button" onClick={onPrint} className="qb-link py-2 text-sm lg:hidden">
            Print
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={onSave}
            className="qb-btn-primary w-full rounded px-4 py-2 text-sm disabled:opacity-60 sm:w-auto"
          >
            Save
          </button>
          <div className="w-full sm:w-auto">
              <QbSplitButton
                label="Save and new"
                onPrimary={onSaveAndNew}
                options={[{ label: "Save and close", onClick: onSave }]}
                disabled={saving}
              />
          </div>
        </div>
      </div>
    </div>
  );
}

export function QbInlineFormFooter({
  onCancel,
  onClear,
  onPrint,
  onSave,
  onSaveAndNew,
  saving,
}: {
  onCancel: () => void;
  onClear: () => void;
  onPrint: () => void;
  onSave: () => void;
  onSaveAndNew: () => void;
  saving?: boolean;
}) {
  return (
    <div className="qb-register-inline-footer qb-no-print">
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={onCancel} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
          Cancel
        </button>
        <button type="button" onClick={onClear} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
          Clear
        </button>
        <button type="button" onClick={onPrint} className="qb-link py-2 text-sm">
          Print
        </button>
      </div>
      <div className="flex w-full flex-col gap-2 sm:flex-row sm:justify-end lg:w-auto">
        <button
          type="button"
          disabled={saving}
          onClick={onSave}
          className="qb-btn-primary w-full rounded px-4 py-2 text-sm disabled:opacity-60 sm:w-auto"
        >
          Save
        </button>
        <div className="w-full sm:w-auto">
            <QbSplitButton
              label="Save and new"
              onPrimary={onSaveAndNew}
              options={[{ label: "Save and close", onClick: onSave }]}
              disabled={saving}
            />
        </div>
      </div>
    </div>
  );
}

export function QbDrawer({
  open,
  title,
  subtitle,
  onClose,
  children,
  footer,
}: {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  if (!open) return null;
  return (
    <div className="qb-no-print fixed inset-0 z-50 flex justify-end bg-black/30" onClick={onClose}>
      <div
        className="qb-expenses-root flex h-full w-full max-w-md flex-col bg-white shadow-xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between border-b px-4 py-3">
          <div>
            <h3 className="font-semibold text-slate-900">{title}</h3>
            {subtitle ? <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p> : null}
          </div>
          <button type="button" onClick={onClose} className="rounded p-1 text-slate-500 hover:bg-slate-100">
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="flex-1 overflow-auto p-4">{children}</div>
        {footer ? <div className="border-t border-[var(--qb-border)] bg-slate-50 p-4">{footer}</div> : null}
      </div>
    </div>
  );
}
