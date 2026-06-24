@echo off
setlocal
set "ROOT=%~dp0"
set "PY=%ROOT%.venv\Scripts\python.exe"
set "MG=%ROOT%manage.py"
set "FX=%ROOT%QB-Data\SkyLine_Tours_Foreign_Currency_GL_v2.xlsx"
set "GL=%ROOT%QB-Data\SkyLine_Tours_General_Ledger_All_Accounts.xlsx"
set "STEP=%~1"
set "SUPPLIER=%~2"
if "%STEP%"=="" set "STEP=help"
if /I "%STEP%"=="help" goto :help
if /I "%STEP%"=="audit" goto :audit
if /I "%STEP%"=="repair" goto :repair
if /I "%STEP%"=="validate" goto :validate
echo Unknown step: %STEP%
goto :help

:audit
"%PY%" "%MG%" audit_supplier_foreign_parity --fx-workbook "%FX%" --gl-workbook "%GL%" --report DOCS/exports/supplier_foreign_parity_audit.csv
exit /b %ERRORLEVEL%

:repair
if "%SUPPLIER%"=="" (
  "%PY%" "%MG%" repair_supplier_foreign_documents --fx-workbook "%FX%" --gl-workbook "%GL%" --confirm --import-missing
) else (
  "%PY%" "%MG%" repair_supplier_foreign_documents --fx-workbook "%FX%" --gl-workbook "%GL%" --supplier-code %SUPPLIER% --confirm --import-missing
)
exit /b %ERRORLEVEL%

:validate
if "%SUPPLIER%"=="" (
  "%PY%" "%MG%" audit_supplier_foreign_parity --fx-workbook "%FX%" --gl-workbook "%GL%" --fail-on-mismatch
) else (
  "%PY%" "%MG%" audit_supplier_foreign_parity --fx-workbook "%FX%" --gl-workbook "%GL%" --supplier-code %SUPPLIER% --fail-on-mismatch
)
exit /b %ERRORLEVEL%

:help
echo Usage: supplier_foreign_repair.bat [audit^|repair [supplier_id]^|validate [supplier_id]]
exit /b 0
