import { describe, expect, it } from "vitest";
import axios from "axios";

import { autoMapColumns, countQbCsvDataRows, normalizeImportHeader, parseImportMismatch } from "./imports";

describe("imports column auto-map", () => {
  it("normalizes headers like the backend", () => {
    expect(normalizeImportHeader("Full name")).toBe("full_name");
    expect(normalizeImportHeader("Transaction Type")).toBe("transaction_type");
  });

  it("maps chart of accounts headers", () => {
    const headers = ["Number", "Full name", "Type", "Detail type", "Currency"];
    const mapping = autoMapColumns(headers, [
      { key: "number", label: "Number" },
      { key: "full_name", label: "Full name" },
      { key: "type", label: "Type" },
      { key: "detail_type", label: "Detail type" },
      { key: "currency", label: "Currency" },
    ]);
    expect(mapping.number).toBe("Number");
    expect(mapping.full_name).toBe("Full name");
    expect(mapping.type).toBe("Type");
  });

  it("does not map COA Type column to account history transaction type", () => {
    const headers = ["Number", "Full name", "Type", "Detail type", "Description"];
    const mapping = autoMapColumns(headers, [
      { key: "entry_date", label: "Date", required: true },
      { key: "transaction_type", label: "Transaction type", required: true },
      { key: "amount", label: "Amount", required: true },
    ]);
    expect(mapping.entry_date).toBeNull();
    expect(mapping.transaction_type).toBeNull();
    expect(mapping.amount).toBeNull();
  });

  it("parses import export mismatch from axios error", () => {
    const error = {
      isAxiosError: true,
      response: {
        data: {
          success: false,
          error: "This file looks like QuickBooks Account List.",
          message: "This file looks like QuickBooks Account List.",
          data: {
            code: "import_export_mismatch",
            details: {
              detected_export_type: "chart_of_accounts",
              export_mismatch: true,
              suggested_entity: "chart_of_accounts",
            },
          },
        },
      },
    };
    Object.setPrototypeOf(error, axios.AxiosError.prototype);
    const parsed = parseImportMismatch(error);
    expect(parsed.mismatch?.suggested_entity).toBe("chart_of_accounts");
    expect(parsed.message).toContain("Account List");
  });
});

describe("countQbCsvDataRows", () => {
  it("excludes GL section headers and total rows", () => {
    const csv = [
      "SkyLine Tours,,,,",
      ",Transaction date,Transaction type,Amount,Full name,Account full name",
      "11101 Cash on hand EGP,,,,,",
      ",01/01/2025,Journal Entry,100,11101 Cash on hand EGP,11101 Cash on hand EGP",
      "Total for 11101 Cash on hand EGP,,,,,",
      ",01/02/2025,Expense,50,11101 Cash on hand EGP,11101 Cash on hand EGP",
    ].join("\n");
    expect(countQbCsvDataRows(csv)).toBe(2);
  });
});
