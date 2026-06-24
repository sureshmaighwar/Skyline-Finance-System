"""Repair foreign-currency supplier AP documents using FX workbook amounts."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.console_safe import safe_write
from core.import_services.gl_all_accounts_router import preview_workbook_route_target, route_gl_row
from core.import_services.gl_workbook_parser import iter_workbook_rows
from core.models import BankAccount, Bill, Supplier
from core.supplier_foreign_document_services import (
    _parse_date,
    _row_supplier_name,
    _signed_ledger_amount,
    _supplier_has_document_for_workbook_row,
    _quantize,
    _workbook_tx_category,
    build_supplier_foreign_index,
    find_bill_for_missing_payment,
    normalize_supplier_key,
    repair_supplier_foreign_documents,
    resolve_foreign_document_amount,
    resolve_workbook_bank_account,
)


class Command(BaseCommand):
    help = "Repair AP documents for foreign suppliers: USD/SAR/EUR amounts from FX workbook."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--fx-workbook", default="")
        parser.add_argument("--gl-workbook", default="")
        parser.add_argument("--supplier-code", type=int, default=None, help="Supplier id (e.g. 1226 Nile Dolphin)")
        parser.add_argument("--dry-run", action="store_true", default=False)
        parser.add_argument("--confirm", action="store_true", default=False)
        parser.add_argument("--import-missing", action="store_true", default=False)

    def handle(self, *args, **options) -> None:
        dry_run = bool(options.get("dry_run")) and not options.get("confirm")
        if not dry_run and not options.get("confirm") and not options.get("dry_run"):
            raise CommandError("Pass --dry-run to preview or --confirm to apply repairs.")

        fx_raw = (options.get("fx_workbook") or "").strip()
        gl_raw = (options.get("gl_workbook") or "").strip()
        from core.supplier_foreign_document_services import default_fx_workbook_path, default_gl_workbook_path

        fx_path = Path(fx_raw).expanduser().resolve() if fx_raw else default_fx_workbook_path()
        gl_path = Path(gl_raw).expanduser().resolve() if gl_raw else default_gl_workbook_path()
        if not fx_path.exists():
            raise CommandError(f"FX workbook not found: {fx_path}")

        index = build_supplier_foreign_index(fx_path, gl_path if gl_path.exists() else None)
        supplier_id = options.get("supplier_code")
        suppliers = (
            [Supplier.objects.select_related("currency").get(pk=supplier_id)]
            if supplier_id
            else list(
                Supplier.objects.filter(is_active=True)
                .exclude(currency__code__iexact="EGP")
                .select_related("currency")
                .order_by("id")
            )
        )
        if not suppliers:
            raise CommandError("No foreign-currency suppliers matched.")

        user = None
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.filter(is_active=True).order_by("id").first()

        results: list[dict] = []
        for supplier in suppliers:
            result = repair_supplier_foreign_documents(supplier, index, dry_run=dry_run)
            if options.get("import_missing") and not dry_run and result.get("missing_workbook_rows"):
                imported = self._import_missing_rows(
                    supplier,
                    result["missing_workbook_rows"],
                    gl_path,
                    index,
                    user,
                )
                result["imported_missing"] = imported
            results.append(result)

        safe_write(self.stdout, json.dumps(results, indent=2, default=str))
        updated = sum(
            1
            for result in results
            for row in result.get("document_updates") or []
            if row.get("updated")
        )
        missing = sum(len(result.get("missing_workbook_rows") or []) for result in results)
        safe_write(
            self.stdout,
            f"Suppliers: {len(results)} | updated: {updated} | missing workbook rows: {missing} | dry_run={dry_run}",
        )

    def _import_missing_rows(
        self,
        supplier: Supplier,
        missing_rows: list[dict],
        gl_path: Path,
        index,
        user,
    ) -> list[dict]:
        if not gl_path.exists():
            return [{"error": f"GL workbook not found: {gl_path}"}]

        supplier_keys = {normalize_supplier_key(supplier.display_name)}
        if supplier.company_name:
            supplier_keys.add(normalize_supplier_key(supplier.company_name))

        imported: list[dict] = []
        for missing in missing_rows:
            target_date = missing.get("date")
            target_ledger = missing.get("ledger_amount")
            target_foreign = (missing.get("foreign_amount") or "").strip()
            entry_date = _parse_date(target_date or "")
            if entry_date and _supplier_has_document_for_workbook_row(
                supplier,
                entry_date=entry_date,
                tx_type=missing.get("tx_type") or "",
                ledger_amount=_signed_ledger_amount(target_ledger or "0")[1],
                foreign_amount=(
                    Decimal(str(target_foreign))
                    if target_foreign
                    else None
                ),
            ):
                imported.append({"missing": missing, "status": "skipped", "message": "document_already_exists"})
                continue
            matched = None
            for row in iter_workbook_rows(gl_path):
                name = _row_supplier_name(row.raw_payload)
                if normalize_supplier_key(name) not in supplier_keys:
                    continue
                row_date = _parse_date(row.raw_payload.get("Date") or "")
                if not row_date or row_date.isoformat() != target_date:
                    continue
                _, ledger_amount = _signed_ledger_amount(row.raw_payload.get("Amount") or "0")
                if target_foreign:
                    lookup = resolve_foreign_document_amount(
                        supplier,
                        entry_date=row_date,
                        ledger_amount_egp=ledger_amount,
                        tx_type=row.raw_payload.get("Transaction Type") or "",
                        index=index,
                    )
                    resolved_foreign = lookup.foreign_amount if lookup is not None else None
                    if resolved_foreign is None or _quantize(resolved_foreign) != _quantize(Decimal(target_foreign)):
                        if str(ledger_amount) != str(target_ledger):
                            continue
                elif str(ledger_amount) != str(target_ledger):
                    continue
                matched = row
                break
            if not matched:
                imported.append({"missing": missing, "status": "gl_row_not_found"})
                continue

            account = resolve_workbook_bank_account(matched.sheet_name or "")
            if not account:
                imported.append({"missing": missing, "status": "account_not_found"})
                continue

            side, amount = _signed_ledger_amount(matched.raw_payload.get("Amount") or "0")
            route_row = {
                "transaction_type": matched.raw_payload.get("Transaction Type") or "",
                "bank_account_id": account.id,
                "bank_account_code": account.code,
                "section_account": matched.sheet_name,
                "entry_date": (_parse_date(matched.raw_payload.get("Date") or "") or entry_date).isoformat(),
                "amount": str(amount),
                "side": side,
                "num": matched.raw_payload.get("Num") or "",
                "number": matched.raw_payload.get("Num") or "",
                "entry_name": matched.raw_payload.get("Name") or "",
                "memo": matched.raw_payload.get("Memo/Description") or "",
                "split_account_raw": matched.raw_payload.get("Split") or "",
                "distribution_account": matched.raw_payload.get("Distribution Account") or "",
                "customer": matched.raw_payload.get("Customer") or "",
                "supplier": matched.raw_payload.get("Supplier") or "",
                "project": matched.raw_payload.get("Customer") or "",
            }
            target = preview_workbook_route_target(route_row, account)
            tx_category = _workbook_tx_category(missing.get("tx_type") or "")

            if tx_category == "payment":
                payment_result = self._import_missing_payment(
                    supplier,
                    route_row=route_row,
                    account=account,
                    entry_date=entry_date or _parse_date(target_date or ""),
                    index=index,
                    user=user,
                    target_foreign=target_foreign,
                    target_ledger=target_ledger or "0",
                )
                payment_result["missing"] = missing
                payment_result["target"] = target
                imported.append(payment_result)
                continue

            with transaction.atomic():
                result = route_gl_row(
                    route_row,
                    user,
                    skip_duplicates=True,
                    update_existing=False,
                    post_register=False,
                    repair_missing_document=True,
                    supplier_fx_index=index,
                )
            imported.append(
                {
                    "missing": missing,
                    "status": result.status,
                    "document_type": result.document_type,
                    "document_id": result.document_id,
                    "message": result.message,
                    "target": target,
                }
            )
        return imported

    def _import_missing_payment(
        self,
        supplier: Supplier,
        *,
        route_row: dict,
        account: BankAccount,
        entry_date,
        index,
        user,
        target_foreign: str,
        target_ledger: str,
    ) -> dict:
        from core.accounting_docs_services import import_bill_payment_from_qb
        from core.bank_constants import SIDE_CREDIT
        from core.import_services.gl_transaction_router import append_qb_gl_memo, build_gl_row_fingerprint_from_row

        if entry_date is None:
            return {"status": "error", "message": "missing payment date"}

        side = route_row.get("side") or SIDE_CREDIT
        ledger_amount = Decimal(str(route_row.get("amount") or "0"))
        lookup = resolve_foreign_document_amount(
            supplier,
            entry_date=entry_date,
            ledger_amount_egp=ledger_amount,
            name=str(route_row.get("entry_name") or ""),
            tx_type=str(route_row.get("transaction_type") or ""),
            index=index,
        )
        pay_amount = lookup.foreign_amount if lookup and lookup.foreign_amount is not None else ledger_amount
        if target_foreign:
            expected_foreign = _quantize(Decimal(str(target_foreign)))
            if _quantize(pay_amount) != expected_foreign:
                pay_amount = expected_foreign

        foreign_for_match = pay_amount if lookup and lookup.foreign_amount is not None else None
        target_bill = find_bill_for_missing_payment(
            supplier,
            entry_date,
            foreign_amount=foreign_for_match,
            ledger_amount=Decimal(str(target_ledger or ledger_amount)),
        )

        key = build_gl_row_fingerprint_from_row(route_row)
        memo = append_qb_gl_memo(str(route_row.get("memo") or ""), key)
        signed = pay_amount if side == SIDE_CREDIT else -pay_amount

        reopened = False
        with transaction.atomic():
            if target_bill and target_bill.status == Bill.STATUS_PAID and target_bill.balance_due == 0:
                target_bill.status = Bill.STATUS_OPEN
                target_bill.balance_due = _quantize(Decimal(str(target_bill.total or "0")))
                target_bill.save(update_fields=["status", "balance_due", "updated_at"])
                reopened = True

            pay_result = import_bill_payment_from_qb(
                supplier=supplier,
                payment_date=entry_date,
                signed_amount=signed,
                payment_account_id=account.id,
                currency_id=lookup.currency_id if lookup and lookup.currency_id else supplier.currency_id,
                bill_no=str(route_row.get("num") or route_row.get("number") or ""),
                memo=memo,
                idempotency_key=key,
                user=user,
                allow_surplus_vendor_credit=False,
                import_mode=True,
                payment_account_label=str(account.code or ""),
                deferred_match=True,
                target_bill_id=target_bill.id if target_bill else None,
                post_to_register=False,
            )
            if reopened and not pay_result.get("payment_created"):
                # No payment was created; undo the bill reopen so it stays paid.
                target_bill.status = Bill.STATUS_PAID
                target_bill.balance_due = Decimal("0")
                target_bill.save(update_fields=["status", "balance_due", "updated_at"])

        if pay_result.get("payment_created"):
            payment_row = pay_result.get("payment") or {}
            return {
                "status": "created",
                "document_type": "bill_payment",
                "document_id": payment_row.get("id"),
                "message": pay_result.get("reason") or "created",
            }

        with transaction.atomic():
            fallback = route_gl_row(
                route_row,
                user,
                skip_duplicates=True,
                update_existing=False,
                post_register=False,
                repair_missing_document=True,
                deferred_payment_match=True,
                supplier_fx_index=index,
            )
        return {
            "status": fallback.status,
            "document_type": fallback.document_type,
            "document_id": fallback.document_id,
            "message": fallback.message or pay_result.get("reason"),
        }
