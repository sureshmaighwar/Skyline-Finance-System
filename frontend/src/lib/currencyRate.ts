const RATE_DECIMALS = 4;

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

export function oneEgpEqualsLabel(units: number, foreignCode: string): string {
  const code = foreignCode.trim() || "units";
  const formatted = units.toFixed(RATE_DECIMALS).replace(/\.?0+$/, "") || units.toFixed(RATE_DECIMALS);
  return `1 EGP ≈ ${formatted} ${code}`;
}
