/** Static rental unit labels merged with room API options on register forms. */

import type { QbSelectOption } from "../components/expenses/qb/QbShell";

export const RENTAL_UNIT_PREFIX = "unit:";

/** 59 static unit labels (special entries + Unit 57 … Unit 1). */
export const RENTAL_UNITS: readonly string[] = [
  "Unit#504",
  "UNIT##406",
  ...Array.from({ length: 57 }, (_, i) => `Unit ${57 - i}`),
];

export function rentalUnitValue(label: string): string {
  return `${RENTAL_UNIT_PREFIX}${label}`;
}

export function isRentalUnitValue(value: string): boolean {
  return value.startsWith(RENTAL_UNIT_PREFIX);
}

export function rentalUnitLabelFromValue(value: string): string | null {
  if (!isRentalUnitValue(value)) return null;
  return value.slice(RENTAL_UNIT_PREFIX.length);
}

export function parseUnitSelection(value: string): { unit_room_id?: number | null; unit_label?: string | null } {
  if (!value) return { unit_room_id: null, unit_label: null };
  if (isRentalUnitValue(value)) {
    return { unit_room_id: null, unit_label: rentalUnitLabelFromValue(value) };
  }
  const id = Number(value);
  return Number.isFinite(id) ? { unit_room_id: id, unit_label: null } : { unit_room_id: null, unit_label: null };
}

export const ROOM_LIST_CAP = 40;

export function mergeRegisterUnitOptions(rooms: { id: number; label: string }[]): QbSelectOption[] {
  const roomOpts = rooms.map((r) => ({ value: String(r.id), label: r.label, subLabel: "Room" }));
  const rentalOpts = RENTAL_UNITS.map((u) => ({
    value: rentalUnitValue(u),
    label: u,
    subLabel: "Rental unit",
  }));
  return [...roomOpts, ...rentalOpts];
}

/** Split merged options for grouped dropdown: all rental units; rooms capped when not searching. */
export function filterGroupedUnitOptions(
  options: QbSelectOption[],
  search: string,
): { rooms: QbSelectOption[]; rentalUnits: QbSelectOption[] } {
  const q = search.trim().toLowerCase();
  const rooms = options.filter((o) => !isRentalUnitValue(o.value));
  const rentalUnits = options.filter((o) => isRentalUnitValue(o.value));

  if (!q) {
    return { rooms: rooms.slice(0, ROOM_LIST_CAP), rentalUnits };
  }

  const match = (o: QbSelectOption) =>
    o.label.toLowerCase().includes(q) || (o.subLabel?.toLowerCase().includes(q) ?? false);

  return { rooms: rooms.filter(match), rentalUnits: rentalUnits.filter(match) };
}

/** Register Name column: "Cash customer EGP: {unit}" when a unit is selected. */
export function computeRegisterEntryName(unitValue: string, unitOptions: QbSelectOption[]): string {
  if (!unitValue) return "";
  const hit = unitOptions.find((o) => o.value === unitValue);
  const label = hit?.label ?? rentalUnitLabelFromValue(unitValue);
  if (!label) return "";
  return `Cash customer EGP: ${label}`;
}
