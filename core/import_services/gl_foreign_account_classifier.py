"""Classify COA accounts and apply deterministic currency corrections from FX workbook."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.db import transaction

from core.import_services.base import resolve_import_currency_code
from core.import_services.gl_foreign_workbook_parser import iter_foreign_workbook_rows, sheet_account_code
from core.models import BankAccount, Currency

HOME_CURRENCY = "EGP"

_NAME_CURRENCY_TOKENS: dict[str, str] = {
    "USD": "USD",
    "SAR": "SAR",
    "AED": "AED",
    "EURO": "EUR",
    "EUR": "EUR",
    "GBP": "GBP",
    "EGP": "EGP",
}

_LINE_CURRENCY_MAJORITY_THRESHOLD = Decimal("0.90")
_NUMERIC_ACCOUNT_CODE = re.compile(r"^\d{4,6}$")


def _currency_from_name(name: str) -> str | None:
    upper = (name or "").upper()
    if re.search(r"\bEGP\b", upper):
        return HOME_CURRENCY
    for token, code in _NAME_CURRENCY_TOKENS.items():
        if token == "EGP":
            continue
        if re.search(rf"\b{re.escape(token)}\b", upper):
            return code
    return None


def _line_currency_majority_by_account_code(workbook_path: str | Path) -> dict[str, Counter[str]]:
    """Line-currency majority per numeric COA code (ignores orphan sheets like 'BM Bank USD')."""
    by_code: dict[str, Counter[str]] = defaultdict(Counter)
    for row in iter_foreign_workbook_rows(workbook_path):
        code = sheet_account_code(row.sheet_name)
        if not _NUMERIC_ACCOUNT_CODE.match(code):
            continue
        if not (row.sheet_name or "").strip().startswith(code):
            continue
        lc = (row.fx_payload.get("Line Currency") or row.raw_payload.get("Line Currency") or "").strip().upper()
        if lc:
            by_code[code][lc] += 1
    return by_code


def _strong_line_currency_majority(majority: Counter[str]) -> str:
    """Return resolved currency code when >=90% of line-currency rows agree."""
    if not majority:
        return ""
    total = sum(majority.values())
    if total <= 0:
        return ""
    top_raw, top_count = majority.most_common(1)[0]
    if Decimal(top_count) / Decimal(total) < _LINE_CURRENCY_MAJORITY_THRESHOLD:
        return ""
    return resolve_import_currency_code(top_raw) or ""


def plan_foreign_account_classification(workbook_path: str | Path) -> dict[str, Any]:
    """Dry-run classification and currency correction plan."""
    line_majority = _line_currency_majority_by_account_code(workbook_path)
    auto_fix: list[dict[str, str]] = []
    review: list[dict[str, str]] = []
    for account in BankAccount.objects.select_related("currency").filter(is_active=True).order_by("code"):
        current = account.currency.code if account.currency_id else ""
        name_code = _currency_from_name(account.name)
        majority = line_majority.get(account.code)
        line_code = _strong_line_currency_majority(majority) if majority else ""

        if name_code == HOME_CURRENCY:
            if current and current.upper() != HOME_CURRENCY:
                auto_fix.append(
                    {
                        "code": account.code,
                        "name": account.name,
                        "from": current,
                        "to": HOME_CURRENCY,
                        "reason": "name_explicit_egp",
                    }
                )
            continue

        if not name_code:
            continue

        if line_code and name_code != line_code:
            if current.upper() in {name_code.upper(), line_code.upper()}:
                continue
            review.append(
                {
                    "code": account.code,
                    "name": account.name,
                    "current": current,
                    "candidates": ",".join(sorted({name_code, line_code})),
                }
            )
            continue

        if not line_code and name_code != HOME_CURRENCY:
            if current.upper() == name_code.upper():
                continue
            review.append(
                {
                    "code": account.code,
                    "name": account.name,
                    "current": current,
                    "candidates": name_code,
                }
            )
            continue

        target = name_code
        if line_code and line_code != name_code:
            continue
        if target != current:
            auto_fix.append(
                {
                    "code": account.code,
                    "name": account.name,
                    "from": current,
                    "to": target,
                    "reason": "name_and_line_currency_agree",
                }
            )
    return {
        "auto_fix_count": len(auto_fix),
        "review_count": len(review),
        "auto_fix": auto_fix[:25],
        "review": review[:25],
    }


@transaction.atomic
def apply_foreign_account_classification(workbook_path: str | Path) -> dict[str, Any]:
    """Apply only deterministic currency corrections."""
    plan = plan_foreign_account_classification(workbook_path)
    updated = 0
    for row in plan.get("auto_fix") or []:
        code = row.get("to") or ""
        if not code:
            continue
        currency = Currency.objects.filter(code__iexact=code, is_active=True).first()
        account = BankAccount.objects.filter(code=row["code"]).first()
        if not currency or not account:
            continue
        if account.currency_id == currency.id:
            continue
        account.currency = currency
        account.save(update_fields=["currency", "updated_at"])
        updated += 1
    return {**plan, "updated": updated}


def is_true_foreign_account(account: BankAccount) -> bool:
    """True when account master currency is not EGP."""
    if not account.currency_id:
        return False
    return (account.currency.code or "").upper() != HOME_CURRENCY
