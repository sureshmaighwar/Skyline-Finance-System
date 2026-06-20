import { describe, expect, it } from "vitest";

import { buildExportFilename, companySlug, resolveDatePreset } from "./reportDatePresets";

describe("resolveDatePreset", () => {
  const anchor = new Date("2026-06-20T12:00:00");

  it("matches this_month", () => {
    expect(resolveDatePreset("this_month", undefined, undefined, anchor)).toEqual({
      fromDate: "2026-06-01",
      toDate: "2026-06-20",
    });
  });

  it("matches this_year range", () => {
    expect(resolveDatePreset("this_year", undefined, undefined, anchor)).toEqual({
      fromDate: "2026-01-01",
      toDate: "2026-12-31",
    });
  });

  it("uses custom dates", () => {
    expect(resolveDatePreset("custom", "2026-04-01", "2026-06-20", anchor)).toEqual({
      fromDate: "2026-04-01",
      toDate: "2026-06-20",
    });
  });
});

describe("buildExportFilename", () => {
  it("prefixes company slug and uses date range", () => {
    expect(
      buildExportFilename("SkyLine Tours", "general_ledger", "2026-04-01", "2026-06-20", "xlsx"),
    ).toBe("skyline_tours-general_ledger-2026-04-01_to_2026-06-20.xlsx");
  });

  it("uses single as-of date", () => {
    expect(buildExportFilename("SkyLine Tours", "balance_sheet", null, "2026-06-20", "csv")).toBe(
      "skyline_tours-balance_sheet-2026-06-20.csv",
    );
  });

  it("slugifies company name", () => {
    expect(companySlug("SKY-LINE TOURS")).toBe("sky_line_tours");
  });
});
