"""Restore EGP open bills from QuickBooks Unpaid Bills.xls ground truth."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.accounting_docs_services import _quantize, create_bill, resolve_bill_due_date
from core.import_services.gl_transaction_router import resolve_supplier
from core.models import Bill, Currency, Supplier, UsersProfile


def _parse_xls_date(raw: str | float) -> date | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, float):
        try:
            import xlrd

            return xlrd.xldate_as_datetime(raw, 0).date()
        except Exception:
            return None
    text = str(raw).strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def _load_unpaid_rows(path: Path) -> list[dict[str, str | Decimal | date]]:
    try:
        import xlrd
    except ImportError as exc:
        raise CommandError("xlrd required. pip install xlrd") from exc

    book = xlrd.open_workbook(str(path))
    sheet = book.sheet_by_index(0)
    if sheet.nrows < 2:
        return []

    header = [str(sheet.cell_value(0, c)).strip().lower() for c in range(sheet.ncols)]
    col = {name: idx for idx, name in enumerate(header)}

    def _cell(row_idx: int, *names: str) -> str:
        for name in names:
            idx = col.get(name)
            if idx is not None:
                return str(sheet.cell_value(row_idx, idx) or "").strip()
        return ""

    rows: list[dict[str, str | Decimal | date]] = []
    for row_idx in range(1, sheet.nrows):
        supplier_name = _cell(row_idx, "supplier", "vendor", "name")
        if not supplier_name:
            continue
        balance_raw = _cell(row_idx, "balance", "open balance", "amount")
        try:
            balance = Decimal(str(balance_raw)).quantize(Decimal("0.01"))
        except Exception:
            continue
        if balance <= 0:
            continue
        due = _parse_xls_date(_cell(row_idx, "due date", "bill date") or sheet.cell_value(row_idx, col.get("due date", 1)))
        amount_raw = _cell(row_idx, "amount")
        try:
            total = Decimal(str(amount_raw or balance)).quantize(Decimal("0.01"))
        except Exception:
            total = balance
        rows.append(
            {
                "supplier_name": supplier_name,
                "due_date": due,
                "bill_date": due,
                "balance": balance,
                "total": total,
            }
        )
    return rows


def _bill_identity(bill: Bill) -> tuple[int, str, Decimal]:
    return (
        bill.supplier_id,
        bill.bill_date.isoformat() if bill.bill_date else "",
        _quantize(Decimal(str(bill.total or "0"))),
    )


def _row_identity(supplier_id: int, bill_date: date | None, total: Decimal) -> tuple[int, str, Decimal]:
    return (supplier_id, bill_date.isoformat() if bill_date else "", _quantize(total))


@transaction.atomic
def restore_open_bills_from_unpaid_xls(
    path: Path,
    user,
    *,
    close_extra: bool = True,
    egp_only: bool = True,
) -> dict[str, int]:
    """Ensure open bills match Unpaid Bills.xls; optionally close non-matching open bills."""
    rows = _load_unpaid_rows(path)
    egp = Currency.objects.filter(code="EGP", is_active=True).first()
    if not egp:
        raise CommandError("EGP currency not found.")

    expected_counts: Counter[tuple[int, str, Decimal]] = Counter()
    for row in rows:
        supplier = resolve_supplier(str(row["supplier_name"]), "")
        if not supplier:
            continue
        bill_date = row.get("bill_date") or row.get("due_date")
        if not isinstance(bill_date, date):
            continue
        total = Decimal(str(row["total"]))
        expected_counts[_row_identity(supplier.id, bill_date, total)] += 1

    created = reopened = updated = closed = 0

    for identity, needed in expected_counts.items():
        supplier_id, bill_date_str, total = identity
        bill_date = date.fromisoformat(bill_date_str)
        supplier = Supplier.objects.filter(pk=supplier_id).first()
        if not supplier:
            continue

        existing = list(
            Bill.objects.filter(
                supplier_id=supplier_id,
                bill_date=bill_date,
                total=total,
            ).order_by("id")
        )
        open_existing = [
            bill
            for bill in existing
            if bill.status in [Bill.STATUS_OPEN, Bill.STATUS_PARTIAL] and bill.balance_due > 0
        ]
        paid_existing = [bill for bill in existing if bill not in open_existing]

        for bill in open_existing:
            if bill.balance_due != total:
                bill.balance_due = total
                bill.status = Bill.STATUS_OPEN
                bill.save(update_fields=["balance_due", "status", "updated_at"])
                updated += 1

        while len(open_existing) < needed and paid_existing:
            bill = paid_existing.pop(0)
            bill.balance_due = total
            bill.status = Bill.STATUS_OPEN
            bill.save(update_fields=["balance_due", "status", "updated_at"])
            open_existing.append(bill)
            reopened += 1

        while len(open_existing) < needed:
            due_resolved = resolve_bill_due_date(bill_date, supplier, explicit_due=bill_date)
            suffix = len(existing) + created + 1
            detail = create_bill(
                {
                    "supplier_id": supplier.id,
                    "currency_id": egp.id,
                    "bill_date": bill_date,
                    "due_date": due_resolved,
                    "payment_term_id": supplier.payment_term_id,
                    "bill_no": f"UNPAID-{supplier.id}-{bill_date.isoformat()}-{str(total)[:8]}-{suffix}"[:50],
                    "memo": f"Restored from Unpaid Bills.xls ({total} open)",
                    "amounts_are": Bill.AMOUNTS_EXCLUSIVE,
                    "category_lines": [
                        {
                            "chart_account_id": None,
                            "description": f"Unpaid Bills restore {supplier.display_name}",
                            "amount": str(total),
                            "tax_rate_id": None,
                        }
                    ],
                    "item_lines": [],
                },
                user,
                import_mode=True,
            )
            created += 1
            new_bill = Bill.objects.filter(pk=detail["id"]).first()
            if new_bill:
                open_existing.append(new_bill)
                existing.append(new_bill)

    if close_extra:
        supplier_ids = {ident[0] for ident in expected_counts.keys()}
        open_qs = Bill.objects.filter(
            supplier_id__in=supplier_ids,
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
        )
        if egp_only:
            open_qs = open_qs.filter(currency__code="EGP")

        open_by_identity: dict[tuple[int, str, Decimal], list[Bill]] = {}
        for bill in open_qs.order_by("id"):
            open_by_identity.setdefault(_bill_identity(bill), []).append(bill)

        for identity, bills in open_by_identity.items():
            allowed = expected_counts.get(identity, 0)
            for extra in bills[allowed:]:
                extra.balance_due = Decimal("0")
                extra.status = Bill.STATUS_PAID
                extra.memo = f"{(extra.memo or '').strip()} [Closed: not in Unpaid Bills.xls]"[:5000]
                extra.save(update_fields=["balance_due", "status", "memo", "updated_at"])
                closed += 1

        if egp_only:
            unlisted = Bill.objects.filter(
                status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
                balance_due__gt=0,
                currency__code="EGP",
            ).exclude(supplier_id__in=supplier_ids)
            for bill in unlisted:
                bill.balance_due = Decimal("0")
                bill.status = Bill.STATUS_PAID
                bill.memo = f"{(bill.memo or '').strip()} [Closed: supplier not in Unpaid Bills.xls]"[:5000]
                bill.save(update_fields=["balance_due", "status", "memo", "updated_at"])
                closed += 1

    return {
        "xls_rows": len(rows),
        "created": created,
        "reopened": reopened,
        "updated": updated,
        "closed_extra": closed,
    }


class Command(BaseCommand):
    help = "Sync EGP open bills to QuickBooks Unpaid Bills.xls (recovery after bad GL backfill)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "xls_path",
            type=str,
            help="Path to Unpaid Bills.xls",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply changes (default dry-run).",
        )
        parser.add_argument(
            "--no-close-extra",
            action="store_true",
            help="Do not close open EGP bills missing from the xls.",
        )

    def handle(self, *args, **options) -> None:
        path = Path(options["xls_path"]).expanduser()
        if not path.is_file():
            raise CommandError(f"File not found: {path}")

        rows = _load_unpaid_rows(path)
        total = sum(Decimal(str(r["balance"])) for r in rows)
        self.stdout.write(f"Unpaid Bills.xls: {len(rows)} open row(s), EGP {total.quantize(Decimal('0.01'))}")

        by_supplier: dict[str, Decimal] = {}
        for row in rows:
            name = str(row["supplier_name"])
            by_supplier[name] = by_supplier.get(name, Decimal("0")) + Decimal(str(row["balance"]))
        for name, amt in sorted(by_supplier.items(), key=lambda item: item[1], reverse=True)[:15]:
            self.stdout.write(f"  {name}: {amt.quantize(Decimal('0.01'))} EGP")

        if not options.get("confirm"):
            self.stdout.write(self.style.WARNING("Dry run only. Re-run with --confirm to apply."))
            return

        profile = UsersProfile.objects.select_related("user").filter(role__iexact="admin").first()
        user = profile.user if profile else None
        if not user:
            from django.contrib.auth import get_user_model

            user = get_user_model().objects.filter(is_active=True).first()
        if not user:
            raise CommandError("No active admin user for bill creation.")

        result = restore_open_bills_from_unpaid_xls(
            path,
            user,
            close_extra=not options.get("no_close_extra"),
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Done: created {result['created']}, reopened {result['reopened']}, "
                f"updated {result['updated']}, closed extra {result['closed_extra']}."
            )
        )
