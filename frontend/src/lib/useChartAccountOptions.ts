import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";

import { fetchBankAccounts, type BankAccountRow } from "./bankAccounts";
import { buildChartAccountTreeOptions, type ChartAccountPickerContext } from "./chartAccountTree";
import { accountTypeLabel } from "./bankAccountTypes";
import type { QbSelectOption } from "../components/expenses/qb/QbShell";

const ACCOUNT_TYPE_LABEL_CACHE = new Map<string, string>();

function cachedAccountTypeLabel(value: string): string {
  if (!ACCOUNT_TYPE_LABEL_CACHE.has(value)) {
    ACCOUNT_TYPE_LABEL_CACHE.set(value, accountTypeLabel(value));
  }
  return ACCOUNT_TYPE_LABEL_CACHE.get(value) ?? value;
}

export function chartAccountOptions(rows: BankAccountRow[]): QbSelectOption[] {
  return rows.map((a) => ({
    value: String(a.id),
    label: `${a.code} ${a.name}`,
    subLabel: a.account_type_label || cachedAccountTypeLabel(a.account_type),
  }));
}

export function useChartAccountOptions(accountType?: string, pickerContext: ChartAccountPickerContext = "default") {
  const query = useQuery({
    queryKey: ["chart-accounts", accountType ?? "all", pickerContext],
    queryFn: () =>
      fetchBankAccounts({
        is_active: "true",
        account_type: accountType || undefined,
        limit: 500,
        ordering: "code",
        include_balance: "false",
      }),
    staleTime: 60_000,
  });

  const options = useMemo(() => chartAccountOptions(query.data?.results ?? []), [query.data?.results]);
  const treeOptions = useMemo(
    () => buildChartAccountTreeOptions(query.data?.results ?? [], pickerContext),
    [query.data?.results, pickerContext],
  );
  const byId = useMemo(() => {
    const map = new Map<string, BankAccountRow>();
    for (const row of query.data?.results ?? []) {
      map.set(String(row.id), row);
    }
    return map;
  }, [query.data?.results]);

  return {
    options,
    treeOptions,
    byId,
    rows: query.data?.results ?? [],
    isLoading: query.isLoading,
    isError: query.isError,
    refetch: query.refetch,
  };
}
