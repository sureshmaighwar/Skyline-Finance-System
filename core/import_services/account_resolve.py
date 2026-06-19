"""Resolve QuickBooks account labels to BankAccount rows."""

from __future__ import annotations

import re

from core.models import BankAccount

_CODE_NAME_RE = re.compile(
    r"^(\S+)\s*[—–\-]\s*(.+)$",
    re.UNICODE,
)
_CODE_SPACE_NAME_RE = re.compile(
    r"^(\d+)\s+(.+)$",
)


def resolve_bank_account(label: str) -> BankAccount | None:
    """Match a QuickBooks account label to a chart-of-accounts row."""
    text = (label or "").strip()
    if not text:
        return None

    by_code = BankAccount.objects.filter(code__iexact=text).first()
    if by_code:
        return by_code

    by_name = BankAccount.objects.filter(name__iexact=text).first()
    if by_name:
        return by_name

    for pattern in (_CODE_NAME_RE, _CODE_SPACE_NAME_RE):
        match = pattern.match(text)
        if match:
            code, name = match.group(1).strip(), match.group(2).strip()
            combined = BankAccount.objects.filter(code__iexact=code, name__iexact=name).first()
            if combined:
                return combined
            by_code = BankAccount.objects.filter(code__iexact=code).first()
            if by_code:
                return by_code
            by_name = BankAccount.objects.filter(name__iexact=name).first()
            if by_name:
                return by_name

    if ":" in text:
        leaf = text.split(":")[-1].strip()
        if leaf and leaf != text:
            leaf_match = resolve_bank_account(leaf)
            if leaf_match:
                return leaf_match

    code_prefix = text.split()[0] if text.split() else ""
    if code_prefix and code_prefix.isdigit():
        by_prefix = BankAccount.objects.filter(code__iexact=code_prefix).first()
        if by_prefix:
            return by_prefix

    return None


def resolve_split_account(label: str) -> tuple[BankAccount | None, str | None]:
    """Resolve split/category label; return (account, warning_if_unmatched)."""
    text = (label or "").strip()
    if not text:
        return None, None

    account = resolve_bank_account(text)
    if account:
        return account, None

    # Try code-only or name-only partial matches for split labels like "Opening balance equity"
    by_name = BankAccount.objects.filter(name__icontains=text).first()
    if by_name and text.lower() in by_name.name.lower():
        return by_name, f"Split matched loosely: {text} → {by_name.name}"

    return None, f"Split account not found: {text}"


def resolve_bank_in_supplier_currency(currency_id: int, label: str = "") -> BankAccount | None:
    """Resolve an active bank/cash account in the given currency for AP import payments."""
    from core.import_services.gl_transaction_router import is_bank_cash_account

    if label:
        account = resolve_bank_account(label)
        if account and account.currency_id == currency_id and is_bank_cash_account(account):
            return account

    for row in BankAccount.objects.filter(currency_id=currency_id, is_active=True).order_by("code"):
        if is_bank_cash_account(row):
            return row
    return None
