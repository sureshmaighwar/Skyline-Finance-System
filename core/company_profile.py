"""Company letterhead for PDF vouchers and financial reports."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings


@dataclass(frozen=True)
class CompanyLetterhead:
    """QuickBooks-style company block for printed documents."""

    name: str
    address_line1: str
    address_line2: str
    report_basis: str
    timezone_name: str

    def address_lines(self) -> list[str]:
        lines = [line.strip() for line in (self.address_line1, self.address_line2) if line and line.strip()]
        return lines

    def footer_timestamp(self, *, when: datetime | None = None) -> str:
        tz_name = self.timezone_name or "Africa/Cairo"
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = ZoneInfo("UTC")
        moment = when or datetime.now(tz)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=tz)
        else:
            moment = moment.astimezone(tz)
        basis = self.report_basis or "Accrual"
        return f"{basis} basis | {moment.strftime('%A, %B %d, %Y %I:%M %p %Z')}"


@dataclass(frozen=True)
class DocumentLetterhead:
    """Title varies by document type; company block is shared."""

    name: str
    address_line1: str
    address_line2: str
    report_basis: str
    timezone_name: str
    document_title: str

    def address_lines(self) -> list[str]:
        lines = [line.strip() for line in (self.address_line1, self.address_line2) if line and line.strip()]
        return lines

    def footer_timestamp(self, *, when: datetime | None = None) -> str:
        tz_name = self.timezone_name or "Africa/Cairo"
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = ZoneInfo("UTC")
        moment = when or datetime.now(tz)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=tz)
        else:
            moment = moment.astimezone(tz)
        basis = self.report_basis or "Accrual"
        return f"{basis} basis | {moment.strftime('%A, %B %d, %Y %I:%M %p %Z')}"


DOCUMENT_TITLES: dict[str, str] = {
    "expense": "Expense Voucher",
    "invoice": "Invoice",
    "bill": "Bill",
    "journal": "Journal Entry",
    "transfer": "Transfer",
    "bill_payment": "Bill Payment",
    "receive_payment": "Receive Payment",
}


def get_company_letterhead() -> CompanyLetterhead:
    """Load letterhead from Django settings / environment."""
    return CompanyLetterhead(
        name=getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
        address_line1=getattr(settings, "FINANCE_COMPANY_ADDRESS_LINE1", ""),
        address_line2=getattr(settings, "FINANCE_COMPANY_ADDRESS_LINE2", ""),
        report_basis=getattr(settings, "FINANCE_REPORT_BASIS", "Accrual"),
        timezone_name=getattr(settings, "FINANCE_REPORT_TIMEZONE", "Africa/Cairo"),
    )


def get_document_letterhead(doc_type: str) -> DocumentLetterhead:
    """Letterhead with document-specific title for voucher PDFs."""
    base = get_company_letterhead()
    return DocumentLetterhead(
        name=base.name,
        address_line1=base.address_line1,
        address_line2=base.address_line2,
        report_basis=base.report_basis,
        timezone_name=base.timezone_name,
        document_title=DOCUMENT_TITLES.get(doc_type, doc_type.replace("_", " ").title()),
    )


def letterhead_meta_dict() -> dict[str, Any]:
    """Serialize letterhead for report API meta blocks."""
    head = get_company_letterhead()
    return {
        "company_name": head.name,
        "company_address_lines": head.address_lines(),
        "report_basis": head.report_basis,
        "footer_timestamp": head.footer_timestamp(),
    }
