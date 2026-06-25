import { describe, expect, it } from "vitest";

import { buildBillProjectOptions, buildProjectOptions, type ProjectDropdownRow } from "./customerProjects";
import { filterGroupedUnitOptions, normalizeSearchText } from "./rentalUnits";

function project(partial: Partial<ProjectDropdownRow> & { id: number; name: string }): ProjectDropdownRow {
  return {
    customer_name: "",
    ref_token: "",
    is_unit: false,
    ...partial,
  };
}

describe("buildProjectOptions", () => {
  it("lists unit projects first in numeric order, then other projects by name", () => {
    const options = buildProjectOptions([
      project({ id: 1, name: "1485*FILE", is_unit: false }),
      project({ id: 2, name: "Unit 11", is_unit: true }),
      project({ id: 3, name: "Unit 5", is_unit: true }),
      project({ id: 4, name: "Aswan project", is_unit: false }),
    ]);
    expect(options.map((o) => o.label)).toEqual(["Unit 5", "Unit 11", "1485*FILE", "Aswan project"]);
  });

  it("encodes a project as unit:{name} so the label linkage matches", () => {
    const [opt] = buildProjectOptions([project({ id: 7, name: "Unit 5", is_unit: true })]);
    expect(opt.value).toBe("unit:Unit 5");
    expect(opt.subLabel).toBe("Unit");
  });
});

describe("buildBillProjectOptions", () => {
  it("encodes a project as p:{id} for bill line project_id linkage", () => {
    const [opt] = buildBillProjectOptions([
      project({ id: 42, name: "Unit 5", is_unit: true, customer_name: "NDC" }),
    ]);
    expect(opt.value).toBe("p:42");
    expect(opt.label).toBe("Unit 5");
    expect(opt.subLabel).toBe("Unit");
  });
});

describe("space-insensitive search", () => {
  it("normalizes whitespace", () => {
    expect(normalizeSearchText("Unit 5")).toBe("unit5");
    expect(normalizeSearchText("  UNIT  5 ")).toBe("unit5");
  });

  it("matches unit5 and unit 5 against grouped options", () => {
    const options = [
      { value: "unit:Unit 5", label: "Unit 5", subLabel: "Unit" },
      { value: "unit:Unit 11", label: "Unit 11", subLabel: "Unit" },
    ];
    expect(filterGroupedUnitOptions(options, "unit5").rentalUnits.map((o) => o.label)).toEqual(["Unit 5"]);
    expect(filterGroupedUnitOptions(options, "unit 5").rentalUnits.map((o) => o.label)).toEqual(["Unit 5"]);
  });
});
