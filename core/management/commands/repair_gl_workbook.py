"""Repair GL workbook import: remove misrouted AP cheque expenses and apply bill payments."""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from core.accounting_docs_services import import_bill_payment_from_qb
from core.expense_services import delete_expense
from core.import_services.gl_all_accounts_router import preview_workbook_route_target
from core.import_services.gl_ap_post_reconcile import apply_ap_post_reconcile, plan_ap_post_reconcile
from core.import_services.gl_transaction_router import (
    _QB_GL_MEMO_TAG,
    build_gl_row_fingerprint_from_row,
    resolve_supplier,
)
from core.models import BankRegisterEntry, Bill, BillPayment, Expense, ImportRun, RawLedgerRow, UsersProfile


def _resolve_user(email: str | None):
    User = get_user_model()
    if email:
        user = User.objects.filter(email__iexact=email.strip()).first()
        if user:
            return user
    profile = (
        UsersProfile.objects.filter(role__in=["admin", "accounting_head"]).select_related("user").order_by("user_id").first()
    )
    if profile:
        return profile.user
    return User.objects.filter(is_active=True).order_by("id").first()


def plan_gl_workbook_ap_repair(import_run_id: int) -> dict[str, Any]:
    """Identify misrouted cheque expenses and missing bill payments for an import run."""
    run = ImportRun.objects.filter(pk=import_run_id).first()
    if not run:
        raise ValueError(f"ImportRun {import_run_id} not found.")

    register_by_fp = {
        row.raw_row_fingerprint: row
        for row in BankRegisterEntry.objects.filter(import_run=run).select_related("bank_account")
    }

    misrouted_expenses: list[dict[str, Any]] = []
    payment_candidates: list[dict[str, Any]] = []

    rows = RawLedgerRow.objects.filter(import_run=run).order_by("entry_date", "id")
    for row in rows.iterator(chunk_size=500):
        register = register_by_fp.get(row.raw_row_fingerprint)
        if not register:
            continue
        payload = row.raw_payload or {}
        route_row = {
            "transaction_type": payload.get("Transaction Type") or "",
            "bank_account_id": register.bank_account_id,
            "bank_account_code": register.bank_account.code if register.bank_account_id else "",
            "section_account": row.source_sheet_name or "",
            "entry_date": register.entry_date.isoformat(),
            "amount": str(register.amount),
            "side": register.side,
            "num": payload.get("Num") or "",
            "number": payload.get("Num") or "",
            "entry_name": payload.get("Name") or "",
            "memo": payload.get("Memo/Description") or "",
            "split_account_raw": payload.get("Split") or "",
            "distribution_account": payload.get("Distribution Account") or "",
            "customer": payload.get("Customer") or "",
            "supplier": payload.get("Supplier") or "",
        }
        if preview_workbook_route_target(route_row, register.bank_account) != "bill_payment":
            continue

        key = build_gl_row_fingerprint_from_row(route_row)
        if BillPayment.objects.filter(memo__icontains=key).exists():
            continue

        supplier = resolve_supplier(route_row["entry_name"], route_row["supplier"])
        if not supplier:
            continue

        payment_candidates.append(
            {
                "raw_row_id": row.id,
                "supplier_id": supplier.id,
                "supplier_name": supplier.display_name or supplier.name,
                "payment_date": register.entry_date.isoformat(),
                "amount": str(register.amount),
                "fingerprint": key,
            }
        )

        expense = (
            Expense.objects.filter(
                supplier_id=supplier.id,
                payment_date=register.entry_date,
                total=register.amount,
            )
            .filter(Q(memo__icontains=key) | Q(memo__icontains=_QB_GL_MEMO_TAG))
            .first()
        )
        if expense:
            misrouted_expenses.append(
                {
                    "expense_id": expense.id,
                    "supplier_name": supplier.display_name or supplier.name,
                    "payment_date": register.entry_date.isoformat(),
                    "amount": str(register.amount),
                    "fingerprint": key,
                }
            )

    open_bills = Bill.objects.filter(status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL]).count()
    return {
        "import_run_id": import_run_id,
        "misrouted_expenses": misrouted_expenses,
        "payment_candidates": payment_candidates,
        "open_bills": open_bills,
        "bill_payments": BillPayment.objects.count(),
    }


def apply_gl_workbook_ap_repair(import_run_id: int, user) -> dict[str, Any]:
    """Void misrouted expenses and create missing bill payments chronologically."""
    plan = plan_gl_workbook_ap_repair(import_run_id)
    removed_expenses = 0
    payments_created = 0
    payment_errors: list[str] = []

    register_by_fp = {
        row.raw_row_fingerprint: row
        for row in BankRegisterEntry.objects.filter(import_run_id=import_run_id).select_related("bank_account")
    }

    for item in plan["misrouted_expenses"]:
        with transaction.atomic():
            delete_expense(int(item["expense_id"]), user)
            removed_expenses += 1

    candidates = sorted(plan["payment_candidates"], key=lambda row: (row["payment_date"], row["raw_row_id"]))
    for item in candidates:
        row = RawLedgerRow.objects.filter(pk=item["raw_row_id"]).first()
        register = register_by_fp.get(row.raw_row_fingerprint) if row else None
        if not row or not register:
            continue
        supplier = resolve_supplier(
            str(row.raw_payload.get("Name") or ""),
            str(row.raw_payload.get("Supplier") or ""),
        )
        if not supplier:
            continue
        payload = row.raw_payload or {}
        key = build_gl_row_fingerprint_from_row(
            {
                "transaction_type": payload.get("Transaction Type") or "",
                "bank_account_code": register.bank_account.code if register.bank_account_id else "",
                "section_account": row.source_sheet_name or "",
                "entry_date": register.entry_date.isoformat(),
                "amount": str(register.amount),
                "side": register.side,
                "num": payload.get("Num") or "",
                "entry_name": payload.get("Name") or "",
                "memo": payload.get("Memo/Description") or "",
                "split_account_raw": payload.get("Split") or "",
                "distribution_account": payload.get("Distribution Account") or "",
            }
        )
        if BillPayment.objects.filter(memo__icontains=key).exists():
            continue
        with transaction.atomic():
            result = import_bill_payment_from_qb(
                supplier=supplier,
                payment_date=register.entry_date,
                signed_amount=register.amount if register.side == "credit" else -register.amount,
                payment_account_id=register.bank_account_id,
                currency_id=register.bank_account.currency_id,
                bill_no=str(payload.get("Num") or ""),
                memo=f"QuickBooks import: {key}",
                idempotency_key=key,
                user=user,
                allow_surplus_vendor_credit=False,
                import_mode=True,
                payment_account_label=register.bank_account.code if register.bank_account_id else "",
                deferred_match=True,
                post_to_register=False,
            )
        if result.get("payment_created"):
            payments_created += 1
        elif result.get("reason"):
            payment_errors.append(f"{item['supplier_name']} {item['payment_date']}: {result['reason']}")

    open_bills = Bill.objects.filter(status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL]).count()
    return {
        **plan,
        "removed_expenses": removed_expenses,
        "payments_created": payments_created,
        "payment_errors": payment_errors[:20],
        "open_bills_after": open_bills,
        "bill_payments_after": BillPayment.objects.count(),
    }


class Command(BaseCommand):
    help = (
        "Repair misrouted AP cheque expenses, apply missing bill payments, "
        "and reconcile AP bills for a GL import run."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--run-id", type=int, required=True)
        parser.add_argument("--confirm", action="store_true", help="Apply repairs (default dry-run).")
        parser.add_argument(
            "--reconcile-ap",
            action="store_true",
            help="Close partial/non-upscale bills, dedup payments, restore from Unpaid Bills.xls.",
        )
        parser.add_argument(
            "--unpaid-xls",
            type=str,
            default="",
            help="Path to Unpaid Bills.xls for Up Scale restore.",
        )
        parser.add_argument(
            "--dedup-vendor-credits",
            action="store_true",
            help="Remove duplicate OPEN vendor credit bills (same supplier/date/amount).",
        )
        parser.add_argument("--user-email", type=str, default="")

    def handle(self, *args, **options) -> None:
        run_id = int(options["run_id"])
        if not ImportRun.objects.filter(pk=run_id).exists():
            raise CommandError(f"ImportRun {run_id} not found.")

        reconcile_ap = bool(options.get("reconcile_ap"))
        unpaid_xls = str(options.get("unpaid_xls") or "").strip()
        dedup_vendor_credits = bool(options.get("dedup_vendor_credits"))

        if dedup_vendor_credits:
            from core.gl_backfill_repair_services import (
                apply_duplicate_vendor_credit_repair,
                plan_duplicate_vendor_credit_repair,
            )

            if not options.get("confirm"):
                plan = plan_duplicate_vendor_credit_repair()
                self.stdout.write("Vendor credit dedup dry run:")
                self.stdout.write(f"  duplicate_groups={plan['duplicate_groups']}")
                self.stdout.write(f"  credits_to_remove={plan['credits_to_remove']}")
                for sample in plan.get("samples") or []:
                    self.stdout.write(
                        f"    bill {sample['bill_id']} {sample['supplier_name']} "
                        f"{sample['bill_date']} {sample['balance_due']}"
                    )
                self.stdout.write("Pass --confirm to remove duplicate vendor credits.")
                return

            result = apply_duplicate_vendor_credit_repair()
            self.stdout.write(self.style.SUCCESS("Vendor credit dedup complete."))
            self.stdout.write(
                f"  credits_removed={result['credits_removed']} "
                f"open_vendor_credits_after={result['open_vendor_credits_after']}"
            )
            return

        if reconcile_ap:
            if not options.get("confirm"):
                plan = plan_ap_post_reconcile(unpaid_xls_path=unpaid_xls or None)
                self.stdout.write("AP reconcile dry run:")
                self.stdout.write(f"  partial_paid_to_close={plan['partial_paid_to_close']}")
                self.stdout.write(f"  non_upscale_open_to_close={plan['non_upscale_open_to_close']}")
                self.stdout.write(f"  duplicate_bill_payments={plan['duplicate_bill_payments']}")
                self.stdout.write(f"  open_bills_before={plan['open_bills_before']}")
                self.stdout.write(f"  upscale_open_before={plan['upscale_open_before']}")
                if not plan["restore"].get("skipped"):
                    self.stdout.write(f"  restore_from={plan['restore'].get('xls_path')}")
                self.stdout.write("Pass --confirm to apply AP reconcile.")
                return

            user = _resolve_user(options.get("user_email"))
            if not user:
                raise CommandError("No active user found for audit.")
            result = apply_ap_post_reconcile(user, unpaid_xls_path=unpaid_xls or None)
            self.stdout.write(self.style.SUCCESS("AP reconcile complete."))
            self.stdout.write(
                f"  partial_closed={result['partial_closed']} "
                f"non_upscale_closed={result['non_upscale_closed']} "
                f"payments_removed={result['dedup'].get('payments_removed', 0)} "
                f"open_bills={result['open_bills_after']} "
                f"upscale_open={result['upscale_open_after']} "
                f"upscale_total_egp={result['upscale_open_total_egp']}"
            )
            restore = result.get("restore") or {}
            if not restore.get("skipped"):
                self.stdout.write(
                    f"  restore: created={restore.get('created', 0)} "
                    f"reopened={restore.get('reopened', 0)} closed_extra={restore.get('closed_extra', 0)}"
                )
            return

        if not options.get("confirm"):
            plan = plan_gl_workbook_ap_repair(run_id)
            self.stdout.write("Dry run:")
            self.stdout.write(f"  misrouted_expenses={len(plan['misrouted_expenses'])}")
            self.stdout.write(f"  payment_candidates={len(plan['payment_candidates'])}")
            self.stdout.write(f"  open_bills={plan['open_bills']}")
            self.stdout.write(f"  bill_payments={plan['bill_payments']}")
            self.stdout.write("Pass --confirm to execute repair, or --reconcile-ap for bill state reconcile.")
            return

        user = _resolve_user(options.get("user_email"))
        if not user:
            raise CommandError("No active user found for audit.")
        result = apply_gl_workbook_ap_repair(run_id, user)
        self.stdout.write(self.style.SUCCESS("Repair complete."))
        self.stdout.write(
            f"  removed_expenses={result['removed_expenses']} "
            f"payments_created={result['payments_created']} "
            f"open_bills={result['open_bills_after']} "
            f"bill_payments={result['bill_payments_after']}"
        )
        if result["payment_errors"]:
            self.stdout.write("  payment_errors (sample):")
            for line in result["payment_errors"][:10]:
                self.stdout.write(f"    {line}")
