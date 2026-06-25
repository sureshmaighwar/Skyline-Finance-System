# Commands runbook (Finance)

Short, sequence-based log of commands used on this codebase.

[001] `pip install -r requirements.txt` ? Install Python dependencies for the Django API.

[002] `cd frontend && npm install` ? Install React/Vite frontend dependencies.

[003] `cd frontend && npm run build` ? Production build; output goes to `frontend/build/` for Whitenoise/collectstatic.

[004] `python manage.py migrate` ? Apply migrations (creates `core_currency` and `core_detailedtransactionlog` only).

[005] `python manage.py skyline_seed_egp` ? Insert/ensure fixed EGP currency row.

[006] `python manage.py collectstatic --noinput` ? Collect built frontend assets into `staticfiles/` (used by `start.bat` / `start.sh`).

[007] `python manage.py runserver 0.0.0.0:8000` ? Run API + served SPA after build/collectstatic.

[008] `cd frontend && npm run dev` ? Vite dev server on port 3000 with `/api` proxied to Django on 8000.

[009] `python manage.py inspectdb` ? Regenerate/refine reflected models against the real PostgreSQL schema (do not alter legacy tables).

[010] `python manage.py inspectdb reservations users` ? Inspect specific legacy tables when aligning `core/models.py` field names and types.

[011] Open `DOCS/index.html` in a browser ? View the animated documentation portal (local file or static server).

[012] `npx --yes serve DOCS -p 5555` ? Optional: serve the `DOCS` folder over HTTP for markdown + portal preview (run from repo parent or adjust path).

[013] `python -m pip install --upgrade pip` ? Upgrade pip **via the venv interpreter** (use when bare `pip install --upgrade pip` errors on Windows while modifying pip).

[014] `python -c "import django; import psycopg2"` ? Quick sanity check after `pip install -r requirements.txt` (confirms Django + PostgreSQL driver import on the active venv, e.g. Python 3.13 + `psycopg2-binary` wheel).

[015] `python manage.py check` ? Validate Django config and models after aligning `core/models.py` with `real_schema.txt`.

[016] `python manage.py ensure_finance_admin --email <email> --password <password>` ? Create or update a finance-system super-admin backed by `users` + `users_profile`.

[016b] `python manage.py ensure_finance_staff --password <password>` ? Create or update all five finance roles (ceo, admin, accounting_head, accounting_team, receptionist) on production. Optional: `--only ceo`.

[016c] `bash scripts/vps-manual-deploy.sh` ? On VPS: git pull, npm build, collectstatic, restart Gunicorn; set `LIVE_PW=...` to run staff password update in the same pass. See [DEPLOY-CI.md](DEPLOY-CI.md) for GitHub Actions auto-deploy.

[017] `cd frontend && npm run build` ? Rebuild the Django-served SPA after fixing same-origin API base handling.

[018] `python manage.py collectstatic --noinput` ? Refresh collected static assets after the frontend rebuild.

[019] `cd frontend && npm install @tanstack/react-query framer-motion lucide-react zod sonner clsx tailwind-merge @hookform/resolvers` ? Add frontend state, motion, icon, validation, toast, and utility dependencies for the finance UI redesign.

[020] `cd frontend && npm install -D tailwindcss postcss autoprefixer @tailwindcss/vite` ? Add Tailwind CSS tooling and the Vite plugin for the redesigned frontend styling system.

[021] `cd frontend && npm run build` ? Build the redesigned finance frontend and verify the production bundle compiles successfully.

[022] `python manage.py collectstatic --noinput` ? Publish the rebuilt finance frontend assets for Django-served pages.

[019] .venv\Scripts\python.exe manage.py collectstatic --noinput - Refresh collected static assets using the repo virtualenv on Windows.

[023] `.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000` - Restart the local Django dev server on Windows so API checks can run against a live app.

[024] `.venv\Scripts\python.exe manage.py shell -c "from core.models import UserType, User, UsersProfile, Reservation ..."` - Inspect available user types, existing role/profile data, and reservation fields before choosing a safe demo-user type.

[025] `.venv\Scripts\python.exe -` - Run an inline Django ORM script that creates or updates the receptionist, accounting team, and accounting head demo users with a known test password.

[026] `.venv\Scripts\python.exe -` - Run an inline API verification script that logs in all four accounts and calls only the allowed read-only dashboard endpoints with bearer tokens.

[027] `npm run build` ? Attempted frontend build verification after login form fix; shell wrapper on Windows hit a path-quoting parser issue in this workspace.

[028] `npm run build` ? Attempted frontend build verification after dashboard/search/report fixes; the same Windows shell-wrapper parser issue blocked command execution in this workspace.

[029] `.venv\Scripts\python.exe manage.py check` ? Validate Django settings/models while debugging receptionist transaction save failures.

[030] `.venv\Scripts\python.exe manage.py shell -c "from django.db import connection; ... transactions_log ..."` ? Inspect `transactions_log` database columns against the unmanaged Django model.

[031] `.venv\Scripts\python.exe manage.py shell -c "from core.models import TransactionType; ..."` ? List allowed transaction type rows after a `transaction_types_type_check` insert failure.

[032] `.venv\Scripts\python.exe manage.py shell -c "from core import services; ... create_receptionist_transaction ..."` ? Reproduce and verify receptionist payment creation with rollback-safe ORM checks.

[033] `.venv\Scripts\python.exe manage.py check` ? Validate Django settings/models after adding receptionist payment transaction filters.

[034] `.venv\Scripts\python.exe manage.py shell -c "from rest_framework.test import APIRequestFactory; ... MyTransactionsView ..."` ? Smoke test the receptionist payment transactions endpoint with pagination.

[035] `npm run build` ? Attempted frontend build verification for the new receptionist payments page; Windows shell-wrapper path quoting blocked command startup.

[036] `.venv\Scripts\python.exe manage.py shell -c "from rest_framework.test import APIRequestFactory; ... ordering='amount_desc' ..."` ? Smoke test filtered/sorted receptionist payment transactions endpoint.

[037] `.venv\Scripts\python.exe manage.py check` ? Validate Django models/settings after adding payment clearance model and APIs.

[038] `.venv\Scripts\python.exe manage.py migrate` ? Apply `core.0003_payment_clearance` and create only `core_paymentclearance`.

[039] `.venv\Scripts\python.exe manage.py shell -c "from rest_framework.test import APIRequestFactory; ... PaymentClearanceToggleView ..."` ? Rollback-safe smoke test for Team check, Head approve, dropdowns, and totals.

[040] `npm --prefix frontend run build` ? Build the React frontend after clearance workflow dashboard integration.

[041] `.venv\Scripts\python.exe manage.py collectstatic --noinput` ? Collect the rebuilt frontend assets for Django/Whitenoise serving.

[042] `.venv\Scripts\python.exe manage.py check` ? Validate Django config after adding clearance report export endpoint.

[043] `.venv\Scripts\python.exe manage.py shell -c "from rest_framework.test import APIRequestFactory; ... PaymentClearanceExportCsvView ..."` ? Smoke test clearance report preview filters and selected-column CSV export.

[044] `npm --prefix frontend run build` ? Build the frontend after adding Accounting Team report preview/export modal.

[045] `.venv\Scripts\python.exe manage.py collectstatic --noinput` ? Collect rebuilt assets for the report preview/export changes.

[046] `.venv\Scripts\python.exe manage.py shell -c "from rest_framework.test import APIRequestFactory; ... action='uncheck' ..."` ? Rollback-safe smoke test for Team check then uncheck with mandatory reason.

[047] `npm --prefix frontend run build` ? Build the frontend after fixing nested report/uncheck modal stacking.

[048] `.venv\Scripts\python.exe manage.py collectstatic --noinput` ? Collect rebuilt assets for the modal stacking fix.

[049] `python manage.py migrate && python manage.py check && npm --prefix frontend run build` ? Attempt full verification after Head clearance/currency updates; blocked because the active Python environment did not have Django installed.

[050] `npm --prefix "e:\Project's\Sky-Line-Tours\Finance-System\Finance\frontend" run build` ? Build the React frontend after Head approval and currency form updates.

[051] `python -m compileall "e:\Project's\Sky-Line-Tours\Finance-System\Finance\core"` ? Compile backend Python modules for syntax validation without requiring Django imports.

[052] `npm --prefix "e:\Project's\Sky-Line-Tours\Finance-System\Finance\frontend" run build` ? Rebuild frontend after the final Head clearance read-only UI adjustment.

[053] `python -m compileall "e:\Project's\Sky-Line-Tours\Finance-System\Finance\core" && npm --prefix "e:\Project's\Sky-Line-Tours\Finance-System\Finance\frontend" run build` ? Verify backend syntax and frontend build after adding Accounting Head approval filters.

[054] `npm --prefix "e:\Project's\Sky-Line-Tours\Finance-System\Finance\frontend" run build` ? Build frontend after compact search/clear/custom filter drawers were applied across dashboards.

[055] `python -m compileall "e:\Project's\Sky-Line-Tours\Finance-System\Finance\core" && npm --prefix "e:\Project's\Sky-Line-Tours\Finance-System\Finance\frontend" run build` ? Verify audited payment edit/delete/view actions and bulk approval UI.

[056] `python -m compileall "e:\Project's\Sky-Line-Tours\Finance-System\Finance\core" && npm --prefix "e:\Project's\Sky-Line-Tours\Finance-System\Finance\frontend" run build` ? Verify idempotent Head approval fix and listing-only refresh buttons.

[057] `python -m compileall "e:\Project's\Sky-Line-Tours\Finance-System\Finance\core" && npm --prefix "e:\Project's\Sky-Line-Tours\Finance-System\Finance\frontend" run build` ? Verify Accounting Head audited payment create/edit/delete actions.

[058] `npm --prefix frontend run build && python manage.py check` ? Verify selection-mode and Head approval reversal changes; frontend build passed, global Python lacked Django.

[059] `.venv\Scripts\python.exe manage.py check` ? Run Django system checks through the project virtual environment after Head clearance workflow updates.

[060] `npm --prefix frontend run build && .venv\Scripts\python.exe manage.py check` ? Verify bulk check/uncheck selection-mode fixes for Team and Head dashboards.

[061] `python manage.py migrate core && python manage.py ensure_ceo_user && npm --prefix frontend run build` ? Apply CEO clearance workflow migration, seed CEO user, and build frontend.

[062] `.venv\Scripts\python.exe manage.py migrate core && .venv\Scripts\python.exe manage.py ensure_ceo_user && npm --prefix frontend run build` ? Re-run CEO migration/seed; hide Head clearance stage filters (queue tabs scope listing).

[063] Documentation: added `DOCS/PROJECT-DEEP-DIVE.md`, `DOCS/GITHUB-REPOSITORY.md`, root `LICENSE` (MIT), updated `ARCHITECTURE-AND-FILE-MAP.md`, `README.md` files, `DOCS/index.html` portal cards.

[064] Map repo to X: subst before git when path apostrophe breaks PowerShell wrappers; layered commits via C:\\PROGRA~1\\Git\\cmd\\git.exe and -F .git_tmp_msg.txt; pushed main upstream.

[065] `pip install -r requirements.txt && python manage.py migrate` ? SecurityAuditLog migration, SimpleJWT blacklist, Argon2; review `DOCS/SECURITY-GUIDE.md`.

[066] `.venv\Scripts\python.exe manage.py migrate core` ? Apply `0007_receptionist_transaction_meta` (`core_receptionisttransactionmeta` for receptionist soft-hide). Then `npm --prefix frontend run build` for receptionist dashboard (current-stay list, new reservation modal, payment collection stats, 30-minute edit/hide).
[067] git add/commit/push PaymentCollectionTable desk_date session fix; npm run build (frontend verify).

[068] `payment_collection_stats` ? additive `currency_buckets`, `method_buckets`, `egp_collected_raw`, `egp_paid_on_active_stays`; progress = paid on active stays ? invoiced (not period ? outstanding).

[069] Frontend: `PaymentCollectionTable` vertical summary (Framer Motion), `paymentCollectionAggregate.ts`; invalidate `collection-stats` from reception desk + payments page; removed page totals-by-method table on payments list.

[070] Frontend: `currencyRate.ts`, Head currency drawer ? dual ?1 EGP equals? helper, edit without code field; fix `rateHint` in desktop currencies table.

[071] Documentation: `DOCS/RECEPTION-COLLECTION-AND-CURRENCY.md`, refreshed README (mermaid, highlights), API/ARCHITECTURE/FRONTEND guides, `index.html` portal card.
[072] `cd Finance; $env:DJANGO_SETTINGS_MODULE='finance_backend.settings'; .\.venv\Scripts\Activate.ps1; python -m pytest core/tests/test_accounting_docs.py core/tests/test_bank_services.py -q` ? targeted accounting/bank pytest (11 passed).

[073] `npm run test` (frontend) ? Vitest `taxTotals.test.ts` (5 passed).

[074] `npx tsc --noEmit` (frontend) ? TypeScript check clean after unified tax flow.

[075] git commit `125146b` + push `main` ? `origin` ? unified tax flow, bank accounts, accounting docs, migration 0022, API reference update.

[076] `cmd /c C:\Users\sures\run_finance_cmd.bat manage.py test core.tests.test_invoices -v 2` ? Invoice/receive-payment unit and integration tests (totals, permissions, customer filter, register DEBIT).

[077] `cmd /c C:\Users\sures\run_finance_cmd.bat manage.py migrate --check` ? Verify single migration leaf after removing duplicate `0023_invoices.py`.

[078] `cmd /c C:\Users\sures\run_finance_frontend.bat test` ? Vitest `invoiceTotals.test.ts` + `taxTotals.test.ts`.

[079] `npx tsc --noEmit` (frontend via `run_finance_frontend.bat` cwd) ? TypeScript check after invoice module (`InvoiceLineGrid` `onDelete` fix).

[080] `cmd /c C:\Users\sures\run_finance_frontend.bat build` ? Production build for invoice + receive payment pages and `quickbooks-invoices.css`.

[081] `python manage.py migrate core` ? Apply migration `0023_alter_bankregisterentry_source_type_invoice_and_more` (invoice + receive payment tables).

[082] `npm run build && .venv\Scripts\python.exe manage.py collectstatic --noinput` ? Rebuild frontend after Receive Payment filter/column components + collectstatic for Whitenoise.

[083] `cmd /c C:\Users\sures\run_finance_cmd.bat manage.py createcachetable` ? Create `django_cache` table for DatabaseCache (throttles + lockout across workers).

[084] `cmd /c C:\Users\sures\run_finance_cmd.bat manage.py migrate core 0024_ipblock` ? Apply `core_ipblock` table migration.

[085] `cmd /c C:\Users\sures\run_finance_cmd.bat manage.py test core.tests.test_invoices core.tests.test_security core.tests.test_admin_security -v 2` ? Invoice + security + admin security test suite.

[086] `cmd /c C:\Users\sures\run_finance_frontend.bat test` ? Vitest including `rentalUnits.test.ts` grouped unit filter.

[087] `cmd /c C:\Users\sures\run_finance_frontend.bat exec npx tsc --noEmit` ? TypeScript check after UX/security/admin panel changes.

[088] `cmd /c C:\Users\sures\run_finance_frontend.bat build` ? Production build after Invoice UX + Admin Security Center UI.

[089] `DOCS/runbooks/SECURITY-TESTING.md` ? Pre-deployment security testing checklist, manual RBAC/IP/audit tests, sign-off template.

[092] `python manage.py ensure_cache_table` ? Create/verify `django_cache` for DatabaseCache (production throttles + lockout).

[093] `cmd /c C:\Users\sures\run_finance_cmd.bat manage.py test core.tests.test_security -v 1` ? Health 503 gate + security tests after live cache deploy fix.

[094] `scripts/vps-deploy.sh` ? Added `ensure_cache_table` + strict `/api/health/` cache validation before Gunicorn restart.

[095] `start.sh` / `start.bat` ? Run `ensure_cache_table` after migrate on local production-style startup.

[096] `frontend/vite.config.ts` ? Rollup output `js/` + `css/` (not `static/js/`) so lazy chunks resolve to `/static/js/...` not `/static/static/js/...`.

[097] `npm run build` + `grep /static/static/` on `frontend/build/js/index-*.js` ? Must return no matches before deploy.

[098] `scripts/vps-deploy.sh` ? Verifies lazy chunk `InvoicesPage-*.js` and rejects bundles containing `/static/static/`.

[099] `pip install xlrd openpyxl` ? Backend QuickBooks `.xls`/`.xlsx` parsing for bulk import.

[100] `python manage.py test core.tests.test_import_services -v 1` ? Bulk import parser and preview tests.

[101] `cd frontend && npm install xlsx && npm test -- imports.test.ts` ? Frontend import column auto-map tests.

[102] `python manage.py test core.tests.test_import_services -v 1` ? QB export detection, COA TOTAL skip, account-history mismatch 400 tests.

[103] `cd frontend && npm test -- imports.test.ts` ? Import mismatch axios parsing + COA/history column guard tests.

[104] `python manage.py test core.tests.test_import_services -v 1` ? COA missing_currencies + currency serializer rate rounding tests.

[105] Dropdown Setup ? Add currency with explicit code (AED) and rate max 4 decimals before COA import from Account List CSV.

[106] `python manage.py test core.tests.test_import_services -v 1` ? EURO?EUR alias, preview error_rows, CORS idempotency commit fix.

[107] Restart `runserver` after `CORS_ALLOW_HEADERS` change; hard refresh SPA before Confirm import on COA.

[108] `python manage.py test core.tests.test_import_services -v 1` ? Account History resolver, XLS dates, error_rows, register commit tests.

[109] cd frontend && npx tsc --noEmit && npm run build ? verify frontend CI typecheck and production build after imports.ts fix.

[110] `python manage.py test core.tests.test_import_services -v 1` ? Register rawdata CSV header detection, bank_account_id import, Debit/Credit side mapping.

[111] .venv\Scripts\python.exe manage.py test core.tests.test_import_services -v 1 ? verify import_services tests (Finance path via [char]39).
[112] cd frontend; npx tsc --noEmit ? frontend TypeScript check.

[113] .venv\Scripts\python.exe manage.py test core.tests.test_bank_services core.tests.test_import_services -v 2 ? register balance map, newest-first sort, import tests.

[114] cd frontend && npx tsc --noEmit ? verify BankRegisterTable ending balance props compile.

[115] `python manage.py test core.tests.test_import_services -v 1` ? Suppliers XLS NUL fix, HTML-.xls fallback, QB vendor column mapping.

[116] `.venv\Scripts\python.exe manage.py test core.tests.test_import_services -v 1` ? import preview file cache + Supplier column mapping dedup tests.

[117] `cd frontend; npx tsc --noEmit` ? verify BulkImportModal fileBytes cache compiles.

[118] `.venv\Scripts\python.exe manage.py test core.tests.test_import_services core.tests.test_accounting_docs -v 1` ? supplier opening balance import + dashboard summary tests.

[119] `cd frontend; npx tsc --noEmit` ? verify QbSuppliersSummaryBanner and supplier import_balances UI compile.

[120] **Windows dev:** `.venv\Scripts\python.exe manage.py reset_qb_supplier_data --confirm` ? **Linux VPS:** `cd /var/www/stayline/skyline-finance && sudo -u stayline .venv/bin/python manage.py reset_qb_supplier_data --confirm` ? remove QB-imported bills/payments/expenses before supplier transaction re-import.

[121] `.venv\Scripts\python.exe manage.py test core.tests.test_import_services core.tests.test_accounting_docs -v 1` ? supplier transaction list import + banner summary tests.

[122] `cd frontend; npx tsc --noEmit` ? verify supplier_transactions import entity and responsive banner compile.

[123] `cd frontend; npx tsc --noEmit` + `python manage.py test core.tests.test_import_services -v 1` ? SuppliersImportMenu dropdown, onSwitchEntity mismatch recovery, import_balances defaults.

[124] `cd frontend; npm run build` ? production SPA build after Suppliers import dropdown UX.

[125] `bash scripts/vps-deploy.sh` on VPS (finance.staylinebooking.com) ? deploy Import dropdown + supplier_transactions to production; hard refresh browser after deploy.

[126] **Windows dev:** `.venv\Scripts\python.exe manage.py reset_qb_supplier_data --confirm` ? **Linux VPS:** `sudo -u stayline .venv/bin/python manage.py reset_qb_supplier_data --confirm` (from `/var/www/stayline/skyline-finance`) ? then Suppliers ? Import ? Import transactions (QB report) with Transaction List by Supplier CSV.

[127] Updated `DOCS/guides/BULK-IMPORT.md` ? dual Windows/Linux `reset_qb_supplier_data` examples + Production (Linux VPS) section for stayline user.
[128] cd frontend; npx tsc --noEmit ? TypeScript verification (no emit).
[129] python manage.py test core.tests.test_import_services core.tests.test_accounting_docs -v 1 ? import/accounting doc tests.

[130] `python manage.py test core.tests.test_import_services core.tests.test_accounting_docs -v 1` ? Validate GL linked import router, strict balance preview, and account-history commit flow.

[131] `cd frontend && npx tsc --noEmit` ? Type-check import modal options and account-history GL preview UI toggles.

[132] `python manage.py reset_quickbooks_migration` (dry run) ? show counts before full QB migration wipe; add `--confirm --all --include-invoices --include-suppliers --reset-coa-balances` on VPS to delete register, bills, expenses, journals, transfers, invoices, suppliers, and reset COA openings.

[133] `python manage.py validate_coa_import --csv=path/to/Account_List.csv --strict` ? compare every Skyline account balance to QuickBooks Account List CSV (zero, positive, negative).

[134] `python manage.py backfill_receptionist_register --since=YYYY-MM-DD --confirm` ? post cleared receptionist payments to 11107 register after COA balance-as-of cutover.

[135] `python manage.py test core.tests.test_import_services.TransactionRoutingTests core.tests.test_import_services.ValidateCoaImportTests -v 1` ? routing + COA validation unit tests.

[136] `python manage.py test core.tests.test_import_services.RegisterCsvImportTests core.tests.test_import_services.TransactionRoutingTests core.tests.test_import_services.ImportBalancePolicyTests -v 2` ? COA balance freeze toggle + register Payment import path.

[137] `python -m pytest core/tests/test_import_services.py::RegisterCsvImportTests core/tests/test_import_services.py::StrictImportCheckboxTests -q` ? strict import checkbox contract: register-only Expense when linked OFF, commit re-preview helpers, supplier AP-only when linked OFF.

[138] `python -m pytest core/tests/test_bank_services.py::RegisterCategoryFieldsTests core/tests/test_bank_services.py::CreateRegisterEntryExpenseTests core/tests/test_import_services.py::TransferPreviewStrictTests core/tests/test_import_services.py::GlRowSplitResolveTests -q` ? register manual entry chart_account fix, transfer split preview errors, commit split_account_id resolution.

[139] `python -m pytest core/tests/test_bank_services.py::RegisterEntryActionsTests core/tests/test_import_services.py::RegisterCsvImportTests::test_reimport_linked_on_marks_existing_register_rows -q` ? register Edit/Delete for expense rows, import re-dedup already_exists preview.

[140] subst Z: + Z:\.venv\Scripts\python.exe -m pytest (with DJANGO_SETTINGS_MODULE=finance_backend.settings) on RegisterEntryActionsTests + reimport test ? targeted run 4 passed, 2 failed.

[141] VPS: `PYTHONIOENCODING=utf-8 python manage.py reset_quickbooks_migration --confirm --all ...` ? workaround latin-1 UnicodeEncodeError; fixed em dash in reset_quickbooks_migration.py.

[142] `.venv\Scripts\python.exe manage.py test core.tests.test_import_services.GlLinkedImportTests.test_load_gl_csv_qb_section_format core.tests.test_import_services.GlLinkedImportTests.test_gl_qb_sections_no_section_header_errors -v 2` ? GL CSV section-header loader + preview error regression.

[143] `npm test -- --run src/lib/imports.test.ts` ? countQbCsvDataRows excludes GL section headers and Total for rows.

[144] `.venv\Scripts\python.exe manage.py test core.tests.test_invoices.ComputeReceivePaymentTotalsTests core.tests.test_import_services.GlLinkedImportTests.test_route_gl_payment_no_open_invoices -v 2` ? fix GL Payment commit quantize error when no open invoices.

[145] `python manage.py test core.tests.test_import_services.StrictImportCheckboxTests -v 1` ? GL commit skip re-preview when options unchanged + bulk dedup helpers.

[146] `cd frontend && npx tsc --noEmit` ? verify import commit 600s timeout + 504 error message compile.

[147] `Z:\.venv\Scripts\python.exe manage.py test core.tests.test_import_services.GlUpsertFingerprintTests -v 2` ? GL full-row fingerprint upsert + BB running-balance seed tests.

[148] `python -m pytest core/tests/test_import_services.py -k "test_gl_bank_sections_only_toggle or test_gl_bank_section_filter" -q` ? GL bank_sections_only toggle row counts + mirror section filter.

[149] `python -m pytest core/tests/test_import_services.py -k "preview_register_scoped_skips_gl_duplicate_prefetch or test_preview_two_payments_same_amount_both_create or test_beginning_balance_seeds_running_balance" -q` ? verify GL preview timeout/perf regression tests for register-scoped duplicate prefetch skip + fingerprint behavior.

[150] `$env:DJANGO_SETTINGS_MODULE="finance_backend.settings"; .venv\Scripts\python.exe -m pytest core\tests\test_import_services.py -k "preview_register_scoped_skips_gl_duplicate_prefetch or test_preview_two_payments_same_amount_both_create or test_beginning_balance_seeds_running_balance" -q` ? rerun targeted import tests under Django settings (3 passed).

[151] `cd frontend && npx tsc --noEmit` ? type-check frontend after adding preview import 600s timeout.

[152] `python -m pytest core/tests/test_bank_services.py core/tests/test_fx_services.py core/tests/test_accounting_docs.py -q` ? UX Phase 1 register search, FX conversion, supplier banner tests.

[153] `python manage.py repost_journal_registers` ? dry-run cross-currency JE register re-post after FX fix; add `--apply` when approved.

[154] `python manage.py migrate core 0027` ? add nullable `supplier_id` FK on `core_expense` for supplier-linked expenses.

[155] `python -m pytest core/tests/test_accounting_docs.py core/tests/test_expense_services.py -q` ? supplier dashboard summary, supplier_id validation after UX Phase 2/3.

[156] `python manage.py migrate` ? apply `0027_expense_supplier_fk` + `0028_journal_entry_void_fields`; restart Django after migrate.

[157] `python -m pytest core/tests/test_accounting_docs.py -q` ? supplier FX balance rollup, banner reconciliation, bill exchange-rate EGP totals after Fix Wave.

[158] `python manage.py test core.tests.test_accounting_docs -v 1` ? use this when `pytest` fails with `DJANGO_SETTINGS_MODULE` / `INSTALLED_APPS` (no root pytest.ini); migrations `0027`+`0028` applied via migrate subagent.

[159] `python manage.py test core.tests.test_accounting_docs -v 1` ? supplier banner QB buckets (bills owed vs vendor credits), journal unvoid, import coverage after Supplier Banner AP fix.

[160] `python manage.py diagnose_supplier_ap` / `repair_import_surplus_credits --confirm` ? find/remove import surplus `-CR` vendor credits before Transaction List re-import (Banner Fix v2).

[161] `python manage.py test core.tests.test_accounting_docs -v 1` ? QB parity wave: bill FK serializer, resolve_bill_due_date, GL Bill route, banner tests.

[162] `python manage.py repair_bill_due_dates --confirm` ? recompute due dates from payment terms / Net 30 after GL import (overdue vs open bills split).
[163] `python -m pytest core/tests/test_import_services.py::TransferPreviewStrictTests -q` ? verify transfer equity split routes to journal entry (not preview error).
[164] `python -m pytest core/tests/test_import_services.py core/tests/test_accounting_docs.py -q` ? import routing + AP tests after QB parity fixes.
[165] `python manage.py validate_coa_import --csv="FULL_PATH\SkyLine Tours_Account List.csv" --strict` ? COA balance parity (use full path to CSV, not filename only).
[166] `python manage.py reset_quickbooks_migration --all --include-suppliers --include-invoices --confirm` ? full wipe before QB parity re-import playbook (BULK-IMPORT.md).

[167] `python manage.py migrate core 0029` ? add `ref_number` + `qb_extra` on `core_bank_register_entry` for GL metadata capture.

[168] `python manage.py test core.tests.test_register_metadata core.tests.test_import_services.TransferPreviewStrictTests -v 1` ? register qb_extra + transfer routing tests after QB parity wave.

[169] `cmd /c "cd /d E:\Project*\Sky-Line-Tours\Finance-System\Finance && .venv\Scripts\python.exe manage.py test core.tests.test_import_services.SupplierTransactionImportFixTests core.tests.test_import_services.SupplierTransactionImportTests -v 2"` ? supplier TL two-pass commit + category/currency fixes (8 tests OK).

[170] `reset_qb_supplier_data --confirm` then SPA Import transactions with `SkyLine Tours_Transaction List by Supplier.csv` (suppliers master required); `diagnose_supplier_ap` for banner parity.

[171] `python manage.py test core.tests.test_import_services.StrictImportCheckboxTests.test_commit_expense_row_creates_expense core.tests.test_import_services.SupplierTransactionImportFixTests -v 1` ? supplier TL expense commit NameError fix + import tests.

[172] After deploy: `reset_qb_supplier_data --confirm` ? re-import Transaction List (Create linked documents ON) ? `diagnose_supplier_ap --supplier Elgaafary` (expect qb_expenses ~36, qb_total ~45).

[173] Supplier banner QB parity: currency-filtered bill payments, 3-segment banner UI, import reset guard ? verify with `diagnose_supplier_ap` (full run, no --supplier) vs QuickBooks unpaid/paid counts.

[174] Zero-skip Transaction List import: unique idempotency keys (`__source_row__` + memo), auto-purge QB AP on TL commit (`replace_qb_supplier_ap` default ON). User playbook: `python manage.py reset_qb_supplier_data --confirm` ? import suppliers master if needed ? single TL import (Create linked ON, COA OFF) ? `python manage.py diagnose_supplier_ap` (target: skipped 0, bills_skipped_duplicate 0, payments_skipped_no_bills 0, banner ~EGP 4.65M).

[175] Payment apply AP parity: chronological TL commit per supplier, import_mode currency fallback, `diagnose_supplier_import --supplier-id 570`. Re-import: `reset_qb_supplier_data --confirm` ? single TL import ? `diagnose_supplier_ap` + hard refresh SPA (`Ctrl+Shift+R`). Targets: `payments_skipped_no_bills` near 0, banner bills owed aligns with QB vendor list.

[176] CSV parity + payment deferral: `python manage.py validate_supplier_csv_ap --csv="...\SkyLine Tours_Transaction List by Supplier.csv"` (pre-import expected AP) ? `reset_qb_supplier_data --confirm` ? SPA TL import (Create linked ON) ? `validate_supplier_csv_ap --csv="..." --compare-db` (exit 0) ? `diagnose_supplier_ap` ? hard refresh SPA. Targets: `fixable_payment_skips=0`, `payments_deferred_applied` > 0 for Fairmont-style rows, up scale EGP 4,650,000 on supplier list, banner = validator `expected_bills_owed_egp`.

[177] Adjacent-pair deferral fix: deferred payment applies only when `payment.source_row + 1 == bill.source_row` (no FIFO on unrelated bills). Re-import: `reset_qb_supplier_data --confirm` ? `validate_supplier_csv_ap --csv="C:\Users\sures\Downloads\Documents\DATA\SkyLine Tours_Transaction List by Supplier.csv"` ? SPA TL import ? same command with `--compare-db` (use full path, not `...`) ? search up scale (EGP 4,650,000) + banner ~4.9M EGP.

[178] GL-only migration (Projects + supplier parity): `python manage.py migrate` ? `reset_quickbooks_migration --confirm --all --include-suppliers --reset-coa-balances` ? COA Account List ? Suppliers master (opening balance OFF) ? Projects xlsx import (Projects1?4) ? GL files in order (Jan?Jun 2025, Jul?Aug, Sep, Oct, Nov, Dec, Apr 1?15, Apr 16?30 2026) with Create linked ON, Update COA OFF, Import AP sections ON, Skip duplicates OFF ? `python manage.py validate_gl_supplier_ap --compare-db` ? hard refresh SPA. Do NOT import monthly subset files (JAN/FEB/MARCH/MAY/JUNE) if using combined Jan?Jun. Pass: banner EGP unpaid = 4,650,000, up scale open = 4,650,000.

[179] Post-Import AP Fix v2 (additive, no wipe): `python manage.py migrate core 0031` ? `cd frontend && npm run build` ? `python manage.py collectstatic --noinput` ? preview missing GL docs: `python manage.py backfill_gl_documents --csv-dir "C:\Users\sures\Downloads\Documents\DATA"` ? apply: same with `--confirm` ? `python manage.py repair_bill_due_dates --confirm` ? validate: `python manage.py validate_gl_supplier_ap --compare-db --vendor-only --match-supplier-master --egp-banner --unpaid-xls "C:\Users\sures\Downloads\Documents\DATA\Unpaid Bills.xls" --csv-dir "C:\Users\sures\Downloads\Documents\DATA"` ? hard refresh SPA (`Ctrl+Shift+R`). Import Projects1?4.xlsx via Projects page separately. Pass: up scale DB open = EGP 4,650,000; banner matches Unpaid Bills.xls; Bills page shows all open bills; register search `up scale` ~23 rows.

[180] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py backfill_gl_documents --csv-dir "C:\Users\sures\Downloads\Documents\DATA"" ? GL backfill dry-run preview (Missing candidates / would create counts).

[181] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py backfill_gl_documents --csv-dir C:\Users\sures\Downloads\Documents\DATA --limit 5 --confirm" ? GL backfill smoke test (5 creates, transaction.atomic per row).

[182] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py backfill_gl_documents --csv-dir C:\Users\sures\Downloads\Documents\DATA" ? GL backfill full dry-run after smoke test (candidate counts).

[183] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py test core.tests.test_import_services.GlBackfillPathTests -v 2" ? unit tests for GL path resolver and atomic backfill confirm.

[184] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py test core.tests.test_import_services.GlBackfillPathTests core.tests.test_import_services.GlBackfillSupplierResolveTests -v 2" ? GL backfill 2026 monthly path resolver + up scale supplier resolve tests.

[185] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py backfill_gl_documents --csv-dir C:\Users\sures\Downloads\Documents\DATA" ? dry-run after 2026 monthly scan fix (expect 13 GL files, higher candidate count).

[186] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py backfill_gl_documents --csv-dir C:\Users\sures\Downloads\Documents\DATA --confirm" ? apply GL backfill (3-pass bills?payments?deferred retry; skip reason summary on stdout).

[187] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py validate_gl_supplier_ap --compare-db --vendor-only --match-supplier-master --egp-banner --unpaid-xls C:\Users\sures\Downloads\Documents\DATA\Unpaid Bills.xls --csv-dir C:\Users\sures\Downloads\Documents\DATA" ? post-backfill AP parity check (target up scale EGP 4,650,000).

[188] Fix: `_MONTHLY_SUBSET_RE` month capture group (IndexError on `match.group(2)` for JAN2026/MARCH.2026csv) ? re-run dry-run then `--confirm` after pull.

[189] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py test core.tests.test_import_services.GlBackfillPathTests core.tests.test_import_services.GlBackfillSupplierResolveTests -v 2 --keepdb" ? verify MARCH.2026csv load + closed-bill fingerprint re-import fixes.

[190] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py backfill_gl_documents --csv-dir C:\Users\sures\Downloads\Documents\DATA --confirm" ? re-apply GL backfill after closed-bill fingerprint fix (up scale open AP target ~4.65M EGP).

[191] **Run GL backfill/validate outside Cursor IDE** (Windows Terminal or PowerShell) to avoid IDE OOM on 13 large GL CSVs. Dry-run writes JSONL cache (~684 candidates); full `--confirm` or `--confirm-from-cache` typically 5?15 min.

[192] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py backfill_gl_documents --csv-dir C:\Users\sures\Downloads\Documents\DATA" ? scan-only dry-run (writes `.gl_backfill_candidates.jsonl` in csv-dir; no full preview in RAM).

[193] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py backfill_gl_documents --confirm-from-cache C:\Users\sures\Downloads\Documents\DATA\.gl_backfill_candidates.jsonl" ? apply backfill from prior scan cache (no GL re-scan).

[194] cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py test core.tests.test_import_services.GlBackfillPathTests -v 2 --keepdb" ? ap_backfill_scan memory + path resolver tests.
[195] AP parity fix v3: `python manage.py test core.tests.test_import_services.GlBackfillConfirmFromCacheTests core.tests.test_import_services.GlOpenBillDedupTests -v 2 --keepdb` ? confirm-from-cache + open-bill dedup tests.

[196] GL backfill apply (cache, no extra --confirm): `python manage.py backfill_gl_documents --confirm-from-cache "C:\Users\sures\Downloads\Documents\DATA\.gl_backfill_candidates.jsonl"` ? applies bills/payments from prior scan JSONL.

[197] Projects xlsx batch: `python manage.py import_projects_xlsx --dir "C:\Users\sures\Downloads\Documents\DATA"` ? imports Projects1?4.xlsx into Customer/Project dropdowns.

[198] Post-fix validate: `python manage.py validate_gl_supplier_ap --compare-db --vendor-only --egp-banner --unpaid-xls "C:\Users\sures\Downloads\Documents\DATA\Unpaid Bills.xls" --csv-dir "C:\Users\sures\Downloads\Documents\DATA"` ? banner EGP should match Unpaid Bills.xls (~4.65M for up scale).

[199] GL reset dry-run: `python manage.py reset_and_reimport_gl --csv-dir "C:\Users\sures\Downloads\Documents\DATA"` ? preview delete counts + 13 resolved GL files (no writes).

[200] Full GL reset + re-import: `python manage.py reset_and_reimport_gl --confirm --csv-dir "C:\Users\sures\Downloads\Documents\DATA"` ? reset ? projects ? 13 GL bulk import ? backfill ? repair due dates ? validate (run in Windows Terminal; not Cursor IDE for OOM).

[201] Keep existing projects after reset: `python manage.py reset_and_reimport_gl --confirm --skip-projects --csv-dir "C:\Users\sures\Downloads\Documents\DATA"`.

[202] Reset wipe only: `python manage.py reset_and_reimport_gl --confirm --reset-only` ? same scope as `reset_quickbooks_migration --all --reset-coa-balances`.

[203] Dedup/import tests: `python manage.py test core.tests.test_import_services.SupplierTransactionDedupeDisplayTests core.tests.test_import_services.GlExpenseImportDedupTests core.tests.test_import_services.ResetAndReimportGlCommandTests core.tests.test_import_services.UpscaleBillAfterResetTests -v 2 --keepdb`.

[204] GL re-import performance fix + COA/suppliers pipeline: `python manage.py test core.tests.test_import_services.CreateExpenseImportModeTests core.tests.test_import_services.ResolveProjectFromGlTests core.tests.test_import_services.ResetAndReimportGlCommandTests -v 2 --keepdb` ? import_mode stub, project GL matching, skip-reset recovery.

[205] URGENT AP recovery (post bad GL backfill): `cmd /c "subst X: E:\Project's\Sky-Line-Tours\Finance-System\Finance && X:\.venv\Scripts\python.exe manage.py repair_gl_backfill_payments --confirm"` ? `restore_open_bills_from_unpaid_xls "C:\Users\sures\Downloads\Documents\DATA\Unpaid Bills.xls" --confirm` ? validate banner vs xls.

[206] GL backfill payment-date guard tests: `python manage.py test core.tests.test_import_services.ImportBillPaymentFromQbTests.test_open_bills_for_payment_excludes_future_bill_dates core.tests.test_import_services.GlBackfillPaymentRepairTests -v2 --keepdb`.

[205] **Recovery after interrupted GL import** (DB already wiped, keep 162 projects): `python manage.py reset_and_reimport_gl --confirm --skip-reset --skip-projects --csv-dir "C:\Users\sures\Downloads\Documents\DATA"` ? COA balances ? suppliers master ? GL 13 files ? backfill ? repair ? validate.

[206] **Full clean re-import** (Windows Terminal, not IDE ? avoids OOM): `python manage.py reset_and_reimport_gl --confirm --skip-projects --csv-dir "C:\Users\sures\Downloads\Documents\DATA"` ? reset ? COA ? suppliers ? GL ? backfill ? repair ? validate.

[207] Dry-run preview new pipeline: `python manage.py reset_and_reimport_gl --csv-dir "C:\Users\sures\Downloads\Documents\DATA"` ? shows COA file, suppliers file, 13 GL files, step list.

[208] GL preview perf fix tests: `python manage.py test core.tests.test_import_services.GlLinkedImportTests.test_preview_route_skips_duplicate_without_marker_db_lookup -v 2 --keepdb` ? duplicate skip without per-row memo DB lookup.

[209] Migrate project reported balances: `python manage.py migrate core 0032_customer_project_reported_balances`.

[210] Projects xlsx with Income/Cost/Profit: `python manage.py import_projects_xlsx --dir "C:\Users\sures\Downloads\Documents\DATA"` ? updates `reported_income`, `reported_costs`, `reported_profit` on existing projects.

[211] **Manual COA + suppliers via UI, then GL only**: `python manage.py reset_and_reimport_gl --confirm --skip-reset --skip-coa --skip-suppliers-import --skip-projects --csv-dir "C:\Users\sures\Downloads\Documents\DATA"`.

[212] **Wipe transactions only** (keep COA balances + suppliers): `python manage.py reset_quickbooks_migration --confirm --all` ? no `--reset-coa-balances`, no `--include-suppliers`.

[213] Frontend rebuild after Projects UI: `cd frontend && npm run build && cd .. && python manage.py collectstatic --noinput`.

[214] GL backfill confirm cache-path fix tests: `python manage.py test core.tests.test_import_services.GlBackfillConfirmFromCacheTests.test_confirm_without_cache_path_defaults_to_csv_dir core.tests.test_import_services.GlBackfillConfirmFromCacheTests.test_confirm_zero_candidates_skips_without_assert -v 2 --keepdb --noinput` ? confirm=True without cache_path defaults to `.gl_backfill_candidates.jsonl` in csv dir.

[215] **Balance display sync (no GL reset)**: `python manage.py migrate core 0033_supplier_reported_open_balance` ? dry-run `python manage.py sync_reference_balances --suppliers-xls "C:\Users\sures\Downloads\Documents\DATA\Suppliers.xls" --coa-csv "C:\Users\sures\Downloads\Documents\DATA\SkyLine Tours_Account List.csv"` ? apply with `--confirm`.

[216] Balance/project filter tests: `python manage.py test core.tests.test_accounting_docs.SupplierDisplayOpenBalanceTests core.tests.test_bank_services.SerializeBankAccountListBalanceTests core.tests.test_project_services -v 2 --keepdb`.

[217] **COA bank balance reconcile (freeze history)**: dry-run `python manage.py reconcile_coa_bank_balances` ? apply `python manage.py reconcile_coa_bank_balances --confirm` (optional `--coa-csv "...\SkyLine Tours_Account List.csv"` first).

[218] **Project link backfill from GL**: dry-run `python manage.py backfill_project_links --csv-dir "C:\Users\sures\Downloads\Documents\DATA" --project-ref 108` ? apply `--confirm`.

[219] Post-fix test suite: `python manage.py test core.tests.test_bank_services.ReconcileCoaBankBalanceTests core.tests.test_bank_services.RegisterSearchFilterTests core.tests.test_project_services -v 2 --keepdb`.

[220] Full balance + project + register fix sequence: `sync_reference_balances --coa-csv ... --confirm` ? `reconcile_coa_bank_balances --confirm` ? `backfill_project_links --csv-dir ... --confirm` ? `cd frontend && npm run build`.

[221] **PowerShell one-liners** (do NOT use `^` ? that is CMD only). Example:
`python manage.py sync_reference_balances --coa-csv "C:\Users\sures\Downloads\Documents\DATA\SkyLine Tours_Account List.csv" --confirm`
`python manage.py backfill_project_links --csv-dir "C:\Users\sures\Downloads\Documents\DATA" --project-ref 108 --confirm`

[222] **Project transaction parity (Unit 108 ~450)**: `python manage.py backfill_project_links --csv-dir "C:\Users\sures\Downloads\Documents\DATA" --project-ref 108 --confirm` ? rebuilds GL index cache + register tags; verify `python manage.py shell -c "from core.project_services import list_project_transactions; print(list_project_transactions(105, limit=500)['count'])"`. Tests: `python manage.py test core.tests.test_project_services -v 2 --keepdb`.


[223] cd Finance && .venv\Scripts\python.exe C:\Users\sures\analyze_unit108_gl.py ? scan 13 QB GL CSVs for Unit 108 (resolve_project_from_gl); output data/unit108_gl_analysis.json.

[224] **Live deploy (code only)**: push `main` ? VPS `bash /var/www/stayline/skyline-finance/scripts/vps-deploy.sh` ? browser Ctrl+Shift+R on finance.staylinebooking.com.

[225] **Live QB backup**: `sudo bash /var/www/stayline/skyline-finance/scripts/live-qb-migration.sh backup` ? pg_dump to `/home/stayline/backups/`.

[226] **Live QB reset** (partial/wrong import): `export QB_DATA_DIR=/home/stayline/qb-data` ? `sudo bash scripts/live-qb-migration.sh reset --confirm`.

[227] **Live QB import** (after UI: Account List + Suppliers master): `sudo bash scripts/live-qb-migration.sh import --confirm` ? projects, 13 GL files, backfill, project links, reconcile, validate.

[228] **Live QB verify**: `sudo bash scripts/live-qb-migration.sh verify` ? validate_gl_supplier_ap + Unit 108 transaction count. Guide: `DOCS/guides/LIVE-QB-MIGRATION.md`.

[229] **Supplier master import fix**: GL pipeline `import_suppliers_master` no longer sets `reported_open_balance` when `import_balances=False`; partial reset clears stale reported balances. After full GL: `sync_reference_balances --suppliers-xls ... --confirm` optional for list display parity.

[230] **Phase A hotfixes**: `python manage.py test core.tests.test_import_services.ConsoleSafeTests core.tests.test_import_services.CoaCountGuardTests core.tests.test_import_services.ValidateUnicodeVendorOutputTests -v 2 --keepdb` ? ASCII-safe validate, COA guard, pipeline validate wrapper.

[231] **Unified QB CLI**: `python manage.py qb_migration assess --csv-dir QB-Data` | `qb_migration master --confirm` | `gl --confirm` | `repair-banner --confirm` | `post-steps --confirm` | `verify`.

[232] **Live banner repair** (GL already 13/13): `export QB_DATA_DIR=/var/www/stayline/skyline-finance/DATA DB_NAME=skyline_booking` ? `sudo bash scripts/live-qb-migration.sh repair --confirm` ? `verify`.

[233] **GL checkpoint resume**: interrupted GL re-run skips files recorded in `data/import_checkpoints/gl_*.json` (per-file resume in `import_gl_files`).

[235] **Post-import parity (no GL re-import)**: `diagnose_project_transactions --project-ref 108` | `validate_supplier_list_balances --suppliers-xls "$DATA/Suppliers.xls"` | `validate_coa_reference_balances --coa-csv "$DATA/SkyLine Tours_Account List.csv"` ? `sync_reference_balances --suppliers-xls ... --coa-csv ... --confirm` ? `validate_gl_supplier_ap --compare-db --egp-banner`. Tests: `python manage.py test core.tests.test_accounting_docs core.tests.test_coa_reference_balance core.tests.test_project_services core.tests.test_project_backfill_performance -v 2 --keepdb`.

[236] **VPS post-deploy parity sync** (code deploy only): `export DATA=/var/www/stayline/skyline-finance/DATA DB_NAME=skyline_booking` ? `python manage.py sync_reference_balances --suppliers-xls "$DATA/Suppliers.xls" --coa-csv "$DATA/SkyLine Tours_Account List.csv" --confirm` ? `validate_gl_supplier_ap --compare-db --egp-banner --csv-dir "$DATA/General Ledger" --unpaid-xls "$DATA/Unpaid Bills.xls"` ? `diagnose_project_transactions --project-ref 108`.

[entry] call .venv\Scripts\activate.bat && python manage.py migrate core --noinput
[entry] cd frontend && npm run build
[237] Customer master + reports: `python manage.py migrate core --noinput` | tests `python manage.py test core.tests.test_customer_master core.tests.test_financial_reports -v 2 --keepdb --noinput` | QA checklist `DOCS/guides/CUSTOMER-REPORTS-QA.md`.
[238] Reports modernization: hierarchical BS/P&L, account_balances report, GL sort/export-all, branded exports, frontend dnd-kit customize drawer | `npm install` in frontend then `npm run build`.

[238] Financial reports pytest: `='finance_backend.settings'; .venv\Scripts\python.exe -m pytest core/tests/test_financial_reports.py -v --tb=short` (from Z:).

[239] Financial reports backend package: `$env:DJANGO_SETTINGS_MODULE='finance_backend.settings'; .venv\Scripts\python.exe -m pytest core/tests/test_financial_reports.py -v --tb=short` ? 10 passed (date presets, balance sheet totals, export, registry).

[auto] subst X: + python manage.py test core.tests.test_financial_reports (15 OK); X:\frontend npm install/test/build ? test and build failures logged in agent run.
[240] Test run via mapped drive: subst X: 'E:\Project''s\Sky-Line-Tours\Finance-System\Finance' then .\.venv\Scripts\python.exe manage.py test core.tests.test_financial_reports --keepdb (16 passed).
[241] Frontend test run: cd frontend && npm test (vitest, 6 files / 24 tests passed).
[242] Exact commands rerun in mapped X: .\.venv\Scripts\Activate.ps1 && python manage.py test core.tests.test_financial_reports --keepdb; cd frontend && npm test (both green).
[243] Reporting system fix/expand: branded export filenames, GL ledger_rows, expanded catalog (trial balance, aging, open invoices, etc.), preset date sync, BS expand/collapse, full column customize drawer | tests: `python manage.py test core.tests.test_financial_reports --keepdb` + `cd frontend && npm test`.
[244] Fix reports not loading: ReportViewerPage effectiveColumns (remove prefsLoaded gate), catalog error/retry UI, localhost auth bootstrap 401 handling, catalog staleTime 5min | `cd frontend && npm test` + `python manage.py test core.tests.test_financial_reports --keepdb`.
[245] Report export parity: hierarchy PDF matches preview, collapsed-row export filter, `/download/` ad-blocker-safe route, dev Vite proxy for blob downloads | tests: `python manage.py test core.tests.test_financial_reports --keepdb` + `cd frontend && npm test`.
[246] Export fidelity: Noto Sans + Noto Sans Arabic fonts, arabic-reshaper/bidi PDF pipeline, professional XLSX (typed numbers, styling), CSV UTF-8 BOM | `pip install -r requirements.txt` then `python manage.py test core.tests.test_financial_reports --keepdb`.
[246] Noto PDF fonts + bidi: mkdir core/assets/fonts; curl GitHub raw URLs 404 ? extracted NotoSans v2.015 + NotoSansArabic v2.013 release zips; .\.venv\Scripts\pip.exe install arabic-reshaper python-bidi.
[247] Fix export ERR_BLOCKED_BY_CLIENT: route file export through POST `/api/financial-reports/run/` with `format` (avoids ad-blocker `/download/` filter) | `python manage.py test core.tests.test_financial_reports --keepdb`.

[248] Graphify full context graph: `subst X: "E:\Project's\Sky-Line-Tours\Finance-System\Finance"` ? `cd /d X:\` ? `graphify update . --force` (4474 nodes, AST-only) ? copy `graphify-out/{graph.json,graph.html,GRAPH_REPORT.md,manifest.json}` ? `DOCS/graphify/graphify-out/` ? `graphify export callflow-html --output DOCS/graphify/skyline-finance-callflow.html`.
[249] Graphify query examples: `graphify query "JWT authentication login permissions"` | `graphify query "financial reports export" --graph DOCS/graphify/graphify-out/graph.json` | regen docs in `DOCS/graphify/README.md`.
[250] **Local accounting wipe** (keep COA QuickBooks column + supplier/project lists): dry-run `python manage.py reset_quickbooks_migration --all --include-invoices` ? apply `python manage.py reset_quickbooks_migration --confirm --all --include-invoices` (NO `--reset-coa-balances`, NO `--include-suppliers`). Clears register, bills, expenses, journals, transfers, invoices, invoice payments; clears supplier `reported_open_balance` + project `reported_*`; keeps `BankAccount.starting_balance` and reception `transactions_log`. Extended command also clears `CustomerProject.reported_income/costs/profit` and `Customer.opening_balance`.
[251] **Full accounting wipe** (empty slate before re-import; reception untouched): `subst X: "E:\Project's\Sky-Line-Tours\Finance-System\Finance"` ? `cd /d X:\` ? dry-run `python manage.py reset_quickbooks_migration --full-accounting-wipe` ? apply `python manage.py reset_quickbooks_migration --confirm --full-accounting-wipe` (alias: `--all --include-invoices --include-suppliers --include-customers --delete-coa-accounts`; do NOT combine with `--reset-coa-balances`). Verify: `python manage.py shell -c "from core.models import BankAccount,Supplier,CustomerProject,Bill,BankRegisterEntry; print(BankAccount.objects.count(), Supplier.objects.count(), CustomerProject.objects.count(), Bill.objects.count(), BankRegisterEntry.objects.count())"` ? expect `0 0 0 0 0`. Re-import order: currencies ? COA Account List ? projects ? suppliers ? GL account_history (linked docs ON).
[252] GL all-accounts v3 implementation verify attempt: `subst X: "E:\Project's\Sky-Line-Tours\Finance-System\Finance"` ? `py -3 manage.py test core.tests.test_gl_import_models core.tests.test_gl_fingerprints` (blocked locally: Django package missing in active environment).
[253] **CLI full QuickBooks migration** (reference balances on masters, live ledger from GL All Accounts): `subst X: "E:\Project's\Sky-Line-Tours\Finance-System\Finance"` ? `cd /d X:\` ? `.venv\Scripts\python.exe manage.py migrate` ? (1) currencies manual in UI Dropdown Setup ? (2) `.venv\Scripts\python.exe manage.py import_coa_account_list --csv-dir "PATH\TO\QB-Data"` ? (3) `.venv\Scripts\python.exe manage.py import_projects_xlsx --dir "PATH\TO\QB-Data"` ? (4) `.venv\Scripts\python.exe manage.py import_suppliers_master --csv-dir "PATH\TO\QB-Data"` ? (5) `.venv\Scripts\python.exe manage.py import_gl_workbook --file "PATH\TO\General Ledger All Accounts.xlsx" --ref-dir "PATH\TO\QB-Data" --organization-id 1 --mode initial_migration`. Dry-run COA/suppliers: add `--dry-run`. Verify: `.venv\Scripts\python.exe manage.py validate_coa_reference_balances --coa-csv "...\Account List.csv"`.
[254] **CLI migration ? list-only masters then GL** (projects first, COA reference, suppliers list-only): `subst X: "E:\Project's\Sky-Line-Tours\Finance-System\Finance"` ? `cd /d X:\` ? `$DATA="X:\QB-Data"` ? `$PY="X:\.venv\Scripts\python.exe"` ? optional wipe `& $PY manage.py reset_quickbooks_migration --confirm --full-accounting-wipe` ? `& $PY manage.py migrate` ? (1) currencies manual UI ? (2) `& $PY manage.py import_projects_xlsx --dir $DATA --list-only` ? (3) `& $PY manage.py import_coa_account_list --csv-dir $DATA` ? (4) `& $PY manage.py import_suppliers_master --csv-dir $DATA` (default list-only; add `--with-reference-balances` for QB open balance column) ? validate `& $PY manage.py validate_projects_master --dir $DATA` | `& $PY manage.py validate_coa_reference_balances --coa-csv "$DATA\SkyLine Tours_Account List.csv"` | `& $PY manage.py validate_supplier_list_balances --suppliers-xls "$DATA\Suppliers.xls" --count-only` ? (5) GL `& $PY manage.py import_gl_workbook --file "$DATA\General Ledger All Accounts.xlsx" --ref-dir $DATA --organization-id 1 --mode initial_migration`.
[255] **GL All Accounts ? bill filters + validate + import** (masters already imported; do NOT wipe before GL): `subst X: "E:\Project's\Sky-Line-Tours\Finance-System\Finance"` ? `Set-Location X:\` ? `$PY="X:\.venv\Scripts\python.exe"` ? `$DATA="X:\QB-Data"` ? `$GL="$DATA\SkyLine_Tours_General_Ledger_All_Accounts.xlsx"` ? pre-import `& $PY manage.py validate_gl_workbook --file $GL` ? full import `& $PY manage.py import_gl_workbook --file $GL --ref-dir $DATA --organization-id 1 --mode initial_migration` ? post-import `& $PY manage.py validate_gl_workbook --file $GL --compare-db --run-id RUN_ID --expect-paid-bills 140 --expect-paid-total 8560054 --expect-unpaid-bills 5 --expect-unpaid-total 4650000 --expect-unpaid-vendor "Up Scale"`. Bills created only when Transaction type=Bill AND Distribution Account contains Accounts Payable. Tests: `python manage.py test core.tests.test_gl_workbook_bills core.tests.test_gl_all_accounts_pipeline -v 2`.
[256] **GL pre-import validation ONLY** (no import until PASS): `Set-Location X:\` ? `$PY="X:\.venv\Scripts\python.exe"` ? `$DATA="X:\QB-Data"` ? `$GL="$DATA\SkyLine_Tours_General_Ledger_All_Accounts.xlsx"` ? `& $PY manage.py validate_gl_workbook --file $GL --masters-dir $DATA --pre-import --report-file "$DATA\gl_preimport_audit.csv" --expect-paid-total-egp-converted 8560054 --expect-unpaid-upscale 5 --expect-unpaid-total 4650000` ? open CSV in Excel for all 114 accounts ? **only after PASS** run `import_gl_workbook --mode initial_migration`.
[257] **GL pre-import validation v2** (native paid totals, per-account Amount sum, skip Summary-only tabs): same as [256] but `--expect-paid-total-egp-converted` compares native EGP paid + native USD paid (no FX); output columns `summary_amt | amount_sum`; 34 Summary-only accounts warn not fail; optional FX diagnostic via `--expect-paid-total-fx-converted`.
[258] **GL pre-import validation v3** (partial-paid bills closed as paid): add `--expect-paid-bills 140 --expect-unpaid-bills 5` to [256] command; 3 USD partial-paid bills (open &lt; original) count as paid so unpaid = 5 Up Scale EGP only; paid native combined targets ~8560054.
[259] **GL import after PASS** (39097 rows): `Set-Location X:\` ? `$PY`/`$DATA`/`$GL` as [256] ? `& $PY manage.py import_gl_workbook --file $GL --ref-dir $DATA --organization-id 1 --mode initial_migration` (note `Import run N finished` ? save RUN_ID) ? post-check `& $PY manage.py validate_gl_workbook --file $GL --masters-dir $DATA --compare-db --run-id N --expect-paid-bills 140 --expect-paid-total-egp-converted 8560054 --expect-unpaid-bills 5 --expect-unpaid-upscale 5 --expect-unpaid-total 4650000 --report-file "$DATA\gl_postimport_audit.csv"` ? rollback register/raw only: `& $PY manage.py rollback_gl_import --run-id N --confirm`.
[260] **GL import duplicate run fix** (empty `source_file_hash` UniqueViolation): command now hashes workbook before `ImportRun` create and cleans orphan empty-hash runs; retry same import command; failed run reuse: `--resume`; stuck empty-hash cleanup `& $PY manage.py shell -c "from core.models import ImportRun; ImportRun.objects.filter(organization_id=1, source_file_hash='').delete()"`.
[261] **GL import routing fix + re-route** (amount sign, AP cheque, journals): after code deploy `& $PY manage.py import_gl_workbook --file $GL --ref-dir $DATA --organization-id 1 --run-id 1 --routing-only --resume --verbose` ? AP repair `& $PY manage.py repair_gl_workbook --run-id 1 --confirm` ? project links `& $PY manage.py backfill_project_links --csv-dir $DATA --confirm` ? validate [255] post-import flags. Tests: `python manage.py test core.tests.test_gl_import_routing_fixes core.tests.test_gl_workbook_bills core.tests.test_gl_all_accounts_pipeline core.tests.test_gl_supplier_project_models -v 2`.
[262] **GL routing-only bill payment fix** (`select_for_update` requires transaction): wrap each `route_gl_row` in `transaction.atomic()` inside pipeline Stage 3. If run failed mid-route (`status failed`, `bill_pay=0`), retry same command ? only `parse_status=registered` rows re-process (already routed rows skipped).
[263] **GL AP post-reconcile** (partial?paid, 5 Up Scale EGP, bill_pay dedup): `$DATA="X:\QB-Data"` ? dry-run `& $PY manage.py repair_gl_workbook --run-id 1 --reconcile-ap --unpaid-xls "$DATA\Unpaid Bills.xls"` ? apply `& $PY manage.py repair_gl_workbook --run-id 1 --reconcile-ap --unpaid-xls "$DATA\Unpaid Bills.xls" --confirm` ? re-route quarantine `& $PY manage.py import_gl_workbook --file $GL --ref-dir $DATA --organization-id 1 --run-id 1 --routing-only --resume --verbose` ? projects `& $PY manage.py backfill_project_links --csv-dir $DATA --confirm` ? validate [259] post-import flags. Tests: `python manage.py test core.tests.test_gl_ap_post_reconcile core.tests.test_gl_workbook_bills -v 2`.
[264] **Supplier/project parity fix**: sync supplier balances `& $PY manage.py sync_reference_balances --suppliers-xls "$DATA\Suppliers.xls" --confirm` ? diagnose Unit 108 `& $PY manage.py diagnose_project_transactions --project-ref 108` ? CSV backfill `& $PY manage.py backfill_project_links --csv-dir $DATA --confirm` ? workbook backfill `& $PY manage.py backfill_project_links_from_workbook --run-id 1 --confirm` ? validate `& $PY manage.py validate_project_transactions_workbook --run-id 1 --project-ref 108` | `& $PY manage.py validate_gl_supplier_ap --csv-dir $DATA --compare-db` | `& $PY manage.py validate_projects_master --dir $DATA`. Tests: `python manage.py test core.tests.test_supplier_project_parity -v 2`.
[265] **Transaction-driven parity fix** (no Suppliers.xls sync): re-route quarantine `& $PY manage.py import_gl_workbook --file $GL --ref-dir $DATA --organization-id 1 --run-id 1 --routing-only --resume --verbose` ? diagnose Unit 108 before/after `& $PY manage.py diagnose_project_transactions --project-ref 108` ? workbook register backfill `& $PY manage.py backfill_project_links_from_workbook --run-id 1 --confirm` ? validate `& $PY manage.py validate_project_transactions_workbook --run-id 1 --project-ref 108` ? supplier AP DB-only `& $PY manage.py validate_gl_supplier_ap --compare-db-only --vendor Benben`. Tests: `python manage.py test core.tests.test_project_services core.tests.test_accounting_docs core.tests.test_supplier_project_parity -v 2`.
[266] **Over-counting + balance parity fix**: vendor credit dedup `& $PY manage.py repair_gl_workbook --run-id 1 --dedup-vendor-credits --confirm` ? Unit 108 `& $PY manage.py diagnose_project_transactions --project-ref 108` | `& $PY manage.py validate_project_transactions_workbook --run-id 1 --project-ref 108` ? COA reference sync `& $PY manage.py sync_coa_reference_from_register --run-id 1 --confirm` ? verify Benben + account 11107 in UI. Tests: `python manage.py test core.tests.test_project_services core.tests.test_supplier_project_parity core.tests.test_bank_services -v 2`.
[267] **VPS full accounting wipe + ordered QB re-import** (Linux `/var/www/stayline/skyline-finance`, user `stayline`, canonical `$DATA="$APP/QB-Data"`): `export APP=/var/www/stayline/skyline-finance DATA="$APP/QB-Data" PY="$APP/.venv/bin/python" GL="$DATA/SkyLine_Tours_General_Ledger_All_Accounts.xlsx" ORG_ID=1` ? preflight `ls -la "$GL"` ? dry wipe `reset_quickbooks_migration --full-accounting-wipe` ? confirm `--full-accounting-wipe --confirm` ? `migrate` ? COA `import_coa_account_list --csv-dir "$DATA"` ? suppliers `import_suppliers_master --csv-dir "$DATA"` ? projects `import_projects_xlsx --dir "$DATA" --list-only` ? validate masters ? GL `validate_gl_workbook --pre-import` then `import_gl_workbook --mode initial_migration` ? post [266].
[268] **VPS Unicode stdout fix + resume import** (latin-1 SSH): deploy latest main (`manage.py` patches `OutputWrapper` via `core/console_safe.py`); optional `export PYTHONIOENCODING=utf-8 LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8`; if wipe+COA+suppliers done but projects failed, skip re-wipe ? use `$DATA="$APP/QB-Data"` and run `import_projects_xlsx --list-only` then validate + GL + post [266]. Tests: `python manage.py test core.tests.test_console_safe`.
[269] **VPS resume from GL pre-import** (masters already imported; do NOT re-wipe): `cd "$APP" && export DATA="$APP/QB-Data" GL="$DATA/SkyLine_Tours_General_Ledger_All_Accounts.xlsx"` ? `test -f "$GL"` ? `validate_gl_workbook --file "$GL" --masters-dir "$DATA" --pre-import --report-file "$DATA/gl_preimport_audit.csv" --expect-paid-bills 140 --expect-paid-total-egp-converted 8560054 --expect-unpaid-bills 5 --expect-unpaid-upscale 5 --expect-unpaid-total 4650000` ? `import_gl_workbook --file "$GL" --ref-dir "$DATA" --organization-id 1 --mode initial_migration` ? post [266] with `$RUN_ID`. Run one command per line; always `cd "$APP"` before manage.py.
[270] **Fix bills after GL import** (5 Up Scale EGP unpaid only): `$DATA="$APP/QB-Data"` ? dry-run `$PY manage.py repair_gl_workbook --run-id RUN_ID --reconcile-ap --unpaid-xls "$DATA/Unpaid Bills.xls"` ? apply `$PY manage.py repair_gl_workbook --run-id RUN_ID --reconcile-ap --unpaid-xls "$DATA/Unpaid Bills.xls" --confirm`. Closes partial/non-upscale bills, dedups bill payments, restores 5 Up Scale open bills from xls. Tests: `python manage.py test core.tests.test_gl_ap_post_reconcile core.tests.test_accounting_docs.ListBillsUnpaidFilterTests -v 2`.
[271] Category dropdown show-all + wider panels: remove `allowedAccountTypes` filter; boost section order only; panel 560px / max-h-80 | `cd frontend && npm run test -- chartAccountTree`.
[272] **Repair register postings** (dual-sided expense/bill/invoice rows on all related accounts): dry-run `python manage.py repair_register_postings --dry-run` ? apply `python manage.py repair_register_postings --all` (optional `--expenses` only). Tests: `python manage.py test core.tests.test_register_posting -v 2`.
[273] **Django check + migrate** (apostrophe path via subst X:): subst + X:\.venv\Scripts\python.exe manage.py check + manage.py migrate --noinput ? verify supplier_transactions IndentationError fixed.
[274] **Register FX COA fix v2**: `cmd /c C:\Users\sures\run_finance_cmd.bat manage.py test core.tests.test_register_manual_router core.tests.test_bank_services -v 2 --keepdb` ? linked docs post in account COA currency, bare Deposit/Payment ? journal, QB column hidden v2.
[275] **Register FX display + bills**: `cd frontend && npm test -- fxCrossRate` + `manage.py test core.tests.test_fx_services.RegisterCrossRateTests -v 2` ? universal cross-rate 2dp, bill target_bill_id, void RM bills.
[276] **Register bill payment + void fix**: repair RM balances dry-run `X:\.venv\Scripts\python.exe X:\manage.py repair_register_manual_bills` ? apply `--confirm` (optional `--fix-partial` for review log) ? tests `X:\.venv\Scripts\python.exe X:\manage.py test core.tests.test_register_manual_router.RegisterManualRouterIntegrationTests.test_void_register_bill_payments_no_distinct_for_update core.tests.test_register_manual_router.RegisterManualRouterIntegrationTests.test_bill_payment_exact_rm_no_fifo core.tests.test_register_manual_router.RegisterManualRouterIntegrationTests.test_bill_payment_fx_full_pay --keepdb -v 2`.
[277] **Foreign GL FX enrichment** (zero-skip; balances from transactions only): `Set-Location X:\` + `$PY="X:\.venv\Scripts\python.exe"` + `$FX="X:\QB-Data\SkyLine_Tours_Foreign_Currency_GL.xlsx"` + `$ORG=1` + `$RUN_ID=1` ? migrate `& $PY X:\manage.py migrate --noinput` ? validate `& $PY X:\manage.py validate_gl_foreign_enrichment --file $FX --organization-id $ORG` ? coverage gate `& $PY X:\manage.py validate_gl_foreign_enrichment --file $FX --organization-id $ORG --original-run-id $RUN_ID --coverage-check` ? classify `& $PY X:\manage.py classify_foreign_accounts --file $FX --organization-id $ORG --confirm` ? dry-run enrich `& $PY X:\manage.py enrich_gl_foreign_currency --file $FX --organization-id $ORG --original-run-id $RUN_ID --dry-run` ? apply `& $PY X:\manage.py enrich_gl_foreign_currency --file $FX --organization-id $ORG --original-run-id $RUN_ID --confirm` ? post-validate `& $PY X:\manage.py validate_coa_foreign_balances --file $FX --organization-id $ORG --original-run-id $RUN_ID --require-full-fx-coverage` ? tests `& $PY X:\manage.py test core.tests.test_gl_foreign_enrichment core.tests.test_bank_services.SerializeBankAccountListBalanceTests -v 2`.
[278] **Foreign balance rollup repair** (unsigned foreign_amount + signed delta): after code deploy `& $PY X:\manage.py enrich_gl_foreign_currency --file $FX --organization-id $ORG --original-run-id $RUN_ID --dry-run --force-refresh` ? apply `& $PY X:\manage.py enrich_gl_foreign_currency --file $FX --organization-id $ORG --original-run-id $RUN_ID --confirm --force-refresh` ? validate `& $PY X:\manage.py validate_coa_foreign_balances --file $FX --organization-id $ORG --original-run-id $RUN_ID --require-full-fx-coverage` ? spot-check `& $PY X:\manage.py shell -c "from core.bank_services import list_bank_accounts; print(list_bank_accounts(filters={'search':'11102'},page=1,limit=1)['results'][0])"` ? tests `& $PY X:\manage.py test core.tests.test_gl_foreign_enrichment.ForeignRollupNearZeroTests core.tests.test_gl_foreign_enrichment.ParseFxFieldsTests -v 2`.
[279] **COA balance mismatch repair** (foreign magnitude fallback, 11107 rollback, full validation): `Set-Location X:\` + `$PY`/`$FX`/`$COA`/`$ORG`/`$RUN_ID` as [277] ? repair 11107 dry-run `& $PY X:\manage.py rollback_account_register --account-code 11107 --keep-import-run-id $RUN_ID --dry-run` ? apply `& $PY X:\manage.py rollback_account_register --account-code 11107 --keep-import-run-id $RUN_ID --confirm` ? FX backfill `& $PY X:\manage.py enrich_gl_foreign_currency --file $FX --organization-id $ORG --original-run-id $RUN_ID --confirm --force-refresh` ? full COA validate `& $PY X:\manage.py validate_coa_all_balances --coa-csv "$COA\SkyLine Tours_Account List.csv" --file $FX --organization-id $ORG --original-run-id $RUN_ID` ? foreign validate `& $PY X:\manage.py validate_coa_foreign_balances --file $FX --organization-id $ORG --original-run-id $RUN_ID --require-full-fx-coverage` ? tests `& $PY X:\manage.py test core.tests.test_gl_foreign_enrichment.LedgerAmountForBalanceTests core.tests.test_import_services.RegisterDedupHelperTests -v 2`. **CMD (no PowerShell vars):** `cd /d X:\` ? `coa_balance_repair.bat dry-run` ? `coa_balance_repair.bat full` ? single command `run_finance_cmd.bat manage.py rollback_account_register --account-code 11107 --keep-import-run-id 1 --dry-run`. **Do not** run `python.exe` alone (opens broken REPL); always pass `manage.py <command>`.
[280] **COA balance full fix** (UI columns, diagnose, rebuild, rebaseline): `Set-Location X:\` ? `.\coa_balance_repair.ps1 diagnose` ? `.\coa_balance_repair.ps1 full` OR stepwise `dry-run` | `rollback` | `rebuild` | `rebaseline` | `fx-refresh` | `validate` ? direct: `& "X:\.venv\Scripts\python.exe" "X:\manage.py" diagnose_coa_account_balance --code 11107 --coa-csv "X:\QB-Data\SkyLine Tours_Account List.csv" --gl-workbook "X:\QB-Data\SkyLine_Tours_General_Ledger_All_Accounts.xlsx" --supplemental-workbook "X:\QB-Data\11107 Units Rental Revenues-rawdata.xlsx" --run-id 1` ? tests `run_finance_cmd.bat manage.py test core.tests.test_coa_balance_validation core.tests.test_bank_services.SerializeBankAccountListBalanceTests -v 2`.
[281] **COA balance truth fix** (GL register truth validator, rollback+rebaseline sequence): `Set-Location X:\` ? `.\coa_balance_repair.ps1 validate-gl-truth` (runs `validate_gl_workbook --pre-import --run-id 1` + `validate_coa_gl_register_truth`) ? repair `.\coa_balance_repair.ps1 full` (diagnose ? validate-gl-truth ? rollback 11107 ? import-coa-refs ? rebaseline ? validate-gl-truth ? validate) OR stepwise `rollback` | `import-coa-refs` | `rebaseline` ? tests `& $PY X:\manage.py test core.tests.test_coa_balance_validation -v 2`.
[282] **COA Bank Balance = GL Summary** (undo CSV rebaseline, Summary-based validation, transaction fixes): `Set-Location X:\` ? `.\coa_balance_repair.ps1 undo-rebaseline` (`reset_coa_starting_balances --confirm` ? starting_balance=0 so Bank Balance=register_delta) ? `.\coa_balance_repair.ps1 rollback-accounts` (11101, 14300, 71200 non-GL rollback) ? `.\coa_balance_repair.ps1 diagnose-drift 61001` (`diagnose_coa_register_vs_workbook`) ? `.\coa_balance_repair.ps1 fx-refresh` (foreign_amount backfill if needed) ? `.\coa_balance_repair.ps1 validate-gl-truth` (EGP vs GL Summary `net_amount`, foreign vs FX Summary `ending_foreign_balance`; CSV optional) ? `.\coa_balance_repair.ps1 validate` (`validate_coa_all_balances --gl-workbook` + `validate_coa_foreign_balances`) ? **full** = undo-rebaseline + rollback-accounts + diagnose-drift + fx-refresh + validate-gl-truth + validate (no CSV rebaseline). Frontend: COA column storage v3 hides QuickBooks Balance by default. Tests: `run_finance_cmd.bat manage.py test core.tests.test_coa_balance_validation -v 2`.
[283] **FX enrichment force-refresh no-op fix** (`Save with update_fields did not affect any rows`): skip DB save when Pass B / workbook update would restamp identical FX fields ? re-run `.\coa_balance_repair.ps1 fx-refresh` ? tests `X:\.venv\Scripts\python.exe X:\manage.py test core.tests.test_gl_foreign_enrichment.PassBBackfillGateTests -v 2 --keepdb`.
[284] **COA dual-column balance repair** (transaction-level fix, no reset/rebaseline): `Set-Location X:\` ? `.\coa_balance_repair.ps1 audit-drift` (`audit_coa_balance_drift` ? CSV drift + extra register IDs) ? `.\coa_balance_repair.ps1 purge-drift 61001` (`purge_coa_register_orphan_rows --confirm` ? delete orphan sheet rows e.g. Payroll Expenses ? 61001) ? `.\coa_balance_repair.ps1 fx-refresh` ? `.\coa_balance_repair.ps1 validate-gl-truth` (register + bank + quickbooks vs GL/FX Summary) ? `.\coa_balance_repair.ps1 sync-qb-from-summary` (`sync_coa_reference_from_summary --confirm` ? reference_balance = summary when register matches) ? `.\coa_balance_repair.ps1 validate` ? **full** = audit-drift + purge-drift 61001 + fx-refresh + validate-gl-truth + sync-qb-from-summary + validate. Tests: `X:\.venv\Scripts\python.exe X:\manage.py test core.tests.test_coa_balance_validation core.tests.test_coa_register_drift -v 2 --keepdb`.
[285] **Foreign COA row drift fix** (11102/11105 non-GL rollback, Pass B skip workbook-stamped FX): `rollback_account_register --account-code 11102 --keep-import-run-id 1 --confirm` + `rollback_account_register --account-code 11105 --keep-import-run-id 1 --confirm` ? `.\coa_balance_repair.ps1 fx-refresh` (Pass B no longer overwrites Pass A `foreign_amount`) ? `sync_coa_reference_from_summary --confirm` ? `validate-gl-truth` + `validate` (80/80 pass). Tests: `X:\.venv\Scripts\python.exe X:\manage.py test core.tests.test_gl_foreign_enrichment.PassBBackfillGateTests -v 2 --keepdb`.
[286] **Supplier foreign currency repair** (USD/SAR/EUR AP docs from FX workbook, Nile Dolphin 1226): `Set-Location X:\` ? `$PY="X:\.venv\Scripts\python.exe"` ? `$FX="X:\QB-Data\SkyLine_Tours_Foreign_Currency_GL.xlsx"` ? `$GL="X:\QB-Data\SkyLine_Tours_General_Ledger_All_Accounts.xlsx"` ? audit `& $PY X:\manage.py audit_supplier_foreign_parity --fx-workbook $FX --gl-workbook $GL --report DOCS/exports/supplier_foreign_parity_audit.csv` ? dry-run repair `& $PY X:\manage.py repair_supplier_foreign_documents --fx-workbook $FX --gl-workbook $GL --supplier-code 1226 --dry-run` ? apply `& $PY X:\manage.py repair_supplier_foreign_documents --fx-workbook $FX --gl-workbook $GL --supplier-code 1226 --confirm` ? import missing `& $PY X:\manage.py repair_supplier_foreign_documents --fx-workbook $FX --gl-workbook $GL --supplier-code 1226 --confirm --import-missing` ? bulk `& $PY X:\manage.py repair_supplier_foreign_documents --fx-workbook $FX --gl-workbook $GL --confirm` ? validate `& $PY X:\manage.py audit_supplier_foreign_parity --fx-workbook $FX --fail-on-mismatch` ? tests `& $PY X:\manage.py test core.tests.test_supplier_foreign_document_services -v 2 --keepdb`. Batch: `supplier_foreign_repair.bat audit` | `repair 1226` | `validate 1226`.
[287] **Suppliers paid banner parity** (bill payment lines + supplier expenses, FX-aware EGP): `X:\.venv\Scripts\python.exe X:\manage.py diagnose_supplier_ap` (paid last 30 breakdown) ? hard refresh Suppliers page ? compare green Paid card vs QuickBooks ? bulk foreign repair `supplier_foreign_repair.bat repair` if USD vendors still show EGP ledger amounts in expenses.
[288] **Supplier open balance duplicate cleanup** (import-missing double bills, vendor credit repair): `X:\.venv\Scripts\python.exe X:\manage.py cleanup_supplier_import_duplicates --supplier-code 1205 --dry-run` ? apply `... --confirm` ? wrong +601 credit `... --bill-id 3730 --confirm` ? re-repair `X:\manage.py repair_supplier_foreign_documents --confirm` (no `--import-missing` until dedup guards verified) ? verify `X:\.venv\Scripts\python.exe X:\DOCS\exports\_check_balances.py` (GRAND NILE 1205 target -601 USD).
[289] **Supplier QB balance reconcile** (Suppliers.xls live parity): `X:\.venv\Scripts\python.exe X:\manage.py reconcile_supplier_open_balances --suppliers-xls X:\QB-Data\Suppliers.xls --dry-run` ? apply `... --confirm` ? validate `X:\.venv\Scripts\python.exe X:\DOCS\exports\_qb_vs_live.py` (target 69/69 OK except up scale manual). Bulk duplicate cleanup: `cleanup_supplier_import_duplicates --confirm`.
[290] **QB parity package validation** (Suppliers banners, expense voucher PDF, reports): `X:\.venv\Scripts\python.exe X:\manage.py diagnose_supplier_ap` (paid last 30 = bill payments only; open bills include overdue) ? expense PDF `GET /api/expenses/<id>/pdf/` ? reports `X:\.venv\Scripts\python.exe X:\manage.py validate_reports_vs_qb_summary --from-date 2024-01-01 --to-date 2026-06-21 --bs-total -54066301.26 --fail-on-mismatch` ? tests `X:\.venv\Scripts\python.exe X:\manage.py test core.tests.test_supplier_paid_banner core.tests.test_expense_voucher_pdf core.tests.test_financial_reports -v 2 --keepdb`.
[291] **Reports QB parity fix** (data gate ? report engine ? exports/vouchers): Phase 0 `Set-Location X:\` ? `.\coa_balance_repair.ps1 validate-gl-truth` ? `.\coa_balance_repair.ps1 validate` (spot-check 11102, 11107) ? Phase 5 parity `X:\.venv\Scripts\python.exe X:\manage.py validate_reports_vs_qb_summary --from-date 2024-01-01 --qb-workbook "X:\QB-Data\SkyLine_Tours_General_Ledger_All_Accounts.xlsx" --fail-on-mismatch` ? tests `X:\.venv\Scripts\python.exe X:\manage.py test core.tests.test_financial_reports core.tests.test_report_balance_engine core.tests.test_journal_list_report -v 2 --keepdb`.
[292] **Reports EGP consolidation fix** (foreign-units regression, BS balancing, P&L dup keys, PDF adblock/429, txn-list 500): report engine now sums signed EGP `entry.amount` (not `foreign_amount`) so consolidated BS/P&L/TB stay in home currency (Total Assets back to ~-54.10M, matching QB -54.07M); Balance Sheet flips liability/equity to natural sign and closes period income+expense into a synthetic Equity "Net Income" line so Assets = Liabilities + Equity when the ledger is balanced; P&L emits one section total per bucket (no duplicate `total:INCOME/COGS/EXPENSE` keys); `bank_services` now imports `accounting_services, reception_services, services` (fixes `NameError` that 400'd `transaction_list_by_date`); single-document PDFs move to neutral `POST /api/print/document/` (avoids ad-blocker ERR_BLOCKED_BY_CLIENT) and drop bulk `ExportThrottle` (fixes 429). Repro: `& "X:\.venv\Scripts\python.exe" manage.py shell` ? run a `BaseReportParams` through `core.financial_reports.registry.run_report`. Residual balance-sheet gap = genuine register data drift (sum of all account balances = -9.94M, books not double-entry-balanced) ? data-gate item, not a report calc bug. Tests: `& "X:\.venv\Scripts\python.exe" X:\manage.py test core.tests.test_report_balance_engine core.tests.test_financial_reports core.tests.test_journal_list_report -v 1`.

[295] **VPS bash env fix** (Linux only; do NOT use Windows `.venv\Scripts\python.exe`): on one `export` line `APP=$PWD PY="$APP/.venv/bin/python"` leaves `APP` empty so `PY` becomes `/.venv/bin/python`. Set `APP` first, then `PY`; use `/var/www/stayline/skyline-finance/.venv/bin/python` and run Django as `stayline`: `cd /var/www/stayline/skyline-finance && export APP=/var/www/stayline/skyline-finance && export PY="$APP/.venv/bin/python" && export DATA="$APP/QB-Data" && export GL="$DATA/SkyLine_Tours_General_Ledger_All_Accounts.xlsx" && export FX="$DATA/SkyLine_Tours_Foreign_Currency_GL.xlsx" && test -x "$PY" && sudo -u stayline "$PY" manage.py check`.

[297] **Foreign COA QuickBooks Balance shows EGP fix** (BM Bank USD `650000` EGP ? `13635` USD foreign): `core/coa_balance_validation_services.py` adds helper `_coa_reference_sync_target(account, gl_summary, fx_summary, all_deltas, gl_deltas, tolerance)` shared by `preview_sync_coa_reference_from_summary` + `sync_coa_reference_from_summary`. Logic: foreign accounts (`is_true_foreign_account` ? master currency != EGP) ALWAYS resolve a foreign-currency reference ? FX Summary `ending_foreign_balance` when the code is present and register matches (`source=fx_summary`), otherwise fall back to the live foreign register rollup `_display_bank_balance` that the Bank Balance column already shows (`source=foreign_register_rollup`). Previously these accounts were `continue`-skipped when absent from the FX Summary sheet, leaving the QuickBooks Balance (`reference_balance`) at the stale EGP value (e.g. BMBANKUSD 650000 EGP) while Bank Balance correctly showed 13635 USD. EGP accounts unchanged (GL Summary only). Preview rows now include a `source` field. Tests: `core/tests/test_coa_reference_sync_foreign.py` (foreign-not-in-summary ? foreign rollup; foreign-in-summary ? summary value; register/summary mismatch ? skipped). Run: `.venv\Scripts\python.exe manage.py test core.tests.test_coa_reference_sync_foreign --keepdb -v 2`. VPS apply (after `git pull` + restart): `sudo -u stayline "$PY" manage.py sync_coa_reference_from_summary --gl-workbook "$GL" --fx-workbook "$FX" --run-id 1` (dry-run preview) then add `--confirm` to write; hard-refresh finance.staylinebooking.com ? BM Bank USD QuickBooks Balance now matches Bank Balance ($13,635 USD).

[296] **Supplier missing AP rows import** (`repair_supplier_foreign_documents --import-missing`): excludes non-AP FX sheets (Exchange Gain/Loss), resolves 21101 account from sheet label, creates bill payments with `post_register=False` + `repair_missing_document=True` (register already imported); missing-payment fallback wrapped in `transaction.atomic()` (fixes `select_for_update` outside transaction); `find_bill_for_missing_payment` now matches bills `bill_date <= payment_date` (closest date) since bills precede payments; `_supplier_has_document_for_workbook_row` payment detection uses a +/-5 day window and matches applied line amounts so already-imported payments are not re-flagged. Residual missing rows = payment already exists (`duplicate`) or no matching bill exists (`no_open_bills`); neither affects COA/report balances (those validate independently). VPS: `sudo -u stayline "$PY" manage.py repair_supplier_foreign_documents --fx-workbook "$FX" --gl-workbook "$GL" --confirm --import-missing`.

[294] **Register import = no GL dedup (full-column re-import dedup only) + VPS redeploy with transaction-level repair (NO manual COA balance reset/sync).** Code: register-page imports now treat every file row as NEW data and never match against GL transactions. `core/import_services/gl_transaction_router.py` adds `build_register_row_fingerprint` (namespaced `QB-REG-...`, hashes ALL mapped columns: bank, date, type, num, name, memo, split, product, amount, side, recorded_at, supplier, customer, unit, project, qty, rate) + `REGISTER_ROW_FINGERPRINT_PREFIX`. `core/import_services/account_history.py`: `effective_register_import_options` now sets `skip_duplicates=False`, `update_existing=False`, `create_linked_documents=True`, `update_coa_balances=True`, `register_full_row_dedup=True`; `_load_register_full_fingerprints` loads prior `QB-REG-` fingerprints for the account; `_preview_apply_upsert_match` short-circuits to register-only dedup (skip reason `reimport_duplicate` on an exact full-column hit, otherwise `create`, stamping `register_row_fingerprint`); `preview_rows` preloads the register fingerprint set; `commit_rows` passes `gl_duplicate_keys=set()` (empty ? `route_gl_row` never short-circuits on GL markers) with `update_existing=False, skip_duplicates=False` so the router always creates the linked Expense/Bill/Transfer/Invoice/Payment + register mirror, skips the loose `_register_row_exists`/GL checks, and stamps `row["raw_row_fingerprint"]` (NOT added to the live set, so identical lines within one fresh import are all created). `core/register_metadata.py`: `register_create_kwargs_from_import_row` + `sync_register_import_metadata` persist `raw_row_fingerprint` (max 64) onto the created `BankRegisterEntry`. `frontend/.../BulkImportModal.tsx`: helper copy now says no GL duplicate check; only an exact re-import of the same row is skipped. Tests: `core/tests/test_import_services.py` `RegisterFullRowDedupTests` (GL-colliding row still creates; exact re-import skips; changed column creates; fingerprint namespaced/sensitive) + updated `test_register_scoped_import_forces_live_coa_balances` (`skip_duplicates`/`update_existing` False, `register_full_row_dedup` True). Run: `.venv\Scripts\python.exe manage.py test core.tests.test_import_services.RegisterFullRowDedupTests core.tests.test_import_services.RegisterCsvImportTests --keepdb -v 2` (reuse cloned test DB; do NOT drop it). **VPS redeploy + transaction-level repair only** (`/var/www/stayline/skyline-finance`, gunicorn `skyline-finance-gunicorn`): `cd /var/www/stayline/skyline-finance && bash scripts/vps-deploy.sh` (git pull + frontend build + collectstatic) ? `export APP=$PWD PY="$APP/.venv/bin/python" DATA="$APP/QB-Data" GL="$DATA/SkyLine_Tours_General_Ledger_All_Accounts.xlsx" FX="$DATA/SkyLine_Tours_Foreign_Currency_GL.xlsx"` ? `$PY manage.py migrate --noinput` (no new migrations; raw_row_fingerprint column already exists) ? read-only drift `$PY manage.py validate_coa_gl_register_truth --gl-workbook "$GL" --fx-workbook "$FX" --run-id 1` ? FIX TRANSACTIONS ONLY (balances auto-recompute, NO `reset_coa_starting_balances`/`sync_coa_reference_from_summary`): `for CODE in 51101 51100 11102 11107 21101 61014; do $PY manage.py diagnose_coa_register_vs_workbook --code $CODE --run-id 1 --gl-workbook "$GL"; $PY manage.py rollback_account_register --account-code $CODE --keep-import-run-id 1 --dry-run; $PY manage.py rollback_account_register --account-code $CODE --keep-import-run-id 1 --confirm; done` ? `$PY manage.py enrich_gl_foreign_currency --file "$FX" --organization-id 1 --original-run-id 1 --confirm --force-refresh` ? `$PY manage.py repair_supplier_foreign_documents --fx-workbook "$FX" --gl-workbook "$GL" --confirm` ? read-only verify `$PY manage.py validate_coa_all_balances --gl-workbook "$GL" --file "$FX" --organization-id 1 --original-run-id 1` | `$PY manage.py validate_coa_foreign_balances --file "$FX" --organization-id 1 --original-run-id 1 --require-full-fx-coverage` | `$PY manage.py validate_reports_vs_qb_summary --from-date 2024-01-01 --to-date 2026-06-24 --bs-total -54066301.26 --fail-on-mismatch` ? `sudo systemctl restart skyline-finance-gunicorn` ? hard-refresh finance.staylinebooking.com. Removed vs [293]: `reset_coa_starting_balances --dry-run/--confirm` and `sync_coa_reference_from_summary --confirm` (COA balances are cumulative from register transactions; fix transactions/suppliers/bills only). After deploy, open the `11107` register page ? Import ? upload rawdata: every new row creates its own transaction + linked document, no GL dedup, only exact re-imports skipped.

[298] **Register 500 on 11107 (Units Rental Revenues) + missing Receptionist/Register-Entry chooser fix.** Root cause: `core/register_metadata.py` `build_register_enrichment_map` prefetched `lines__invoice__lines__project` for `InvoicePayment` rows, but `InvoiceLine` has no `project` field, so evaluating the queryset raised `AttributeError: ...'lines__invoice__lines__project' is an invalid parameter to prefetch_related()` ? `/api/bank-accounts/944/register/` returned 500. 944 is the only register with `InvoicePayment`-sourced entries (new Receive Payment flow), so only it failed. Fix: drop the invalid token, keep `prefetch_related("lines__invoice__lines__product_service")` (project was never read in the enrichment loop ? behaviour-neutral). Regression guard: `core/tests/test_register_metadata.py::InvoicePaymentEnrichmentTests` builds an `InvoicePayment`-sourced `BankRegisterEntry` and asserts `build_register_enrichment_map` returns without raising. Missing modal: the chart-of-accounts / bank-accounts row click only opens the Receptionist / Register-Entry chooser when `row.receptionist_register` is true (`frontend/src/components/bank/BankAccountsTableShell.tsx` `handleRowClick`); live 11107 had the flag OFF (server log `receptionist_register = False`), so re-assert it idempotently (no schema/data migration; `seed_bank_defaults()` only ran in old migrations 0017/0018). Local + VPS restore: `python manage.py shell -c "from core import bank_services; bank_services.seed_bank_defaults()"` (sets `BankAccount(code='11107').receptionist_register=True`). Verify: `python manage.py shell -c "from core.models import BankAccount; from core import bank_services; print(bank_services.build_account_register(BankAccount.objects.get(pk=944), filters={'ordering':'-entry_date','date_from':'2025-06-24','date_to':'2026-06-24'}, page=1, limit=25).get('count'))"` (expect a count, not a traceback) ? reload `/dashboard/accounting-team/bank-accounts/944/register` (200) ? click row 11107 ? chooser reappears. Tests: `python manage.py test core.tests.test_register_metadata -v 2`. VPS deploy: `cd /var/www/stayline/skyline-finance && bash scripts/vps-deploy.sh` ? `sudo -u stayline /var/www/stayline/skyline-finance/.venv/bin/python manage.py shell -c "from core import bank_services; bank_services.seed_bank_defaults()"` ? `sudo systemctl restart skyline-finance-gunicorn` ? hard-refresh finance.staylinebooking.com. (NOTE: local shell could not run these commands here ? Cursor shell-integration injected a malformed `ps-script` wrapper that fails before the command; run them in a normal PowerShell/cmd terminal.)

[299] **Modal, project transactions, delete, and exports fix.** Code: (A) `core/bank_services.py` `_effective_receptionist_register` forces `receptionist_register=True` for account code `11107` in list/detail serializers; `core/apps.py` `CoreConfig.ready()` calls idempotent `seed_bank_defaults()` on worker start. (B) `core/project_services.py` `list_project_transactions` always merges live invoice + receive-payment rows, then supplements GL cache (no longer either/or). (C) `core/invoice_services.py` `delete_invoice_payment` restores invoice balances/status, removes register entries, deletes payment; `DELETE /api/receive-payments/<id>/`; register `invoice_payment` rows get `can_delete` and cascade via `delete_register_entry`; frontend Delete on open invoices (`InvoicesPage`, `InvoiceFormPage`). (D) Register export frontend uses explicit `/register/export.{csv,xlsx,pdf}` paths; new ad-blocker-safe `GET /api/invoices/export?format=` + frontend `exportInvoices` uses neutral URL. Tests: `python manage.py test core.tests.test_register_metadata core.tests.test_invoice_payment_project_flow core.tests.test_project_services.ProjectGlIndexMergeTests core.tests.test_bank_services.RegisterExportTests core.tests.test_bank_services.ReceptionistRegisterSerializationTests core.tests.test_invoices.DeleteInvoicePaymentTests core.tests.test_invoices.InvoiceExportViewTests core.tests.test_invoices.ReceivePaymentDeleteViewTests -v 2 --keepdb`. Local verify: restart Django on :8000 ? click 11107 ? chooser modal ? Unit 5 project shows new invoice ? register export PDF/CSV/XLSX on 11107 ? invoice list export PDF ? delete open invoice ? delete receive-payment from register row. VPS: `cd /var/www/stayline/skyline-finance && bash scripts/vps-deploy.sh` ? `sudo systemctl restart skyline-finance-gunicorn` ? hard-refresh finance.staylinebooking.com.

[300] **Foreign register balance, FX rate display, force delete/edit, supplier prefill, neutral exports.** Code: `core/bank_services.py` `_entry_balance_magnitude` always sums native `amount` (fixes USD cumulative balance e.g. 11102); FX rate stamped on transfers/posted docs; `repair_register_foreign_amounts` management command (dry-run + `--confirm`). Force delete/edit with register cleanup: journals, bills, invoices, transfers (`update_transfer` PUT), bill/receive payments (`DELETE`, history list pages). Supplier prefill reads `?supplier=` on Bill/Expense forms. Ad-blocker-safe `GET /api/{expenses,bills,journal-entries,suppliers}/export?format=`; register export uses `?format=`. Tests: `python manage.py test core.tests.test_bank_services.ForeignAccountCumulativeBalanceTests core.tests.test_gl_foreign_enrichment -v 2 --keepdb`. Repair: `python manage.py repair_register_foreign_amounts` then `--confirm` if mismatches. Frontend: `cd frontend && npm run build`. VPS: `bash scripts/vps-deploy.sh` ? `python manage.py repair_register_foreign_amounts --confirm` ? `sudo systemctl restart skyline-finance-gunicorn`.

[301] **Foreign COA bank balance = QuickBooks column + live app transactions only (no file reset).** Runtime logic in `core/bank_services.py`: foreign accounts use `reference_balance` as opening; only rows with `import_run_id` null, no `raw_row_fingerprint`, and no legacy amount/foreign_amount mismatch affect Bank Balance / register running total. EGP accounts unchanged. No Excel repair required — restart Django and hard-refresh. Optional: `python manage.py repair_register_foreign_amounts --confirm` only backfills transfer FX rate display metadata.

[293] **QB parity (raw-sign reports) + register-import docs + Bill UI + journal print + VPS redeploy.** Code: `core/financial_reports/profit_loss.py` `_signed_period_amount` no longer negates income (income deltas are already QB-natural debit-positive ? P&L Net Income ? -32.1M, matching QB); `core/financial_reports/balance_sheet.py` `_display_value` returns raw signed balances for ASSET/LIABILITY/EQUITY (QB shows L/E negative) and `_period_net_income` = income - cogs - expense ? Total Assets ? -54.10M = L+E; `core/import_services/account_history.py` register imports now force `create_linked_documents=True` + `update_coa_balances=True` + `skip_duplicates=True`, and `_guard_supplemental_register_import` no longer blocks when linked docs are on (router `route_gl_row` handles row dedup) ? register rows create Expense/Bill/Transfer/Invoice/Payment on their pages; `frontend/.../BulkImportModal.tsx` sends `create_linked_documents:true` + updated copy; Bill form (`BillFormPage.tsx`, `BillCategoryLineGrid.tsx`, `BillItemLineGrid.tsx`, `quickbooks-bills.css`) rebuilt responsive like Invoice (xl sidebar, mobile total hero, collapsible header, dual desktop-table/mobile-card line grids); `JournalEntryFormPage.tsx` shows Print/Download-PDF on posted (read-only) entries. Local verify: `& "X:\.venv\Scripts\python.exe" X:\manage.py test core.tests.test_financial_reports core.tests.test_report_balance_engine -v 1 --keepdb` (42 OK); register-import behaviour confirmed via shell (`effective_register_import_options` ? create_linked_documents/skip_duplicates True; guard returns None with linked docs on; preview routes an Expense row to `target_document="expense"`). Note: DB-backed `test_import_services`/`test_register_manual_router` need a hand-seeded test DB (legacy tables are `managed=False`; a from-scratch migrate fails because a data migration queries `core_expense_tax_rate.kind` before it exists and `0002` FK-references `public.users`) ? keep the existing test DB or clone the live DB; do NOT drop it. **VPS redeploy + Summary-based repair** (`/var/www/stayline/skyline-finance`, user `stayline`, gunicorn `skyline-finance-gunicorn`; balances validated ONLY against GL Summary sheets ? EGP from `SkyLine_Tours_General_Ledger_All_Accounts.xlsx`, foreign from `SkyLine_Tours_Foreign_Currency_GL.xlsx`; Account List CSV NOT used): `bash scripts/vps-deploy.sh` ? `cd /var/www/stayline/skyline-finance && export APP=$PWD PY="$APP/.venv/bin/python" DATA="$APP/QB-Data" GL="$DATA/SkyLine_Tours_General_Ledger_All_Accounts.xlsx" FX="$DATA/SkyLine_Tours_Foreign_Currency_GL.xlsx"` ? `$PY manage.py migrate --noinput` ? `$PY manage.py reset_coa_starting_balances --dry-run` then `--confirm` (starting_balance=0 ? Bank Balance = GL register delta) ? `$PY manage.py validate_gl_workbook --file "$GL" --pre-import --run-id 1` ? `$PY manage.py validate_coa_gl_register_truth --gl-workbook "$GL" --fx-workbook "$FX" --run-id 1` (shows drift) ? per drift account `for CODE in 51101 51100 11102 11107 21101 61014; do $PY manage.py diagnose_coa_register_vs_workbook --code $CODE --run-id 1 --gl-workbook "$GL"; $PY manage.py rollback_account_register --account-code $CODE --keep-import-run-id 1 --dry-run; $PY manage.py rollback_account_register --account-code $CODE --keep-import-run-id 1 --confirm; done` ? `$PY manage.py enrich_gl_foreign_currency --file "$FX" --organization-id 1 --original-run-id 1 --confirm --force-refresh` ? `$PY manage.py repair_supplier_foreign_documents --fx-workbook "$FX" --gl-workbook "$GL" --confirm` ? `$PY manage.py sync_coa_reference_from_summary --gl-workbook "$GL" --fx-workbook "$FX" --run-id 1 --confirm` ? `$PY manage.py validate_coa_all_balances --gl-workbook "$GL" --file "$FX" --organization-id 1 --original-run-id 1` ? `$PY manage.py validate_coa_foreign_balances --file "$FX" --organization-id 1 --original-run-id 1 --require-full-fx-coverage` ? `$PY manage.py validate_reports_vs_qb_summary --from-date 2024-01-01 --to-date 2026-06-24 --bs-total -54066301.26 --fail-on-mismatch` ? `sudo systemctl restart skyline-finance-gunicorn` ? hard-refresh (Ctrl+Shift+R) finance.staylinebooking.com. Code-only register/report/UI fixes are migration-safe; balances repaired against Summary sheets, no full re-import.
[302] **Foreign COA bank balance fix + transfer FX rate on register.** Code: `core/bank_services.py` (QB opening + live rows only), `core/register_posting_services.py` (exchange rate on transfer post), `core/register_metadata.py`. Tests: `X:\.venv\Scripts\python.exe X:\manage.py test core.tests.test_bank_services.ForeignAccountCumulativeBalanceTests core.tests.test_register_metadata -v 2 --keepdb`.


[303] **Git push accounting batch (c5ce3fd).** git add -A + commit feat(accounting): register FX repair, doc force ops, payment history, exports + git push -u origin HEAD on main (78 files: core/frontend accounting, DOCS/exports diagnostics, payment history pages, repair_register_foreign_amounts).

[305] **Foreign workbook audit + register balance repair (Phase 2).** Requires `QB-Data/SkyLine_Tours_Foreign_Currency_GL.xlsx` (or `--file X:\QB-Data\...`). Audit CSV: `.venv\Scripts\python.exe manage.py audit_foreign_workbook_sums --original-run-id 1 --file <FX>` writes `DOCS/exports/foreign_workbook_account_sums.csv`. Duplicate pass (no workbook): `repair_register_foreign_amounts --duplicates-only --original-run-id 1 --confirm`. Full repair: dry-run then `--account-code 11102 --original-run-id 1 --confirm --file <FX>`, then all accounts `--confirm`. Row diagnostic: `.venv\Scripts\python.exe DOCS/exports/_diag_11102.py` (target 485.11). Shared: `core/foreign_register_audit.py`. After `--confirm`: restart Django + hard-refresh register. Windows: `C:\Users\sures\run_foreign_repair.bat`.
