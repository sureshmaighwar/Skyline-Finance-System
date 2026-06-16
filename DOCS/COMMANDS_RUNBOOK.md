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