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

function sortProjectsForDropdown(projects: ProjectDropdownRow[]): ProjectDropdownRow[] {
  const units = projects.filter((p) => p.is_unit).slice();
  const others = projects.filter((p) => !p.is_unit).slice();
  units.sort((a, b) => unitSortKey(a) - unitSortKey(b) || a.name.localeCompare(b.name));
  others.sort((a, b) => a.name.localeCompare(b.name));
  return [...units, ...others];
}

/**
 * Project options for the invoice/receive-payment customer dropdown. A project is stored as
 * `unit:{name}` so the existing customer-unit-label linkage matches it.
 */
export function buildProjectOptions(projects: ProjectDropdownRow[]): QbSelectOption[] {
  return sortProjectsForDropdown(projects).map((p) => ({
    value: `${RENTAL_UNIT_PREFIX}${p.name}`,
    label: p.name,
    subLabel: p.is_unit ? "Unit" : "Project",
  }));
}

/**
 * Project options for bill/expense/journal line Name columns. Values use `p:{id}` so
 * `parseNameSelection` / `formatNameSelection` round-trip with numeric `project_id`.
 */
export function buildBillProjectOptions(projects: ProjectDropdownRow[]): QbSelectOption[] {
  return sortProjectsForDropdown(projects).map((p) => ({
    value: `p:${p.id}`,
    label: p.name,
    subLabel: p.is_unit ? "Unit" : p.customer_name ? `Project · ${p.customer_name}` : "Project",
  }));
}

export function buildRoomOptions(rooms: { id: number; label: string }[]): QbSelectOption[] {
  return rooms.map((r) => ({ value: String(r.id), label: r.label, subLabel: "Room" }));
}
