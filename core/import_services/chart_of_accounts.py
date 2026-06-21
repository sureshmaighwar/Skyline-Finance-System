"""Chart of accounts import from QuickBooks Account List exports."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction

from core.import_services.base import (
    build_suggested_mapping,
    parse_bool_yes,
    parse_decimal,
    preview_error_rows,
    preview_slice,
    resolve_import_currency_code,
    row_value,
    summarize_preview_rows,
)
from core.import_services.qb_label_maps import map_qb_account_type, map_qb_detail_type
from core.models import BankAccount, Currency

ENTITY = "chart_of_accounts"

# QuickBooks Account List has ~432 rows; guard prevents overlap growth from repeat master imports.
COA_MAX_ACCOUNT_COUNT = 450

QB_CURRENCY_ALIASES: dict[str, str] = {
    "EURO": "EUR",
    "US$": "USD",
    "DHS": "AED",
    "DH": "AED",
}

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "number": ("number", "account number", "no", "code"),
    "full_name": ("full name", "account full name", "name"),
    "type": ("type", "account type"),
    "detail_type": ("detail type", "detail"),
    "description": ("description",),
    "currency": ("currency", "currency code"),
    "deleted": ("deleted", "inactive"),
    "total_balance": ("total balance", "balance"),
}

SYSTEM_FIELDS = [
    {"key": "number", "label": "Account number", "required": False},
    {"key": "full_name", "label": "Full name", "required": True},
    {"key": "type", "label": "Account type", "required": True},
    {"key": "detail_type", "label": "Detail type", "required": False},
    {"key": "description", "label": "Description", "required": False},
    {"key": "currency", "label": "Currency", "required": False},
    {"key": "deleted", "label": "Deleted", "required": False},
    {"key": "total_balance", "label": "Total balance (QuickBooks reference)", "required": False},
]

_TWO = Decimal("0.01")


def suggested_mapping(headers: list[str]) -> dict[str, str | None]:
    return build_suggested_mapping(headers, FIELD_ALIASES)


def _coa_skip_reason(row: dict[str, str], mapping: dict[str, str | None]) -> str | None:
    full_name = row_value(row, mapping, "full_name").strip()
    number = row_value(row, mapping, "number").strip()
    if not full_name and not number:
        return "empty row"
    if full_name.upper() == "TOTAL" or number.upper() == "TOTAL":
        return "QuickBooks TOTAL summary row"
    joined = " ".join((full_name, number, row_value(row, mapping, "description"))).lower()
    if "gmt" in joined and any(token in joined for token in ("am", "pm", "202")):
        return "QuickBooks report footer row"
    if not full_name:
        return "missing account name"
    return None


def _derive_code(number: str, full_name: str, used: set[str]) -> str:
    raw = (number or "").strip()
    if raw:
        return raw[:20]
    leaf = full_name.split(":")[-1].strip()
    base = re.sub(r"[^A-Za-z0-9]", "", leaf).upper()[:12] or "ACC"
    code = base
    seq = 1
    while code in used:
        code = f"{base}{seq}"[:20]
        seq += 1
    used.add(code)
    return code


def _default_currency_id() -> int:
    cur = Currency.objects.filter(code__iexact="EGP", is_active=True).first()
    if not cur:
        cur = Currency.objects.filter(is_active=True).order_by("code").first()
    if not cur:
        raise ValueError("No active currency found. Seed currencies before importing accounts.")
    return cur.id


def _resolve_currency_code(raw: str) -> tuple[int | None, list[str]]:
    raw_code = (raw or "EGP").strip().upper() or "EGP"
    code = resolve_import_currency_code(raw_code)
    cur = Currency.objects.filter(code__iexact=code, is_active=True).first()
    if not cur:
        return None, [f"Unknown currency '{raw_code}'."]
    return cur.id, []


def _parent_full_name(full_name: str) -> str:
    return ":".join(full_name.split(":")[:-1]).strip() if ":" in full_name else ""


def _inherit_raw_label(raw_type_by_name: dict[str, str], full_name: str, raw: str) -> str:
    """Walk QB colon hierarchy to inherit Type/Detail type from parent rows."""
    value = (raw or "").strip()
    if value or not full_name:
        return value
    parent = _parent_full_name(full_name)
    while parent:
        inherited = raw_type_by_name.get(parent.lower(), "").strip()
        if inherited:
            return inherited
        parent = _parent_full_name(parent)
    return ""


def _build_raw_label_index(
    rows: list[dict[str, str]],
    mapping: dict[str, str | None],
    field: str,
) -> dict[str, str]:
    index: dict[str, str] = {}
    for row in rows:
        full_name = row_value(row, mapping, "full_name").strip()
        raw = row_value(row, mapping, field).strip()
        if full_name and raw:
            index[full_name.lower()] = raw
    return index


def preview_rows(
    rows: list[dict[str, str]],
    headers: list[str],
    mapping: dict[str, str | None],
    options: dict[str, Any],
) -> dict[str, Any]:
    import_deleted = bool(options.get("import_inactive", False))
    update_existing = options.get("update_existing", True) is not False
    used_codes: set[str] = set(BankAccount.objects.values_list("code", flat=True))
    preview: list[dict[str, Any]] = []
    missing_currencies: set[str] = set()
    raw_type_by_name = _build_raw_label_index(rows, mapping, "type")
    raw_detail_by_name = _build_raw_label_index(rows, mapping, "detail_type")

    for idx, row in enumerate(rows, start=1):
        skip_reason = _coa_skip_reason(row, mapping)
        if skip_reason:
            preview.append({"row": idx, "action": "skip", "full_name": row_value(row, mapping, "full_name"), "reason": skip_reason})
            continue
        full_name = row_value(row, mapping, "full_name")
        if not full_name:
            continue
        deleted = parse_bool_yes(row_value(row, mapping, "deleted"))
        if deleted and not import_deleted:
            preview.append(
                {
                    "row": idx,
                    "action": "skip",
                    "full_name": full_name,
                    "reason": "Deleted/inactive account skipped.",
                }
            )
            continue

        account_type_raw = _inherit_raw_label(
            raw_type_by_name,
            full_name,
            row_value(row, mapping, "type"),
        )
        account_type, type_warning = map_qb_account_type(account_type_raw)
        detail_raw = _inherit_raw_label(
            raw_detail_by_name,
            full_name,
            row_value(row, mapping, "detail_type"),
        )
        detail_type, detail_warning = ("", None)
        if account_type:
            detail_type, detail_warning = map_qb_detail_type(account_type, detail_raw)

        errors: list[str] = []
        warnings: list[str] = []
        if not account_type:
            errors.append(type_warning or "Missing account type.")
        if type_warning and account_type:
            warnings.append(type_warning)
        if detail_warning:
            warnings.append(detail_warning)

        number = row_value(row, mapping, "number")
        code = _derive_code(number, full_name, used_codes) if not number else number[:20]
        if BankAccount.objects.filter(code=code).exists():
            action = "update" if update_existing else "skip"
        else:
            action = "create"

        currency_id, currency_errors = _resolve_currency_code(row_value(row, mapping, "currency"))
        errors.extend(currency_errors)
        if currency_errors:
            qb_code = (row_value(row, mapping, "currency") or "").strip().upper()
            if qb_code:
                missing_currencies.add(qb_code)
        ref_balance = parse_decimal(row_value(row, mapping, "total_balance"))
        if ref_balance is None and options.get("import_balances", True) is not False:
            ref_balance = Decimal("0")
        reference_balance = ref_balance.quantize(_TWO, rounding=ROUND_HALF_UP) if ref_balance is not None else None
        starting_balance = Decimal("0").quantize(_TWO) if options.get("import_balances", True) is not False else None

        csv_vs_current = ""
        if reference_balance is not None and action in {"create", "update"}:
            existing = BankAccount.objects.filter(code=code).first()
            if existing:
                from core.bank_services import compute_register_balance_delta

                current = compute_register_balance_delta(existing)
                delta = (current - reference_balance).quantize(_TWO)
                if abs(delta) > _TWO:
                    csv_vs_current = f"CSV reference {reference_balance} vs live register {current} (Δ {delta})"
                    warnings.append(
                        f"Live register differs from QuickBooks reference. {csv_vs_current}"
                    )

        leaf_name = full_name.split(":")[-1].strip()
        parent_full = _parent_full_name(full_name)

        preview.append(
            {
                "row": idx,
                "action": "error" if errors else action,
                "code": code,
                "name": leaf_name,
                "full_name": full_name,
                "parent_full_name": parent_full,
                "account_type": account_type,
                "detail_type": detail_type,
                "description": row_value(row, mapping, "description"),
                "currency_id": currency_id,
                "reference_balance": str(reference_balance) if reference_balance is not None else "",
                "starting_balance": str(starting_balance) if starting_balance is not None else "",
                "is_subaccount": bool(parent_full),
                "errors": errors,
                "warnings": warnings,
            }
        )

    return {
        "entity": ENTITY,
        "system_fields": SYSTEM_FIELDS,
        "suggested_mapping": suggested_mapping(headers),
        "column_mapping": mapping or suggested_mapping(headers),
        "rows": preview_slice(preview),
        "error_rows": preview_error_rows(preview),
        "total_rows": len(preview),
        "summary": {
            **summarize_preview_rows(preview),
            "importable_accounts": sum(
                1 for row in preview if row.get("action") in {"create", "update"} and not row.get("errors")
            ),
        },
        "parsed_rows": preview,
        "missing_currencies": sorted(missing_currencies),
    }


def _reference_balance_from_row(row: dict[str, Any], *, import_balances: bool) -> Decimal | None:
    if not import_balances:
        return None
    ref = parse_decimal(str(row.get("reference_balance") or ""))
    if ref is None:
        # Legacy preview rows may only have starting_balance populated from CSV.
        legacy = parse_decimal(str(row.get("starting_balance") or ""))
        if legacy is not None and legacy != Decimal("0"):
            ref = legacy
    if ref is None:
        return Decimal("0").quantize(_TWO, rounding=ROUND_HALF_UP)
    return ref.quantize(_TWO, rounding=ROUND_HALF_UP)


def _starting_balance_from_row(row: dict[str, Any], *, import_balances: bool, balance_mode: str) -> Decimal | None:
    """Live ledger opening — always zero on COA master import; GL builds register balance."""
    del row, balance_mode
    if not import_balances:
        return None
    return Decimal("0").quantize(_TWO, rounding=ROUND_HALF_UP)


def _parse_balance_as_of_date(options: dict[str, Any]) -> date | None:
    raw = str(options.get("balance_as_of_date") or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        pass
    for fmt in ("%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw[:10], fmt).date()
        except ValueError:
            continue
    return None


@transaction.atomic
def commit_rows(parsed_rows: list[dict[str, Any]], options: dict[str, Any], user) -> dict[str, Any]:
    update_existing = options.get("update_existing", True) is not False
    import_deleted = bool(options.get("import_inactive", False))
    import_balances = options.get("import_balances", True) is not False
    balance_mode = str(options.get("balance_mode") or "set_from_csv")
    balance_as_of = _parse_balance_as_of_date(options)
    default_currency_id = _default_currency_id()

    created = updated = skipped = errors = 0
    error_rows: list[dict[str, Any]] = []
    full_name_map: dict[str, BankAccount] = {}

    # Pass 1 — upsert without parents
    for row in parsed_rows:
        if row.get("action") == "skip":
            skipped += 1
            continue
        if row.get("errors"):
            errors += 1
            error_rows.append(row)
            continue
        if row.get("action") == "update" and not update_existing:
            skipped += 1
            continue
        if parse_bool_yes(str(row.get("deleted", ""))) and not import_deleted:
            skipped += 1
            continue

        code = row["code"]
        existing = BankAccount.objects.filter(code=code).first()
        currency_id = row.get("currency_id") or default_currency_id
        reference = _reference_balance_from_row(row, import_balances=import_balances)
        starting = _starting_balance_from_row(row, import_balances=import_balances, balance_mode=balance_mode)
        payload = {
            "name": row["name"],
            "description": row.get("description") or "",
            "account_type": row["account_type"],
            "detail_type": row.get("detail_type") or "",
            "currency_id": currency_id,
            "is_subaccount": False,
            "parent_id": None,
            "is_active": True,
            "updated_by": user,
        }
        if import_balances:
            if reference is not None:
                payload["reference_balance"] = reference
            elif not existing:
                payload["reference_balance"] = Decimal("0")
            if starting is not None:
                payload["starting_balance"] = starting
            elif not existing:
                payload["starting_balance"] = Decimal("0")
            if balance_as_of:
                payload["balance_as_of_date"] = balance_as_of
        if existing and import_balances and balance_mode == "adjust_for_register":
            from core.bank_services import _bulk_manual_balance_deltas

            register_delta = _bulk_manual_balance_deltas([existing.id]).get(existing.id, Decimal("0"))
            payload["starting_balance"] = (-register_delta).quantize(_TWO, rounding=ROUND_HALF_UP)
        if existing:
            for key, val in payload.items():
                setattr(existing, key, val)
            existing.save()
            updated += 1
            account = existing
        else:
            account = BankAccount.objects.create(
                code=code,
                created_by=user,
                **payload,
            )
            created += 1
        full_name_map[row["full_name"].lower()] = account

    # Pass 2 — parents
    for row in parsed_rows:
        parent_full = (row.get("parent_full_name") or "").strip()
        if not parent_full:
            continue
        account = full_name_map.get(row["full_name"].lower())
        parent = full_name_map.get(parent_full.lower()) or BankAccount.objects.filter(name__iexact=parent_full.split(":")[-1]).first()
        if account and parent and account.parent_id != parent.id:
            account.parent = parent
            account.is_subaccount = True
            account.save(update_fields=["parent", "is_subaccount", "updated_at"])

    return {
        "entity": ENTITY,
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "error_rows": preview_slice(error_rows, 100),
    }


COA_TEMPLATE_CSV = """Number,Full name,Type,Detail type,Description,Total balance,Currency,Deleted
11201,NBE EGP,Bank,Checking,Main operating account,0.00,EGP,No
,Fixed assets:Equipment,Fixed Assets,Machinery and equipment,,0.00,EGP,No
"""


def template_csv() -> str:
    return COA_TEMPLATE_CSV


def verify_coa_count_guard(*, max_accounts: int = COA_MAX_ACCOUNT_COUNT) -> dict[str, Any]:
    """Check live COA count against Account List size margin."""
    count = BankAccount.objects.count()
    exceeded = count > max_accounts
    return {
        "coa_count": count,
        "max_allowed": max_accounts,
        "exceeded": exceeded,
        "warning": (
            f"COA account count {count} exceeds guard max {max_accounts}. "
            "Do not re-import Account List after GL — audit duplicate codes."
            if exceeded
            else ""
        ),
    }
