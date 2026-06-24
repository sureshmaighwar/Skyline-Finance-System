# COA balance repair — PowerShell wrapper (runbook [280]/[281]).
# Usage: Set-Location X:\ ; .\coa_balance_repair.ps1 dry-run
param(
    [Parameter(Position = 0)]
    [string]$Action = "help"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHON_BASIC_REPL = "1"

& cmd.exe /c "coa_balance_repair.bat $Action"
exit $LASTEXITCODE
