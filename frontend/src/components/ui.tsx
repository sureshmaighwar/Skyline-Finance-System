import { forwardRef, type ButtonHTMLAttributes, type HTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowUpDown, Filter, Loader2, Search, SlidersHorizontal, X } from "lucide-react";

import { cn } from "../lib/utils";

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "success";

export function Button({
  className,
  variant = "primary",
  loading = false,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; loading?: boolean }) {
  const variantClasses: Record<ButtonVariant, string> = {
    primary: "bg-indigo-600 text-white shadow-sm hover:bg-indigo-700",
    secondary: "bg-slate-900 text-white shadow-sm hover:bg-slate-800",
    ghost: "bg-transparent text-slate-700 hover:bg-slate-100",
    danger: "bg-rose-600 text-white shadow-sm hover:bg-rose-700",
    success: "bg-emerald-600 text-white shadow-sm hover:bg-emerald-700",
  };

  return (
    <button
      className={cn(
        "inline-flex shrink-0 items-center justify-center gap-2 rounded-md px-4 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-60",
        variantClasses[variant],
        className,
      )}
      {...props}
      disabled={props.disabled || loading}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </button>
  );
}

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("min-w-0 rounded-2xl border border-slate-200 bg-white shadow-sm", className)}
      {...props}
    />
  );
}

export function SectionHeader({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-col gap-3 border-b border-slate-200 px-4 py-4 sm:px-6 sm:py-5 lg:flex-row lg:items-start lg:justify-between">
      <div className="min-w-0 space-y-1">
        <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
        {description ? <p className="text-sm text-slate-500">{description}</p> : null}
      </div>
      {action ? <div className="flex min-w-0 w-full flex-wrap items-center gap-2 lg:w-auto lg:justify-end">{action}</div> : null}
    </div>
  );
}

export function Badge({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <span
      className={cn(
        "inline-flex max-w-full items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700",
        className,
      )}
    >
      {children}
    </span>
  );
}

function inputBaseClass(options?: { highlight?: boolean; fixed?: boolean }) {
  const { highlight, fixed } = options ?? {};
  if (fixed) {
    return cn(
      "w-full rounded-xl border border-slate-200 bg-slate-100 px-3 py-2.5 text-sm text-slate-600 shadow-sm outline-none transition",
      "cursor-not-allowed placeholder:text-slate-400 focus:border-slate-300 focus:ring-4 focus:ring-slate-100",
    );
  }
  return cn(
    "w-full rounded-xl border px-3 py-2.5 text-sm text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-100",
    highlight
      ? "border-amber-300 bg-amber-50 focus:border-amber-400 focus:ring-amber-100"
      : "border-slate-300 bg-white",
  );
}

export const Input = forwardRef<
  HTMLInputElement,
  InputHTMLAttributes<HTMLInputElement> & { highlight?: boolean; fixed?: boolean }
>(function Input({ className, highlight, fixed, ...props }, ref) {
  return <input ref={ref} className={cn(inputBaseClass({ highlight, fixed }), className)} {...props} />;
});

export const Select = forwardRef<
  HTMLSelectElement,
  SelectHTMLAttributes<HTMLSelectElement> & { highlight?: boolean; fixed?: boolean }
>(function Select({ className, highlight, fixed, ...props }, ref) {
  return <select ref={ref} className={cn(inputBaseClass({ highlight, fixed }), className)} {...props} />;
});

export const Textarea = forwardRef<
  HTMLTextAreaElement,
  TextareaHTMLAttributes<HTMLTextAreaElement> & { highlight?: boolean; fixed?: boolean }
>(function Textarea({ className, highlight, fixed, ...props }, ref) {
  return <textarea ref={ref} className={cn(inputBaseClass({ highlight, fixed }), "min-h-[96px]", className)} {...props} />;
});

export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: string;
  error?: string;
  children: ReactNode;
}) {
  return (
    <label className="block space-y-1.5">
      <span className="text-sm font-medium text-slate-700">{label}</span>
      {children}
      {error ? <p className="text-xs text-rose-600">{error}</p> : hint ? <p className="text-xs text-slate-500">{hint}</p> : null}
    </label>
  );
}

export function CompactFilterBar({
  searchValue,
  searchPlaceholder,
  onSearchChange,
  onClear,
  onOpenFilters,
  activeFilterCount = 0,
  clearLabel = "Clear filters",
  filtersLabel = "Custom filters",
  className,
}: {
  searchValue: string;
  searchPlaceholder: string;
  onSearchChange: (value: string) => void;
  onClear: () => void;
  onOpenFilters?: () => void;
  activeFilterCount?: number;
  clearLabel?: string;
  filtersLabel?: string;
  className?: string;
}) {
  return (
    <div className={cn("grid gap-3 px-4 pb-4 sm:px-6 sm:pb-6 lg:grid-cols-[minmax(0,1fr)_auto_auto] lg:items-end", className)}>
      <Field label="Search">
        <div className="relative">
          <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <Input
            value={searchValue}
            onChange={(event) => onSearchChange(event.target.value)}
            className="h-12 rounded-2xl pl-11 pr-11"
            placeholder={searchPlaceholder}
          />
          {searchValue ? (
            <button
              type="button"
              className="absolute right-3 top-1/2 inline-flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-full text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
              onClick={() => onSearchChange("")}
              aria-label="Clear search"
            >
              <X className="h-4 w-4" />
            </button>
          ) : null}
        </div>
      </Field>
      <Button variant="ghost" className="h-12 w-full border border-slate-200 bg-white lg:w-auto" onClick={onClear}>
        <Filter className="h-4 w-4" />
        {clearLabel}
      </Button>
      {onOpenFilters ? (
        <Button variant="secondary" className="h-12 w-full lg:w-auto" onClick={onOpenFilters}>
          <SlidersHorizontal className="h-4 w-4" />
          {filtersLabel}
          {activeFilterCount ? (
            <span className="rounded-full bg-white/15 px-2 py-0.5 text-xs text-white">{activeFilterCount}</span>
          ) : null}
        </Button>
      ) : null}
    </div>
  );
}

export function StatCard({
  label,
  value,
  tone = "slate",
  helper,
}: {
  label: string;
  value: string | number;
  tone?: "slate" | "indigo" | "emerald" | "amber" | "rose";
  helper?: string;
}) {
  const tones = {
    slate: "from-slate-900 to-slate-700",
    indigo: "from-indigo-700 to-indigo-500",
    emerald: "from-emerald-700 to-emerald-500",
    amber: "from-amber-500 to-amber-400",
    rose: "from-rose-600 to-rose-500",
  } as const;

  return (
    <Card className="overflow-hidden">
      <div className={cn("h-1 w-full bg-linear-to-r", tones[tone])} />
      <div className="space-y-2 p-5">
        <p className="text-sm font-medium text-slate-500">{label}</p>
        <p className="wrap-break-word text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl">{value}</p>
        {helper ? <p className="text-xs text-slate-400">{helper}</p> : null}
      </div>
    </Card>
  );
}

export function DataTable({
  columns,
  columnKeys,
  children,
  className,
  scrollClassName,
  stickyHeader = false,
}: {
  columns: ReactNode[];
  /** Stable ids for header cells — prevents wrong columns when toggling visibility */
  columnKeys?: (string | number)[];
  children: ReactNode;
  className?: string;
  scrollClassName?: string;
  stickyHeader?: boolean;
}) {
  return (
    <div className={cn("min-w-0 overflow-hidden rounded-2xl border border-slate-200 bg-white", className)}>
      <div className={cn("w-full max-w-full overflow-x-auto", scrollClassName)}>
        <table className="min-w-full divide-y divide-slate-200 text-sm">
          <thead className="bg-slate-50">
            <tr>
              {columns.map((column, index) => (
                <th
                  key={columnKeys?.[index] ?? index}
                  className={cn(
                    "whitespace-nowrap px-4 py-3 text-left font-medium text-slate-500",
                    stickyHeader && "sticky top-0 z-10 bg-slate-50",
                  )}
                >
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="bg-white">{children}</tbody>
        </table>
      </div>
    </div>
  );
}

export function SortHeader({
  label,
  active,
  direction,
  onClick,
}: {
  label: string;
  active: boolean;
  direction: "asc" | "desc";
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-2 rounded-md px-1 py-1 transition hover:text-slate-900",
        active ? "text-slate-900" : "text-slate-500",
      )}
    >
      <span>{label}</span>
      <ArrowUpDown className={cn("h-4 w-4", active ? "text-indigo-600" : "text-slate-400")} />
      {active ? <span className="text-[10px] uppercase tracking-[0.2em] text-indigo-600">{direction}</span> : null}
    </button>
  );
}

export function Pagination({
  page,
  totalPages,
  onPageChange,
}: {
  page: number;
  totalPages: number;
  onPageChange: (page: number) => void;
}) {
  if (totalPages <= 1) {
    return null;
  }

  const visiblePages = new Set<number>([1, totalPages, page - 1, page, page + 1]);
  const pages = Array.from(visiblePages)
    .filter((item) => item >= 1 && item <= totalPages)
    .sort((left, right) => left - right);
  const compactPages: Array<number | "ellipsis"> = [];
  pages.forEach((item, index) => {
    compactPages.push(item);
    const next = pages[index + 1];
    if (next && next - item > 1) {
      compactPages.push("ellipsis");
    }
  });

  return (
    <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-sm text-slate-500">
        Page {page} of {totalPages}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" className="w-auto border border-slate-200 bg-white" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
          Previous
        </Button>
        {compactPages.map((item, index) =>
          item === "ellipsis" ? (
            <span key={`ellipsis-${index}`} className="px-1 text-sm text-slate-400">
              ...
            </span>
          ) : (
            <button
              key={item}
              type="button"
              onClick={() => onPageChange(item)}
              className={cn(
                "h-10 min-w-10 rounded-xl px-3 text-sm font-medium transition",
                item === page ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50",
              )}
            >
              {item}
            </button>
          ),
        )}
        <Button
          variant="ghost"
          className="w-auto border border-slate-200 bg-white"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
        >
          Next
        </Button>
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <Card className="border-dashed">
      <div className="flex flex-col items-center justify-center gap-3 px-6 py-12 text-center">
        <div className="rounded-full bg-slate-100 p-3 text-slate-500">
          <Search className="h-5 w-5" />
        </div>
        <div className="space-y-1">
          <h3 className="text-base font-semibold text-slate-900">{title}</h3>
          <p className="max-w-md text-sm text-slate-500">{description}</p>
        </div>
        {action}
      </div>
    </Card>
  );
}

export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3 p-4">
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="h-12 animate-pulse rounded-xl bg-slate-100" />
      ))}
    </div>
  );
}

export function Modal({
  open,
  title,
  description,
  onClose,
  children,
  maxWidthClass = "max-w-xl",
  showHeader = true,
}: {
  open: boolean;
  title: string;
  description?: string;
  onClose: () => void;
  children: ReactNode;
  maxWidthClass?: string;
  /** When false, only the close control overlays the body (for custom in-content headers). */
  showHeader?: boolean;
}) {
  return (
    <AnimatePresence>
      {open ? (
        <motion.div
          className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/40 p-3 backdrop-blur-sm sm:items-center sm:p-4"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
        >
          <motion.div
            className={cn(
              "relative flex max-h-[calc(100vh-1.5rem)] w-full flex-col overflow-hidden rounded-3xl bg-white shadow-xl sm:max-h-[calc(100vh-2rem)]",
              maxWidthClass,
            )}
            initial={{ opacity: 0, scale: 0.96, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.98, y: 8 }}
            onClick={(event) => event.stopPropagation()}
          >
            {showHeader ? (
              <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-4 py-4 sm:px-6 sm:py-5">
                <div className="min-w-0">
                  <h3 className="text-lg font-semibold text-slate-900">{title}</h3>
                  {description ? <p className="mt-1 text-sm text-slate-500">{description}</p> : null}
                </div>
                <button className="rounded-full p-2 text-slate-400 hover:bg-slate-100 hover:text-slate-700" onClick={onClose}>
                  <X className="h-4 w-4" />
                </button>
              </div>
            ) : (
              <button
                type="button"
                className="absolute right-3 top-3 z-10 rounded-full bg-white/90 p-2 text-slate-500 shadow-sm hover:bg-white hover:text-slate-800 sm:right-4 sm:top-4"
                onClick={onClose}
                aria-label="Close"
              >
                <X className="h-4 w-4" />
              </button>
            )}
            <div className={cn("relative overflow-y-auto p-4 sm:p-6", !showHeader && "pt-12")}>{children}</div>
          </motion.div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}

export function Drawer({
  open,
  title,
  description,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  description?: string;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <AnimatePresence>
      {open ? (
        <motion.div
          className="fixed inset-0 z-50 flex justify-end bg-slate-950/40 backdrop-blur-sm"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
        >
          <motion.div
            className="h-full w-full max-w-xl overflow-y-auto bg-white shadow-2xl"
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", damping: 28, stiffness: 260 }}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-4 py-4 sm:px-6 sm:py-5">
              <div className="min-w-0">
                <h3 className="text-lg font-semibold text-slate-900">{title}</h3>
                {description ? <p className="mt-1 text-sm text-slate-500">{description}</p> : null}
              </div>
              <button className="rounded-full p-2 text-slate-400 hover:bg-slate-100 hover:text-slate-700" onClick={onClose}>
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="p-4 sm:p-6">{children}</div>
          </motion.div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
