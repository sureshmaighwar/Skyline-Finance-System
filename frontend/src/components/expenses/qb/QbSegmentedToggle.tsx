import { cn } from "../../../lib/utils";

export type QbSegmentOption<T extends string> = {
  value: T;
  label: string;
  shortLabel?: string;
};

type QbSegmentedToggleProps<T extends string> = {
  value: T;
  options: QbSegmentOption<T>[];
  onChange: (value: T) => void;
  ariaLabel?: string;
  className?: string;
};

export function QbSegmentedToggle<T extends string>({
  value,
  options,
  onChange,
  ariaLabel,
  className,
}: QbSegmentedToggleProps<T>) {
  return (
    <div
      role="group"
      aria-label={ariaLabel}
      className={cn("inline-flex overflow-hidden rounded-md border border-[var(--qb-border)] bg-slate-100 p-0.5", className)}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            aria-pressed={active}
            className={cn(
              "min-w-[52px] rounded px-2 py-1 text-xs font-medium transition",
              active
                ? "bg-emerald-600 text-white shadow-sm"
                : "text-slate-600 hover:bg-white hover:text-slate-900",
            )}
            onClick={() => onChange(opt.value)}
          >
            <span className="sr-only">{opt.label}</span>
            <span aria-hidden>{opt.shortLabel ?? opt.label}</span>
          </button>
        );
      })}
    </div>
  );
}
