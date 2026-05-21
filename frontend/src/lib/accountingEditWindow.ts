/** Must match ACCOUNTING_EDIT_DAYS in core/accounting_services.py */
export const ACCOUNTING_EDIT_WINDOW_MS = 3 * 24 * 60 * 60 * 1000;

export const ACCOUNTING_EDIT_EXPIRED_MESSAGE = "Edit/Delete expired. Contact Admin.";

type WindowRow = {
  editable_until?: string | null;
  processed_at?: string | null;
  can_edit?: boolean;
};

export function isAccountingEditWindowOpen(row: WindowRow): boolean {
  if (row.can_edit === false) return false;
  if (row.can_edit === true) return true;
  if (row.editable_until) {
    const untilMs = new Date(row.editable_until).getTime();
    if (!Number.isNaN(untilMs)) {
      return Date.now() < untilMs;
    }
  }
  if (row.processed_at) {
    const processedMs = new Date(row.processed_at).getTime();
    if (!Number.isNaN(processedMs)) {
      return Date.now() - processedMs <= ACCOUNTING_EDIT_WINDOW_MS;
    }
  }
  return false;
}
