@echo off
REM COA balance repair sequence (runbook [279]/[280]/[281]/[282]). No PowerShell variables required.
REM PowerShell: Set-Location X:\ ; .\coa_balance_repair.ps1 dry-run
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

set "PY=%~dp0.venv\Scripts\python.exe"
set "GL=%~dp0QB-Data\SkyLine_Tours_General_Ledger_All_Accounts.xlsx"
set "RAW=%~dp0QB-Data\11107 Units Rental Revenues-rawdata.xlsx"
set "FX=%~dp0QB-Data\SkyLine_Tours_Foreign_Currency_GL_v2.xlsx"
set "COA=%~dp0QB-Data\SkyLine Tours_Account List.csv"
set "ORG=1"
set "RUN_ID=1"

set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHON_BASIC_REPL=1"

if not exist "%PY%" (
  echo ERROR: venv python not found: %PY%
  exit /b 1
)

if /i "%~1"=="audit-drift" goto audit_drift
if /i "%~1"=="purge-drift" goto purge_drift
if /i "%~1"=="sync-qb-from-summary" goto sync_qb_from_summary
if /i "%~1"=="dry-run" goto dry_run
if /i "%~1"=="rollback" goto rollback
if /i "%~1"=="rollback-accounts" goto rollback_accounts
if /i "%~1"=="undo-rebaseline" goto undo_rebaseline
if /i "%~1"=="diagnose" goto diagnose
if /i "%~1"=="diagnose-drift" goto diagnose_drift
if /i "%~1"=="validate-gl-truth" goto validate_gl_truth
if /i "%~1"=="import-coa-refs" goto import_coa_refs
if /i "%~1"=="rebuild" goto rebuild
if /i "%~1"=="rebaseline" goto rebaseline
if /i "%~1"=="fx-refresh" goto fx_refresh
if /i "%~1"=="validate" goto validate
if /i "%~1"=="full" goto full

echo COA balance repair — usage:
echo   %~nx0 audit-drift        Bulk audit vs GL/FX Summary + dual-column drift CSV
echo   %~nx0 purge-drift        Delete orphan register rows (default 61001)
echo   %~nx0 sync-qb-from-summary  Set reference_balance from GL/FX Summary
echo   %~nx0 dry-run           Preview 11107 duplicate row deletion
echo   %~nx0 diagnose          Diagnose 11107 + all accounts (GL Summary columns)
echo   %~nx0 validate-gl-truth GL/FX Summary vs register_gl vs live balance
echo   %~nx0 undo-rebaseline   Set starting_balance=0 (Bank Balance = register delta)
echo   %~nx0 rollback          Delete non-GL rows for account 11107
echo   %~nx0 rollback-accounts Rollback non-GL rows for 11101, 14300, 71200
echo   %~nx0 diagnose-drift    Row-level register vs workbook drift (default 61001)
echo   %~nx0 import-coa-refs   Restore reference_balance from Account List CSV
echo   %~nx0 rebuild           Rebuild 11107 GL register (only if GL drift)
echo   %~nx0 rebaseline        Set starting_balance from CSV reference (legacy)
echo   %~nx0 fx-refresh        Re-run foreign currency enrichment
echo   %~nx0 validate          validate_coa_all_balances + foreign validate
echo   %~nx0 full              audit + purge 61001 + fx-refresh + validate + sync-qb
echo.
echo Run from repo root. Current dir: %CD%
exit /b 1

:audit_drift
if not exist "%GL%" (
  echo ERROR: GL workbook not found: %GL%
  exit /b 1
)
echo === Audit all accounts vs GL/FX Summary ===
if exist "%FX%" (
  "%PY%" manage.py audit_coa_balance_drift --gl-workbook "%GL%" --fx-workbook "%FX%" --run-id %RUN_ID%
) else (
  "%PY%" manage.py audit_coa_balance_drift --gl-workbook "%GL%" --run-id %RUN_ID%
)
exit /b !ERRORLEVEL!

:purge_drift
if not exist "%GL%" (
  echo ERROR: GL workbook not found: %GL%
  exit /b 1
)
set "PURGE_CODE=%~2"
if "%PURGE_CODE%"=="" set "PURGE_CODE=61001"
echo === Purge orphan register rows for %PURGE_CODE% ===
if exist "%FX%" (
  "%PY%" manage.py purge_coa_register_orphan_rows --code %PURGE_CODE% --run-id %RUN_ID% --gl-workbook "%GL%" --fx-workbook "%FX%" --confirm
) else (
  "%PY%" manage.py purge_coa_register_orphan_rows --code %PURGE_CODE% --run-id %RUN_ID% --gl-workbook "%GL%" --confirm
)
exit /b !ERRORLEVEL!

:sync_qb_from_summary
if not exist "%GL%" (
  echo ERROR: GL workbook not found: %GL%
  exit /b 1
)
echo === Sync QuickBooks reference_balance from GL/FX Summary ===
if exist "%FX%" (
  "%PY%" manage.py sync_coa_reference_from_summary --gl-workbook "%GL%" --fx-workbook "%FX%" --run-id %RUN_ID% --confirm
) else (
  "%PY%" manage.py sync_coa_reference_from_summary --gl-workbook "%GL%" --run-id %RUN_ID% --confirm
)
exit /b !ERRORLEVEL!

:dry_run
echo === Dry-run: rollback 11107 non-GL register rows ===
"%PY%" manage.py rollback_account_register --account-code 11107 --keep-import-run-id %RUN_ID% --dry-run
exit /b !ERRORLEVEL!

:rollback
echo === Rollback 11107 non-GL register rows ===
"%PY%" manage.py rollback_account_register --account-code 11107 --keep-import-run-id %RUN_ID% --confirm
exit /b !ERRORLEVEL!

:rollback_accounts
echo === Rollback non-GL register rows: 11101, 14300, 71200 ===
for %%A in (11101 14300 71200) do (
  echo --- Account %%A dry-run ---
  "%PY%" manage.py rollback_account_register --account-code %%A --keep-import-run-id %RUN_ID% --dry-run
  if errorlevel 1 exit /b 1
  echo --- Account %%A confirm ---
  "%PY%" manage.py rollback_account_register --account-code %%A --keep-import-run-id %RUN_ID% --confirm
  if errorlevel 1 exit /b 1
)
exit /b 0

:undo_rebaseline
echo === Reset starting balances to zero (dry-run) ===
"%PY%" manage.py reset_coa_starting_balances --dry-run
if errorlevel 1 exit /b 1
echo === Reset starting balances to zero (confirm) ===
"%PY%" manage.py reset_coa_starting_balances --confirm
exit /b !ERRORLEVEL!

:diagnose
if not exist "%COA%" (
  echo ERROR: Account List CSV not found: %COA%
  exit /b 1
)
echo === Diagnose account 11107 ===
"%PY%" manage.py diagnose_coa_account_balance --code 11107 --coa-csv "%COA%" --gl-workbook "%GL%" --supplemental-workbook "%RAW%" --run-id %RUN_ID%
if errorlevel 1 exit /b 1
echo === Diagnose all accounts vs GL Summary ===
"%PY%" manage.py diagnose_coa_all_balances --coa-csv "%COA%" --gl-workbook "%GL%" --run-id %RUN_ID%
exit /b !ERRORLEVEL!

:diagnose_drift
if not exist "%GL%" (
  echo ERROR: GL workbook not found: %GL%
  exit /b 1
)
set "DRIFT_CODE=%~2"
if "%DRIFT_CODE%"=="" set "DRIFT_CODE=61001"
echo === Diagnose register vs workbook drift for %DRIFT_CODE% ===
"%PY%" manage.py diagnose_coa_register_vs_workbook --code %DRIFT_CODE% --run-id %RUN_ID% --gl-workbook "%GL%"
exit /b !ERRORLEVEL!

:validate_gl_truth
if not exist "%GL%" (
  echo ERROR: GL workbook not found: %GL%
  exit /b 1
)
echo === Validate GL workbook internal consistency ===
"%PY%" manage.py validate_gl_workbook --file "%GL%" --pre-import --run-id %RUN_ID%
if errorlevel 1 exit /b 1
echo === Validate COA GL register truth (GL/FX Summary vs register_gl vs live) ===
if exist "%FX%" (
  "%PY%" manage.py validate_coa_gl_register_truth --gl-workbook "%GL%" --fx-workbook "%FX%" --coa-csv "%COA%" --run-id %RUN_ID%
) else (
  "%PY%" manage.py validate_coa_gl_register_truth --gl-workbook "%GL%" --run-id %RUN_ID%
)
exit /b !ERRORLEVEL!

:import_coa_refs
if not exist "%COA%" (
  echo ERROR: Account List CSV not found: %COA%
  exit /b 1
)
echo === Import COA Account List (restore reference_balance from CSV) ===
"%PY%" manage.py import_coa_account_list --csv "%COA%"
exit /b !ERRORLEVEL!

:rebuild
echo === Rebuild 11107 GL register (dry-run) ===
"%PY%" manage.py rebuild_account_register_from_gl --account-code 11107 --run-id %RUN_ID% --gl-workbook "%GL%" --dry-run
if errorlevel 1 exit /b 1
echo === Rebuild 11107 GL register (confirm) ===
"%PY%" manage.py rebuild_account_register_from_gl --account-code 11107 --run-id %RUN_ID% --gl-workbook "%GL%" --confirm
exit /b !ERRORLEVEL!

:rebaseline
if not exist "%COA%" (
  echo ERROR: Account List CSV not found: %COA%
  exit /b 1
)
echo === Rebaseline starting balances (dry-run) ===
"%PY%" manage.py rebaseline_coa_starting_balances --coa-csv "%COA%" --run-id %RUN_ID% --dry-run
if errorlevel 1 exit /b 1
echo === Rebaseline starting balances (confirm) ===
"%PY%" manage.py rebaseline_coa_starting_balances --coa-csv "%COA%" --run-id %RUN_ID% --confirm
exit /b !ERRORLEVEL!

:fx_refresh
if not exist "%FX%" (
  echo ERROR: FX workbook not found: %FX%
  exit /b 1
)
echo === Foreign currency enrichment (force-refresh) ===
"%PY%" manage.py enrich_gl_foreign_currency --file "%FX%" --organization-id %ORG% --original-run-id %RUN_ID% --confirm --force-refresh
exit /b !ERRORLEVEL!

:validate
if not exist "%GL%" (
  echo ERROR: GL workbook not found: %GL%
  exit /b 1
)
if not exist "%FX%" (
  echo ERROR: FX workbook not found: %FX%
  exit /b 1
)
echo === Validate all COA balances vs GL/FX Summary ===
"%PY%" manage.py validate_coa_all_balances --gl-workbook "%GL%" --file "%FX%" --organization-id %ORG% --original-run-id %RUN_ID%
if errorlevel 1 exit /b 1
echo === Validate foreign balances ===
"%PY%" manage.py validate_coa_foreign_balances --file "%FX%" --organization-id %ORG% --original-run-id %RUN_ID% --require-full-fx-coverage
exit /b !ERRORLEVEL!

:full
call "%~f0" audit-drift
if errorlevel 1 exit /b 1
call "%~f0" purge-drift 61001
if errorlevel 1 exit /b 1
call "%~f0" fx-refresh
if errorlevel 1 exit /b 1
call "%~f0" validate-gl-truth
if errorlevel 1 exit /b 1
call "%~f0" sync-qb-from-summary
if errorlevel 1 exit /b 1
call "%~f0" validate
exit /b !ERRORLEVEL!
