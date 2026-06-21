import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { buildChartAccountTreeOptions, type ChartAccountPickerContext } from "../../../lib/chartAccountTree";
import { fetchBankAccount, fetchBankAccounts, formatBankMoney } from "../../../lib/bankAccounts";
import {
  CHART_SELECT_PANEL_MAX_HEIGHT_CLASS,
  CHART_SELECT_PANEL_MIN_WIDTH,
} from "../../../lib/chartSelectLayout";
import { QbSearchableSelect, type QbSelectOption } from "../../expenses/qb/QbShell";

type QbAccountSelectProps = {
  label?: string;
  value: string;
  onChange: (value: string) => void;
  accountType?: string;
  pickerContext?: ChartAccountPickerContext;
  currencyId?: string;
  showBalance?: boolean;
  disabled?: boolean;
  error?: boolean;
  placeholder?: string;
};

export function QbAccountSelect({
  label = "Account",
  value,
  onChange,
  accountType,
  pickerContext = "default",
  currencyId,
  showBalance = false,
  disabled,
  error,
  placeholder,
}: QbAccountSelectProps) {
  const navigate = useNavigate();

  const listQuery = useQuery({
    queryKey: ["qb-accounts", accountType ?? "all"],
    queryFn: () =>
      fetchBankAccounts({
        is_active: "true",
        account_type: accountType || undefined,
        limit: 500,
        ordering: "code",
        include_balance: "false",
      }),
    staleTime: 30_000,
  });

  const balanceQuery = useQuery({
    queryKey: ["bank-account-balance", value],
    enabled: showBalance && Boolean(value),
    queryFn: () => fetchBankAccount(Number(value)),
    staleTime: 15_000,
  });

  const filteredRows = (listQuery.data?.results ?? []).filter(
    (a) => !currencyId || String(a.currency_id) === currencyId,
  );
  const options: QbSelectOption[] = buildChartAccountTreeOptions(filteredRows, pickerContext);

  const balance = balanceQuery.data;

  return (
    <div>
      <QbSearchableSelect
        label={label}
        value={value}
        options={options}
        onChange={onChange}
        disabled={disabled}
        error={error}
        isLoading={listQuery.isLoading}
        isError={listQuery.isError}
        emptyMessage="No accounts yet — use Add new"
        placeholder={placeholder ?? "Select account…"}
        panelMinWidth={CHART_SELECT_PANEL_MIN_WIDTH}
        panelMaxHeightClass={CHART_SELECT_PANEL_MAX_HEIGHT_CLASS}
        onAddNew={() => navigate("/dashboard/accounting-team/bank-accounts/new")}
        addNewLabel="+ Add new"
        treeMode
      />
      {showBalance && balance ? (
        <p className="mt-1 text-right text-xs tabular-nums text-slate-500">
          Balance: {formatBankMoney(balance.quickbooks_balance, balance.currency_code)}
        </p>
      ) : null}
    </div>
  );
}
