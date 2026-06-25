"""FX workbook lookup and repair helpers for foreign-currency supplier AP documents."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterator

from django.conf import settings
from django.db import transaction

from core.models import Bill, BillPayment, BillPaymentLine, BankAccount, Currency, Expense, Supplier

TWO = Decimal("0.01")
HOME_CURRENCY = "EGP"
_QB_GL_FINGERPRINT_RE = re.compile(r"\[QB:GL:([^\]]+)\]", re.IGNORECASE)
_AP_SHEET_PREFIX = "21101"


def is_supplier_ap_workbook_sheet(sheet_name: str) -> bool:
    """True for AP register sheets (21101*); excludes FX gain/loss and other GL tabs."""
    from core.import_services.gl_transaction_router import _is_ap_section_label

    return _is_ap_section_label(sheet_name or "")


def resolve_workbook_bank_account(sheet_name: str) -> BankAccount | None:
    """Resolve COA account from GL/FX workbook sheet label."""
    from core.import_services.gl_foreign_workbook_parser import sheet_account_code
    from core.import_services.gl_workbook_summary import extract_account_code

    code = extract_account_code(sheet_name or "") or sheet_account_code(sheet_name or "")
    if not code or not code[0].isdigit():
        return None
    return BankAccount.objects.filter(code=code).first()


def find_bill_for_missing_payment(
    supplier: Supplier,
    payment_date: date,
    *,
    foreign_amount: Decimal | None,
    ledger_amount: Decimal,
) -> Bill | None:
    """Find a bill to attach a missing workbook payment (open first, then paid-without-payment)."""
    candidates: list[tuple[int, int, Bill]] = []
    amount_targets: set[Decimal] = set()
    if foreign_amount is not None:
        amount_targets.add(_quantize(abs(foreign_amount)))
    amount_targets.add(_quantize(abs(ledger_amount)))

    # Bills are dated on/before their payment; match the closest one by date.
    bills = Bill.objects.filter(supplier_id=supplier.id, bill_date__lte=payment_date).order_by("-bill_date", "id")
    for bill in bills:
        total = _quantize(abs(Decimal(str(bill.total or "0"))))
        if total not in amount_targets:
            continue
        has_payment = BillPaymentLine.objects.filter(bill_id=bill.id).exists()
        date_distance = (payment_date - bill.bill_date).days if bill.bill_date else 9999
        if bill.status in (Bill.STATUS_OPEN, Bill.STATUS_PARTIAL) and bill.balance_due > 0:
            candidates.append((0, date_distance, bill))
        elif not has_payment:
            candidates.append((1, date_distance, bill))

    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1], item[2].id))
    return candidates[0][2]


def _quantize(value: Decimal) -> Decimal:
    return Decimal(str(value or "0")).quantize(TWO, rounding=ROUND_HALF_UP)


def _parse_date(raw: str) -> date | None:
    value = (raw or "").strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _signed_ledger_amount(raw: str) -> tuple[str, Decimal]:
    amount = Decimal(str(raw or "0")).quantize(TWO, rounding=ROUND_HALF_UP)
    if amount >= 0:
        return "debit", amount
    return "credit", abs(amount)


def _unsigned_magnitude(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    return abs(value).quantize(TWO, rounding=ROUND_HALF_UP)


def normalize_supplier_key(name: str) -> str:
    """Collapse supplier label to lowercase alphanumeric (matches GL router folding)."""
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def extract_gl_fingerprint_from_memo(memo: str) -> str | None:
    match = _QB_GL_FINGERPRINT_RE.search(memo or "")
    return match.group(1) if match else None


def default_fx_workbook_path() -> Path:
    base = Path(getattr(settings, "PROJECT_GL_CSV_DIR", "QB-Data"))
    for name in (
        "SkyLine_Tours_Foreign_Currency_GL_v2.xlsx",
        "SkyLine_Tours_Foreign_Currency_GL.xlsx",
    ):
        candidate = base / name
        if candidate.is_file():
            return candidate
    return base / "SkyLine_Tours_Foreign_Currency_GL_v2.xlsx"


def default_gl_workbook_path() -> Path:
    base = Path(getattr(settings, "PROJECT_GL_CSV_DIR", "QB-Data"))
    return base / "SkyLine_Tours_General_Ledger_All_Accounts.xlsx"


def is_foreign_currency_supplier(supplier: Supplier) -> bool:
    if not supplier.currency_id:
        return False
    code = (supplier.currency.code or HOME_CURRENCY).upper()
    return code != HOME_CURRENCY


@dataclass(frozen=True)
class ForeignDocumentAmount:
    foreign_amount: Decimal
    exchange_rate: Decimal | None
    currency_code: str
    currency_id: int | None
    ledger_amount_egp: Decimal
    source: str


@dataclass(frozen=True)
class IndexedSupplierWorkbookRow:
    sheet_name: str
    source_row_number: int
    entry_date: date
    tx_type: str
    name: str
    memo: str
    num: str
    ledger_amount: Decimal
    side: str
    foreign_amount: Decimal | None
    exchange_rate: Decimal | None
    currency_code: str
    fingerprint_key: str = ""


@dataclass
class SupplierForeignWorkbookIndex:
    fx_workbook_path: Path | None = None
    gl_workbook_path: Path | None = None
    rows_by_supplier: dict[str, list[IndexedSupplierWorkbookRow]] = field(default_factory=dict)
    by_supplier_date_ledger: dict[tuple[str, str, str], list[IndexedSupplierWorkbookRow]] = field(
        default_factory=dict
    )
    by_supplier_date_foreign: dict[tuple[str, str, str], list[IndexedSupplierWorkbookRow]] = field(
        default_factory=dict
    )
    by_fingerprint: dict[str, IndexedSupplierWorkbookRow] = field(default_factory=dict)

    def add_row(self, row: IndexedSupplierWorkbookRow, supplier_key: str) -> None:
        self.rows_by_supplier.setdefault(supplier_key, []).append(row)
        ledger_key = (supplier_key, row.entry_date.isoformat(), str(row.ledger_amount))
        self.by_supplier_date_ledger.setdefault(ledger_key, []).append(row)
        if row.foreign_amount is not None:
            foreign_key = (supplier_key, row.entry_date.isoformat(), str(row.foreign_amount))
            self.by_supplier_date_foreign.setdefault(foreign_key, []).append(row)
        if row.fingerprint_key:
            self.by_fingerprint.setdefault(row.fingerprint_key, row)


_module_index: SupplierForeignWorkbookIndex | None = None


def _parse_decimal(value: str | None) -> Decimal | None:
    from core.import_services.base import parse_decimal

    return parse_decimal(value or "")


def _resolve_import_currency_code(code: str) -> str | None:
    from core.import_services.base import resolve_import_currency_code

    return resolve_import_currency_code(code)
def _resolve_currency_id(code: str) -> int | None:
    resolved = _resolve_import_currency_code((code or "").strip())
    if not resolved:
        return None
    currency = Currency.objects.filter(code__iexact=resolved, is_active=True).first()
    return currency.id if currency else None


def parse_fx_row_for_supplier(
    row: Any,
    supplier_currency_code: str,
    *,
    fx_payload: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Parse FX columns for AP document amounts (unsigned foreign magnitudes)."""
    from core.import_services.gl_foreign_workbook_parser import ParsedForeignWorkbookRow

    if isinstance(row, ParsedForeignWorkbookRow):
        raw_payload = row.raw_payload
        row_fx = row.fx_payload
    else:
        raw_payload = getattr(row, "raw_payload", row if isinstance(row, dict) else {})
        row_fx = fx_payload or getattr(row, "fx_payload", None) or {}

    fx_payload = row_fx or {}

    line_code = (fx_payload.get("Line Currency") or supplier_currency_code or "").strip().upper()
    line_code = _resolve_import_currency_code(line_code) or supplier_currency_code or HOME_CURRENCY

    exchange_rate = _parse_decimal(fx_payload.get("Exchange Rate") or "")
    foreign_debit = _unsigned_magnitude(_parse_decimal(fx_payload.get("Foreign Debit") or ""))
    foreign_credit = _unsigned_magnitude(_parse_decimal(fx_payload.get("Foreign Credit") or ""))
    raw_foreign = _parse_decimal(fx_payload.get("Foreign Amount") or "")

    side, ledger_amount = _signed_ledger_amount(raw_payload.get("Amount") or "0")

    foreign_amount: Decimal | None
    if raw_foreign is not None:
        foreign_amount = _unsigned_magnitude(raw_foreign)
    elif foreign_debit is not None or foreign_credit is not None:
        foreign_amount = abs((foreign_debit or Decimal("0")) - (foreign_credit or Decimal("0"))).quantize(
            TWO, rounding=ROUND_HALF_UP
        )
    else:
        foreign_amount = None

    if line_code == HOME_CURRENCY:
        exchange_rate = Decimal("1")
        if foreign_amount is None:
            foreign_amount = ledger_amount
    elif foreign_amount is None and exchange_rate is not None and exchange_rate > 0:
        foreign_amount = (ledger_amount / exchange_rate).quantize(TWO, rounding=ROUND_HALF_UP)

    return {
        "exchange_rate": exchange_rate,
        "foreign_amount": foreign_amount,
        "currency_code": line_code,
        "currency_id": _resolve_currency_id(line_code),
        "ledger_amount": ledger_amount,
        "side": side,
    }


def _row_supplier_name(payload: dict[str, str]) -> str:
    for key in ("Name", "Supplier"):
        value = (payload.get(key) or "").strip()
        if value:
            return value
    return ""


def _index_workbook_row(
    index: SupplierForeignWorkbookIndex,
    *,
    sheet_name: str,
    source_row_number: int,
    payload: dict[str, str],
    fx_payload: dict[str, str] | None,
    supplier_currency_code: str,
    fingerprint_key: str = "",
) -> None:
    entry_date = _parse_date(payload.get("Date") or "")
    if not entry_date:
        return
    name = _row_supplier_name(payload)
    supplier_key = normalize_supplier_key(name)
    if not supplier_key:
        return

    merged = dict(payload)
    if fx_payload:
        merged.update(fx_payload)
    parsed = parse_fx_row_for_supplier(
        payload,
        supplier_currency_code,
        fx_payload=fx_payload,
    )
    indexed = IndexedSupplierWorkbookRow(
        sheet_name=sheet_name,
        source_row_number=source_row_number,
        entry_date=entry_date,
        tx_type=(payload.get("Transaction Type") or "").strip(),
        name=name,
        memo=(payload.get("Memo/Description") or "").strip(),
        num=(payload.get("Num") or "").strip(),
        ledger_amount=parsed["ledger_amount"],
        side=parsed["side"],
        foreign_amount=parsed["foreign_amount"],
        exchange_rate=parsed["exchange_rate"],
        currency_code=parsed["currency_code"],
        fingerprint_key=fingerprint_key,
    )
    index.add_row(indexed, supplier_key)


def build_supplier_foreign_index(
    fx_workbook: str | Path | None = None,
    gl_workbook: str | Path | None = None,
) -> SupplierForeignWorkbookIndex:
    """Index FX workbook rows (primary) and GL AP sheet rows (secondary)."""
    fx_path = Path(fx_workbook).expanduser().resolve() if fx_workbook else default_fx_workbook_path()
    gl_path = Path(gl_workbook).expanduser().resolve() if gl_workbook else default_gl_workbook_path()
    index = SupplierForeignWorkbookIndex(
        fx_workbook_path=fx_path if fx_path.exists() else None,
        gl_workbook_path=gl_path if gl_path.exists() else None,
    )

    supplier_currency_by_key: dict[str, str] = {}
    for supplier in Supplier.objects.filter(is_active=True).select_related("currency"):
        for label in (supplier.display_name, supplier.company_name or ""):
            key = normalize_supplier_key(label)
            if key:
                supplier_currency_by_key[key] = supplier.currency.code if supplier.currency_id else HOME_CURRENCY

    if fx_path.exists():
        from core.import_services.gl_foreign_workbook_parser import iter_foreign_workbook_rows

        for row in iter_foreign_workbook_rows(fx_path):
            if not is_supplier_ap_workbook_sheet(row.sheet_name):
                continue
            name = _row_supplier_name(row.raw_payload)
            supplier_key = normalize_supplier_key(name)
            currency_code = supplier_currency_by_key.get(supplier_key, HOME_CURRENCY)
            _index_workbook_row(
                index,
                sheet_name=row.sheet_name,
                source_row_number=row.source_row_number,
                payload=row.raw_payload,
                fx_payload=row.fx_payload,
                supplier_currency_code=currency_code,
            )

    if gl_path.exists():
        from core.import_services.gl_workbook_parser import iter_workbook_rows

        for row in iter_workbook_rows(gl_path):
            if not (row.sheet_name or "").strip().startswith(_AP_SHEET_PREFIX):
                continue
            name = _row_supplier_name(row.raw_payload)
            supplier_key = normalize_supplier_key(name)
            if not supplier_key:
                continue
            ledger_key = (
                supplier_key,
                (_parse_date(row.raw_payload.get("Date") or "") or date.min).isoformat(),
                str(_signed_ledger_amount(row.raw_payload.get("Amount") or "0")[1]),
            )
            if ledger_key in index.by_supplier_date_ledger:
                continue
            currency_code = supplier_currency_by_key.get(supplier_key, HOME_CURRENCY)
            _index_workbook_row(
                index,
                sheet_name=row.sheet_name,
                source_row_number=row.source_row_number,
                payload=row.raw_payload,
                fx_payload=None,
                supplier_currency_code=currency_code,
            )

    return index


def get_or_build_supplier_foreign_index(
    fx_workbook: str | Path | None = None,
    gl_workbook: str | Path | None = None,
    *,
    force_refresh: bool = False,
) -> SupplierForeignWorkbookIndex | None:
    global _module_index
    if force_refresh or _module_index is None:
        fx_path = Path(fx_workbook).expanduser() if fx_workbook else default_fx_workbook_path()
        if not fx_path.exists():
            return None
        _module_index = build_supplier_foreign_index(fx_workbook, gl_workbook)
    return _module_index


def _pick_unique_row(candidates: list[IndexedSupplierWorkbookRow], tx_type: str) -> IndexedSupplierWorkbookRow | None:
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    norm_type = (tx_type or "").strip().lower()
    filtered = [row for row in candidates if norm_type in (row.tx_type or "").lower()]
    if len(filtered) == 1:
        return filtered[0]
    return candidates[0]


def resolve_foreign_document_amount(
    supplier: Supplier,
    *,
    entry_date: date,
    ledger_amount_egp: Decimal,
    name: str = "",
    tx_type: str = "",
    fingerprint_key: str = "",
    index: SupplierForeignWorkbookIndex | None = None,
) -> ForeignDocumentAmount | None:
    """Resolve foreign document amount for a GL/supplier row."""
    if not is_foreign_currency_supplier(supplier):
        return None

    idx = index or get_or_build_supplier_foreign_index()
    if idx is None:
        return None

    supplier_keys = {normalize_supplier_key(supplier.display_name)}
    if supplier.company_name:
        supplier_keys.add(normalize_supplier_key(supplier.company_name))
    if name:
        supplier_keys.add(normalize_supplier_key(name))

    if fingerprint_key and fingerprint_key in idx.by_fingerprint:
        row = idx.by_fingerprint[fingerprint_key]
        if row.foreign_amount is not None:
            return ForeignDocumentAmount(
                foreign_amount=row.foreign_amount,
                exchange_rate=row.exchange_rate,
                currency_code=supplier.currency.code,
                currency_id=supplier.currency_id,
                ledger_amount_egp=_quantize(ledger_amount_egp),
                source="fx_workbook_fingerprint",
            )

    ledger = _quantize(abs(ledger_amount_egp))
    for supplier_key in supplier_keys:
        if not supplier_key:
            continue
        ledger_key = (supplier_key, entry_date.isoformat(), str(ledger))
        row = _pick_unique_row(idx.by_supplier_date_ledger.get(ledger_key, []), tx_type)
        if row and row.foreign_amount is not None:
            return ForeignDocumentAmount(
                foreign_amount=row.foreign_amount,
                exchange_rate=row.exchange_rate,
                currency_code=supplier.currency.code,
                currency_id=supplier.currency_id,
                ledger_amount_egp=ledger,
                source="fx_workbook",
            )

    rate = Decimal(str(supplier.currency.conversion_rate_to_egp or "1"))
    if rate > 0:
        foreign = (ledger / rate).quantize(TWO, rounding=ROUND_HALF_UP)
        return ForeignDocumentAmount(
            foreign_amount=foreign,
            exchange_rate=rate,
            currency_code=supplier.currency.code,
            currency_id=supplier.currency_id,
            ledger_amount_egp=ledger,
            source="computed_from_rate",
        )
    return None


def resolve_document_amounts_for_supplier(
    supplier: Supplier | None,
    *,
    ledger_amount: Decimal,
    entry_date: date,
    name: str = "",
    tx_type: str = "",
    fingerprint_key: str = "",
    index: SupplierForeignWorkbookIndex | None = None,
) -> tuple[Decimal, int | None, Decimal | None]:
    """Return (document_amount, currency_id, exchange_rate) for AP document creation."""
    if not supplier or not is_foreign_currency_supplier(supplier):
        return _quantize(abs(ledger_amount)), None, None

    lookup = resolve_foreign_document_amount(
        supplier,
        entry_date=entry_date,
        ledger_amount_egp=ledger_amount,
        name=name,
        tx_type=tx_type,
        fingerprint_key=fingerprint_key,
        index=index,
    )
    if lookup:
        return lookup.foreign_amount, lookup.currency_id, lookup.exchange_rate
    return _quantize(abs(ledger_amount)), supplier.currency_id, None


def list_supplier_workbook_rows(
    supplier: Supplier,
    index: SupplierForeignWorkbookIndex,
) -> list[IndexedSupplierWorkbookRow]:
    keys = {normalize_supplier_key(supplier.display_name)}
    if supplier.company_name:
        keys.add(normalize_supplier_key(supplier.company_name))
    rows: list[IndexedSupplierWorkbookRow] = []
    for key in keys:
        rows.extend(index.rows_by_supplier.get(key, []))
    rows.sort(key=lambda row: (row.entry_date, row.source_row_number))
    return rows


def _match_workbook_row_to_document(
    supplier: Supplier,
    *,
    doc_date: date,
    doc_total: Decimal,
    memo: str,
    tx_type: str,
    index: SupplierForeignWorkbookIndex,
) -> IndexedSupplierWorkbookRow | None:
    fingerprint = extract_gl_fingerprint_from_memo(memo)
    if fingerprint and fingerprint in index.by_fingerprint:
        return index.by_fingerprint[fingerprint]

    supplier_keys = {normalize_supplier_key(supplier.display_name)}
    if supplier.company_name:
        supplier_keys.add(normalize_supplier_key(supplier.company_name))

    total = _quantize(abs(doc_total))
    for supplier_key in supplier_keys:
        for key_suffix in (str(total),):
            foreign_key = (supplier_key, doc_date.isoformat(), key_suffix)
            row = _pick_unique_row(index.by_supplier_date_foreign.get(foreign_key, []), tx_type)
            if row:
                return row
            ledger_key = (supplier_key, doc_date.isoformat(), key_suffix)
            row = _pick_unique_row(index.by_supplier_date_ledger.get(ledger_key, []), tx_type)
            if row:
                return row

        rate = Decimal(str(supplier.currency.conversion_rate_to_egp or "1"))
        if rate > 0:
            egp_guess = _quantize(total * rate)
            ledger_key = (supplier_key, doc_date.isoformat(), str(egp_guess))
            row = _pick_unique_row(index.by_supplier_date_ledger.get(ledger_key, []), tx_type)
            if row:
                return row
    return None


def _scale_decimal(value: Decimal, old_total: Decimal, new_total: Decimal) -> Decimal:
    old_abs = abs(old_total)
    if old_abs <= 0:
        return new_total
    return _quantize(value * (new_total / old_total))


def _workbook_tx_category(tx_type: str) -> str:
    """Classify FX workbook transaction labels for dedup and import guards."""
    tx = (tx_type or "").lower()
    if "credit" in tx:
        return "credit"
    if "payment" in tx or "cheque" in tx or "check" in tx:
        return "payment"
    if "expense" in tx:
        return "expense"
    if "bill" in tx:
        return "bill"
    return "other"


def _supplier_has_document_for_workbook_row(
    supplier: Supplier,
    *,
    entry_date: date,
    tx_type: str,
    ledger_amount: Decimal,
    foreign_amount: Decimal | None,
) -> bool:
    """Return True when DB already has a bill/expense/payment matching this workbook row."""
    category = _workbook_tx_category(tx_type)
    amounts: list[Decimal] = []
    if foreign_amount is not None:
        amounts.append(_quantize(abs(foreign_amount)))
    amounts.append(_quantize(abs(ledger_amount)))
    unique_amounts = list(dict.fromkeys(amounts))

    if category in {"bill", "credit"}:
        for bill in Bill.objects.filter(supplier_id=supplier.id, bill_date=entry_date):
            bill_total = _quantize(abs(Decimal(str(bill.total or "0"))))
            if bill_total in unique_amounts:
                return True
        return False

    if category == "expense":
        for expense in Expense.objects.filter(supplier_id=supplier.id, payment_date=entry_date):
            expense_total = _quantize(abs(Decimal(str(expense.total or "0"))))
            if expense_total in unique_amounts:
                return True
        return False

    if category == "payment":
        from datetime import timedelta

        date_lo = entry_date - timedelta(days=5)
        date_hi = entry_date + timedelta(days=5)
        payment_ids = BillPaymentLine.objects.filter(bill__supplier_id=supplier.id).values_list(
            "bill_payment_id", flat=True
        )
        for payment in BillPayment.objects.filter(
            pk__in=payment_ids, payment_date__gte=date_lo, payment_date__lte=date_hi
        ):
            payment_total = _quantize(abs(Decimal(str(payment.total_amount or "0"))))
            if payment_total in unique_amounts:
                return True
        for line in BillPaymentLine.objects.filter(
            bill__supplier_id=supplier.id,
            bill_payment__payment_date__gte=date_lo,
            bill_payment__payment_date__lte=date_hi,
        ):
            applied = _quantize(abs(Decimal(str(line.payment_amount or "0"))))
            if applied in unique_amounts:
                return True
        return False

    return False


def _dedupe_missing_workbook_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Collapse duplicate FX workbook rows that share date, category, and amount."""
    seen: set[tuple[str, str, str]] = set()
    deduped: list[dict[str, str]] = []
    for row in rows:
        amount = row.get("foreign_amount") or row.get("ledger_amount") or "0"
        key = (row.get("date") or "", _workbook_tx_category(row.get("tx_type") or ""), str(amount))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
    return deduped


@transaction.atomic
def repair_bill_foreign_amounts(
    bill: Bill,
    supplier: Supplier,
    workbook_row: IndexedSupplierWorkbookRow,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    if workbook_row.foreign_amount is None:
        return {"updated": False, "reason": "no_foreign_amount"}

    old_total = _quantize(Decimal(str(bill.total or "0")))
    new_total = workbook_row.foreign_amount
    tx_norm = (workbook_row.tx_type or "").lower()
    is_credit = old_total < 0 or "credit" in tx_norm
    if is_credit and new_total > 0:
        new_total = -abs(new_total)
    elif not is_credit and new_total < 0:
        new_total = abs(new_total)
    if old_total == new_total and bill.currency_id == supplier.currency_id:
        return {"updated": False, "reason": "already_correct"}

    paid = _quantize(old_total - Decimal(str(bill.balance_due or "0")))
    balance_due = _quantize(Decimal(str(bill.balance_due or "0")))
    if old_total != 0:
        open_fraction = balance_due / old_total
        new_balance = _quantize(new_total * open_fraction)
    else:
        new_balance = new_total if bill.status in (Bill.STATUS_OPEN, Bill.STATUS_PARTIAL) else Decimal("0")

    result = {
        "document_type": "bill",
        "document_id": bill.id,
        "old_total": str(old_total),
        "new_total": str(new_total),
        "old_currency_id": bill.currency_id,
        "new_currency_id": supplier.currency_id,
        "updated": not dry_run,
    }
    if dry_run:
        return result

    bill.currency_id = supplier.currency_id
    bill.exchange_rate = workbook_row.exchange_rate
    bill.total = new_total
    bill.subtotal = new_total
    bill.balance_due = new_balance
    if new_balance == 0:
        bill.status = Bill.STATUS_PAID
    elif new_balance == new_total:
        bill.status = Bill.STATUS_OPEN
    else:
        bill.status = Bill.STATUS_PARTIAL
    bill.save(update_fields=["currency_id", "exchange_rate", "total", "subtotal", "balance_due", "status", "updated_at"])

    for line in bill.category_lines.all():
        line.amount = _scale_decimal(Decimal(str(line.amount or "0")), old_total, new_total)
        line.save(update_fields=["amount"])
    for line in bill.item_lines.all():
        line.amount = _scale_decimal(Decimal(str(line.amount or "0")), old_total, new_total)
        line.save(update_fields=["amount"])
    return result


@transaction.atomic
def repair_expense_foreign_amounts(
    expense: Expense,
    supplier: Supplier,
    workbook_row: IndexedSupplierWorkbookRow,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    if workbook_row.foreign_amount is None:
        return {"updated": False, "reason": "no_foreign_amount"}

    old_total = _quantize(Decimal(str(expense.total or "0")))
    new_total = workbook_row.foreign_amount
    if old_total == new_total and expense.currency_id == supplier.currency_id:
        return {"updated": False, "reason": "already_correct"}

    result = {
        "document_type": "expense",
        "document_id": expense.id,
        "old_total": str(old_total),
        "new_total": str(new_total),
        "updated": not dry_run,
    }
    if dry_run:
        return result

    expense.currency_id = supplier.currency_id
    expense.total = new_total
    expense.save(update_fields=["currency_id", "total", "updated_at"])
    for line in expense.lines.all():
        line.amount = _scale_decimal(Decimal(str(line.amount or "0")), old_total, new_total)
        line.save(update_fields=["amount"])
    return result


@transaction.atomic
def repair_bill_payment_foreign_amounts(
    payment: BillPayment,
    supplier: Supplier,
    workbook_row: IndexedSupplierWorkbookRow,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    if workbook_row.foreign_amount is None:
        return {"updated": False, "reason": "no_foreign_amount"}

    old_total = _quantize(Decimal(str(payment.total_amount or "0")))
    new_total = workbook_row.foreign_amount
    if old_total == new_total and payment.currency_id == supplier.currency_id:
        return {"updated": False, "reason": "already_correct"}

    result = {
        "document_type": "bill_payment",
        "document_id": payment.id,
        "old_total": str(old_total),
        "new_total": str(new_total),
        "updated": not dry_run,
    }
    if dry_run:
        return result

    payment.currency_id = supplier.currency_id
    payment.exchange_rate = workbook_row.exchange_rate
    payment.total_amount = new_total
    payment.save(update_fields=["currency_id", "exchange_rate", "total_amount"])

    for line in payment.lines.filter(bill__supplier_id=supplier.id):
        line.payment_amount = _scale_decimal(Decimal(str(line.payment_amount or "0")), old_total, new_total)
        line.save(update_fields=["payment_amount"])
    return result


def repair_supplier_foreign_documents(
    supplier: Supplier,
    index: SupplierForeignWorkbookIndex,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Repair bills, expenses, and bill payments for one foreign supplier."""
    matched_workbook_rows: set[tuple[str, int]] = set()
    updates: list[dict[str, Any]] = []
    currency_mismatches = 0

    for bill in Bill.objects.filter(supplier_id=supplier.id).select_related("currency"):
        if bill.currency_id != supplier.currency_id:
            currency_mismatches += 1
        tx_label = "Vendor Credit" if Decimal(str(bill.total or "0")) < 0 else "Bill"
        row = _match_workbook_row_to_document(
            supplier,
            doc_date=bill.bill_date,
            doc_total=Decimal(str(bill.total or "0")),
            memo=bill.memo or "",
            tx_type=tx_label,
            index=index,
        )
        if row:
            matched_workbook_rows.add((row.sheet_name, row.source_row_number))
            updates.append(repair_bill_foreign_amounts(bill, supplier, row, dry_run=dry_run))
        else:
            updates.append({"document_type": "bill", "document_id": bill.id, "updated": False, "reason": "no_workbook_match"})

    for expense in Expense.objects.filter(supplier_id=supplier.id).select_related("currency"):
        if expense.currency_id != supplier.currency_id:
            currency_mismatches += 1
        row = _match_workbook_row_to_document(
            supplier,
            doc_date=expense.payment_date,
            doc_total=Decimal(str(expense.total or "0")),
            memo=expense.memo or "",
            tx_type="Expense",
            index=index,
        )
        if row:
            matched_workbook_rows.add((row.sheet_name, row.source_row_number))
            updates.append(repair_expense_foreign_amounts(expense, supplier, row, dry_run=dry_run))
        else:
            updates.append(
                {"document_type": "expense", "document_id": expense.id, "updated": False, "reason": "no_workbook_match"}
            )

    payment_ids = (
        BillPaymentLine.objects.filter(bill__supplier_id=supplier.id)
        .values_list("bill_payment_id", flat=True)
        .distinct()
    )
    for payment in BillPayment.objects.filter(pk__in=payment_ids).select_related("currency"):
        if payment.currency_id != supplier.currency_id:
            currency_mismatches += 1
        row = _match_workbook_row_to_document(
            supplier,
            doc_date=payment.payment_date,
            doc_total=Decimal(str(payment.total_amount or "0")),
            memo=payment.memo or "",
            tx_type="Bill Payment",
            index=index,
        )
        if row:
            matched_workbook_rows.add((row.sheet_name, row.source_row_number))
            updates.append(repair_bill_payment_foreign_amounts(payment, supplier, row, dry_run=dry_run))
        else:
            updates.append(
                {
                    "document_type": "bill_payment",
                    "document_id": payment.id,
                    "updated": False,
                    "reason": "no_workbook_match",
                }
            )

    workbook_rows = list_supplier_workbook_rows(supplier, index)
    missing_rows: list[dict[str, str]] = []
    for row in workbook_rows:
        if not is_supplier_ap_workbook_sheet(row.sheet_name):
            continue
        key = (row.sheet_name, row.source_row_number)
        if key in matched_workbook_rows:
            continue
        tx_norm = (row.tx_type or "").lower()
        if not any(token in tx_norm for token in ("bill", "expense", "check", "payment", "credit")):
            continue
        if _supplier_has_document_for_workbook_row(
            supplier,
            entry_date=row.entry_date,
            tx_type=row.tx_type,
            ledger_amount=row.ledger_amount,
            foreign_amount=row.foreign_amount,
        ):
            continue
        if _workbook_tx_category(row.tx_type) == "payment":
            has_bill = Bill.objects.filter(supplier_id=supplier.id, bill_date=row.entry_date).exists()
            if not has_bill:
                continue
        missing_rows.append(
            {
                "date": row.entry_date.isoformat(),
                "tx_type": row.tx_type,
                "name": row.name,
                "ledger_amount": str(row.ledger_amount),
                "foreign_amount": str(row.foreign_amount or ""),
                "sheet": row.sheet_name,
                "row": str(row.source_row_number),
            }
        )
    missing_rows = _dedupe_missing_workbook_rows(missing_rows)

    return {
        "supplier_id": supplier.id,
        "supplier_name": supplier.display_name,
        "currency_code": supplier.currency.code if supplier.currency_id else HOME_CURRENCY,
        "workbook_row_count": len(workbook_rows),
        "document_updates": updates,
        "currency_mismatch_count_before": currency_mismatches,
        "missing_workbook_rows": missing_rows,
    }


def iter_foreign_suppliers() -> Iterator[Supplier]:
    return Supplier.objects.filter(is_active=True).exclude(currency__code__iexact=HOME_CURRENCY).select_related("currency")


def audit_supplier_foreign_parity(
    index: SupplierForeignWorkbookIndex,
    *,
    supplier_id: int | None = None,
) -> dict[str, Any]:
    """Compare workbook vs DB for foreign-currency suppliers."""
    rows: list[dict[str, Any]] = []
    suppliers = (
        [Supplier.objects.select_related("currency").get(pk=supplier_id)]
        if supplier_id
        else list(iter_foreign_suppliers())
    )

    for supplier in suppliers:
        repair_result = repair_supplier_foreign_documents(supplier, index, dry_run=True)
        doc_count = (
            Bill.objects.filter(supplier_id=supplier.id).count()
            + Expense.objects.filter(supplier_id=supplier.id).count()
            + BillPaymentLine.objects.filter(bill__supplier_id=supplier.id).values("bill_payment_id").distinct().count()
        )
        currency_mismatch = 0
        for bill in Bill.objects.filter(supplier_id=supplier.id).only("currency_id"):
            if bill.currency_id != supplier.currency_id:
                currency_mismatch += 1
        for expense in Expense.objects.filter(supplier_id=supplier.id).only("currency_id"):
            if expense.currency_id != supplier.currency_id:
                currency_mismatch += 1
        payment_ids = BillPaymentLine.objects.filter(bill__supplier_id=supplier.id).values_list(
            "bill_payment_id", flat=True
        )
        for payment in BillPayment.objects.filter(pk__in=payment_ids).only("currency_id"):
            if payment.currency_id != supplier.currency_id:
                currency_mismatch += 1

        sample_drift = ""
        bill = Bill.objects.filter(supplier_id=supplier.id).order_by("id").first()
        if bill:
            wb_row = _match_workbook_row_to_document(
                supplier,
                doc_date=bill.bill_date,
                doc_total=Decimal(str(bill.total or "0")),
                memo=bill.memo or "",
                tx_type="Bill",
                index=index,
            )
            if wb_row and wb_row.foreign_amount is not None:
                sample_drift = f"bill {bill.id}: db={bill.total} expected={wb_row.foreign_amount}"

        rows.append(
            {
                "supplier_id": supplier.id,
                "supplier_name": supplier.display_name,
                "supplier_currency": supplier.currency.code if supplier.currency_id else HOME_CURRENCY,
                "workbook_rows": repair_result["workbook_row_count"],
                "db_documents": doc_count,
                "missing_workbook_rows": len(repair_result["missing_workbook_rows"]),
                "currency_mismatch_count": currency_mismatch,
                "sample_amount_drift": sample_drift,
            }
        )

    return {
        "supplier_count": len(rows),
        "rows": rows,
        "total_currency_mismatches": sum(int(row["currency_mismatch_count"]) for row in rows),
        "total_missing_rows": sum(int(row["missing_workbook_rows"]) for row in rows),
    }


def export_parity_audit_csv(rows: list[dict[str, Any]], report_path: Path) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "supplier_id",
        "supplier_name",
        "supplier_currency",
        "workbook_rows",
        "db_documents",
        "missing_workbook_rows",
        "currency_mismatch_count",
        "sample_amount_drift",
    ]
    with report_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})
