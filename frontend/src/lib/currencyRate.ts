const RATE_DECIMALS = 2;

export function parsePositiveNumber(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const numeric = Number.parseFloat(trimmed);
  if (!Number.isFinite(numeric) || numeric <= 0) return null;
  return numeric;
}

/** EGP per 1 unit of foreign currency (stored `conversion_rate_to_egp`). */
export function egpPerUnit(rateToEgp: number): number {
  return rateToEgp;
}

/** Foreign units per 1 EGP (market-style quote, e.g. 5.3 PKR per 1 EGP). */
export function unitsPerEgp(rateToEgp: number): number | null {
  if (!Number.isFinite(rateToEgp) || rateToEgp <= 0) return null;
  return 1 / rateToEgp;
}

export function formatRateToEgp(rate: number): string {
  return rate.toFixed(RATE_DECIMALS);
}

/** Round to 4 decimal places for API payload (matches DB `conversion_rate_to_egp`). */
export function formatRateToEgpForApi(rate: number): string {
  return rate.toFixed(4);
}

export function rateFromUnitsPerEgpForApi(units: number): string {
  return formatRateToEgpForApi(1 / units);
}

export function formatUnitsPerEgp(rateToEgp: number): string {
  const units = unitsPerEgp(rateToEgp);
  if (units == null) return "";
  return units.toFixed(RATE_DECIMALS).replace(/\.?0+$/, "") || units.toFixed(RATE_DECIMALS);
}

export function rateFromUnitsPerEgp(units: number): string {
  return formatRateToEgp(1 / units);
}

export function foreignToEgp(amount: number, rateToEgp: number): number {
  const value = amount * rateToEgp;
  if (!Number.isFinite(value)) return 0;
  return Math.round(value * 100) / 100;
}

/** Convert EGP ledger amount to foreign units using stored rate_to_egp. */
export function egpToForeign(egpAmount: number, rateToEgp: number): number {
  const rate = Number(rateToEgp || 1);
  if (!Number.isFinite(egpAmount) || !Number.isFinite(rate) || rate <= 0) return 0;
  return Math.round((egpAmount / rate) * 100) / 100;
}

export function oneEgpEqualsLabel(units: number, foreignCode: string): string {
  const code = foreignCode.trim() || "units";
  const formatted = units.toFixed(RATE_DECIMALS).replace(/\.?0+$/, "") || units.toFixed(RATE_DECIMALS);
  return `1 EGP ≈ ${formatted} ${code}`;
}

/** Convert an amount denominated in USD to another currency via EGP bridge rates. */
export function convertUsdToCurrency(
  usdAmount: number,
  targetCode: string,
  usdRateToEgp: number,
  targetRateToEgp: number,
): number {
  if (!Number.isFinite(usdAmount) || usdAmount <= 0) return 0;
  const egp = usdAmount * usdRateToEgp;
  if (targetCode.toUpperCase() === "EGP") {
    return Math.round(egp * 100) / 100;
  }
  if (!Number.isFinite(targetRateToEgp) || targetRateToEgp <= 0) return 0;
  return Math.round((egp / targetRateToEgp) * 100) / 100;
}

export function rateLabel(fromCode: string, fromRateToEgp: number, toCode: string, toRateToEgp: number): string {
  const from = fromCode.toUpperCase();
  const to = toCode.toUpperCase();
  if (from === to) return `Rate: 1 ${from} = 1 ${to}`;
  if (from === "USD" && to === "EGP") {
    return `Rate: 1 USD = ${formatRateToEgp(fromRateToEgp)} EGP`;
  }
  const cross = fromRateToEgp / toRateToEgp;
  return `Rate: 1 ${from} = ${formatRateToEgp(cross)} ${to}`;
}

type CurrencyRateRow = {
  code: string;
  name?: string;
  conversion_rate_to_egp: string;
};

/** Find the accounting-head USD row (code may be USD, US$, or name contains Dollar). */
export function findUsdCurrency(currencies: CurrencyRateRow[]): CurrencyRateRow | undefined {
  const byCode = currencies.find((c) => c.code.toUpperCase() === "USD");
  if (byCode) return byCode;
  const byUsSymbol = currencies.find((c) => c.code.toUpperCase() === "US$");
  if (byUsSymbol) return byUsSymbol;
  return currencies.find((c) => /dollar|usd|\$|دولار/i.test(`${c.code} ${c.name ?? ""}`));
}

/** Convert main-website USD stay total into guest payment currency. */
export function convertWebsiteUsdTotal(
  usdAmount: number,
  target: CurrencyRateRow | undefined,
  usd: CurrencyRateRow | undefined,
): number | null {
  if (!Number.isFinite(usdAmount) || usdAmount <= 0 || !target) return null;
  const targetCode = target.code.toUpperCase();
  if (targetCode === "USD" || targetCode === "US$") {
    return Math.round(usdAmount * 100) / 100;
  }
  if (!usd) return null;
  const usdRate = Number(usd.conversion_rate_to_egp);
  const targetRate = Number(target.conversion_rate_to_egp);
  if (!Number.isFinite(usdRate) || usdRate <= 0 || !Number.isFinite(targetRate) || targetRate <= 0) return null;
  return convertUsdToCurrency(usdAmount, target.code, usdRate, targetRate);
}
