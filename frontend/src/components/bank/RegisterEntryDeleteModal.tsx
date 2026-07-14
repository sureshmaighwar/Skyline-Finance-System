import { AlertTriangle } from "lucide-react";

import { formatRegisterAmountDisplay, type RegisterEntryRow } from "../../lib/bankAccounts";
import { Button, Modal } from "../ui";

type RegisterEntryDeleteModalProps = {
  open: boolean;
  rows: RegisterEntryRow[];
  currencyCode?: string;
  onClose: () => void;
  onConfirm: () => void;
  deleting?: boolean;
};

const SOURCE_LABELS: Record<string, string> = {
  manual: "Manual",
  expense: "Expense",
  receptionist: "Receptionist",
  journal: "Journal",
  transfer: "Transfer",
  bill: "Bill",
  bill_payment: "Bill payment",
  invoice: "Invoice",
  invoice_payment: "Invoice payment",
};

function rowAmount(row: RegisterEntryRow, currencyCode: string): { primary: string; secondary?: string } {
  const ledger = row.debit || row.credit || row.amount;
  return formatRegisterAmountDisplay(row, currencyCode, ledger);
}

export function RegisterEntryDeleteModal({
  open,
  rows,
  currencyCode = "EGP",
  onClose,
  onConfirm,
  deleting,
}: RegisterEntryDeleteModalProps) {
  const isBulk = rows.length > 1;
  const first = rows[0];
  const isExpense = !isBulk && first?.source === "expense";
  const isJournalVoid = !isBulk && first?.source === "journal" && first?.delete_action === "void";
  const isJournalDelete = !isBulk && first?.source === "journal" && first?.delete_action === "delete";

  const title = isBulk
    ? `Delete ${rows.length} entries?`
    : isJournalVoid
      ? "Void journal entry?"
      : isJournalDelete
        ? "Delete journal entry?"
        : isExpense
          ? "Delete expense?"
          : "Delete register entry?";
  const description = isBulk
    ? "Selected register entries will be permanently removed."
    : isJournalVoid
      ? "The posted journal entry will be voided with reversing register lines. The original entry remains for audit."
      : isJournalDelete
        ? "The draft journal entry and its register lines will be permanently removed."
        : isExpense
          ? "The linked expense and its register line will be removed. This cannot be undone."
          : "This register entry will be permanently removed.";

  return (
    <Modal open={open} onClose={onClose} title={title} description={description} maxWidthClass="max-w-lg">
      <div className="mb-4 flex items-start gap-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
        <p className="text-sm text-rose-900">
          {isJournalVoid
            ? "Voiding creates reversing entries on the bank register. Use the Journal Entries page to unvoid if needed."
            : isExpense
              ? "Deleting an expense removes it from the Expenses page and this bank register."
              : "This action cannot be undone. Review the details below before confirming."}
        </p>
      </div>

      <ul className="mb-6 max-h-52 space-y-2 overflow-y-auto text-sm">
        {rows.slice(0, 5).map((row) => {
          const amount = rowAmount(row, currencyCode);
          return (
          <li
            key={String(row.id)}
            className="rounded-lg border border-slate-200 bg-gradient-to-r from-slate-50 to-sky-50/40 px-3 py-2.5"
          >
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <span>
                <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Date</span>
                <span className="ml-1.5 font-medium text-slate-800">{row.entry_date}</span>
              </span>
              <span>
                <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Type</span>
                <span className="ml-1.5 font-medium text-slate-800">{row.transaction_type}</span>
              </span>
              <span>
                <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Source</span>
                <span className="ml-1.5 font-medium text-slate-800">
                  {SOURCE_LABELS[row.source] ?? row.source}
                </span>
              </span>
              <span>
                <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Amount</span>
                <span className="ml-1.5 font-semibold tabular-nums text-slate-900">
                  {amount.primary}
                  {amount.secondary ? (
                    <span className="ml-1 text-xs font-normal text-slate-500">{amount.secondary}</span>
                  ) : null}
                </span>
              </span>
            </div>
            {row.memo ? (
              <p className="mt-1.5 truncate text-xs text-slate-600" dir="auto" title={row.memo}>
                {row.memo}
              </p>
            ) : null}
          </li>
          );
        })}
        {rows.length > 5 ? <li className="px-1 text-slate-500">…and {rows.length - 5} more</li> : null}
      </ul>

      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose} disabled={deleting}>
          Cancel
        </Button>
        <Button variant="danger" onClick={onConfirm} disabled={deleting}>
          {deleting ? "Working…" : isBulk ? `Delete ${rows.length}` : isJournalVoid ? "Void" : "Delete"}
        </Button>
      </div>
    </Modal>
  );
}
