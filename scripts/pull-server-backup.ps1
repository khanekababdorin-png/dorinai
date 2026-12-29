# DORIN AI - copy the newest SERVER nightly backup to this PC (T-044). Never connects anywhere else.
# What it does:
#   1. ssh to the server alias "dorin" (HostName/Port come from your %USERPROFILE%\.ssh\config; nothing is stored here)
#      and runs /usr/local/bin/dorin-backup-export, which sends the newest nightly folder as a tar stream.
#      - default (unattended): user "dorinpull" with the separate pull-only key (no passphrase). On the server that key
#        is forced to run ONLY the export (install-backup.sh --pull-key); it cannot open a shell or touch other files.
#      - -Manual: your normal "dorin" login (root, your passphrase key; ssh asks for the passphrase).
#   2. unpacks it into backups\server\<YYYY-MM-DD>\ and checks every file against the SHA256SUMS made on the server.
#      A folder is only kept when all checksums match; otherwise nothing changes and the script exits with an error.
#   2b. (T-067) unpacks the personnel documents folder of uploads.tar.gz into the same date folder
#      (scripts\extract_personnel.py), so a person's name can be searched in Explorer and their folder opened.
#   2c. (T-093c) keeps every original sales file once in backups\server\sales-files (never deleted) and links it into the
#      date folder, so each date folder is complete without a second copy.
#      T-093f: the server sends only the sales files of the last 14 days; every other file listed in SALES.sha256 must
#      already be in sales-files (checked by its SHA-256). Readable folders: sales-files\<branch>\<Jalali yyyy-mm>\.
#      T-105 (D-121, superseded the month folders): sales-files\<branch>\1405-10-02.xlsx (replaced / voided in old\),
#      plain files; a file renamed on the server is renamed here by its SHA-256 (no second download, no duplicate under
#      the old name); a file whose bytes are not kept under a listed name goes to sales-files\_not-on-server\ (never
#      deleted). Logic: scripts\sales-sync.ps1.
#      A listed file that is on neither side (this PC was off for more than 14 days, or a new PC) does NOT stop the
#      pull: the date folder is kept with SALES-MISSING.txt, the log says WARNING and the exit code is 3. Then run once:
#        .\scripts\pull-server-backup.ps1 -Manual -AllSales
#   3. keeps the newest 30 date folders in backups\server\ (older date folders are deleted; nothing else is touched).
# One line per run in backups\server\pull.log. The backups hold real business data: backups\ is never committed (.gitignore).
# Usage (PowerShell, from D:\dorinai):
#   .\scripts\pull-server-backup.ps1            # unattended pull key
#   .\scripts\pull-server-backup.ps1 -Manual    # your own key (asks for the passphrase)
# Why ssh + tar and not scp: the pull-only key is limited to one fixed command; scp/sftp would need read access to
# files on the server, which is exactly what the restriction takes away. The copy is the same bytes either way.
param(
    [string]$HostAlias = "dorin",
    [string]$PullUser = "dorinpull",
    [string]$KeyFile = "",
    [string]$Dest = "",
    [int]$Keep = 30,
    [switch]$Manual,
    [switch]$AllSales,        # T-093f: with -Manual only — the server sends every sales file once more
    [string]$SshExe = ""      # only for testing; default: Windows OpenSSH client
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $Dest) { $Dest = Join-Path $Root "backups\server" }
if (-not $KeyFile) { $KeyFile = Join-Path $HOME ".ssh\dorin_pull_ed25519" }
$Log = Join-Path $Dest "pull.log"
$DayRx = '^\d{4}-\d{2}-\d{2}$'

function Write-Log([string]$msg) {
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Add-Content -Path $Log -Value $line -Encoding UTF8
    Write-Host $line
}

# backups\server is created once with access for this Windows user, SYSTEM and Administrators only
if (-not (Test-Path $Dest)) {
    New-Item -ItemType Directory -Force $Dest | Out-Null
    & icacls $Dest /inheritance:r /grant:r "${env:USERNAME}:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null
}

$mode = if ($Manual) { "manual" } else { "pull-key" }
if ($AllSales -and -not $Manual) { Write-Log "FAILED: -AllSales works only together with -Manual (your own key)."; exit 2 }
if ($AllSales) { $mode = "manual, all sales files" }
$Ssh = $SshExe
if (-not $Ssh) { $Ssh = Join-Path $env:SystemRoot "System32\OpenSSH\ssh.exe" }
if (-not (Test-Path $Ssh)) { $Ssh = (Get-Command ssh.exe -ErrorAction SilentlyContinue).Source }
if (-not $Ssh) { Write-Log "FAILED: ssh.exe not found (Windows OpenSSH client)."; exit 2 }
$Tar = Join-Path $env:SystemRoot "System32\tar.exe"
if (-not (Test-Path $Tar)) { Write-Log "FAILED: $Tar not found."; exit 2 }

$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Part = Join-Path $Dest ".incoming-$Stamp.tar"
$ErrFile = Join-Path $Dest ".incoming-$Stamp.err"
$Inc = Join-Path $Dest ".incoming-$Stamp"
$exitCode = 1
try {
    if ($Manual) {
        $sshArgs = @($HostAlias, "/usr/local/bin/dorin-backup-export")
        if ($AllSales) { $sshArgs += "--all-sales" }
    } else {
        if (-not (Test-Path $KeyFile)) { throw "pull key not found: $KeyFile (see docs\deploy\backup-setup.md)" }
        # BatchMode: never prompt (a passphrase key from the ssh config is skipped, an unknown host key fails).
        # -l overrides the alias's User; HostName/Port/host key still come from the "dorin" alias.
        $sshArgs = @("-o", "BatchMode=yes", "-o", "ConnectTimeout=30", "-i", "`"$KeyFile`"", "-l", $PullUser, $HostAlias, "dorin-backup-export")
    }
    # Start-Process writes stdout straight to the file (binary-safe; a PowerShell 5.1 «>» would corrupt the tar).
    $p = Start-Process -FilePath $Ssh -ArgumentList $sshArgs -NoNewWindow -Wait -PassThru `
        -RedirectStandardOutput $Part -RedirectStandardError $ErrFile
    $sshErr = if (Test-Path $ErrFile) { (Get-Content $ErrFile -Raw) } else { "" }
    if ($p.ExitCode -ne 0) { throw "ssh exit $($p.ExitCode): $($sshErr.Trim())" }
    if (-not (Test-Path $Part) -or (Get-Item $Part).Length -lt 1024) { throw "nothing received from the server" }

    New-Item -ItemType Directory -Force $Inc | Out-Null
    & $Tar -xf $Part -C $Inc
    if ($LASTEXITCODE -ne 0) { throw "tar could not unpack the stream (exit $LASTEXITCODE)" }
    $top = @(Get-ChildItem -LiteralPath $Inc -Force)
    if ($top.Count -ne 1 -or -not $top[0].PSIsContainer -or $top[0].Name -notmatch $DayRx) {
        throw "unexpected content (expected exactly one YYYY-MM-DD folder)"
    }
    $Day = $top[0].Name
    $dayDir = $top[0].FullName

    # checksums made on the server
    $sums = Join-Path $dayDir "SHA256SUMS"
    if (-not (Test-Path $sums)) { throw "$Day has no SHA256SUMS" }
    $checked = @()
    foreach ($line in Get-Content $sums) {
        if (-not $line.Trim()) { continue }
        if ($line -notmatch '^([0-9a-fA-F]{64}) [ *]([^/\\]+)$') { throw "bad SHA256SUMS line: $line" }
        $want = $Matches[1].ToLower(); $name = $Matches[2]
        $f = Join-Path $dayDir $name
        if (-not (Test-Path -LiteralPath $f)) { throw "$name listed in SHA256SUMS but missing" }
        $got = (Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash.ToLower()
        if ($got -ne $want) { throw "checksum mismatch: $name" }
        $checked += $name
    }
    if (-not ($checked -contains "db.dump" -or $checked -contains "db.sql.gz")) { throw "no database file in $Day" }

    # T-093c: the original sales files. Each one is kept ONCE in <Dest>\sales-files and the day folder gets a hard link
    # to it: every day folder stays complete, no space is used again for an old file, and deleting an old day folder
    # never deletes the kept copy. (Folders made before T-093c have no SALES.sha256.)
    # T-093f: SALES.sha256 lists ALL sales files; the stream carries only the recent ones (dorin-backup-export), the
    # others must already be kept here. A file on neither side is reported, never invented.
    $salesNote = ""
    $daySales = Join-Path $dayDir "sales"
    $salesList = Join-Path $dayDir "SALES.sha256"
    $missingSales = @()
    if ((Test-Path -LiteralPath $daySales) -and -not (Test-Path -LiteralPath $salesList)) { throw "$Day has sales files but no SALES.sha256" }
    if (Test-Path -LiteralPath $salesList) {
        # T-105 (D-121): the same tidy names as the app; a file renamed on the server is found here by its SHA-256,
        # an old name is removed only when its bytes are kept under the new name (scripts\sales-sync.ps1).
        . (Join-Path $PSScriptRoot "sales-sync.ps1")
        $sync = Sync-SalesFiles -DaySales $daySales -SalesList $salesList -Store (Join-Path $Dest "sales-files")
        $missingSales = @($sync.Missing)
        $salesNote = "; sales files: $($sync.All) ($($sync.Sent) sent, $($sync.New) new, $($sync.Renamed) renamed here, $($sync.Removed) old names removed, $($sync.Aside) kept aside)"
        if ($missingSales.Count -gt 0) {
            $txt = @("These sales files are listed in SALES.sha256 but are not on this PC (not sent: older than 14 days).",
                     "Run once:  .\scripts\pull-server-backup.ps1 -Manual -AllSales", "") + $missingSales
            Set-Content -LiteralPath (Join-Path $dayDir "SALES-MISSING.txt") -Value $txt -Encoding UTF8
            $salesNote += "; WARNING: $($missingSales.Count) sales file(s) missing on this PC (see SALES-MISSING.txt; run -Manual -AllSales)"
        }
    }

    $final = Join-Path $Dest $Day
    if (Test-Path $final) {
        $old = "$final.old-$Stamp"
        Rename-Item -LiteralPath $final -NewName (Split-Path -Leaf $old)
        Move-Item -LiteralPath $dayDir -Destination $final
        Remove-Item -LiteralPath $old -Recurse -Force
    } else {
        Move-Item -LiteralPath $dayDir -Destination $final
    }
    $sizeMb = [math]::Round(((Get-ChildItem -LiteralPath $final -File | Measure-Object Length -Sum).Sum / 1MB), 1)

    # T-067 (D-087): personnel documents unpacked as readable folders (<day>\<personnel>\<full name>\...), so a
    # person's name can be searched in Explorer. Never fatal: the verified uploads.tar.gz stays either way.
    $personnelNote = ""
    $Py = Join-Path $Root ".venv\Scripts\python.exe"
    $upl = Join-Path $final "uploads.tar.gz"
    if ((Test-Path -LiteralPath $upl) -and (Test-Path $Py)) {
        try {
            $pyOut = & $Py -I (Join-Path $PSScriptRoot "extract_personnel.py") $upl $final
            $personnelNote = "; " + (($pyOut | Out-String).Trim())
        } catch {
            $personnelNote = "; personnel unpack failed: $($_.Exception.Message)"
        }
    } elseif (Test-Path -LiteralPath $upl) {
        $personnelNote = "; personnel folder not unpacked (no .venv python)"
    }

    # retention: newest $Keep date folders
    $removed = 0
    Get-ChildItem -LiteralPath $Dest -Directory | Where-Object { $_.Name -match $DayRx } |
        Sort-Object Name -Descending | Select-Object -Skip $Keep | ForEach-Object {
            Remove-Item -LiteralPath $_.FullName -Recurse -Force; $removed++
        }
    Write-Log "OK ($mode): $Day -> $final ($sizeMb MB; checked: $($checked -join ', ')); old folders removed: $removed$personnelNote$salesNote"
    $exitCode = if ($missingSales.Count -gt 0) { 3 } else { 0 }
} catch {
    Write-Log "FAILED ($mode): $($_.Exception.Message)"
    $exitCode = 1
} finally {
    foreach ($t in @($Part, $ErrFile, $Inc)) {
        if (Test-Path -LiteralPath $t) { Remove-Item -LiteralPath $t -Recurse -Force -ErrorAction SilentlyContinue }
    }
}
exit $exitCode
