import { describe, expect, it } from "vitest";

import { computeInvoiceLiveTotals } from "./invoiceTotals";
import { computeReceivePaymentTotals } from "./receivePaymentTotals";

describe("computeInvoiceLiveTotals", () => {
  it("applies 20% discount on 8999", () => {
    const totals = computeInvoiceLiveTotals(
      [{ qty: "1", rate: "8999", amount: "8999", tax_rate_id: null }],
      "exclusive",
      {},
      "percent",
      "20",
    );
    expect(totals.subtotal).toBe(8999);
    expect(totals.discountAmount).toBe(1799.8);
    expect(totals.total).toBe(7199.2);
  });

  it("uses qty times rate when invoice line amount is stale zero", () => {
    const totals = computeInvoiceLiveTotals(
      [{ qty: "2", rate: "1,250.25", amount: "0.00", tax_rate_id: null }],
      "exclusive",
      {},
      "amount",
      "0",
    );
    expect(totals.subtotal).toBe(2500.5);
    expect(totals.total).toBe(2500.5);
  });
});

describe("computeReceivePaymentTotals", () => {
  it("derives received from applied line payments (no credit)", () => {
    const totals = computeReceivePaymentTotals({ 1: "3000", 2: "2000" }, new Set([1, 2]));
    expect(totals.amountApplied).toBe(5000);
    expect(totals.amountReceived).toBe(5000);
    expect(totals.amountCredit).toBe(0);
  });

  it("only counts selected rows", () => {
    const totals = computeReceivePaymentTotals({ 1: "3000", 2: "2000" }, new Set([1]));
    expect(totals.amountApplied).toBe(3000);
    expect(totals.amountReceived).toBe(3000);
  });
});
