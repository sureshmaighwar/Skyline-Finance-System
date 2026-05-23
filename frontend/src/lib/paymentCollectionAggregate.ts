export type CurrencyBucket = {
  currency_code: string;
  total: string;
  count: number;
};

export type MethodBucket = {
  total: string;
  currency_code: string;
  count: number;
};

export type OtherPaymentRow = {
  currency: string;
  amount: string;
  notes: string;
  amount_egp: string;
};

export type CollectionStats = {
  range_type: string;
  start_date: string;
  end_date: string;
  target_amount: string;
  invoiced_amount_egp?: string;
  collected_amount_egp: string;
  progress_percent: number;
  cash_breakdown: string[];
  cash_by_currency: Record<string, string>;
  cash_egp_total: string;
  instapay_egp: string;
  visa_egp: string;
  other_egp_total: string;
  other_rows: OtherPaymentRow[];
  currency_buckets?: CurrencyBucket[];
  method_buckets?: Record<string, MethodBucket>;
  egp_collected_raw?: string;
  egp_paid_on_active_stays?: string;
  transaction_count: number;
  active_reservation_count: number;
  desk_date?: string;
};

export type CurrencyRowTheme = {
  row: string;
  badge: string;
  amount: string;
};

export type CurrencyCollectionRowData = {
  code: string;
  total: string;
  count: number;
  formattedAmount: string;
  symbol: string;
  theme: CurrencyRowTheme;
  isBase: boolean;
};

export type MethodCollectionRowData = {
  method: "Instapay" | "Visa" | "Other";
  total: string;
  count: number;
  currencyCode: string;
  formattedAmount: string;
  theme: { row: string; icon: string };
};

const CURRENCY_SYMBOLS: Record<string, string> = {
  EGP: "E£",
  USD: "$",
  EUR: "€",
  GBP: "£",
  SAR: "SAR",
  AED: "د.إ",
};

const CURRENCY_THEMES: Record<string, CurrencyRowTheme> = {
  EGP: {
    row: "bg-emerald-100/60 border-l-4 border-emerald-500 text-emerald-900",
    badge: "bg-emerald-200/80 text-emerald-900",
    amount: "text-emerald-950",
  },
  USD: {
    row: "bg-blue-50/70 border-l-4 border-blue-400 text-blue-900",
    badge: "bg-blue-100 text-blue-800",
    amount: "text-blue-950",
  },
  EUR: {
    row: "bg-violet-50/70 border-l-4 border-violet-400 text-violet-900",
    badge: "bg-violet-100 text-violet-800",
    amount: "text-violet-950",
  },
  SAR: {
    row: "bg-amber-50/70 border-l-4 border-amber-400 text-amber-900",
    badge: "bg-amber-100 text-amber-800",
    amount: "text-amber-950",
  },
};

const DEFAULT_CURRENCY_THEME: CurrencyRowTheme = {
  row: "bg-slate-50/80 border-l-4 border-slate-300 text-slate-800",
  badge: "bg-slate-100 text-slate-700",
  amount: "text-slate-900",
};

const METHOD_THEMES: Record<MethodCollectionRowData["method"], { row: string; icon: string }> = {
  Instapay: { row: "bg-cyan-50/80 border-l-4 border-cyan-400", icon: "text-cyan-700" },
  Visa: { row: "bg-slate-50/80 border-l-4 border-slate-400", icon: "text-slate-700" },
  Other: { row: "bg-amber-50/80 border-l-4 border-amber-400", icon: "text-amber-700" },
};

const METHOD_ORDER: MethodCollectionRowData["method"][] = ["Instapay", "Visa", "Other"];

const amountFormatters = new Map<string, Intl.NumberFormat>();

function getAmountFormatter(code: string): Intl.NumberFormat {
  const key = code || "EGP";
  let formatter = amountFormatters.get(key);
  if (!formatter) {
    formatter = new Intl.NumberFormat("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    amountFormatters.set(key, formatter);
  }
  return formatter;
}

export function currencySymbol(code: string): string {
  return CURRENCY_SYMBOLS[code.toUpperCase()] ?? code.toUpperCase();
}

export function formatRawAmount(code: string, total: string | number): string {
  const numeric = typeof total === "string" ? Number.parseFloat(total) : total;
  const safe = Number.isFinite(numeric) ? numeric : 0;
  return getAmountFormatter(code).format(safe);
}

export function formatRawAmountLabel(code: string, total: string | number): string {
  const upper = code.toUpperCase();
  const formatted = formatRawAmount(upper, total);
  if (upper === "MIXED") return formatted;
  const sym = currencySymbol(upper);
  return sym.length <= 2 ? `${sym}${formatted}` : `${formatted} ${upper}`;
}

function bucketFromLegacy(stats: CollectionStats): CurrencyBucket[] {
  const map = new Map<string, { total: number; count: number }>();

  for (const [code, amount] of Object.entries(stats.cash_by_currency || {})) {
    const numeric = Number.parseFloat(amount) || 0;
    map.set(code, { total: numeric, count: map.get(code)?.count ?? 0 });
  }

  for (const row of stats.other_rows || []) {
    const code = (row.currency || "EGP").toUpperCase();
    const numeric = Number.parseFloat(row.amount) || 0;
    const prev = map.get(code) ?? { total: 0, count: 0 };
    map.set(code, { total: prev.total + numeric, count: prev.count + 1 });
  }

  const inst = Number.parseFloat(stats.instapay_egp) || 0;
  if (inst > 0) {
    const prev = map.get("EGP") ?? { total: 0, count: 0 };
    map.set("EGP", { total: prev.total + inst, count: prev.count });
  }

  const visa = Number.parseFloat(stats.visa_egp) || 0;
  if (visa > 0) {
    const prev = map.get("EGP") ?? { total: 0, count: 0 };
    map.set("EGP", { total: prev.total + visa, count: prev.count });
  }

  return [...map.entries()].map(([currency_code, v]) => ({
    currency_code,
    total: v.total.toFixed(2),
    count: v.count,
  }));
}

export function buildCurrencyRows(stats: CollectionStats | undefined): CurrencyCollectionRowData[] {
  if (!stats) return [];

  const buckets =
    stats.currency_buckets?.length ? stats.currency_buckets : bucketFromLegacy(stats);

  const sorted = [...buckets].sort((a, b) => {
    const aEgp = a.currency_code === "EGP" ? 0 : 1;
    const bEgp = b.currency_code === "EGP" ? 0 : 1;
    if (aEgp !== bEgp) return aEgp - bEgp;
    return a.currency_code.localeCompare(b.currency_code);
  });

  return sorted.map((bucket) => {
    const code = bucket.currency_code.toUpperCase();
    return {
      code,
      total: bucket.total,
      count: bucket.count,
      formattedAmount: formatRawAmountLabel(code, bucket.total),
      symbol: currencySymbol(code),
      theme: CURRENCY_THEMES[code] ?? DEFAULT_CURRENCY_THEME,
      isBase: code === "EGP",
    };
  });
}

function emptyMethodBucket(): MethodBucket {
  return { total: "0.00", currency_code: "EGP", count: 0 };
}

export function buildMethodRows(stats: CollectionStats | undefined): MethodCollectionRowData[] {
  const buckets = stats?.method_buckets;

  return METHOD_ORDER.map((method) => {
    const bucket = buckets?.[method] ?? emptyMethodBucket();
    const currencyCode = (bucket.currency_code || "EGP").toUpperCase();
    return {
      method,
      total: bucket.total,
      count: bucket.count,
      currencyCode,
      formattedAmount: formatRawAmountLabel(currencyCode, bucket.total),
      theme: METHOD_THEMES[method],
    };
  });
}

export function rawEgpCollected(stats: CollectionStats | undefined): string {
  if (!stats) return "0.00";
  if (stats.egp_collected_raw) return stats.egp_collected_raw;
  const egpBucket = stats.currency_buckets?.find((b) => b.currency_code === "EGP");
  return egpBucket?.total ?? "0.00";
}
