import { PRESET_LABELS, type ReportDatePreset } from "../../lib/reports";

type AccountOption = {
  id: number;
  label: string;
};

type BooleanFilterDef = {
  id: string;
  label: string;
};

type SelectFilterDef = {
  id: string;
  label: string;
  required?: boolean;
  options?: Array<{ value: string; label: string }>;
};

type Props = {
  preset: ReportDatePreset;
  fromDate: string;
  toDate: string;
  presets: ReportDatePreset[];
  search?: string;
  hideZero?: boolean;
  showSearch?: boolean;
  showHideZero?: boolean;
  showAccountFilter?: boolean;
  accountId?: number | "";
  accountOptions?: AccountOption[];
  accountRequired?: boolean;
  accountLabel?: string;
  booleanFilters?: BooleanFilterDef[];
  booleanFilterValues?: Record<string, boolean>;
  selectFilters?: SelectFilterDef[];
  selectFilterValues?: Record<string, string>;
  onBooleanFilterChange?: (id: string, value: boolean) => void;
  onSelectFilterChange?: (id: string, value: string) => void;
  onPresetChange: (preset: ReportDatePreset) => void;
  onFromDateChange: (value: string) => void;
  onToDateChange: (value: string) => void;
  onSearchChange?: (value: string) => void;
  onHideZeroChange?: (value: boolean) => void;
  onAccountChange?: (value: number | "") => void;
  onCustomize: () => void;
};

export function ReportFilterBar({
  preset,
  fromDate,
  toDate,
  presets,
  search = "",
  hideZero = false,
  showSearch = false,
  showHideZero = false,
  showAccountFilter = false,
  accountId = "",
  accountOptions = [],
  accountRequired = false,
  accountLabel = "Specific account",
  booleanFilters = [],
  booleanFilterValues = {},
  selectFilters = [],
  selectFilterValues = {},
  onBooleanFilterChange,
  onSelectFilterChange,
  onPresetChange,
  onFromDateChange,
  onToDateChange,
  onSearchChange,
  onHideZeroChange,
  onAccountChange,
  onCustomize,
}: Props) {
  const custom = preset === "custom";

  return (
    <div className="mb-4 flex flex-wrap items-end gap-4 rounded border border-slate-200 bg-white p-4 shadow-sm">
      <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
        Report period
        <select
          value={preset}
          onChange={(e) => onPresetChange(e.target.value as ReportDatePreset)}
          className="qb-input min-w-[200px] rounded border border-slate-200 px-3 py-2 text-sm"
        >
          {presets.map((p) => (
            <option key={p} value={p}>
              {PRESET_LABELS[p] ?? p}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
        From
        <input
          type="date"
          value={fromDate}
          disabled={!custom}
          onChange={(e) => onFromDateChange(e.target.value)}
          className="qb-input rounded border border-slate-200 px-3 py-2 text-sm disabled:bg-slate-50"
        />
      </label>
      <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
        To
        <input
          type="date"
          value={toDate}
          disabled={!custom}
          onChange={(e) => onToDateChange(e.target.value)}
          className="qb-input rounded border border-slate-200 px-3 py-2 text-sm disabled:bg-slate-50"
        />
      </label>
      {showAccountFilter && onAccountChange ? (
        <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
          {accountLabel}
          {accountRequired ? " *" : ""}
          <select
            value={accountId === "" ? "" : String(accountId)}
            onChange={(e) => onAccountChange(e.target.value ? Number(e.target.value) : "")}
            className="qb-input min-w-[240px] rounded border border-slate-200 px-3 py-2 text-sm"
          >
            <option value="">{accountRequired ? "Select an account…" : "All accounts"}</option>
            {accountOptions.map((account) => (
              <option key={account.id} value={account.id}>
                {account.label}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      {showSearch && onSearchChange ? (
        <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
          Search
          <input
            type="search"
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Description or account…"
            className="qb-input min-w-[200px] rounded border border-slate-200 px-3 py-2 text-sm"
          />
        </label>
      ) : null}
      {selectFilters.length > 0 && onSelectFilterChange ? (
        <>
          {selectFilters.map((filter) => (
            <label key={filter.id} className="flex flex-col gap-1 text-xs font-medium text-slate-600">
              {filter.label}
              <select
                value={selectFilterValues[filter.id] ?? ""}
                onChange={(e) => onSelectFilterChange(filter.id, e.target.value)}
                className="qb-input min-w-[200px] rounded border border-slate-200 px-3 py-2 text-sm"
              >
                {!filter.required ? <option value="">All</option> : null}
                {(filter.options ?? []).map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </>
      ) : null}
      {showHideZero && onHideZeroChange ? (
        <label className="flex items-center gap-2 pb-2 text-sm text-slate-700">
          <input type="checkbox" checked={hideZero} onChange={(e) => onHideZeroChange(e.target.checked)} />
          Hide zero balances
        </label>
      ) : null}
      {booleanFilters.length > 0 && onBooleanFilterChange ? (
        <div className="flex flex-wrap items-center gap-4 pb-2">
          {booleanFilters.map((filter) => (
            <label key={filter.id} className="flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={booleanFilterValues[filter.id] ?? true}
                onChange={(e) => onBooleanFilterChange(filter.id, e.target.checked)}
              />
              {filter.label}
            </label>
          ))}
        </div>
      ) : null}
      <div className="ml-auto pb-0.5">
        <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm font-medium" onClick={onCustomize}>
          Customize
        </button>
      </div>
    </div>
  );
}
