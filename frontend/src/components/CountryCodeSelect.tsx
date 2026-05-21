import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Search } from "lucide-react";

import {
  COUNTRIES,
  formatCountryOption,
  getCountryByDialAndCode,
  RECEPTION_DEFAULT_DIAL,
  type Country,
} from "../data/countries";
import { cn } from "../lib/utils";
import { Input } from "./ui";

type Props = {
  value: string;
  onChange: (dialCode: string) => void;
  /** ISO code when multiple countries share one dial code (e.g. US vs CA for +1). */
  countryCode?: string;
  onCountryCodeChange?: (isoCode: string) => void;
  disabled?: boolean;
  className?: string;
};

export function CountryCodeSelect({ value, onChange, countryCode, onCountryCodeChange, disabled, className }: Props) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);

  const selected =
    getCountryByDialAndCode(value || RECEPTION_DEFAULT_DIAL, countryCode) ??
    COUNTRIES.find((c) => c.dialCode === RECEPTION_DEFAULT_DIAL) ??
    COUNTRIES[0];

  const filtered = useMemo(() => {
    const term = filter.trim().toLowerCase();
    if (!term) return COUNTRIES;
    return COUNTRIES.filter(
      (c) =>
        c.name.toLowerCase().includes(term) ||
        c.dialCode.includes(term) ||
        c.code.toLowerCase().includes(term),
    );
  }, [filter]);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) {
        setOpen(false);
        setFilter("");
      }
    }
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [open]);

  function selectCountry(country: Country) {
    onChange(country.dialCode);
    onCountryCodeChange?.(country.code);
    setOpen(false);
    setFilter("");
  }

  return (
    <div ref={rootRef} className={cn("relative", className)}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen((prev) => !prev)}
        className={cn(
          "flex h-[42px] w-full items-center gap-2 rounded-xl border border-slate-300 bg-white px-3 text-left text-sm shadow-sm transition",
          "hover:border-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-4 focus:ring-indigo-100",
          disabled && "cursor-not-allowed opacity-60",
          open && "border-indigo-500 ring-4 ring-indigo-100",
        )}
        aria-haspopup="listbox"
        aria-expanded={open}
      >
        <span className="min-w-0 flex-1 truncate font-medium text-slate-900">{selected.name}</span>
        <span className="shrink-0 text-slate-500">{selected.dialCode}</span>
        <ChevronDown className={cn("h-4 w-4 shrink-0 text-slate-400 transition", open && "rotate-180")} />
      </button>

      {open ? (
        <div className="absolute left-0 right-0 z-30 mt-1.5 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-lg">
          <div className="border-b border-slate-100 p-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <Input
                className="h-9 py-1.5 pl-8 text-sm"
                placeholder="Search country"
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
                autoFocus
              />
            </div>
          </div>
          <ul className="max-h-52 overflow-y-auto py-1" role="listbox">
            {filtered.length === 0 ? (
              <li className="px-3 py-4 text-center text-sm text-slate-500">No countries found.</li>
            ) : (
              filtered.map((country) => {
                const active = selected.code === country.code && selected.dialCode === country.dialCode;
                return (
                  <li key={`${country.code}-${country.dialCode}`} role="option" aria-selected={active}>
                    <button
                      type="button"
                      onClick={() => selectCountry(country)}
                      className={cn(
                        "flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm transition",
                        active ? "bg-indigo-50 text-indigo-900" : "text-slate-700 hover:bg-slate-50",
                      )}
                    >
                      <span className="min-w-0 truncate font-medium">{country.name}</span>
                      <span className="flex shrink-0 items-center gap-2">
                        <span className="text-slate-500">{country.dialCode}</span>
                        {active ? <Check className="h-4 w-4 text-indigo-600" /> : null}
                      </span>
                    </button>
                  </li>
                );
              })
            )}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export { formatCountryOption, RECEPTION_DEFAULT_DIAL };
