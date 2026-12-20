# DORIN AI - daily local backup of the DEVELOPMENT data (T-018). Never real business data.
# Database: SQLite ONLINE backup (safe while the app runs) + uploads folder (zip), verified, into backups\daily\.
# T-070 (owner): NO brand-originals.zip any more (it held the ~15 GB brand videos) and never any video file
# (backup_tools.VIDEO_EXT). The brand originals stay in docs\brand and go to the flash backup (without videos).
# Keeps 30 daily backups; the first backup of each Jalali month is also kept in backups\monthly\ (12 kept).
# One log line per run in backups\backup.log. No secrets, no network.
# Usage (PowerShell, from D:\dorinai):  .\scripts\backup.ps1
param(
    [string]$Db = "",
    [string]$Uploads = "",
    [string]$Dest = "",
    [string]$Brand = "",              # T-070: ignored (kept so old command lines still work)
    [int]$KeepDaily = 30,
    [int]$KeepMonthly = 12
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $Db) { $Db = Join-Path $Root "data\dev\dorin-dev.sqlite3" }
if (-not $Uploads) { $Uploads = Join-Path $Root "data\dev\uploads" }
if (-not $Dest) { $Dest = Join-Path $Root "backups" }
$Py = Join-Path $Root ".venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"
New-Item -ItemType Directory -Force (Join-Path $Dest "daily") | Out-Null
& $Py (Join-Path $PSScriptRoot "backup_tools.py") backup --db $Db --uploads $Uploads --dest $Dest `
    --keep-daily $KeepDaily --keep-monthly $KeepMonthly
if ($LASTEXITCODE -ne 0) {
    Write-Error "DORIN backup FAILED (exit $LASTEXITCODE). See $Dest\backup.log"
    exit $LASTEXITCODE
}
exit 0
