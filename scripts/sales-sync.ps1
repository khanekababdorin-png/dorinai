# DORIN AI - T-105 (D-121): put the sales files of one pulled night folder into backups\server\sales-files with the
# SAME tidy names as the app (sales-files\<branch>\1405-10-02.xlsx, replaced / voided files in <branch>\old\).
# Dot-sourced by pull-server-backup.ps1; tested by src/server/apps/salesfiles/tests_t105.py. Never connects anywhere.
#
# Rules
#   * SALES.sha256 (made on the server) lists EVERY sales file with its SHA-256. A listed file is taken from the stream
#     (sent: the recent ones) or, when it was not sent, from this PC's own copy - also when that copy still has an OLD
#     name (found by its SHA-256; this is how a file renamed on the server gets its new name here without a download).
#   * Plain files, not inside an archive; the night folder gets a hard link to each kept file (as before, T-093c).
#   * A kept file under an old name is DELETED ONLY when the same bytes are kept under the listed new name; any other
#     unlisted file is moved to sales-files\_not-on-server\ - never deleted.
#   * A listed file that is neither sent nor on this PC is reported (Missing), never invented.
function Get-DorinSha([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLower()
}

function Move-DorinAside([string]$Path, [string]$Target) {
    $dst = $Target; $i = 2
    while (Test-Path -LiteralPath $dst) { $dst = "$Target.$i"; $i++ }
    New-Item -ItemType Directory -Force (Split-Path -Parent $dst) | Out-Null
    Move-Item -LiteralPath $Path -Destination $dst
    return $dst
}

function Sync-SalesFiles {
    param([string]$DaySales, [string]$SalesList, [string]$Store)
    $res = [pscustomobject]@{ All = 0; Sent = 0; New = 0; Renamed = 0; Removed = 0; Aside = 0; Missing = @() }
    New-Item -ItemType Directory -Force $Store | Out-Null
    $storeFull = (Resolve-Path -LiteralPath $Store).Path.TrimEnd('\')
    $asideRoot = Join-Path $storeFull "_not-on-server"
    $moving = Join-Path $storeFull "_moving"

    # 1. what the server lists
    $listed = [ordered]@{}
    foreach ($line in Get-Content -LiteralPath $SalesList) {
        if (-not $line.Trim()) { continue }
        if ($line -notmatch '^([0-9a-fA-F]{64}) [ *]\./([A-Za-z0-9_\-/]+\.xlsx)$') { throw "bad SALES.sha256 line: $line" }
        $listed[$Matches[2].Replace("/", "\")] = $Matches[1].ToLower()
    }

    # 2. what this PC keeps already (old names included): SHA-256 -> path
    $byHash = @{}
    foreach ($f in @(Get-ChildItem -LiteralPath $storeFull -File -Recurse)) {
        $h = Get-DorinSha $f.FullName
        if (-not $byHash.ContainsKey($h)) { $byHash[$h] = $f.FullName }
    }

    # 3. every listed file at its listed name
    $placed = @{}
    foreach ($rel in @($listed.Keys)) {
        $want = $listed[$rel]
        $src = Join-Path $DaySales $rel
        $kept = Join-Path $storeFull $rel
        $sent = Test-Path -LiteralPath $src
        if ($sent) {
            $res.Sent++
            if ((Get-DorinSha $src) -ne $want) { throw "checksum mismatch: $rel" }
        }
        $keptHash = $null
        if (Test-Path -LiteralPath $kept) { $keptHash = Get-DorinSha $kept }
        if ($keptHash -ne $want) {
            if ($keptHash) {                       # other bytes on this name: aside until step 4 decides
                $parked = Move-DorinAside $kept (Join-Path $moving ([guid]::NewGuid().ToString() + ".xlsx"))
                if ($byHash[$keptHash] -eq $kept) { $byHash[$keptHash] = $parked }
            }
            New-Item -ItemType Directory -Force (Split-Path -Parent $kept) | Out-Null
            if ($sent) {
                Copy-Item -LiteralPath $src -Destination $kept
                $res.New++
            } elseif ($byHash.ContainsKey($want) -and (Test-Path -LiteralPath $byHash[$want])) {
                Copy-Item -LiteralPath $byHash[$want] -Destination $kept
                $res.Renamed++
            } else {
                $res.Missing += $rel.Replace("\", "/")
                continue
            }
            if ((Get-DorinSha $kept) -ne $want) { throw "kept sales file differs: $rel" }
            $byHash[$want] = $kept
        }
        $placed[$want] = $true
        if ($sent) { Remove-Item -LiteralPath $src -Force }
        New-Item -ItemType Directory -Force (Split-Path -Parent $src) | Out-Null
        New-Item -ItemType HardLink -Path $src -Value $kept | Out-Null
        $res.All++
    }

    # 4. files under an old name: removed only when the same bytes are kept under the new name, else kept aside
    foreach ($f in @(Get-ChildItem -LiteralPath $storeFull -File -Recurse)) {
        $rel = $f.FullName.Substring($storeFull.Length + 1)
        if ($listed.Contains($rel)) { continue }
        $h = Get-DorinSha $f.FullName
        if ($placed.ContainsKey($h)) {
            Remove-Item -LiteralPath $f.FullName -Force
            $res.Removed++
        } elseif (-not $rel.StartsWith("_not-on-server\")) {
            $inner = $rel
            if ($inner.StartsWith("_moving\")) { $inner = $inner.Substring(8) }
            Move-DorinAside $f.FullName (Join-Path $asideRoot $inner) | Out-Null
            $res.Aside++
        }
    }
    # empty folders left by old names (never the store itself)
    Get-ChildItem -LiteralPath $storeFull -Directory -Recurse | Sort-Object { $_.FullName.Length } -Descending |
        Where-Object { -not (Get-ChildItem -LiteralPath $_.FullName -Force) } | ForEach-Object { Remove-Item -LiteralPath $_.FullName }
    return $res
}
