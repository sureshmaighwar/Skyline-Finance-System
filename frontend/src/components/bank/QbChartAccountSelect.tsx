import { useChartAccountOptions } from "../../lib/useChartAccountOptions";
import { QbSearchableSelect, type QbSelectOption } from "../expenses/qb/QbShell";

export { chartAccountOptions, useChartAccountOptions } from "../../lib/useChartAccountOptions";

type QbChartAccountSelectProps = {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  accountType?: string;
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
  disabled,
  error,
  placeholder,
  onAddNew,
  options: optionsProp,
  isLoading: isLoadingProp,
  isError: isErrorProp,
}: QbChartAccountSelectProps) {
  const internal = useChartAccountOptions(accountType);
  const options = optionsProp ?? internal.options;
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
      onAddNew={onAddNew}
      addNewLabel="+ Add account"
    />
  );
}
