import { useChartAccountOptions } from "../../lib/useChartAccountOptions";
import type { ChartAccountPickerContext } from "../../lib/chartAccountTree";
import {
  CHART_SELECT_PANEL_MAX_HEIGHT_CLASS,
  CHART_SELECT_PANEL_MIN_WIDTH,
} from "../../lib/chartSelectLayout";
import { QbSearchableSelect, type QbSelectOption } from "../expenses/qb/QbShell";

export { chartAccountOptions, useChartAccountOptions } from "../../lib/useChartAccountOptions";
export type { ChartAccountPickerContext } from "../../lib/chartAccountTree";

type QbChartAccountSelectProps = {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  accountType?: string;
  pickerContext?: ChartAccountPickerContext;
  disabled?: boolean;
  error?: boolean;
  placeholder?: string;
  onAddNew?: () => void;
  options?: QbSelectOption[];
  isLoading?: boolean;
  isError?: boolean;
};

export function QbChartAccountSelect({
  label = "Category",
  value,
  onChange,
  accountType,
  pickerContext = "default",
  disabled,
  error,
  placeholder,
  onAddNew,
  options: optionsProp,
  isLoading: isLoadingProp,
  isError: isErrorProp,
}: QbChartAccountSelectProps) {
  const internal = useChartAccountOptions(accountType, pickerContext);
  const options = optionsProp ?? internal.treeOptions;
  const isLoading = isLoadingProp ?? (optionsProp ? false : internal.isLoading);
  const isError = isErrorProp ?? (optionsProp ? false : internal.isError);

  return (
    <QbSearchableSelect
      label={label}
      value={value}
      options={options}
      onChange={onChange}
      disabled={disabled}
      error={error}
      isLoading={isLoading}
      isError={isError}
      emptyMessage="No chart accounts yet — use Add account"
      placeholder={placeholder ?? "Select account…"}
      panelMinWidth={CHART_SELECT_PANEL_MIN_WIDTH}
      panelMaxHeightClass={CHART_SELECT_PANEL_MAX_HEIGHT_CLASS}
      onAddNew={onAddNew}
      addNewLabel="+ Add account"
      treeMode
    />
  );
}