"""Resolve QuickBooks account labels to BankAccount rows."""

from __future__ import annotations

import re
from typing import Dict, Tuple

from core.models import BankAccount

_CODE_NAME_RE = re.compile(
    r"^(\S+)\s*[—–\-]\s*(.+)$",
    re.UNICODE,
)
_CODE_SPACE_NAME_RE = re.compile(
    r"^(\d+)\s+(.+)$",
)

# In-memory lookup populated by prefetch_bank_accounts() for bulk GL scans.
_by_code: Dict[str, BankAccount] | None = None
_by_name: Dict[str, BankAccount] | None = None
_by_code_name: Dict[Tuple[str, str], BankAccount] | None = None
_name_substring_index: list[BankAccount] | None = None


def clear_bank_account_cache() -> None:
    """Clear prefetched account lookups (e.g. after tests)."""
    global _by_code, _by_name, _by_code_name, _name_substring_index
    _by_code = None
    _by_name = None
    _by_code_name = None
    _name_substring_index = None


def prefetch_bank_accounts() -> int:
    """Load all BankAccount rows into memory for fast label resolution during GL scans."""
    global _by_code, _by_name, _by_code_name, _name_substring_index
    accounts = list(BankAccount.objects.all())
    by_code: Dict[str, BankAccount] = {}
    by_name: Dict[str, BankAccount] = {}
    by_code_name: Dict[Tuple[str, str], BankAccount] = {}
    for account in accounts:
        code_key = (account.code or "").strip().lower()
        name_key = (account.name or "").strip().lower()
        if code_key:
            by_code.setdefault(code_key, account)
        if name_key:
            by_name.setdefault(name_key, account)
        if code_key and name_key:
            by_code_name.setdefault((code_key, name_key), account)
    _by_code = by_code
    _by_name = by_name
    _by_code_name = by_code_name
    _name_substring_index = accounts
    return len(accounts)


def _resolve_from_cache(text: str) -> BankAccount | None:
    if _by_code is None:
        return None
    key = text.strip().lower()
    if not key:
        return None

    account = _by_code.get(key)
    if account:
        return account
    account = _by_name.get(key)
    if account:
        return account

    for pattern in (_CODE_NAME_RE, _CODE_SPACE_NAME_RE):
        match = pattern.match(text)
        if match:
            code, name = match.group(1).strip().lower(), match.group(2).strip().lower()
            combined = _by_code_name.get((code, name))
            if combined:
                return combined
            account = _by_code.get(code)
            if account:
                return account
            account = _by_name.get(name)
            if account:
                return account

    if ":" in text:
        leaf = text.split(":")[-1].strip()
        if leaf and leaf != text:
            leaf_match = _resolve_from_cache(leaf)
            if leaf_match:
                return leaf_match

    code_prefix = text.split()[0] if text.split() else ""
    if code_prefix and code_prefix.isdigit():
        account = _by_code.get(code_prefix.lower())
        if account:
            return account

    return None


def resolve_bank_account(label: str) -> BankAccount | None:
    """Match a QuickBooks account label to a chart-of-accounts row."""
    text = (label or "").strip()
    if not text:
        return None

    if _by_code is not None:
        cached = _resolve_from_cache(text)
        if cached:
            return cached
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

    if _name_substring_index is not None:
        text_lower = text.lower()
        for candidate in _name_substring_index:
            name_lower = (candidate.name or "").lower()
            if text_lower in name_lower:
                return candidate, f"Split matched loosely: {text} → {candidate.name}"
        return None, f"Split account not found: {text}"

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
