import { describe, expect, it } from "vitest";

import { filterGroupedUnitOptions, mergeRegisterUnitOptions, rentalUnitValue } from "./rentalUnits";

describe("filterGroupedUnitOptions", () => {
  it("shows all rental units when not searching and caps rooms", () => {
    const rooms = Array.from({ length: 50 }, (_, i) => ({ id: i + 1, label: `Room ${i + 1}` }));
    const options = mergeRegisterUnitOptions(rooms);
    const grouped = filterGroupedUnitOptions(options, "");
    expect(grouped.rentalUnits.length).toBeGreaterThan(0);
    expect(grouped.rooms.length).toBeLessThanOrEqual(40);
    expect(grouped.rentalUnits.some((o) => o.value === rentalUnitValue("Unit 1"))).toBe(true);
  });

  it("filters both groups when searching", () => {
    const options = mergeRegisterUnitOptions([{ id: 1, label: "Deluxe Suite" }]);
    const grouped = filterGroupedUnitOptions(options, "unit 5");
    expect(grouped.rentalUnits.some((o) => o.label.includes("Unit 5"))).toBe(true);
    expect(grouped.rooms.length).toBe(0);
  });
});
