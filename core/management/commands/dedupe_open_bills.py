"""Close duplicate open bills sharing supplier + bill_date + balance_due."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from core.bill_dedup_services import apply_open_bill_dedup, plan_open_bill_dedup, supplier_open_ap_diagnostic
from core.import_services.gl_transaction_router import resolve_supplier


class Command(BaseCommand):
    help = "Dedupe open bills by (supplier, bill_date, balance_due). Dry-run unless --confirm."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply dedupe (zero balance + PAID on duplicates).",
        )
        parser.add_argument(
            "--egp-only",
            action="store_true",
            help="Only dedupe EGP-currency suppliers.",
        )
        parser.add_argument(
            "--diagnose-supplier",
            type=str,
            default="up scale",
            help="Print open-AP diagnostic for supplier name (default: up scale).",
        )

    def handle(self, *args, **options) -> None:
        confirm = options["confirm"]
        egp_only = options["egp_only"]
        diagnose_name = (options.get("diagnose_supplier") or "").strip()

        if diagnose_name:
            diag = supplier_open_ap_diagnostic(supplier_name=diagnose_name)
            self.stdout.write(f"\nDiagnostic: {diagnose_name}")
            if not diag.get("found"):
                resolved = resolve_supplier(diagnose_name, "")
                if resolved:
                    diag = supplier_open_ap_diagnostic(supplier_name=resolved.display_name)
            if diag.get("found"):
                self.stdout.write(
                    f"  Supplier #{diag['supplier_id']} {diag['supplier_name']} ({diag['currency']})"
                )
                self.stdout.write(
                    f"  Bills: {diag['all_bills']} total, {diag['paid_bills']} paid, "
                    f"{diag['gl_tagged_bills']} GL-tagged"
                )
                self.stdout.write(
                    f"  Open: {diag['open_bill_count']} bills, total {diag['open_balance_total']} "
                    f"{diag['currency']}"
                )
                self.stdout.write(f"  Duplicate open groups: {diag['duplicate_open_groups']}")
                for row in diag.get("open_bills") or []:
                    flags = []
                    if row.get("has_gl_fingerprint"):
                        flags.append("GL")
                    if row.get("has_payments"):
                        flags.append("paid-lines")
                    flag_text = f" [{', '.join(flags)}]" if flags else ""
                    self.stdout.write(
                        f"    #{row['id']} {row['bill_no'] or '-'} "
                        f"{row['bill_date']} {row['balance_due']}{flag_text}"
                    )
            else:
                self.stdout.write(self.style.WARNING(f"  Supplier not found for '{diagnose_name}'"))

        actions = plan_open_bill_dedup(egp_only=egp_only)
        scope = "EGP suppliers only" if egp_only else "all currencies"
        self.stdout.write(f"\nDuplicate open bill plan ({scope}): {len(actions)} bill(s) to close")

        by_supplier: dict[str, int] = {}
        total_balance = 0
        for action in actions:
            by_supplier[action.supplier_name] = by_supplier.get(action.supplier_name, 0) + 1
            self.stdout.write(
                f"  CLOSE #{action.closed_id} -> keep #{action.keeper_id} | "
                f"{action.supplier_name} | {action.bill_date} | {action.balance_due}"
            )
            try:
                total_balance += float(action.balance_due)
            except ValueError:
                pass

        if by_supplier:
            self.stdout.write("\nBy supplier:")
            for name, count in sorted(by_supplier.items(), key=lambda item: (-item[1], item[0])):
                self.stdout.write(f"  {name}: {count} duplicate(s)")

        if not confirm:
            self.stdout.write(self.style.WARNING("\nDry-run only. Pass --confirm to apply."))
            return

        result = apply_open_bill_dedup(egp_only=egp_only)
        self.stdout.write(
            self.style.SUCCESS(
                f"\nClosed {result['bills_closed']} duplicate bill(s) "
                f"(skipped {result['skipped']})."
            )
        )

        if diagnose_name:
            diag_after = supplier_open_ap_diagnostic(supplier_name=diagnose_name)
            if diag_after.get("found"):
                self.stdout.write(
                    f"After dedupe — {diag_after['supplier_name']}: "
                    f"{diag_after['open_bill_count']} open, "
                    f"total {diag_after['open_balance_total']} {diag_after['currency']}"
                )
