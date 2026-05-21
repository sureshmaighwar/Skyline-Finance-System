/** Must match `EDIT_WINDOW_MINUTES` in core/reception_services.py */
export const RECEPTION_EDIT_WINDOW_MS = 30 * 60 * 1000;

type WindowRow = {
  editable_until?: string | null;
  processed_at?: string | null;
  can_edit?: boolean;
};

/** Client-side check so buttons update in real time (not only on refetch). */
export function isReceptionEditWindowOpen(row: WindowRow): boolean {
  if (row.editable_until) {
    const untilMs = new Date(row.editable_until).getTime();
    if (!Number.isNaN(untilMs)) {
      return Date.now() < untilMs;
    }
  }
  if (row.processed_at) {
    const processedMs = new Date(row.processed_at).getTime();
    if (!Number.isNaN(processedMs)) {
      return Date.now() - processedMs <= RECEPTION_EDIT_WINDOW_MS;
    }
  }
  return Boolean(row.can_edit);
}
