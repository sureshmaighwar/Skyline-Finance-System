import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import api from "../../../api";
import { apiData } from "../../../envelope";
import { QbSearchableSelect, type QbSelectOption } from "../../expenses/qb/QbShell";

type CurrencyRow = { id: number; code: string; name: string; conversion_rate_to_egp?: string };

type QbCurrencyRateBarProps = {
  currencyId: string;
  onCurrencyChange: (id: string) => void;
  exchangeRate: string;
  onExchangeRateChange: (rate: string) => void;
  disabled?: boolean;
  className?: string;
};

export function QbCurrencyRateBar({
  currencyId,
  onCurrencyChange,
  exchangeRate,
  onExchangeRateChange,
  disabled,
  className,
}: QbCurrencyRateBarProps) {
  const currenciesQuery = useQuery({
    queryKey: ["currencies"],
    queryFn: async () => apiData<CurrencyRow[]>(await api.get("/api/config/currencies/")),
    staleTime: 60_000,
  });

  const options: QbSelectOption[] = useMemo(
    () => (currenciesQuery.data ?? []).map((c) => ({ value: String(c.id), label: c.code, subLabel: c.name })),
    [currenciesQuery.data],
  );

  const currencyCode = currenciesQuery.data?.find((c) => String(c.id) === currencyId)?.code ?? "EGP";

  useEffect(() => {
    if (!currencyId) return;
    const row = currenciesQuery.data?.find((c) => String(c.id) === currencyId);
    if (row?.conversion_rate_to_egp) onExchangeRateChange(row.conversion_rate_to_egp);
  }, [currencyId, currenciesQuery.data, onExchangeRateChange]);

  return (
    <div className={className ?? "flex min-w-0 flex-col gap-4 sm:flex-row sm:flex-wrap sm:items-end"}>
      <div className="min-w-0 flex-1 sm:min-w-[10rem]">
        <QbSearchableSelect label="Currency" value={currencyId} options={options} onChange={onCurrencyChange} disabled={disabled} />
      </div>
      <div className="min-w-0 flex-1 sm:min-w-[12rem]">
        <label className="mb-1 block text-xs font-medium text-slate-600">Exchange rate</label>
        <div className="flex items-center gap-2 rounded border border-[var(--qb-border)] bg-white px-3 py-2 text-sm">
          <span className="whitespace-nowrap text-slate-500">1 {currencyCode} =</span>
          <input
            type="number"
            step="0.0001"
            min="0"
            value={exchangeRate ?? ""}
            onChange={(e) => onExchangeRateChange(e.target.value)}
            disabled={disabled}
            className="qb-input w-full min-w-0 border-0 p-0 text-right tabular-nums focus:ring-0"
            placeholder="Rate"
          />
          <span className="text-slate-500">EGP</span>
        </div>
      </div>
    </div>
  );
}
