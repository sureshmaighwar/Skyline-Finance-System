import { describe, expect, it } from "vitest";

import {
  crossRateToEntryRateEgp,
  formatRate2dp,
  ledgerAmountFromCross,
  resolveCrossRate,
} from "./fxCrossRate";

const RATES = { EGP: 1, USD: 52, SAR: 12.5, AED: 13.5 };

describe("formatRate2dp", () => {
  it("rounds to two decimals", () => {
    expect(formatRate2dp("12.5000")).toBe("12.50");
    expect(formatRate2dp("0.08001")).toBe("0.08");
    expect(formatRate2dp(52)).toBe("52.00");
  });
});

describe("resolveCrossRate", () => {
  it("EGP entry on SAR account", () => {
    const r = resolveCrossRate("EGP", "SAR", RATES);
    expect(r.crossRateDisplay).toBe("0.08");
    expect(r.rateLabel).toBe("1 EGP = 0.08 SAR");
  });

  it("USD entry on SAR account", () => {
    const r = resolveCrossRate("USD", "SAR", RATES);
    expect(r.crossRateDisplay).toBe("4.16");
  });

  it("USD entry on EGP account", () => {
    const r = resolveCrossRate("USD", "EGP", RATES);
    expect(r.crossRateDisplay).toBe("52.00");
    expect(r.rateLabel).toBe("1 USD = 52.00 EGP");
  });

  it("same currency hides rate", () => {
    const r = resolveCrossRate("SAR", "SAR", RATES);
    expect(r.sameCurrency).toBe(true);
    expect(r.rateLabel).toBe("");
  });
});

describe("crossRateToEntryRateEgp", () => {
  it("converts SAR cross back to EGP entry rate", () => {
    expect(crossRateToEntryRateEgp("4.16", "USD", "SAR", RATES)).toBe("52.00");
    expect(crossRateToEntryRateEgp("0.08", "EGP", "SAR", RATES)).toBe("1.00");
  });
});

describe("ledgerAmountFromCross", () => {
  it("computes SAR ledger from EGP input", () => {
    expect(ledgerAmountFromCross("100", "0.08")).toBe("8.00");
  });
});
