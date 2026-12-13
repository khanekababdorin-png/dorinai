# DORIN AI - restore a backup (T-018).
# DEFAULT: restores into a SEPARATE test database (backups\restore-test\dorin-restore-test.sqlite3) and never touches
# the live development database. The backup is verified first (checksums, integrity_check, table counts).
# Overwriting the live DB needs the explicit switch -OverwriteLive; a safety copy of the live DB is made first.
# Usage (PowerShell, from D:\dorinai):
#   .\scripts\restore.ps1                         # latest daily backup -> test DB
#   .\scripts\restore.ps1 -Backup "D:\dorinai\backups\daily\<folder>"
#   .\scripts\restore.ps1 -Backup <folder> -OverwriteLive     # ONLY with the owner's approval; stop the app first
param(
    [string]$Backup = "latest",
    [string]$Target = "",
    [switch]$OverwriteLive
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Dest = Join-Path $Root "backups"
$Live = Join-Path $Root "data\dev\dorin-dev.sqlite3"
$Py = Join-Path $Root ".venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"
$args2 = @((Join-Path $PSScriptRoot "backup_tools.py"), "restore", "--backup", $Backup, "--dest", $Dest, "--live", $Live)
if ($OverwriteLive) {
    $args2 += @("--target", $Live, "--overwrite-live")
} else {
    if (-not $Target) { $Target = Join-Path $Dest "restore-test\dorin-restore-test.sqlite3" }
    $args2 += @("--target", $Target)
}
& $Py @args2
if ($LASTEXITCODE -ne 0) {
    Write-Error "DORIN restore FAILED (exit $LASTEXITCODE)."
    exit $LASTEXITCODE
}
exit 0
