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
#   the original sales files and SALES.sha256) — T-093f: of sales/ only the files that came in the last
#   $SALES_RECENT_DAYS days (the PC keeps every older one already; SALES.sha256 still lists ALL of them, so the PC sees at
#   once if one is missing). «dorin-backup-export --all-sales» (root only, by hand) sends every sales file — the folder named in
#   /opt/dorin/backups/nightly/LATEST (written by dorin-backup after a complete run), or, when LATEST is missing
#   (backups made before T-044), the newest YYYY-MM-DD folder. Uncompressed tar: the files inside are already compressed.
# The pull key cannot give it any argument (sudoers allows it only WITHOUT arguments; the forced command
#   ignores anything the SSH client asks for), so it can read only this one folder: no shell, no other files, no writes,
#   no deletes. The only argument, --all-sales, is for root by hand.
# Messages go to standard error (standard output is the tar stream). One line per export in /var/log/dorin-backup.log.
set -Eeuo pipefail

NIGHTLY=/opt/dorin/backups/nightly
LOG=/var/log/dorin-backup.log
SALES_RECENT_DAYS=14         # T-093f: a sales file is sent on the nights within 14 days after it came in
export TZ=Asia/Tehran

err() { printf '%s\n' "$*" >&2; }
note() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG" 2>/dev/null || true; }

[[ $EUID -eq 0 ]] || { err "❌ dorin-backup-export must run as root (sudo)."; exit 1; }
ALL_SALES=""
case "${1:-}" in
    "") ;;
    --all-sales) ALL_SALES=1 ;;
    *) err "❌ unknown argument: $1 (only --all-sales)"; exit 1 ;;
esac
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

# T-093f: the list of what is sent — every file at the top of the folder, and of sales/ the recent files only (or all)
list_files() {
    find "$NIGHTLY/$DAY" -mindepth 1 -maxdepth 1 -type f -printf "$DAY/%P\0"
    if [[ -d "$NIGHTLY/$DAY/sales" ]]; then
        if [[ -n "$ALL_SALES" ]]; then
            find "$NIGHTLY/$DAY/sales" -type f -printf "$DAY/sales/%P\0"
        else
            find "$NIGHTLY/$DAY/sales" -type f -mtime "-$SALES_RECENT_DAYS" -printf "$DAY/sales/%P\0"
        fi
    fi
}
n_all=0; [[ -d "$NIGHTLY/$DAY/sales" ]] && n_all=$(find "$NIGHTLY/$DAY/sales" -type f | wc -l)
n_sent=$(list_files | tr -cd '\0' | wc -c)
note "export: $DAY sent (caller: ${SUDO_USER:-root}; files: $n_sent; sales files on the server: $n_all${ALL_SALES:+, all sent})"
err "sending $DAY"
list_files | tar -cf - -C "$NIGHTLY" --no-recursion --null -T -
