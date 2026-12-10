# Rebuild a venv from scratch and run the whole pytest suite under a NON-DEFAULT schema.
#
# Usage (Windows PowerShell):
#   $env:DATABASE_URL="postgresql+psycopg://user:pass@host:5433/dazi_test"
#   $env:TEST_DB_SCHEMA="cl3085_verify_a"      # any schema name except public
#   powershell -ExecutionPolicy Bypass -File scripts/verify_venv.ps1
#
# ASCII-only on purpose: Windows PowerShell 5.1 reads .ps1 as ANSI/GBK, a UTF-8 file
# with Chinese text parses as garbage and dies with "string is missing the terminator".
#
# Steps: fresh venv -> pip install -r requirements.txt -> migrate ensure (explicit --schema)
#        -> pytest with --schema-check (writes evidence/06-schema_check.json).
$ErrorActionPreference = "Stop"
if (-not $env:DATABASE_URL) { throw "DATABASE_URL is required" }
$schema = if ($env:TEST_DB_SCHEMA) { $env:TEST_DB_SCHEMA } else { "cl3085_verify" }
$env:TEST_DB_SCHEMA = $schema
$env:PYTHONUTF8 = "1"
$logDir = Join-Path (Get-Location) "evidence"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "06-pytest-venv-verify.log"
$env:SCHEMA_CHECK_OUT = Join-Path $logDir "06-schema_check.json"
if (Test-Path $env:SCHEMA_CHECK_OUT) { Remove-Item -Force $env:SCHEMA_CHECK_OUT }
# -rA: list every passed/failed test in the log, so the log itself proves the count
$env:PYTEST_ADDOPTS = "-rA"
Set-Content -Encoding ascii -Path $log -Value ("# venv from scratch + pytest, TEST_DB_SCHEMA=" + $schema)
python -m venv .venv-verify
$py = ".venv-verify\Scripts\python.exe"
& $py -m pip install --disable-pip-version-check -q -r requirements.txt
# Redirect through cmd.exe so PowerShell does not read subprocess stderr as a terminating error
cmd /c "`"$py`" -m scripts.migrate ensure --schema $schema >> `"$log`" 2>&1"
cmd /c "`"$py`" -m pytest tests --no-header -p no:cacheprovider --schema-check -rA >> `"$log`" 2>&1"
$code = $LASTEXITCODE
Get-Content -Encoding utf8 $log | Select-Object -Last 3
if (Test-Path $env:SCHEMA_CHECK_OUT) { Get-Content -Encoding utf8 $env:SCHEMA_CHECK_OUT }
exit $code