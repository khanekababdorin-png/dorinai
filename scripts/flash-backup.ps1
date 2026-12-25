# T-062 (owner, D-075 + follow-up D-076): copy the project to the owner's USB flash drive labelled «DorinAI».
#
#   <drive>:\DorinAI-backup\<yyyy-MM-dd>\dorinai\          the whole repo folder (incl. .git, .env, data\)
#                                                            except .venv, node_modules, __pycache__,
#                                                            docs\brand\originals\picker, docs\brand\originals\videos
#                                                            backups\server, backups\keep, .pytest_cache — and (T-069,
#                                                            owner) anywhere: every video file, site-upload*.zip,
#                                                            brand-originals.zip, temp files (see $ExcludeFiles)
#   <drive>:\DorinAI-backup\<yyyy-MM-dd>\dorinai\backups\server\<newest>   only the newest server-backup folder
#   <drive>:\DorinAI-backup\<yyyy-MM-dd>\dorinai\backups\keep\<newest>     only the newest kept local backup folder
#   <drive>:\DorinAI-backup\<yyyy-MM-dd>\_backup-ok.txt     written only when that copy finished without error
#
# Order (owner, follow-up): count → if the flash is short of space, delete the OLDEST dated copy one at a time until it
# fits (never today's folder, never the last good copy) → copy → only after the copy finished OK: mark it good and keep
# the newest 4 dated copies (older ones removed). A failed copy removes nothing. Running twice on the same day refreshes
# that day's copy. The script copies files only: it never opens or prints the contents of .env or data.
#
# Usage:  double-click flash-backup.cmd in the repo root
#         powershell -File scripts\flash-backup.ps1 -DryRun            count only, nothing written or removed
#         -TargetRoot X:\folder   use this folder instead of the flash drive (testing)   -NoPause  no key press at end
param(
    [switch]$DryRun,
    [string]$TargetRoot = "",
    [switch]$NoPause,
    [int]$Keep = 4,
    [string]$Label = "DorinAI"          # volume label of the flash drive
)

$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

$Source = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path.TrimEnd("\")
$Stamp = Get-Date -Format "yyyy-MM-dd"
$OkMark = "_backup-ok.txt"
$Originals = Join-Path $Source "docs\brand\originals"
$ExcludeDirs = @(".venv", "node_modules", "__pycache__", ".pytest_cache",
                 (Join-Path $Originals "picker"),
                 (Join-Path $Originals "videos"),
                 (Join-Path $Source "backups\server"),
                 (Join-Path $Source "backups\keep"))
# T-069 (owner): ALWAYS excluded, anywhere in the project (robocopy name wildcards; also in backups\server|keep\<newest>):
# every video file; site-upload*.zip; brand-originals.zip (the daily backup's zip of docs\brand\originals = the ~15 GB
# brand videos; the photo originals are copied directly from docs\brand); temp files. Kept: code, .git, docs, data
# (database + personnel documents), database backups.
$VideoExt = @("mp4", "mov", "avi", "mkv", "webm", "m4v", "wmv", "flv", "mpg", "mpeg", "3gp", "ts", "m2ts", "mts")
$ExcludeFiles = @($VideoExt | ForEach-Object { "*.$_" }) +
                @("site-upload*.zip", "brand-originals.zip", "*.tmp", "*.temp", "~$*", "*.pyc", "Thumbs.db")

function Stop-Backup([string]$Message) {
    Write-Host ""
    Write-Host "ERROR — $Message" -ForegroundColor Red
    if (-not $NoPause) { Write-Host ""; Write-Host "برای بستن یک کلید بزنید..."; [void][Console]::ReadKey($true) }
    exit 1
}

function Find-FlashRoot {
    # A drive whose volume label is «DorinAI» (removable first; a USB SSD may report itself as a fixed disk).
    $disks = @(Get-CimInstance Win32_LogicalDisk | Where-Object { $_.VolumeName -eq $Label -and $_.DriveType -in 2, 3 })
    $srcDrive = (Split-Path -Qualifier $Source).ToUpper()
    $disks = @($disks | Where-Object { $_.DeviceID.ToUpper() -ne $srcDrive } | Sort-Object { $_.DriveType })
    if ($disks.Count -eq 0) { return $null }
    if ($disks.Count -gt 1) {
        Write-Host ("بیش از یک درایو با نام «{0}» پیدا شد؛ درایو {1} استفاده می‌شود." -f $Label, $disks[0].DeviceID) -ForegroundColor Yellow
    }
    return "$($disks[0].DeviceID)\"
}

function Get-Newest([string]$Folder) {
    if (-not (Test-Path $Folder)) { return $null }
    # T-093c: backups\server\sales-files is not a dated backup (its files are complete inside every dated folder too)
    return Get-ChildItem -Path $Folder -Directory | Where-Object { $_.Name -ne "sales-files" } |
        Sort-Object Name -Descending | Select-Object -First 1
}

function Get-Dated {
    # the dated copies on the flash, newest first (only yyyy-MM-dd folders; anything else is never touched)
    if (-not (Test-Path $Root)) { return @() }
    return @(Get-ChildItem -Path $Root -Directory | Where-Object { $_.Name -match '^\d{4}-\d{2}-\d{2}$' } |
             Sort-Object Name -Descending)
}

function Get-FolderBytes([string]$Path) {
    $s = (Get-ChildItem -LiteralPath $Path -Recurse -File -Force -ErrorAction SilentlyContinue |
          Measure-Object -Property Length -Sum).Sum
    return [int64]$(if ($s) { $s } else { 0 })
}

function Remove-Copy($Folder, [string]$Why) {
    # DryRun: only reported. Returns $true when (it would be) removed.
    if ($DryRun) { $script:removed += "$($Folder.Name) ($Why، پاک می‌شد)"; return $true }
    try { Remove-Item -LiteralPath $Folder.FullName -Recurse -Force; $script:removed += "$($Folder.Name) ($Why)"; return $true }
    catch { $Errors.Add("پاک کردن نسخه‌ی قدیمی $($Folder.Name): $($_.Exception.Message)"); return $false }
}

$Totals = [ordered]@{ Files = [int64]0; Bytes = [int64]0; Failed = [int64]0 }
$Errors = New-Object System.Collections.Generic.List[string]
$removed = @()

function Invoke-Copy([string]$From, [string]$To, [string[]]$XD, [string[]]$XF, [bool]$ListOnly) {
    # Returns @{Code; Files; Bytes; CopyBytes; Failed}. Files / Bytes = total in the source (= size of this part of the
    # backup); CopyBytes = what still has to be written (new or changed); Failed = files robocopy could not copy.
    $rc = @($From, $To, "/MIR", "/R:1", "/W:1", "/XJ", "/FFT", "/BYTES", "/NFL", "/NDL", "/NP", "/NJH")
    if ($XD.Count -gt 0) { $rc += "/XD"; $rc += $XD }
    if ($XF.Count -gt 0) { $rc += "/XF"; $rc += $XF }
    if ($ListOnly) { $rc += "/L" }
    $out = & robocopy @rc
    $r = @{ Code = $LASTEXITCODE; Files = [int64]0; Bytes = [int64]0; CopyFiles = [int64]0; CopyBytes = [int64]0; Failed = [int64]0 }
    # summary lines «Dirs / Files / Bytes : total copied skipped mismatch FAILED extras» (labels may be translated)
    $rows = @($out | Where-Object { $_ -match '^\s*\S+\s*:\s+\d+\s+\d+\s+\d+\s+\d+\s+\d+\s+\d+\s*$' })
    if ($rows.Count -ge 3) {
        $f = ($rows[1] -split ':', 2)[1].Trim() -split '\s+'
        $b = ($rows[2] -split ':', 2)[1].Trim() -split '\s+'
        $r.Files = [int64]$f[0]; $r.CopyFiles = [int64]$f[1]; $r.Failed = [int64]$f[4]
        $r.Bytes = [int64]$b[0]; $r.CopyBytes = [int64]$b[1]
    }
    return $r
}

Write-Host "پشتیبان‌گیری روی فلش — DORIN AI" -ForegroundColor Cyan
if ($DryRun) { Write-Host "حالت آزمایشی (DryRun): هیچ فایلی کپی یا پاک نمی‌شود؛ فقط شمارش." -ForegroundColor Yellow }

if ($TargetRoot) {
    $Root = $TargetRoot.TrimEnd("\")
} else {
    $flash = Find-FlashRoot
    if (-not $flash) {
        Stop-Backup ("فلش با نام «{0}» پیدا نشد. فلش را وصل کنید و نام آن (Label) را «{0}» بگذارید، بعد دوباره اجرا کنید." -f $Label)
    }
    $Root = Join-Path $flash "DorinAI-backup"
}
$Dest = Join-Path $Root $Stamp
Write-Host "مبدأ:  $Source"
Write-Host "مقصد:  $Dest"
Write-Host ""

$jobs = @(@{ Name = "پوشه‌ی پروژه"; From = $Source; To = (Join-Path $Dest "dorinai"); XD = $ExcludeDirs; XF = $ExcludeFiles })
foreach ($sub in "server", "keep") {
    $newest = Get-Newest (Join-Path $Source "backups\$sub")
    if ($newest) {
        $jobs += @{ Name = "backups\$sub\$($newest.Name)"; From = $newest.FullName
                    To = (Join-Path $Dest "dorinai\backups\$sub\$($newest.Name)"); XD = @(); XF = $ExcludeFiles }
    } else {
        Write-Host "پوشه‌ای در backups\$sub نیست؛ رد شد." -ForegroundColor Yellow
    }
}

# 1) count (list only): the size of the backup and what still has to be written
#    T-069: robocopy's «Total» also counts EXCLUDED files (as skipped), so the size of the backup is counted against an
#    empty, never-created folder (= what a fresh copy writes); «needed» is counted against the real destination.
$needed = [int64]0
$Empty = Join-Path ([System.IO.Path]::GetTempPath()) ("dorin-flash-count-" + [guid]::NewGuid().ToString("N"))
foreach ($j in $jobs) {
    Write-Host ("در حال شمارش: {0} ..." -f $j.Name)
    $size = Invoke-Copy $j.From $Empty $j.XD $j.XF $true
    $r = Invoke-Copy $j.From $j.To $j.XD $j.XF $true
    if ($r.Code -ge 8 -or $size.Code -ge 8) { $Errors.Add(("{0}: robocopy کد {1}" -f $j.Name, [math]::Max($r.Code, $size.Code))) }
    $Totals.Files += $size.CopyFiles; $Totals.Bytes += $size.CopyBytes; $needed += $r.CopyBytes
}

# 2) space: short → delete the OLDEST dated copy one at a time until it fits; never today's, never the last good copy
#    (the newest copy marked good; when none is marked, the newest dated copy is protected the same way)
$qual = Split-Path -Qualifier $Root
$free = [int64](New-Object System.IO.DriveInfo $qual).AvailableFreeSpace
$freeAtStart = $free
$others = @(Get-Dated | Where-Object { $_.Name -ne $Stamp })
$good = @($others | Where-Object { Test-Path (Join-Path $_.FullName $OkMark) })
$protected = if ($good.Count -gt 0) { $good[0].Name } elseif ($others.Count -gt 0) { $others[0].Name } else { "" }
if ($needed -gt $free) {
    $candidates = @($others | Where-Object { $_.Name -ne $protected } | Sort-Object Name)      # oldest first
    foreach ($c in $candidates) {
        if ($needed -le $free) { break }
        $sz = Get-FolderBytes $c.FullName
        if (Remove-Copy $c "برای جا") {
            $free = if ($DryRun) { $free + $sz } else { [int64](New-Object System.IO.DriveInfo $qual).AvailableFreeSpace }
        }
    }
}
$enough = $needed -le $free
if (-not $enough) {
    $Errors.Add(("جای خالی فلش کافی نیست: لازم {0:N2} گیگابایت، خالی {1:N2} گیگابایت (آخرین نسخه‌ی سالم نگه داشته شد). فلش بزرگ‌تر بگذارید." -f ($needed / 1GB), ($free / 1GB)))
}

# 3) copy (not in DryRun, not without space); today's mark is removed first and written again only on success
$copied = $false
if (-not $DryRun -and $enough -and $Errors.Count -eq 0) {
    $mark = Join-Path $Dest $OkMark
    if (Test-Path $mark) { Remove-Item -LiteralPath $mark -Force }
    foreach ($j in $jobs) {
        Write-Host ("در حال کپی: {0} ..." -f $j.Name)
        $r = Invoke-Copy $j.From $j.To $j.XD $j.XF $false
        if ($r.Code -ge 8) { $Errors.Add(("{0}: robocopy کد {1}" -f $j.Name, $r.Code)) }
        $Totals.Failed += $r.Failed
    }
    if ($Totals.Failed -gt 0) { $Errors.Add("$($Totals.Failed) فایل کپی نشد") }
    if ($Errors.Count -eq 0) {
        Set-Content -LiteralPath $mark -Encoding UTF8 -Value @(
            "DORIN AI flash backup OK", (Get-Date -Format "yyyy-MM-dd HH:mm:ss"),
            ("files: {0}" -f $Totals.Files), ("bytes: {0}" -f $Totals.Bytes))
        $copied = $true
    }
}

# 4) only after a good copy (DryRun: as if it were good): keep the newest $Keep dated copies, today's included
if ($copied -or ($DryRun -and $Errors.Count -eq 0)) {
    $names = @(Get-Dated | Where-Object { $_.Name -ne $Stamp } | ForEach-Object { $_.Name })
    $names = @($Stamp) + $names
    foreach ($o in @(Get-Dated | Where-Object { ($names.IndexOf($_.Name)) -ge $Keep })) {
        if ($DryRun -and ($removed | Where-Object { $_ -like "$($o.Name) *" })) { continue }     # already counted
        [void](Remove-Copy $o "بیش از $Keep نسخه")
    }
}

$gb = "{0:N2}" -f ($Totals.Bytes / 1GB)
Write-Host ""
Write-Host "—— خلاصه ——" -ForegroundColor Cyan
if ($DryRun) {
    Write-Host ("حجم پشتیبان (اگر واقعی اجرا شود): {0} گیگابایت ({1:N0} بایت)" -f $gb, $Totals.Bytes)
    Write-Host ("تعداد فایل‌ها: {0:N0}" -f $Totals.Files)
    Write-Host ("باید نوشته شود: {0:N2} گیگابایت · جای خالی فلش: {1:N2} گیگابایت" -f ($needed / 1GB), ($freeAtStart / 1GB))
} else {
    Write-Host ("حجم پشتیبان: {0} گیگابایت ({1:N0} بایت)" -f $gb, $Totals.Bytes)
    Write-Host ("تعداد فایل‌ها: {0:N0}" -f $Totals.Files)
}
Write-Host ("نسخه‌های نگه‌داشته روی فلش: آخرین {0} تاریخ" -f $Keep)
if ($removed.Count -gt 0) { Write-Host ("نسخه‌های قدیمی: {0}" -f ($removed -join "، ")) }
if ($Errors.Count -eq 0) {
    if ($DryRun) { Write-Host "OK — آزمایش بدون خطا؛ هیچ چیزی کپی نشد." -ForegroundColor Green }
    else { Write-Host "OK — پشتیبان‌گیری کامل شد." -ForegroundColor Green }
    $exit = 0
} else {
    Write-Host "ERROR — مشکل داشت:" -ForegroundColor Red
    $Errors | ForEach-Object { Write-Host " - $_" -ForegroundColor Red }
    if (-not $DryRun) { Write-Host "هیچ نسخه‌ی قدیمی بعد از خطا پاک نشد." -ForegroundColor Yellow }
    $exit = 1
}
if (-not $NoPause) { Write-Host ""; Write-Host "برای بستن یک کلید بزنید..."; [void][Console]::ReadKey($true) }
exit $exit
