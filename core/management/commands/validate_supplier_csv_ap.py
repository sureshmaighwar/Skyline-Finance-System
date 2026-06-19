"""Validate supplier Transaction List CSV expected open AP vs database."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.accounting_docs_services import _currency_rates_map, calc_supplier_open_balance, suppliers_dashboard_summary
from core.fx_services import amount_to_egp, document_rate_to_egp
from core.import_services.csv_ap_simulator import simulate_supplier_ap_from_rows
from core.import_services.supplier_transactions import load_supplier_report_rows, preview_rows, suggested_mapping
from core.models import Supplier


class Command(BaseCommand):
    help = (
        "Simulate expected open AP per vendor from QuickBooks Transaction List CSV; "
        "optional --compare-db fails when DB deltas exceed tolerance."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--csv", type=str, required=True, help="Path to Transaction List by Supplier CSV.")
        parser.add_argument(
            "--compare-db",
            action="store_true",
            help="Compare simulated open balances to live database (exit 1 on mismatch).",
        )
        parser.add_argument(
            "--tolerance",
            type=str,
            default="0.01",
            help="Max allowed |delta| in EGP per vendor (default 0.01).",
        )
        parser.add_argument(
            "--supplier",
            type=str,
            default="",
            help="Filter output to one supplier name substring.",
        )

    def handle(self, *args, **options) -> None:
        csv_path = Path(options["csv"]).expanduser()
        if not csv_path.is_file():
            raise CommandError(f"CSV not found: {csv_path}")

        tolerance = Decimal(str(options["tolerance"]))
        supplier_filter = (options.get("supplier") or "").strip().lower()
        compare_db = bool(options.get("compare_db"))

        file_bytes = csv_path.read_bytes()
        headers, rows = load_supplier_report_rows(file_bytes)
        mapping = suggested_mapping(headers)
        preview = preview_rows(rows, headers, mapping, {"create_linked_documents": True})
        parsed_rows = preview.get("parsed_rows") or []

        for row in parsed_rows:
            supplier = None
            sid = row.get("supplier_id")
            if sid:
                supplier = Supplier.objects.filter(pk=sid).select_related("currency").first()
            if supplier and supplier.currency_id:
                row["currency_code"] = supplier.currency.code

        simulation = simulate_supplier_ap_from_rows(parsed_rows)
        rates = _currency_rates_map()

        self.stdout.write(f"CSV: {csv_path.name}")
        self.stdout.write(
            "Parity target: QuickBooks Vendor Center open balance per supplier "
            "(CSV footer totals are net transaction sums, not open AP)."
        )
        self.stdout.write(f"Expected bills owed (banner target EGP): {simulation['expected_bills_owed_egp']}")
        self.stdout.write(
            f"Simulated deferred-then-applied payments: {simulation['payments_deferred_applied']}; "
            f"true orphan payments: {simulation['unapplied_orphan_count']}"
        )

        mismatches: list[str] = []
        open_vendors = 0
        shown = 0
        for vendor in simulation["vendors"]:
            name = vendor["supplier_name"]
            if supplier_filter and supplier_filter not in name.lower():
                continue
            native = Decimal(vendor["expected_open_native"])
            if native > 0:
                open_vendors += 1
            if native <= 0 and vendor["unapplied_orphan_count"] == 0 and not compare_db:
                continue

            line = (
                f"  {name}: {vendor['expected_open_native']} {vendor['currency_code']} "
                f"({vendor['expected_open_egp']} EGP)"
            )
            if vendor["unapplied_orphan_count"]:
                line += f" | orphans={vendor['unapplied_orphan_count']}"

            if compare_db:
                db_supplier = Supplier.objects.filter(display_name__iexact=name).first()
                if not db_supplier:
                    db_supplier = Supplier.objects.filter(display_name__icontains=name).first()
                if not db_supplier:
                    mismatches.append(f"{name}: supplier not in database")
                    line += " | DB: MISSING"
                else:
                    db_native = calc_supplier_open_balance(db_supplier.id)
                    code = db_supplier.currency.code if db_supplier.currency_id else "EGP"
                    db_rate = document_rate_to_egp(code, None, rates_by_code=rates)
                    db_egp = amount_to_egp(db_native, code, db_rate)
                    expected_egp = Decimal(vendor["expected_open_egp"])
                    delta_egp = abs(db_egp - expected_egp)
                    line += f" | DB: {db_native} {code} ({_quantize(db_egp)} EGP)"
                    if delta_egp > tolerance:
                        mismatches.append(
                            f"{name}: delta EGP {delta_egp} (expected {expected_egp}, db {_quantize(db_egp)})"
                        )
                        line = self.style.ERROR(line)
                    elif db_native != native:
                        line = self.style.WARNING(line)
                    else:
                        line = self.style.SUCCESS(line)

            self.stdout.write(line)
            shown += 1

        if shown == 0:
            self.stdout.write("  (no vendors with open AP or orphans matching filter)")
        else:
            self.stdout.write(f"  ({open_vendors} vendor(s) with simulated open AP > 0)")

        if compare_db:
            summary = suppliers_dashboard_summary()
            banner_egp = Decimal(str(summary.get("unpaid", {}).get("combined_egp_total") or "0"))
            expected_banner = Decimal(simulation["expected_bills_owed_egp"])
            banner_delta = abs(banner_egp - expected_banner)
            self.stdout.write(
                f"\nBanner bills owed EGP: {banner_egp} (expected {expected_banner}, delta {banner_delta})"
            )
            if banner_delta > tolerance:
                mismatches.append(f"Banner delta EGP {banner_delta}")

        if mismatches:
            self.stdout.write(self.style.ERROR(f"\n{len(mismatches)} mismatch(es):"))
            for msg in mismatches[:30]:
                self.stdout.write(self.style.ERROR(f"  - {msg}"))
            raise CommandError("CSV vs DB AP parity check failed.")

        if compare_db:
            self.stdout.write(self.style.SUCCESS("\nCSV vs DB AP parity OK."))


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))
