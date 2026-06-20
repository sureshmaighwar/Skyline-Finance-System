import { PRESET_LABELS, type ReportDatePreset } from "../../lib/reports";

type Props = {
  preset: ReportDatePreset;
  fromDate: string;
  toDate: string;
  presets: ReportDatePreset[];
  search?: string;
  hideZero?: boolean;
  showSearch?: boolean;
  showHideZero?: boolean;
  onPresetChange: (preset: ReportDatePreset) => void;
  onFromDateChange: (value: string) => void;
  onToDateChange: (value: string) => void;
  onSearchChange?: (value: string) => void;
  onHideZeroChange?: (value: boolean) => void;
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
  onPresetChange,
  onFromDateChange,
  onToDateChange,
  onSearchChange,
  onHideZeroChange,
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
      {showHideZero && onHideZeroChange ? (
        <label className="flex items-center gap-2 pb-2 text-sm text-slate-700">
          <input type="checkbox" checked={hideZero} onChange={(e) => onHideZeroChange(e.target.checked)} />
          Hide zero balances
        </label>
      ) : null}
      <div className="ml-auto pb-0.5">
        <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm font-medium" onClick={onCustomize}>
          Customize
        </button>
      </div>
    </div>
  );
}
