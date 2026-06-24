import { useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";

import api from "../../../api";
import { apiData } from "../../../envelope";
import {
  buildRatesByCode,
  formatRate2dp,
  HOME_CURRENCY_CODE,
  resolveCrossRate,
  type CurrencyRateRow,
} from "../../../lib/fxCrossRate";
import { QbSearchableSelect, type QbSelectOption } from "../../expenses/qb/QbShell";

type QbCurrencyRateBarProps = {
  currencyId: string;
  onCurrencyChange: (id: string) => void;
  exchangeRate: string;
  onExchangeRateChange: (rate: string) => void;
  /** Ledger/target currency for cross-rate (default EGP for bills/invoices). */
  targetCurrencyCode?: string;
  disabled?: boolean;
  className?: string;
};

export function QbCurrencyRateBar({
  currencyId,
  onCurrencyChange,
  exchangeRate,
  onExchangeRateChange,
  targetCurrencyCode = HOME_CURRENCY_CODE,
  disabled,
  className,
}: QbCurrencyRateBarProps) {
  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () => apiData<CurrencyRateRow[]>(await api.get("/api/config/currencies/")),
    staleTime: 60_000,
  });

  const options: QbSelectOption[] = useMemo(
    () =>
      (currenciesQuery.data ?? []).map((c) => ({
        value: String(c.id),
        label: c.code,
        subLabel: c.name,
      })),
    [currenciesQuery.data],
  );

  const currencyCode = currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.code ?? HOME_CURRENCY_CODE;
  const targetCode = (targetCurrencyCode || HOME_CURRENCY_CODE).toUpperCase();
  const entryCode = currencyCode.toUpperCase();
  const showRate = entryCode !== targetCode;

  const ratesByCode = useMemo(() => buildRatesByCode(currenciesQuery.data), [currenciesQuery.data]);

  useEffect(() => {
    if (!currencyId || !showRate) {
      return;
    }
    const cross = resolveCrossRate(entryCode, targetCode, ratesByCode);
    onExchangeRateChange(cross.crossRateDisplay);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- auto-fill only when currency/target changes
  }, [currencyId, entryCode, targetCode, showRate, ratesByCode]);

  return (
    <div className={className ?? "flex min-w-0 flex-col gap-4 sm:flex-row sm:flex-wrap sm:items-end"}>
      <div className="min-w-0 flex-1 sm:min-w-[10rem]">
        <QbSearchableSelect
          label="Currency"
          value={currencyId}
          options={options}
          onChange={onCurrencyChange}
          disabled={disabled}
        />
      </div>
      {showRate ? (
        <div className="min-w-0 flex-1 sm:min-w-[12rem]">
          <label className="mb-1 block text-xs font-medium text-slate-600">Exchange rate</label>
          <div className="flex items-center gap-2 rounded border border-[var(--qb-border)] bg-white px-3 py-2 text-sm">
            <span className="whitespace-nowrap text-slate-500">1 {entryCode} =</span>
            <input
              type="number"
              step="0.01"
              min="0"
              value={exchangeRate ?? ""}
              onChange={(e) => onExchangeRateChange(formatRate2dp(e.target.value))}
              disabled={disabled}
              className="qb-input w-full min-w-0 border-0 p-0 text-right tabular-nums focus:ring-0"
              placeholder="Rate"
            />
            <span className="text-slate-500">{targetCode}</span>
          </div>
        </div>
      ) : null}
    </div>
  );
}
