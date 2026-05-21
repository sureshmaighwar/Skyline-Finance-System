/** Stayline-style room label: `102 · Standard Double Room` */
export function formatRoomLabel(room: {
  room_number?: string | null;
  room_name?: string | null;
  label?: string | null;
  id?: number;
}): string {
  if (room.label?.trim()) {
    return room.label.trim();
  }
  const number = (room.room_number || "").trim() || (room.id != null ? String(room.id) : "");
  const name = (room.room_name || "").trim();
  if (number && name) {
    return `${number} · ${name}`;
  }
  return number || name || "—";
}
