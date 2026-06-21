import { describe, expect, it } from "vitest";

import { buildChartAccountTreeOptions } from "./chartAccountTree";
import type { BankAccountRow } from "./bankAccounts";

function row(partial: Partial<BankAccountRow> & Pick<BankAccountRow, "id" | "code" | "name" | "account_type">): BankAccountRow {
  return {
    description: "",
    account_type_label: "",
    detail_type: "",
    detail_type_label: "",
    parent_id: null,
    parent_label: null,
    is_subaccount: false,
    currency_id: 1,
    currency_code: "EGP",
    starting_balance: "0",
    balance_as_of_date: null,
    receptionist_register: false,
    is_active: true,
    quickbooks_balance: "0",
    bank_balance: "0",
    ...partial,
  };
}

describe("buildChartAccountTreeOptions", () => {
  it("orders section, type group, parent, then sub-account", () => {
    const options = buildChartAccountTreeOptions([
      row({ id: 1, code: "11101", name: "Cash EGP", account_type: "cash_and_equivalents" }),
      row({
        id: 2,
        code: "11101-1",
        name: "Petty cash",
        account_type: "cash_and_equivalents",
        parent_id: 1,
        is_subaccount: true,
      }),
    ]);

    const accounts = options.filter((o) => o.kind === "account");
    expect(accounts.map((o) => o.label)).toEqual(["11101 Cash EGP", "11101-1 Petty cash"]);
    expect(accounts[1].indentLevel).toBeGreaterThan(accounts[0].indentLevel ?? 0);
    expect(options.some((o) => o.kind === "group" && o.label.includes("Cash"))).toBe(true);
  });

  it("expense_line puts EXPENSE section before ASSET", () => {
    const options = buildChartAccountTreeOptions(
      [
        row({ id: 1, code: "11101", name: "Cash EGP", account_type: "cash_and_equivalents" }),
        row({ id: 2, code: "61000", name: "General Admin", account_type: "expense" }),
      ],
      "expense_line",
    );

    const sectionHeaders = options.filter((o) => o.kind === "group" && o.indentLevel === 0);
    expect(sectionHeaders[0]?.label).toBe("EXPENSE");
    expect(sectionHeaders.some((o) => o.label === "ASSET")).toBe(true);
  });

  it("expense_line still includes cash accounts below prioritized sections", () => {
    const options = buildChartAccountTreeOptions(
      [
        row({ id: 1, code: "11101", name: "Cash EGP", account_type: "cash_and_equivalents" }),
        row({ id: 2, code: "61000", name: "General Admin", account_type: "expense" }),
      ],
      "expense_line",
    );

    const expenseIndex = options.findIndex((o) => o.kind === "group" && o.label === "EXPENSE");
    const assetIndex = options.findIndex((o) => o.kind === "group" && o.label === "ASSET");
    expect(expenseIndex).toBeGreaterThanOrEqual(0);
    expect(assetIndex).toBeGreaterThan(expenseIndex);
    expect(options.some((o) => o.kind === "account" && o.label.includes("11101"))).toBe(true);
    expect(options.some((o) => o.kind === "account" && o.label.includes("61000"))).toBe(true);
  });

  it("sub-account subLabel references parent", () => {
    const options = buildChartAccountTreeOptions([
      row({ id: 1, code: "61000", name: "General Admin", account_type: "expense" }),
      row({
        id: 2,
        code: "61001",
        name: "Payroll",
        account_type: "expense",
        parent_id: 1,
        parent_label: "61000 General Admin",
        is_subaccount: true,
      }),
    ]);

    const child = options.find((o) => o.value === "2");
    expect(child?.subLabel).toMatch(/^Sub-account of 61000/);
    expect(child?.subLabel?.length).toBeLessThanOrEqual(28);
    expect(child?.subLabel).toMatch(/\u2026$/);
  });

  it("expense_payment prioritizes ASSET section and still includes expense accounts", () => {
    const options = buildChartAccountTreeOptions(
      [
        row({ id: 1, code: "61000", name: "General Admin", account_type: "expense" }),
        row({ id: 2, code: "11101", name: "Cash EGP", account_type: "cash_and_equivalents" }),
      ],
      "expense_payment",
    );

    const sectionHeaders = options.filter((o) => o.kind === "group" && o.indentLevel === 0);
    expect(sectionHeaders[0]?.label).toBe("ASSET");
    expect(options.some((o) => o.kind === "account" && o.label.includes("61000"))).toBe(true);
    expect(options.some((o) => o.kind === "account" && o.label.includes("11101"))).toBe(true);
  });
});
