import { ClipboardList, Users } from "lucide-react";
import { Modal } from "../ui";
import type { BankAccountRow } from "../../lib/bankAccounts";

type BankAccountChoiceModalProps = {
  account: BankAccountRow | null;
  open: boolean;
  onClose: () => void;
  onReceptionist: (account: BankAccountRow) => void;
  onRegister: (account: BankAccountRow) => void;
};

export function BankAccountChoiceModal({ account, open, onClose, onReceptionist, onRegister }: BankAccountChoiceModalProps) {
  if (!account) return null;

  return (
    <Modal open={open} onClose={onClose} title={`${account.code} — ${account.name}`} maxWidthClass="max-w-lg">
      <p className="mb-4 text-sm text-slate-600">Choose how you want to work with this account.</p>
      <div className="qb-bank-choice-grid grid grid-cols-2 gap-4">
        <button type="button" className="qb-bank-choice-card" onClick={() => onReceptionist(account)}>
          <Users className="h-8 w-8 text-sky-600" />
          <span className="text-base font-semibold text-slate-800">Receptionist</span>
          <span className="text-xs text-slate-500">Payment clearance & approvals</span>
        </button>
        <button type="button" className="qb-bank-choice-card" onClick={() => onRegister(account)}>
          <ClipboardList className="h-8 w-8 text-amber-600" />
          <span className="text-base font-semibold text-slate-800">Register Entry</span>
          <span className="text-xs text-slate-500">Manual entries & account register</span>
        </button>
      </div>
    </Modal>
  );
}
