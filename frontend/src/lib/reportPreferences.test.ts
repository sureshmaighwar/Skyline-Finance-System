import { describe, expect, it, beforeEach } from "vitest";

import { loadReportPrefs, mergeColumnPrefs, resolveEffectiveColumns, saveReportPrefs } from "./reportPreferences";

function createStorage() {
  const store = new Map<string, string>();
  return {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => {
      store.set(key, value);
    },
    removeItem: (key: string) => {
      store.delete(key);
    },
    clear: () => store.clear(),
  };
}

describe("reportPreferences", () => {
  beforeEach(() => {
    Object.defineProperty(globalThis, "localStorage", {
      value: createStorage(),
      configurable: true,
    });
  });

  it("saves and loads column prefs", () => {
    saveReportPrefs("balance_sheet", {
      columns: ["label", "balance"],
      numberFormat: { negative_red: true },
    });
    const loaded = loadReportPrefs("balance_sheet");
    expect(loaded?.columns).toEqual(["label", "balance"]);
    expect(loaded?.numberFormat.negative_red).toBe(true);
  });

  it("mergeColumnPrefs filters unknown columns", () => {
    saveReportPrefs("general_ledger", { columns: ["entry_date", "bogus"], numberFormat: {} });
    const merged = mergeColumnPrefs(
      "general_ledger",
      ["entry_date", "description"],
      ["entry_date", "description", "debit"],
    );
    expect(merged).toEqual(["entry_date"]);
  });

  it("maps legacy transaction detail source column to transaction type", () => {
    saveReportPrefs("transaction_detail_by_account", {
      columns: ["entry_date", "source", "debit"],
      numberFormat: {},
    });

    const loaded = loadReportPrefs("transaction_detail_by_account");
    const merged = mergeColumnPrefs(
      "transaction_detail_by_account",
      ["entry_date", "transaction_type", "debit"],
      ["entry_date", "transaction_type", "debit", "credit"],
    );

    expect(loaded?.columns).toEqual(["entry_date", "transaction_type", "debit"]);
    expect(merged).toEqual(["entry_date", "transaction_type", "debit"]);
  });

  it("resolveEffectiveColumns prefers selected columns", () => {
    const catalogItem = {
      id: "balance_sheet",
      columns: [{ id: "label", label: "Label" }, { id: "balance", label: "Balance" }],
      default_columns: ["label", "balance"],
    };
    expect(resolveEffectiveColumns(catalogItem, ["label"])).toEqual(["label"]);
  });

  it("resolveEffectiveColumns normalizes stale selected source column", () => {
    const catalogItem = {
      id: "transaction_detail_by_account",
      columns: [
        { id: "entry_date", label: "Date" },
        { id: "transaction_type", label: "Transaction Type" },
        { id: "debit", label: "Debit" },
      ],
      default_columns: ["entry_date", "transaction_type", "debit"],
    };

    expect(resolveEffectiveColumns(catalogItem, ["entry_date", "source", "debit"])).toEqual([
      "entry_date",
      "transaction_type",
      "debit",
    ]);
  });

  it("resolveEffectiveColumns falls back to default_columns", () => {
    const catalogItem = {
      id: "balance_sheet",
      columns: [{ id: "label", label: "Label" }, { id: "balance", label: "Balance" }, { id: "section", label: "Section" }],
      default_columns: ["label", "balance"],
    };
    expect(resolveEffectiveColumns(catalogItem, [])).toEqual(["label", "balance"]);
  });

  it("resolveEffectiveColumns falls back to all catalog columns", () => {
    const catalogItem = {
      id: "general_ledger",
      columns: [{ id: "entry_date", label: "Entry date" }, { id: "debit", label: "Debit" }],
      default_columns: [],
    };
    expect(resolveEffectiveColumns(catalogItem, [])).toEqual(["entry_date", "debit"]);
  });

  it("resolveEffectiveColumns returns empty when catalog missing", () => {
    expect(resolveEffectiveColumns(undefined, ["label"])).toEqual([]);
  });
});
