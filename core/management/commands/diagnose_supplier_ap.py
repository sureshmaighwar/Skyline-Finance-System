"""Report supplier AP subledger health vs banner reconciliation."""

from __future__ import annotations

from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db.models import Q

from core.accounting_docs_services import (
    _bill_amount_to_egp,
    calc_supplier_open_balance,
    supplier_import_coverage,
    suppliers_dashboard_summary,
    _currency_rates_map,
    _supplier_open_balances_reconciliation_egp,
)
from core.fx_services import amount_to_egp, document_rate_to_egp
from core.models import Bill, BillPaymentLine, Expense, Supplier


class Command(BaseCommand):
    help = "Diagnose supplier AP: bill counts, surplus import credits, top balances, banner reconciliation."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--supplier",
            type=str,
            default="",
            help="Filter to one supplier by display name substring (e.g. Elgaafary).",
        )

    def handle(self, *args, **options) -> None:
        supplier_filter = (options.get("supplier") or "").strip()
        supplier_qs = Supplier.objects.filter(is_active=True)
        if supplier_filter:
            supplier_qs = supplier_qs.filter(display_name__icontains=supplier_filter)
            if not supplier_qs.exists():
                self.stdout.write(self.style.ERROR(f"No supplier matching '{supplier_filter}'."))
                return

        paid_with_balance = Bill.objects.filter(status=Bill.STATUS_PAID).exclude(balance_due=0).count()
        qb_bill_count = Bill.objects.filter(bill_no__startswith="QB-").count()
        self.stdout.write(f"QuickBooks-tagged bills (QB-* bill_no): {qb_bill_count}")
        if paid_with_balance:
            self.stdout.write(
                self.style.WARNING(
                    f"Bills marked PAID but balance_due != 0: {paid_with_balance} "
                    "(breaks banner overdue/open counts - repair bill status/balance)."
                )
            )

        positive_bills = Bill.objects.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
        ).count()
        negative_bills = Bill.objects.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__lt=0,
        ).count()
        surplus_credits = Bill.objects.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__lt=0,
        ).filter(
            Q(bill_no__endswith="-CR") | Q(memo__icontains="(vendor credit)"),
        ).count()

        self.stdout.write(f"Open bills (balance_due > 0): {positive_bills}")
        self.stdout.write(f"Vendor credits (balance_due < 0): {negative_bills}")
        self.stdout.write(f"Likely import surplus credits (-CR / vendor credit memo): {surplus_credits}")
        if qb_bill_count > 0 and positive_bills < qb_bill_count // 2:
            self.stdout.write(
                self.style.WARNING(
                    "Many QB-tagged bills exist but few are open - partial import or idempotency collisions "
                    "may have skipped rows. Re-import Transaction List once (auto-purge on commit) after "
                    "reset_qb_supplier_data --confirm."
                )
            )

        rates = _currency_rates_map()
        open_positive = (
            Bill.objects.filter(
                status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
                balance_due__gt=0,
            )
            .select_related("supplier", "currency")
            .order_by("-balance_due")[:10]
        )
        self.stdout.write("\nTop open bills (native balance_due):")
        for bill in open_positive:
            supplier_name = bill.supplier.display_name if bill.supplier_id else "?"
            code = bill.currency.code if bill.currency_id else "EGP"
            egp = _bill_amount_to_egp(bill.balance_due, bill, rates_by_code=rates)
            self.stdout.write(
                f"  {bill.bill_no or bill.id} | {supplier_name} | {bill.balance_due} {code} ({egp} EGP)"
            )

        if supplier_filter:
            for supplier in supplier_qs.select_related("currency"):
                coverage = supplier_import_coverage(supplier.id)
                qb_expenses = Expense.objects.filter(supplier_id=supplier.id, memo__startswith="[QB:").count()
                self.stdout.write(f"\nSupplier: {supplier.display_name} (id={supplier.id})")
                self.stdout.write(f"  Open balance: {calc_supplier_open_balance(supplier.id)}")
                self.stdout.write(
                    f"  QB import coverage: bills={coverage['qb_bills']} "
                    f"payments={coverage['qb_payments']} expenses={coverage['qb_expenses']} "
                    f"total={coverage['qb_total']}"
                )
                self.stdout.write(f"  Expenses with [QB: memo tag: {qb_expenses}")

        row_total_egp = Decimal("0")
        supplier_rows: list[tuple[str, Decimal, Decimal]] = []
        balance_qs = Supplier.objects.filter(is_active=True).select_related("currency")
        if supplier_filter:
            balance_qs = supplier_qs

        for supplier in balance_qs:
            balance = calc_supplier_open_balance(supplier.id)
            if balance == 0:
                continue
            code = supplier.currency.code if supplier.currency_id else "EGP"
            rate = document_rate_to_egp(code, None, rates_by_code=rates)
            egp = amount_to_egp(balance, code, rate)
            row_total_egp += egp
            supplier_rows.append((supplier.display_name, balance, egp))

        supplier_rows.sort(key=lambda row: abs(row[2]), reverse=True)
        scope_label = f"matching '{supplier_filter}'" if supplier_filter else "all active suppliers"
        self.stdout.write(f"\nTop suppliers by |open balance| (EGP) - {scope_label}:")
        if not supplier_rows:
            self.stdout.write("  (none with non-zero open balance)")
        for name, balance, egp in supplier_rows[:20]:
            self.stdout.write(f"  {name}: {balance} ({egp} EGP)")

        credit_bills = (
            Bill.objects.filter(status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL], balance_due__lt=0)
            .select_related("supplier", "currency")
            .order_by("balance_due")[:20]
        )
        self.stdout.write("\nLargest vendor credit bills (native balance_due):")
        for bill in credit_bills:
            supplier_name = bill.supplier.display_name if bill.supplier_id else "?"
            code = bill.currency.code if bill.currency_id else "EGP"
            self.stdout.write(f"  {bill.bill_no or bill.id} | {supplier_name} | {bill.balance_due} {code}")

        summary = suppliers_dashboard_summary()
        recon = summary.get("reconciliation") or {}
        net_ap = Decimal(str(recon.get("supplier_open_balances_egp") or "0"))
        unpaid = summary.get("unpaid") or {}
        overdue = unpaid.get("overdue") or {}
        open_bills = unpaid.get("open_bills") or {}
        self.stdout.write("\nBanner reconciliation (company-wide):")
        self.stdout.write(f"  Net AP (EGP): {net_ap}")
        self.stdout.write(f"  Bills owed (EGP): {recon.get('bills_owed_egp')}")
        self.stdout.write(f"  Vendor credits (EGP): {recon.get('vendor_credits_egp')}")
        self.stdout.write(
            f"  Unpaid: {overdue.get('count', 0)} overdue · {open_bills.get('count', 0)} open bills"
        )
        self.stdout.write(
            f"  Paid last 30 days: {summary.get('paid_last_30', {}).get('count', 0)} "
            f"transactions ({summary.get('paid_last_30', {}).get('egp_total', '0')} EGP)"
        )
        paid = summary.get("paid_last_30") or {}
        if paid.get("by_currency"):
            self.stdout.write(f"    By currency: {paid.get('by_currency')}")
        from datetime import date, timedelta

        cutoff = date.today() - timedelta(days=30)
        from core.models import BillPayment, BillPaymentLine, Expense
        from core.accounting_docs_services import _aggregate_bill_payments_to_egp, _aggregate_payment_lines_to_egp

        payment_ids = (
            BillPaymentLine.objects.filter(bill_payment__payment_date__gte=cutoff)
            .values_list("bill_payment_id", flat=True)
            .distinct()
        )
        payments_qs = BillPayment.objects.filter(pk__in=payment_ids, payment_date__gte=cutoff)
        pay_doc_block = _aggregate_bill_payments_to_egp(payments_qs)
        line_block = _aggregate_payment_lines_to_egp(
            BillPaymentLine.objects.filter(bill_payment__payment_date__gte=cutoff),
            count_lines=True,
        )
        expense_count = Expense.objects.filter(
            payment_date__gte=cutoff, supplier_id__isnull=False
        ).count()

        self.stdout.write(f"    Window start: {cutoff.isoformat()}")
        self.stdout.write(
            f"    Paid banner uses: {pay_doc_block.get('count')} payments "
            f"(lines would count {line_block.get('count')}; expenses excluded: {expense_count})"
        )
        self.stdout.write("    Recent bill payments (banner basis):")
        for payment in payments_qs.select_related("currency").order_by("payment_date")[:20]:
            self.stdout.write(
                f"      {payment.payment_date} | {payment.total_amount} "
                f"{payment.currency.code if payment.currency_id else 'EGP'} | payment #{payment.id}"
            )
        self.stdout.write("    Recent supplier expenses (NOT in paid banner):")
        for expense in (
            Expense.objects.filter(payment_date__gte=cutoff, supplier_id__isnull=False)
            .select_related("supplier", "currency")
            .order_by("payment_date")[:20]
        ):
            self.stdout.write(
                f"      {expense.payment_date} | {expense.supplier.display_name} | "
                f"{expense.total} {expense.currency.code if expense.currency_id else 'EGP'}"
            )

        compare_egp = _quantize(row_total_egp)
        if not supplier_filter:
            banner_row_sum = _supplier_open_balances_reconciliation_egp(rates=rates)
            self.stdout.write(f"  Sum of supplier list open balances (EGP): {compare_egp}")
            delta = _quantize(net_ap - banner_row_sum)
            if delta != 0:
                self.stdout.write(self.style.WARNING(f"  Delta (banner net - list sum): {delta}"))
            else:
                self.stdout.write(self.style.SUCCESS("  List open balances match banner Net AP."))
        else:
            self.stdout.write(
                f"  Filtered supplier open balance sum (EGP): {compare_egp} "
                "(company banner above is not filtered - compare per-supplier only)."
            )

        if summary.get("import_surplus_warning"):
            self.stdout.write(
                self.style.WARNING(
                    "High vendor credit count with zero bills owed - likely import surplus -CR credits.\n"
                    "  Preferred fix: reset + import Transaction List BEFORE GL (see DOCS/guides/BULK-IMPORT.md).\n"
                    "  If using repair_import_surplus_credits --confirm, re-import Transaction List immediately after."
                )
            )
        elif surplus_credits > 50 and positive_bills == 0:
            self.stdout.write(
                self.style.WARNING(
                    f"Found {surplus_credits} surplus-style credits with no open bills.\n"
                    "  Re-import Transaction List by Supplier before running repair_import_surplus_credits."
                )
            )
        elif (positive_bills + negative_bills) < 8 and positive_bills > 0:
            self.stdout.write(
                self.style.WARNING(
                    "Open bill count is low vs typical QuickBooks imports - "
                    "run reset_qb_supplier_data --confirm then a single Transaction List import."
                )
            )

        if payment_count := (
            BillPaymentLine.objects.filter(
                bill_payment__memo__icontains="QuickBooks import",
                bill__bill_no__startswith="QB-",
            )
            .values("bill_payment_id")
            .distinct()
            .count()
        ):
            open_ratio = positive_bills / max(qb_bill_count, 1)
            if qb_bill_count > 20 and open_ratio < 0.1 and not supplier_filter:
                self.stdout.write(
                    self.style.WARNING(
                        f"Many QB bills ({qb_bill_count}) but only {positive_bills} open - "
                        f"{payment_count} import payment lines exist. "
                        "Run diagnose_supplier_import --supplier-id N for vendors with payment skips."
                    )
                )


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))
