#!/usr/bin/env bash
# DORIN AI — send the newest nightly backup to standard output as a tar stream (T-044).
#
# Usage (as root):   dorin-backup-export > newest.tar
#   Normally NOT typed by hand: the Windows script scripts/pull-server-backup.ps1 calls it over SSH, either
#   - unattended, as the pull-only user dorinpull whose key is forced (authorized_keys «command=») to run exactly
#     «sudo -n /usr/local/bin/dorin-backup-export» and nothing else (set up by install-backup.sh --pull-key), or
#   - by hand, as root through the owner's normal «dorin» SSH alias.
#
# What it sends: one folder <YYYY-MM-DD>/ (db.dump or db.sql.gz, uploads.tar.gz, SHA256SUMS; since T-093c also sales/ with
#   the original sales files and SALES.sha256) — the folder named in
#   /opt/dorin/backups/nightly/LATEST (written by dorin-backup after a complete run), or, when LATEST is missing
#   (backups made before T-044), the newest YYYY-MM-DD folder. Uncompressed tar: the files inside are already compressed.
# It takes NO arguments and ignores anything the SSH client asks for, so the pull key can read only this one folder:
#   no shell, no other files, no writes, no deletes.
# Messages go to standard error (standard output is the tar stream). One line per export in /var/log/dorin-backup.log.
set -Eeuo pipefail

NIGHTLY=/opt/dorin/backups/nightly
LOG=/var/log/dorin-backup.log
export TZ=Asia/Tehran

err() { printf '%s\n' "$*" >&2; }
note() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG" 2>/dev/null || true; }

[[ $EUID -eq 0 ]] || { err "❌ dorin-backup-export must run as root (sudo)."; exit 1; }
[[ -t 1 ]] && { err "❌ Output is a terminal; redirect it to a file: dorin-backup-export > newest.tar"; exit 1; }

DAY=""
if [[ -f "$NIGHTLY/LATEST" ]]; then
    DAY=$(head -n1 "$NIGHTLY/LATEST" | tr -d '\r\n ')
fi
if ! [[ "$DAY" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ && -d "$NIGHTLY/$DAY" ]]; then
    DAY=$(find "$NIGHTLY" -mindepth 1 -maxdepth 1 -type d -regextype posix-extended \
              -regex '.*/[0-9]{4}-[0-9]{2}-[0-9]{2}' -printf '%f\n' 2>/dev/null | sort -r | head -n1)
fi
[[ -n "$DAY" ]] || { err "❌ No nightly backup folder found in $NIGHTLY."; note "export: ❌ no backup folder"; exit 1; }
[[ -f "$NIGHTLY/$DAY/SHA256SUMS" ]] || { err "❌ $NIGHTLY/$DAY has no SHA256SUMS."; note "export: ❌ $DAY without SHA256SUMS"; exit 1; }

note "export: $DAY sent (caller: ${SUDO_USER:-root})"
err "sending $DAY"
exec tar -cf - -C "$NIGHTLY" -- "$DAY"
