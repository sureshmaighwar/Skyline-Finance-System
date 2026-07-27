import { describe, expect, it } from "vitest";

import type { BillCategoryLine, BillItemLine, JournalEntryLine } from "./accountingDocs";
import { computeBillLiveTotals, computeJournalTaxSummary } from "./taxTotals";

const taxRatesById: Record<number, string> = { 1: "14" };

describe("computeBillLiveTotals", () => {
  it("adds VAT on exclusive category lines", () => {
    const categoryLines: BillCategoryLine[] = [
      {
        category_id: 1,
        description: "",
        amount: "10000",
        tax_rate_id: 1,
        billable: false,
        customer_id: null,
      },
    ];
    const totals = computeBillLiveTotals(categoryLines, [], "exclusive", taxRatesById);
    expect(totals.subtotal).toBe(10000);
    expect(totals.taxTotal).toBe(1400);
    expect(totals.total).toBe(11400);
  });

  it("extracts VAT from inclusive category lines", () => {
    const categoryLines: BillCategoryLine[] = [
      {
        category_id: 1,
        description: "",
        amount: "11400",
        tax_rate_id: 1,
        billable: false,
        customer_id: null,
      },
    ];
    const totals = computeBillLiveTotals(categoryLines, [], "inclusive", taxRatesById);
    expect(totals.subtotal).toBe(10000);
    expect(totals.taxTotal).toBe(1400);
    expect(totals.total).toBe(11400);
  });

  it("computes item lines from qty and rate when amount is zero", () => {
    const itemLines: BillItemLine[] = [
      {
        product_service_id: 1,
        description: "",
        qty: "2",
        rate: "25",
        amount: "0",
        tax_rate_id: 1,
        billable: false,
        customer_id: null,
      },
    ];
    const totals = computeBillLiveTotals([], itemLines, "exclusive", taxRatesById);
    expect(totals.subtotal).toBe(50);
    expect(totals.taxTotal).toBe(7);
    expect(totals.total).toBe(57);
  });

  it("uses qty times rate when stale item amount disagrees", () => {
    const itemLines: BillItemLine[] = [
      {
        product_service_id: 1,
        description: "",
        qty: "3",
        rate: "1,200.50",
        amount: "0.00",
        tax_rate_id: null,
        billable: false,
        customer_id: null,
      },
    ];
    const totals = computeBillLiveTotals([], itemLines, "exclusive", taxRatesById);
    expect(totals.subtotal).toBe(3601.5);
    expect(totals.total).toBe(3601.5);
  });

  it("parses formatted category amounts consistently", () => {
    const categoryLines: BillCategoryLine[] = [
      {
        category_id: 1,
        description: "",
        amount: "EGP 1,200.50",
        tax_rate_id: null,
        billable: false,
        customer_id: null,
      },
    ];
    const totals = computeBillLiveTotals(categoryLines, [], "exclusive", taxRatesById);
    expect(totals.subtotal).toBe(1200.5);
    expect(totals.total).toBe(1200.5);
  });

  it("ignores tax when bill mode is out_of_scope", () => {
    const categoryLines: BillCategoryLine[] = [
      {
        category_id: 1,
        description: "",
        amount: "10000",
        tax_rate_id: 1,
        billable: false,
        customer_id: null,
      },
    ];
    const totals = computeBillLiveTotals(categoryLines, [], "out_of_scope", taxRatesById);
    expect(totals.subtotal).toBe(10000);
    expect(totals.taxTotal).toBe(0);
    expect(totals.total).toBe(10000);
  });
});

describe("computeJournalTaxSummary", () => {
  it("derives implied tax from debit amounts", () => {
    const lines: JournalEntryLine[] = [
      {
        bank_account_id: 1,
        debit: "10000",
        credit: "0",
        description: "",
        customer_id: null,
        tax_rate_id: 1,
      },
    ];
    const totals = computeJournalTaxSummary(lines, "exclusive", taxRatesById);
    expect(totals.subtotal).toBe(10000);
    expect(totals.taxTotal).toBe(1400);
    expect(totals.total).toBe(11400);
  });

  it("ignores tax when mode is out_of_scope", () => {
    const lines: JournalEntryLine[] = [
      {
        bank_account_id: 1,
        debit: "10000",
        credit: "0",
        description: "",
        customer_id: null,
        tax_rate_id: 1,
      },
    ];
    const totals = computeJournalTaxSummary(lines, "out_of_scope", taxRatesById);
    expect(totals.subtotal).toBe(10000);
    expect(totals.taxTotal).toBe(0);
    expect(totals.total).toBe(10000);
  });

  it("balanced two-line journal uses debit side only", () => {
    const lines: JournalEntryLine[] = [
      {
        bank_account_id: 1,
        debit: "220000",
        credit: "0",
        description: "",
        customer_id: null,
        tax_rate_id: null,
      },
      {
        bank_account_id: 2,
        debit: "0",
        credit: "220000",
        description: "",
        customer_id: null,
        tax_rate_id: null,
      },
    ];
    const totals = computeJournalTaxSummary(lines, "out_of_scope", taxRatesById);
    expect(totals.subtotal).toBe(220000);
    expect(totals.total).toBe(220000);
  });
});
