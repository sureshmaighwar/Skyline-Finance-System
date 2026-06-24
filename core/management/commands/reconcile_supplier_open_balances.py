"""Reconcile supplier live open balances to QuickBooks Suppliers.xls reference."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.accounting_docs_services import calc_supplier_open_balance, create_bill, create_vendor_credit_bill
from core.console_safe import safe_write
from core.import_services.base import parse_decimal
from core.import_services.reference_file_io import read_xls_rows
from core.import_services.suppliers import preview_rows as supplier_preview_rows, suggested_mapping as supplier_mapping
from core.models import Bill, Supplier
from core.reference_balance_services import resolve_supplier_for_qb_name

_TWO = Decimal("0.01")
_SKIP_SUPPLIER_IDS = {1250}  # up scale — duplicate GL imports; manual review


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_TWO)


def _recon_bill_no(supplier_id: int) -> str:
    return f"QB-RECON-{supplier_id}"[:50]


@transaction.atomic
def _apply_reconcile_adjustment(
    supplier: Supplier,
    *,
    delta: Decimal,
    user,
    dry_run: bool,
) -> dict:
    """Close gap between live and QB using one vendor credit or open bill."""
    bill_no = _recon_bill_no(supplier.id)
    existing = Bill.objects.filter(supplier_id=supplier.id, bill_no=bill_no).first()
    if existing:
        live = calc_supplier_open_balance(supplier.id)
        return {
            "supplier_id": supplier.id,
            "status": "already_reconciled",
            "bill_id": existing.id,
            "live": str(live),
        }

    if delta < 0:
        if dry_run:
            return {
                "supplier_id": supplier.id,
                "status": "would_create_vendor_credit",
                "amount": str(delta),
            }
        from core.import_services.account_resolve import resolve_split_account

        equity, _ = resolve_split_account("Opening balance equity")
        credit = create_vendor_credit_bill(
            supplier=supplier,
            bill_date=date.today(),
            amount=delta,
            currency_id=supplier.currency_id,
            bill_no=bill_no,
            memo=f"QB Suppliers.xls balance reconcile ({delta})",
            chart_account_id=equity.id if equity else None,
            user=user,
        )
        return {
            "supplier_id": supplier.id,
            "status": "created_vendor_credit",
            "bill_id": credit.id,
            "amount": str(delta),
            "live_after": str(calc_supplier_open_balance(supplier.id)),
        }

    if dry_run:
        return {
            "supplier_id": supplier.id,
            "status": "would_create_open_bill",
            "amount": str(delta),
        }
    from core.import_services.account_resolve import resolve_split_account

    expense_account, _ = resolve_split_account("Opening balance equity")
    bill_detail = create_bill(
        {
            "supplier_id": supplier.id,
            "currency_id": supplier.currency_id,
            "bill_date": date.today().isoformat(),
            "due_date": date.today().isoformat(),
            "bill_no": bill_no,
            "memo": f"QB Suppliers.xls balance reconcile (+{delta})",
            "amounts_are": Bill.AMOUNTS_EXCLUSIVE,
            "category_lines": [
                {
                    "chart_account_id": expense_account.id if expense_account else None,
                    "description": "QB balance reconcile",
                    "amount": str(delta),
                }
            ],
            "item_lines": [],
        },
        user,
        import_mode=True,
        post_to_register=True,
    )
    return {
        "supplier_id": supplier.id,
        "status": "created_open_bill",
        "bill_id": bill_detail.get("id"),
        "amount": str(delta),
        "live_after": str(calc_supplier_open_balance(supplier.id)),
    }


class Command(BaseCommand):
    help = "Align supplier live open balances with QuickBooks Suppliers.xls Open Balance column."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--suppliers-xls",
            default=r"X:\QB-Data\Suppliers.xls",
            help="QuickBooks Suppliers.xls export path.",
        )
        parser.add_argument("--supplier-code", type=int, default=None)
        parser.add_argument("--tolerance", default="0.01")
        parser.add_argument("--dry-run", action="store_true", default=False)
        parser.add_argument("--confirm", action="store_true", default=False)

    def handle(self, *args, **options) -> None:
        dry_run = bool(options.get("dry_run")) and not options.get("confirm")
        if not dry_run and not options.get("confirm") and not options.get("dry_run"):
            raise CommandError("Pass --dry-run to preview or --confirm to apply.")

        path = Path(options["suppliers_xls"]).expanduser()
        if not path.is_file():
            raise CommandError(f"File not found: {path}")

        tolerance = _quantize(Decimal(str(options.get("tolerance") or "0.01")))
        supplier_filter = options.get("supplier_code")

        headers, rows = read_xls_rows(path)
        mapping = supplier_mapping(headers)
        preview = supplier_preview_rows(rows, headers, mapping, {"import_balances": True, "update_existing": True})

        user = get_user_model().objects.filter(is_active=True).order_by("id").first()
        if not user and not dry_run:
            raise CommandError("No active user for reconcile audit.")

        results: list[dict] = []
        ok = 0
        for row in preview.get("parsed_rows") or []:
            if row.get("errors") or row.get("action") == "skip":
                continue
            ref = parse_decimal(str(row.get("reference_balance") or ""))
            if ref is None:
                continue
            qb = _quantize(ref)
            supplier = resolve_supplier_for_qb_name(
                row.get("display_name") or "",
                str(row.get("account_no") or ""),
            )
            if not supplier:
                continue
            if supplier_filter and supplier.id != supplier_filter:
                continue
            if supplier.id in _SKIP_SUPPLIER_IDS:
                results.append(
                    {
                        "supplier_id": supplier.id,
                        "display_name": supplier.display_name,
                        "status": "skipped_manual_review",
                    }
                )
                continue

            live = calc_supplier_open_balance(supplier.id)
            delta = _quantize(qb - live)
            if abs(delta) <= tolerance:
                ok += 1
                continue

            result = _apply_reconcile_adjustment(supplier, delta=delta, user=user, dry_run=dry_run)
            result["display_name"] = supplier.display_name
            result["qb_balance"] = str(qb)
            result["live_before"] = str(live)
            result["delta"] = str(delta)
            results.append(result)

        safe_write(
            self.stdout,
            json.dumps({"ok": ok, "adjusted": len(results), "results": results}, indent=2, default=str),
        )
