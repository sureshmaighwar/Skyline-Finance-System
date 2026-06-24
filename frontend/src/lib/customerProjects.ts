/** Customer dropdown options for Invoice / Receive Payment: projects (units first) + rooms. */

import api from "../api";
import { apiData } from "../envelope";
import type { QbSelectOption } from "../components/expenses/qb/QbShell";
import { RENTAL_UNIT_PREFIX } from "./rentalUnits";

export type ProjectDropdownRow = {
  id: number;
  name: string;
  customer_name: string;
  ref_token: string;
  is_unit: boolean;
};

export async function fetchProjectsDropdown(search: string): Promise<ProjectDropdownRow[]> {
  const suffix = search ? `?search=${encodeURIComponent(search)}` : "";
  return apiData<ProjectDropdownRow[]>(await api.get(`/api/projects/dropdown/${suffix}`));
}

/** Numeric sort key so "Unit 5" sorts before "Unit 11"; non-numeric units sink to the end. */
function unitSortKey(row: ProjectDropdownRow): number {
  const match = row.name.match(/(\d+)/);
  return match ? Number(match[1]) : Number.MAX_SAFE_INTEGER;
}

/**
 * Project options for the customer dropdown. A project is stored as
 * `unit:{name}` so the existing customer-unit-label linkage matches it.
 * Unit-type projects are listed first (numeric order), then the rest by name.
 */
export function buildProjectOptions(projects: ProjectDropdownRow[]): QbSelectOption[] {
  const units = projects.filter((p) => p.is_unit).slice();
  const others = projects.filter((p) => !p.is_unit).slice();
  units.sort((a, b) => unitSortKey(a) - unitSortKey(b) || a.name.localeCompare(b.name));
  others.sort((a, b) => a.name.localeCompare(b.name));
  const toOption = (p: ProjectDropdownRow): QbSelectOption => ({
    value: `${RENTAL_UNIT_PREFIX}${p.name}`,
    label: p.name,
    subLabel: p.is_unit ? "Unit" : "Project",
  });
  return [...units.map(toOption), ...others.map(toOption)];
}

export function buildRoomOptions(rooms: { id: number; label: string }[]): QbSelectOption[] {
  return rooms.map((r) => ({ value: String(r.id), label: r.label, subLabel: "Room" }));
}
