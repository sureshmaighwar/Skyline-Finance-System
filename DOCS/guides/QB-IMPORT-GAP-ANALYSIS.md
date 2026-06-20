# QuickBooks import gap analysis

Maps import paths to required behavior after the Phase A–D rebuild. Use with [QB-SOURCE-OF-TRUTH.md](QB-SOURCE-OF-TRUTH.md).

## Import paths

| Path | Module | Writes | Banner impact | COA balances |
|------|--------|--------|---------------|--------------|
| UI / CLI Account List | `chart_of_accounts.py` | COA upsert, `starting_balance` | None | Reference only |
| UI Suppliers master | `suppliers.py` (`import_balances=False`) | Supplier rows | None (no opening bills) | None |
| GL 13 files (pipeline) | `account_history.py` + `gl_transaction_router.py` | Register, bills, payments, expenses | **Yes** (open bills) | None (`update_coa_balances=False`) |
| AP backfill | `gl_backfill.py` | Missing bills/payments | **Yes** | None |
| Banner repair | `restore_open_bills_from_unpaid_xls` | Ground-truth EGP bills | **Yes** | None |
| Reference sync | `sync_reference_balances` | `reported_open_balance` on suppliers | **No** (display only) | Reference column |
| COA reconcile | `reconcile_coa_bank_balances` | `affects_balance` freeze | None | Live bank balance |
| Projects xlsx | `projects.py` / `import_projects_xlsx` | Project master | None | None |
| Project links | `backfill_project_links` | Register metadata, GL index | None | None |
| Transaction List by Supplier | `supplier_transactions.py` | AP documents | **Yes** — conflicts with GL | None |

## Gaps closed in Phase A–D

| Gap | Fix |
|-----|-----|
| Validate crashes on Arabic vendor names | `core/console_safe.py` + safe stdout in `validate_gl_supplier_ap` |
| Validate failure treated as import rollback | Pipeline catches validate errors; data retained |
| COA count explosion on repeat master import | `verify_coa_count_guard()` (max 450) |
| Projects UI preview/commit only 50 rows | `projects.preview_rows` returns full `parsed_rows` |
| Interrupted GL re-import | `migration_checkpoint.py` + resume in `import_gl_files` |
| No unified CLI | `manage.py qb_migration` + `live-qb-migration.sh` repair/assess |

## Remaining risks

- Full `commit_rows` for one GL file is still one DB transaction per file (checkpoint resumes files, not rows).
- `route_gl_row` document creation shares the file-level atomic scope in `account_history.commit_rows`.
- Fuzzy vendor matching may still drift GL simulator vs DB; use Unpaid Bills.xls for banner ground truth.

## Forbidden combinations

- Transaction List xlsx + full GL without wipe
- Re-import Account List after GL complete
- `sync_reference_balances` before GL completes
