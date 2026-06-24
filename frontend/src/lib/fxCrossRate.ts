/** Universal register FX cross-rate helpers (EGP hub). Display rates at 2dp only. */

export const HOME_CURRENCY_CODE = "EGP";
export const FX_RATE_DISPLAY_DECIMALS = 2;

export type CurrencyRateRow = { id?: number | string; code: string; name?: string; conversion_rate_to_egp?: string };

export function formatRate2dp(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "";
  const n = Number(value);
  if (!Number.isFinite(n)) return "";
  return n.toFixed(FX_RATE_DISPLAY_DECIMALS);
}

export function buildRatesByCode(rows: CurrencyRateRow[] | undefined): Record<string, number> {
  const map: Record<string, number> = { [HOME_CURRENCY_CODE]: 1 };
  for (const row of rows ?? []) {
    const code = (row.code || HOME_CURRENCY_CODE).toUpperCase();
    const rate = Number.parseFloat(row.conversion_rate_to_egp ?? "1");
    map[code] = Number.isFinite(rate) && rate > 0 ? rate : 1;
  }
  return map;
}

export type CrossRateResult = {
  sameCurrency: boolean;
  crossRate: number;
  crossRateDisplay: string;
  rateLabel: string;
  entryRateEgp: number;
};

export function resolveCrossRate(
  entryCode: string,
  accountCode: string,
  ratesByCode: Record<string, number>,
  entryRateEgpOverride?: number,
): CrossRateResult {
  const entry = (entryCode || HOME_CURRENCY_CODE).toUpperCase();
  const account = (accountCode || HOME_CURRENCY_CODE).toUpperCase();
  if (entry === account) {
    return {
      sameCurrency: true,
      crossRate: 1,
      crossRateDisplay: formatRate2dp(1),
      rateLabel: "",
      entryRateEgp: 1,
    };
  }
  const entryEgp =
    entry === HOME_CURRENCY_CODE
      ? 1
      : entryRateEgpOverride && entryRateEgpOverride > 0
        ? entryRateEgpOverride
        : ratesByCode[entry] ?? 1;
  const accountEgp = account === HOME_CURRENCY_CODE ? 1 : ratesByCode[account] ?? 1;

  let cross: number;
  if (account === HOME_CURRENCY_CODE) {
    cross = entryEgp;
  } else if (entry === HOME_CURRENCY_CODE) {
    cross = accountEgp > 0 ? 1 / accountEgp : 1;
  } else {
    cross = accountEgp > 0 ? entryEgp / accountEgp : entryEgp;
  }
  const crossRateDisplay = formatRate2dp(cross);
  const rateLabel =
    account === HOME_CURRENCY_CODE
      ? `1 ${entry} = ${crossRateDisplay} ${account}`
      : `1 ${entry} = ${crossRateDisplay} ${account}`;

  return {
    sameCurrency: false,
    crossRate: cross,
    crossRateDisplay,
    rateLabel,
    entryRateEgp: entryEgp,
  };
}

/** Convert UI cross-rate to EGP-per-entry-unit for register API payload. */
export function crossRateToEntryRateEgp(
  crossRate: string | number,
  entryCode: string,
  accountCode: string,
  ratesByCode: Record<string, number>,
): string {
  const cross = Number(crossRate);
  const entry = (entryCode || HOME_CURRENCY_CODE).toUpperCase();
  const account = (accountCode || HOME_CURRENCY_CODE).toUpperCase();
  if (!Number.isFinite(cross) || cross <= 0) return "";
  if (account === HOME_CURRENCY_CODE) return formatRate2dp(cross);
  if (entry === HOME_CURRENCY_CODE) return formatRate2dp(1);
  const accountEgp = account === HOME_CURRENCY_CODE ? 1 : ratesByCode[account] ?? 1;
  return formatRate2dp(cross * accountEgp);
}

/** Ledger amount in account currency from foreign entry amount and cross-rate. */
export function ledgerAmountFromCross(
  foreignAmount: string | number,
  crossRate: string | number,
): string | null {
  const foreign = Number(foreignAmount);
  const cross = Number(crossRate);
  if (!Number.isFinite(foreign) || foreign <= 0 || !Number.isFinite(cross) || cross <= 0) return null;
  return (foreign * cross).toFixed(FX_RATE_DISPLAY_DECIMALS);
}

/** Load stored entry→EGP rate as cross-rate for edit drawer. */
export function entryRateEgpToCrossDisplay(
  entryRateEgp: string | number | null | undefined,
  entryCode: string,
  accountCode: string,
  ratesByCode: Record<string, number>,
): string {
  const entry = (entryCode || HOME_CURRENCY_CODE).toUpperCase();
  const account = (accountCode || HOME_CURRENCY_CODE).toUpperCase();
  if (entry === account) return "";
  const override =
    entryRateEgp !== null && entryRateEgp !== undefined && entryRateEgp !== ""
      ? Number(entryRateEgp)
      : undefined;
  return resolveCrossRate(entry, account, ratesByCode, override).crossRateDisplay;
}
