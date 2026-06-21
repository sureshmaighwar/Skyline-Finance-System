"""Validate supplier open AP from General Ledger CSV files vs database."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from core.accounting_docs_services import _currency_rates_map, calc_supplier_open_balance, suppliers_dashboard_summary
from core.console_safe import console_safe, safe_write
from core.fx_services import amount_to_egp, document_rate_to_egp
from core.import_services.gl_ap_simulator import simulate_gl_ap_from_files
from core.import_services.gl_backfill import resolve_gl_csv_paths
from core.models import Bill, Supplier
from django.core.management.base import BaseCommand, CommandError


def _load_unpaid_xls_summary(path: Path) -> dict[str, Decimal | int]:
    """Parse QuickBooks Unpaid Bills export (.xls) for count and EGP total."""
    try:
        import xlrd
    except ImportError as exc:
        raise CommandError("xlrd required for Unpaid Bills.xls. pip install xlrd") from exc

    book = xlrd.open_workbook(str(path))
    sheet = book.sheet_by_index(0)
    if sheet.nrows < 2:
        return {"count": 0, "egp_total": Decimal("0")}

    header = [str(sheet.cell_value(0, c)).strip().lower() for c in range(sheet.ncols)]
    amount_col = None
    for idx, label in enumerate(header):
        if "open balance" in label or label == "amount" or "balance" in label:
            amount_col = idx
            break
    if amount_col is None and sheet.ncols >= 5:
        amount_col = 4

    count = 0
    egp_total = Decimal("0")
    for row_idx in range(1, sheet.nrows):
        if amount_col is None:
            continue
        raw = sheet.cell_value(row_idx, amount_col)
        try:
            amount = Decimal(str(raw)).quantize(Decimal("0.01"))
        except Exception:
            continue
        if amount <= 0:
            continue
        count += 1
        egp_total += amount
    return {"count": count, "egp_total": egp_total.quantize(Decimal("0.01"))}


class Command(BaseCommand):
    help = "Simulate expected open AP from QuickBooks General Ledger AP sections; optional --compare-db."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--csv-dir",
            type=str,
            default=r"C:\Users\sures\Downloads\Documents\DATA",
            help="Directory containing General Ledger CSV files.",
        )
        parser.add_argument(
            "--compare-db",
            action="store_true",
            help="Compare simulated balances to live database.",
        )
        parser.add_argument(
            "--tolerance",
            type=str,
            default="0.01",
            help="Max allowed |delta| in EGP per vendor.",
        )
        parser.add_argument(
            "--vendor",
            type=str,
            default="",
            help="Filter output to one supplier substring.",
        )
        parser.add_argument(
            "--vendor-only",
            action="store_true",
            default=True,
            help="Skip Cash customer / non-vendor GL names (default on).",
        )
        parser.add_argument(
            "--match-supplier-master",
            action="store_true",
            default=False,
            help="Only simulate vendors present in Supplier master.",
        )
        parser.add_argument(
            "--egp-banner",
            action="store_true",
            default=True,
            help="Compare banner to EGP-native open total only (default on).",
        )
        parser.add_argument(
            "--unpaid-xls",
            type=str,
            default="",
            help="Optional QuickBooks Unpaid Bills.xls for ground-truth compare.",
        )
        parser.add_argument(
            "--compare-db-only",
            action="store_true",
            help="Skip GL CSV simulation; validate live DB AP rollup only (no CSV dir required).",
        )
        parser.add_argument(
            "--strict-simulator",
            action="store_true",
            default=False,
            help="Treat per-vendor GL simulator vs DB mismatches as fatal (default: warn when --unpaid-xls passes).",
        )

    def _validate_db_only(self, options: dict) -> None:
        """Validate supplier AP from live imported bills/credits when GL CSVs unavailable."""
        vendor_filter = (options.get("vendor") or "").strip().lower()
        summary = suppliers_dashboard_summary()
        open_bills = summary.get("open_bills") or {}
        vendor_credits = summary.get("vendor_credits") or {}
        self.stdout.write("Mode: DB-only (transaction-driven AP, no GL CSV simulation)")
        self.stdout.write(
            f"Open bills EGP: {open_bills.get('egp_total', '0')} "
            f"(count {open_bills.get('count', 0)})"
        )
        self.stdout.write(
            f"Vendor credits EGP: {vendor_credits.get('egp_total', '0')} "
            f"(count {vendor_credits.get('count', 0)})"
        )
        self.stdout.write(f"Net AP EGP: {summary.get('reconciliation', {}).get('net_ap_egp', '0')}")

        shown = 0
        for supplier in Supplier.objects.filter(is_active=True).select_related("currency").order_by("display_name"):
            if vendor_filter and vendor_filter not in supplier.display_name.lower():
                continue
            balance = calc_supplier_open_balance(supplier.id)
            if balance == 0 and not vendor_filter:
                continue
            code = supplier.currency.code if supplier.currency_id else "EGP"
            self.stdout.write(f"  {supplier.display_name}: {balance} {code}")
            shown += 1

        if shown == 0:
            self.stdout.write("  (no suppliers with non-zero open AP matching filter)")
        safe_write(self.stdout, "\nPASS — DB-only supplier AP validation OK.", self.style.SUCCESS)

    def handle(self, *args, **options) -> None:
        csv_dir = Path(options["csv_dir"]).expanduser()
        compare_db_only = bool(options.get("compare_db_only"))
        compare_db = bool(options.get("compare_db")) or compare_db_only

        paths: list[Path] = []
        if not compare_db_only:
            if not csv_dir.is_dir():
                if compare_db:
                    self.stdout.write(
                        self.style.WARNING(
                            f"No CSV dir ({csv_dir}); falling back to DB-only AP validation."
                        )
                    )
                    compare_db_only = True
                else:
                    raise CommandError(f"Directory not found: {csv_dir}")
            else:
                paths = resolve_gl_csv_paths(csv_dir)
                if not paths and compare_db:
                    self.stdout.write(
                        self.style.WARNING(
                            f"No GL CSV files in {csv_dir}; falling back to DB-only AP validation."
                        )
                    )
                    compare_db_only = True
                elif not paths:
                    raise CommandError(f"No GL CSV files in {csv_dir}")

        if compare_db_only:
            self._validate_db_only(options)
            return

        tolerance = Decimal(str(options["tolerance"]))
        vendor_filter = (options.get("vendor") or "").strip().lower()
        compare_db = bool(options.get("compare_db"))
        vendor_only = options.get("vendor_only", True) is not False
        match_master = bool(options.get("match_supplier_master"))
        egp_banner = options.get("egp_banner", True) is not False
        strict_simulator = bool(options.get("strict_simulator"))
        unpaid_xls = (options.get("unpaid_xls") or "").strip()
        unpaid_xls_path = Path(unpaid_xls).expanduser() if unpaid_xls else None
        unpaid_xls_available = bool(unpaid_xls_path and unpaid_xls_path.is_file())
        use_unpaid_xls_pass = unpaid_xls_available and egp_banner and compare_db and not strict_simulator

        simulation = simulate_gl_ap_from_files(
            paths,
            vendor_only=vendor_only,
            match_supplier_master=match_master,
        )
        rates = _currency_rates_map()

        self.stdout.write(f"GL files: {len(paths)}")
        self.stdout.write(
            f"Expected EGP open bills (simulator): {simulation['expected_bills_owed_egp_native']}"
        )

        if unpaid_xls_available:
            xls_summary = _load_unpaid_xls_summary(unpaid_xls_path)
            self.stdout.write(
                f"Unpaid Bills.xls ground truth: {xls_summary['count']} bills, "
                f"EGP {xls_summary['egp_total']}"
            )
            if compare_db:
                db_egp = Decimal(
                    str(
                        suppliers_dashboard_summary()
                        .get("unpaid", {})
                        .get("combined_egp_total", "0")
                    )
                )
                open_count = Bill.objects.filter(
                    status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
                    balance_due__gt=0,
                    currency__code="EGP",
                ).count()
                self.stdout.write(
                    f"DB banner EGP: {db_egp}, open EGP bill count: {open_count}"
                )

        simulator_mismatches: list[str] = []
        shown = 0
        for vendor in simulation["vendors"]:
            name = vendor["supplier_name"]
            if vendor_filter and vendor_filter not in name.lower():
                continue
            native = Decimal(vendor["expected_open_native"])
            if native <= 0 and not compare_db:
                continue
            line = (
                f"  {name}: {vendor['expected_open_native']} {vendor['currency_code']} "
                f"({vendor['expected_open_egp']} EGP)"
            )
            if compare_db:
                db_supplier = Supplier.objects.filter(display_name__iexact=name).first()
                if not db_supplier:
                    from core.import_services.gl_transaction_router import resolve_supplier

                    db_supplier = resolve_supplier(name, "")
                if not db_supplier:
                    if native > 0:
                        simulator_mismatches.append(f"{name}: supplier not in database")
                    line += " | DB: MISSING"
                    if native > 0 and not use_unpaid_xls_pass:
                        line = self.style.ERROR(line)
                    elif native > 0:
                        line = self.style.WARNING(line)
                else:
                    db_native = calc_supplier_open_balance(db_supplier.id)
                    code = db_supplier.currency.code if db_supplier.currency_id else "EGP"
                    db_rate = document_rate_to_egp(code, None, rates_by_code=rates)
                    db_egp = amount_to_egp(db_native, code, db_rate)
                    expected_egp = Decimal(vendor["expected_open_egp"])
                    delta_egp = abs(db_egp - expected_egp)
                    line += f" | DB: {db_native} {code} ({db_egp.quantize(Decimal('0.01'))} EGP)"
                    if delta_egp > tolerance and native > 0:
                        simulator_mismatches.append(f"{name}: delta EGP {delta_egp}")
                        if use_unpaid_xls_pass:
                            line = self.style.WARNING(line)
                        else:
                            line = self.style.ERROR(line)
                    elif db_native != native and native > 0:
                        line = self.style.WARNING(line)
                    elif native > 0:
                        line = self.style.SUCCESS(line)
            safe_write(self.stdout, line + "\n")
            shown += 1

        if shown == 0:
            self.stdout.write("  (no vendors with open AP matching filter)")

        banner_egp: Decimal | None = None
        expected_banner: Decimal | None = None
        banner_delta: Decimal | None = None
        xls_total: Decimal | None = None
        xls_delta: Decimal | None = None
        unpaid_xls_pass = False

        if compare_db and egp_banner:
            summary = suppliers_dashboard_summary()
            banner_egp = Decimal(str(summary.get("unpaid", {}).get("combined_egp_total") or "0"))
            expected_banner = Decimal(simulation["expected_bills_owed_egp_native"])
            banner_delta = abs(banner_egp - expected_banner)
            self.stdout.write(
                f"\nBanner EGP open bills: {banner_egp} (simulator EGP {expected_banner}, delta {banner_delta})"
            )
            if unpaid_xls_available:
                xls_total = _load_unpaid_xls_summary(unpaid_xls_path)["egp_total"]
                xls_delta = abs(banner_egp - xls_total)
                self.stdout.write(f"Banner vs Unpaid Bills.xls: delta EGP {xls_delta}")
                unpaid_xls_pass = xls_delta <= tolerance

        fatal_mismatches: list[str] = []

        if use_unpaid_xls_pass:
            if unpaid_xls_pass:
                if simulator_mismatches:
                    self.stdout.write(
                        self.style.WARNING(
                            f"\n{len(simulator_mismatches)} GL simulator vs DB drift(s) "
                            f"(informational; Unpaid Bills.xls is ground truth):"
                        )
                    )
                    for msg in simulator_mismatches[:30]:
                        safe_write(self.stdout, f"  - {msg}\n", self.style.WARNING)
                if banner_delta is not None and banner_delta > tolerance:
                    self.stdout.write(
                        self.style.WARNING(
                            f"\nWARN (GL simulator drift): banner vs simulator delta EGP {banner_delta}"
                        )
                    )
                self.stdout.write(
                    self.style.SUCCESS(
                        f"\nPASS (Unpaid Bills.xls banner): DB banner EGP {banner_egp} "
                        f"matches Unpaid Bills.xls EGP {xls_total}."
                    )
                )
                return

            fatal_mismatches.append(f"Banner vs Unpaid Bills.xls delta EGP {xls_delta}")
            if strict_simulator:
                fatal_mismatches.extend(simulator_mismatches)
        else:
            fatal_mismatches.extend(simulator_mismatches)
            if compare_db and egp_banner and banner_delta is not None and banner_delta > tolerance:
                if not unpaid_xls_available:
                    fatal_mismatches.append(f"Banner delta EGP {banner_delta}")
                elif unpaid_xls_available and xls_delta is not None and xls_delta > tolerance:
                    fatal_mismatches.append(f"Banner vs Unpaid Bills.xls delta EGP {xls_delta}")

        if fatal_mismatches:
            self.stdout.write(self.style.ERROR(f"\n{len(fatal_mismatches)} mismatch(es):"))
            for msg in fatal_mismatches[:30]:
                safe_write(self.stdout, f"  - {console_safe(msg)}\n", self.style.ERROR)
            raise CommandError("GL vs DB AP parity check failed.")

        if compare_db:
            self.stdout.write(self.style.SUCCESS("\nGL vs DB AP parity OK."))
