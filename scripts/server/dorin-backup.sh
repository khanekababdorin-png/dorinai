#!/usr/bin/env bash
# DORIN AI — nightly server backup on the VPS (T-030).
#
# Usage (as root):   dorin-backup
#   Normally started by the systemd timer dorin-backup.timer every night at 03:00 Asia/Tehran (installed by dorin-update).
#
# Makes /opt/dorin/backups/nightly/<YYYY-MM-DD>/ (Gregorian date, Asia/Tehran) with:
#   db.sql.gz         pg_dump of the app database (gzip)
#   uploads.tar.gz    the uploaded files folder (DORIN_UPLOAD_DIR from the app .env; default /opt/data/live/uploads)
#   SHA256SUMS        checksums of the two files
# Every file is verified (gzip -t / tar -t) before it replaces an older backup of the same day.
# Retention: the newest 30 daily folders + the newest folder of each of the last 12 months; older folders are deleted
#   (only after a successful backup, and only folders named YYYY-MM-DD inside nightly/).
# Lock: the same /run/dorin-deploy.lock as dorin-update / dorin-rollback, so it never runs together with them
#   (waits up to 2 hours for a running update, then gives up).
# Log: /var/log/dorin-backup.log (and the systemd journal: journalctl -u dorin-backup).
# No secrets, IPs or passwords in this file: only DORIN_DB_NAME and DORIN_UPLOAD_DIR are read from the .env;
#   pg_dump runs as the system user postgres (peer login, no password).
set -Eeuo pipefail

APP=/opt/dorin/server
NIGHTLY=/opt/dorin/backups/nightly
LOG=/var/log/dorin-backup.log
LOCK=/run/dorin-deploy.lock
LOCK_WAIT=7200
KEEP_DAILY=30
KEEP_MONTHLY=12
export TZ=Asia/Tehran

[[ $EUID -eq 0 ]] || { echo "❌ این دستور را با root اجرا کنید (sudo dorin-backup)."; exit 1; }

touch "$LOG"
chmod 640 "$LOG"
exec > >(tee -a "$LOG") 2>&1

log() { printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }

WORK=""
STEP="شروع"
fail() {
    log "❌ پشتیبان شبانه ناموفق بود — مرحله: ${STEP}"
    [[ -n "$WORK" && -d "$WORK" ]] && rm -rf -- "$WORK"
    exit 1
}
trap fail ERR

log "==> پشتیبان شبانه شروع شد"
[[ -f "$APP/.env" ]] || { STEP="خواندن $APP/.env"; false; }

# Only one of dorin-update / dorin-rollback / dorin-backup at a time.
STEP="انتظار برای قفل (به‌روزرسانی در حال اجرا)"
exec 9>"$LOCK"
flock -w "$LOCK_WAIT" 9

# Same rule as dorin-update.sh / settings.py; no other .env value is read.
env_value() { sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$APP/.env" | tail -n1 | tr -d "\"'\r"; }
DB_NAME=$(env_value DORIN_DB_NAME); DB_NAME=${DB_NAME:-dorin}
UPLOAD_DIR=$(env_value DORIN_UPLOAD_DIR)
UPLOAD_DIR=${UPLOAD_DIR:-$(dirname "$(dirname "$APP")")/data/live/uploads}   # settings: PROJECT_ROOT/data/live/uploads
UPLOAD_DIR=${UPLOAD_DIR%/}

DAY=$(date +%Y-%m-%d)
DEST="$NIGHTLY/$DAY"
mkdir -p "$NIGHTLY"
chmod 700 /opt/dorin/backups "$NIGHTLY"
WORK=$(mktemp -d "$NIGHTLY/.work-$DAY-XXXXXX")
chmod 700 "$WORK"
umask 077

# ---------------------------------------------------------------- database
STEP="(1) پشتیبان دیتابیس $DB_NAME"
log "$STEP"
( cd / && runuser -u postgres -- pg_dump --no-password "$DB_NAME" ) | gzip -9 > "$WORK/db.sql.gz"
gzip -t "$WORK/db.sql.gz"
# T-038: gzip's harmless "stdout: Broken pipe" (head stops reading after 4 KB) is silenced; gzip -t above is the check.
[[ $(gzip -dc "$WORK/db.sql.gz" 2>/dev/null | head -c 4096 | wc -c) -gt 0 ]] || { log "    فایل دیتابیس خالی است."; false; }
log "    db.sql.gz ($(du -h "$WORK/db.sql.gz" | cut -f1)) — gzip -t سالم"

# ---------------------------------------------------------------- uploads
STEP="(2) پشتیبان فایل‌های بارگذاری‌شده $UPLOAD_DIR"
log "$STEP"
if [[ -d "$UPLOAD_DIR" ]]; then
    rc=0
    tar -czf "$WORK/uploads.tar.gz" --warning=no-file-changed \
        -C "$(dirname "$UPLOAD_DIR")" "$(basename "$UPLOAD_DIR")" || rc=$?
    # GNU tar: 1 = a file changed while being read (still a usable archive); >1 = real error
    [[ $rc -le 1 ]] || { log "    tar خطا داد (کد $rc)."; false; }
    tar -tzf "$WORK/uploads.tar.gz" > /dev/null
    log "    uploads.tar.gz ($(du -h "$WORK/uploads.tar.gz" | cut -f1), $(tar -tzf "$WORK/uploads.tar.gz" | grep -vc '/$' || true) فایل) — tar -t سالم"
else
    log "    هشدار: پوشهٔ $UPLOAD_DIR وجود ندارد (هنوز فایلی بارگذاری نشده؟) — فقط دیتابیس ذخیره شد."
    printf 'upload folder not found at backup time: %s\n' "$UPLOAD_DIR" > "$WORK/uploads-MISSING.txt"
fi

STEP="(3) ثبت checksum و جایگزینی"
log "$STEP"     # T-038: step 3 is logged too (the log went from (2) to (4))
( cd "$WORK" && sha256sum -- *.gz > SHA256SUMS )
# A re-run on the same day replaces that day's folder only after the new one is complete and verified.
if [[ -d "$DEST" ]]; then
    mv -- "$DEST" "$WORK.old"
    mv -- "$WORK" "$DEST"
    rm -rf -- "$WORK.old"
else
    mv -- "$WORK" "$DEST"
fi
WORK=""
log "    ذخیره شد: $DEST"

# ---------------------------------------------------------------- retention
STEP="(4) پاک کردن پشتیبان‌های قدیمی"
log "$STEP (نگه‌داری: $KEEP_DAILY روز آخر + آخرین پشتیبان هر ماه برای $KEEP_MONTHLY ماه)"
declare -A MONTH_SEEN=()
n_daily=0; n_month=0; n_deleted=0
while IFS= read -r day; do
    keep=""
    if (( n_daily < KEEP_DAILY )); then keep=1; n_daily=$((n_daily + 1)); fi
    month=${day:0:7}
    if [[ -z "${MONTH_SEEN[$month]:-}" ]]; then
        MONTH_SEEN[$month]=1
        if (( n_month < KEEP_MONTHLY )); then keep=1; n_month=$((n_month + 1)); fi
    fi
    if [[ -z "$keep" ]]; then
        rm -rf -- "${NIGHTLY:?}/$day"
        log "    پاک شد: $day"
        n_deleted=$((n_deleted + 1))
    fi
done < <(find "$NIGHTLY" -mindepth 1 -maxdepth 1 -type d -regextype posix-extended \
             -regex '.*/[0-9]{4}-[0-9]{2}-[0-9]{2}' -printf '%f\n' | sort -r)
# leftovers of an interrupted run (older than 1 day)
find "$NIGHTLY" -mindepth 1 -maxdepth 1 -type d -name '.work-*' -mtime +0 -exec rm -rf -- {} +
log "    $n_deleted پوشه پاک شد."

trap - ERR
log "✅ پشتیبان شبانه موفق بود — $DEST   (فضای آزاد دیسک: $(df -h --output=avail /opt/dorin/backups | tail -n1 | tr -d ' '))"
