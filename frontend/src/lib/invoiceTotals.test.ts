import { describe, expect, it } from "vitest";

import { computeInvoiceLiveTotals } from "./invoiceTotals";
import { autoApplyPayments, computeReceivePaymentTotals } from "./receivePaymentTotals";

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
});

describe("computeReceivePaymentTotals", () => {
  it("creates unapplied credit", () => {
    const totals = computeReceivePaymentTotals("10000", {}, new Set());
    expect(totals.amountCredit).toBe(10000);
  });

  it("auto-applies to selected rows", () => {
    const payments = autoApplyPayments(
      "5000",
      [
        { id: 1, open_balance: "3000" },
        { id: 2, open_balance: "4000" },
      ],
      new Set([1, 2]),
    );
    expect(payments[1]).toBe("3000.00");
    expect(payments[2]).toBe("2000.00");
  });
});
