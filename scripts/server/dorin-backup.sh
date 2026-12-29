#!/usr/bin/env bash
# DORIN AI — nightly server backup on the VPS (T-030).
#
# Usage (as root):   dorin-backup
#   Normally started by the systemd timer dorin-backup.timer every night at 03:00 Asia/Tehran (installed by dorin-update
#   or by scripts/server/install-backup.sh, T-044).
#
# Makes /opt/dorin/backups/nightly/<YYYY-MM-DD>/ (Gregorian date, Asia/Tehran) with:
#   db.dump           pg_dump of the app database in custom format (-Fc, compressed; restore with pg_restore) — T-044.
#                     Folders made before T-044 hold db.sql.gz (plain SQL, gzip) instead; both restore steps are in
#                     docs/deploy/backup-setup.md.
#   uploads.tar.gz    the uploaded files folder (DORIN_UPLOAD_DIR from the app .env; default /opt/data/live/uploads)
#                     (T-093c: without its sales/ folder, which is the next item)
#   sales/            T-093c: ALL original sales files, as hard links to /opt/dorin/backups/sales-files (each file is
#                     copied there once; a night adds only the new files and uses no space for the old ones)
#                     (T-093f: the same readable folders as the app; T-105: sales/<branch>/1405-10-02.xlsx, replaced /
#                     voided files sales/<branch>/old/…; dorin-backup-export sends only the recent ones to the PC,
#                     which keeps the others already and finds a renamed one by its SHA-256)
#   SALES.sha256      checksums of the files in sales/ (ALL of them: the PC checks its own copies against it)
#   SHA256SUMS        checksums of the two files (db.dump, uploads.tar.gz)
# Every file is verified (pg_restore --list / tar -t) before it replaces an older backup of the same day.
# T-044: after a successful run, /opt/dorin/backups/nightly/LATEST holds the newest folder name (read by
#   dorin-backup-export, which the Windows script scripts/pull-server-backup.ps1 calls).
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
SALES_STORE=/opt/dorin/backups/sales-files     # T-093c: one copy of every sales file (T-105: a mirror of the app folder)
SALES_ORPHANS=/opt/dorin/backups/sales-files-orphans   # T-105: a store file found nowhere in the app folder (never deleted)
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
# T-044: custom format (-Fc, compressed by pg_dump itself) instead of plain SQL + gzip; written by root from stdout,
#   so the postgres user never needs access to the backup folder.
( cd / && runuser -u postgres -- pg_dump --no-password --format=custom --compress=9 "$DB_NAME" ) > "$WORK/db.dump"
[[ -s "$WORK/db.dump" ]] || { log "    فایل دیتابیس خالی است."; false; }
# pg_restore --list reads the whole table of contents: a truncated or non-custom file fails here.
pg_restore --list "$WORK/db.dump" > "$WORK/.toc"          # set -e: a failure here stops the backup
n_toc=$(grep -vc '^;' "$WORK/.toc" || true); rm -f -- "$WORK/.toc"
[[ $n_toc -gt 0 ]] || { log "    فهرست داخل فایل دیتابیس خالی است."; false; }
log "    db.dump ($(du -h "$WORK/db.dump" | cut -f1), $n_toc مورد در فهرست) — pg_restore --list سالم"

# ---------------------------------------------------------------- uploads
STEP="(2) پشتیبان فایل‌های بارگذاری‌شده $UPLOAD_DIR"
log "$STEP"
if [[ -d "$UPLOAD_DIR" ]]; then
    rc=0
    # T-093c: the sales files have their own step (2b); an upload not confirmed yet is not a record
    base=$(basename "$UPLOAD_DIR")
    tar -czf "$WORK/uploads.tar.gz" --warning=no-file-changed --anchored \
        --exclude="$base/sales" --exclude="$base/sales-draft" \
        -C "$(dirname "$UPLOAD_DIR")" "$base" || rc=$?
    # GNU tar: 1 = a file changed while being read (still a usable archive); >1 = real error
    [[ $rc -le 1 ]] || { log "    tar خطا داد (کد $rc)."; false; }
    tar -tzf "$WORK/uploads.tar.gz" > /dev/null
    log "    uploads.tar.gz ($(du -h "$WORK/uploads.tar.gz" | cut -f1), $(tar -tzf "$WORK/uploads.tar.gz" | grep -vc '/$' || true) فایل) — tar -t سالم"
else
    log "    هشدار: پوشهٔ $UPLOAD_DIR وجود ندارد (هنوز فایلی بارگذاری نشده؟) — فقط دیتابیس ذخیره شد."
    printf 'upload folder not found at backup time: %s\n' "$UPLOAD_DIR" > "$WORK/uploads-MISSING.txt"
fi

# ---------------------------------------------------------------- sales files (T-093c, T-105)
# T-105 (D-121): the app now RENAMES a sales file when its date is found or changed (sales/<branch>/1405-10-02.xlsx,
# replaced / voided files in sales/<branch>/old/). So $SALES_STORE is a MIRROR of the app's sales folder (same paths,
# same bytes) instead of «each path copied once» (T-093c, superseded 1405/10/09). A store file whose path is gone is
# removed only when its bytes are still in the app folder under another name (a rename); otherwise it is moved to
# $SALES_ORPHANS — never deleted. The day folder still gets hard links to the store: every day folder is complete by
# itself, and deleting an old day folder (step 4) never deletes a file. Hidden work folders (.new, .moving) are skipped.
# >>> sales_mirror (T-105; run by apps/salesfiles/tests_t105.py with GNU bash)
sales_mirror() {
    local src=$1 store=$2 orphans=$3 rel sum dst i n_new=0 n_gone=0 n_orph=0
    local -A want=() keep=()
    mkdir -p "$store"
    find "$store" -type f -name '*.part' -delete                  # half-copied file of an interrupted run
    if [[ -d "$src" ]]; then
        while IFS= read -r -d '' rel; do
            rel=${rel#./}
            want["$rel"]=1
            if [[ -f "$store/$rel" ]] && cmp -s -- "$src/$rel" "$store/$rel"; then continue; fi
            if [[ -f "$store/$rel" ]]; then                       # the path now holds other bytes: old bytes aside
                mkdir -p "$store/.replaced/$(dirname "$rel")"
                mv -- "$store/$rel" "$store/.replaced/$rel.$(date +%s%N)"
            fi
            mkdir -p "$store/$(dirname "$rel")"
            cp -- "$src/$rel" "$store/$rel.part"
            cmp -s -- "$src/$rel" "$store/$rel.part"
            mv -- "$store/$rel.part" "$store/$rel"
            n_new=$((n_new + 1))
        done < <(cd "$src" && find . -type f ! -path '*/.*' -print0)
        while read -r sum _; do keep["$sum"]=1; done < <(cd "$src" && find . -type f ! -path '*/.*' -print0 | xargs -0 -r sha256sum --)
    fi
    while IFS= read -r -d '' rel; do
        rel=${rel#./}
        [[ -n "${want[$rel]:-}" ]] && continue
        sum=$(sha256sum -- "$store/$rel" | cut -d' ' -f1)
        if [[ -n "${keep[$sum]:-}" ]]; then                        # renamed: the same bytes are under the new name
            rm -f -- "$store/$rel"
            n_gone=$((n_gone + 1))
        else                                                       # nowhere else: kept aside, never deleted
            dst="$orphans/${rel#.replaced/}"; i=2
            while [[ -e "$dst" ]]; do dst="$orphans/${rel#.replaced/}.$i"; i=$((i + 1)); done
            mkdir -p "$(dirname "$dst")"
            mv -- "$store/$rel" "$dst"
            n_orph=$((n_orph + 1))
        fi
    done < <(cd "$store" && find . -type f -print0)
    find "$store" -mindepth 1 -type d -empty -delete
    echo "$n_new $n_gone $n_orph"
}
# <<< sales_mirror
STEP="(2b) پشتیبان فایل‌های فروش (آینه‌ی پوشه‌های مرتب برنامه)"
log "$STEP"
mkdir -p "$SALES_STORE"
chmod 700 "$SALES_STORE"
mirror_out=$(sales_mirror "$UPLOAD_DIR/sales" "$SALES_STORE" "$SALES_ORPHANS")    # a failure stops the backup (set -E)
read -r n_new n_gone n_orph <<< "$mirror_out"
n_sales=$(find "$SALES_STORE" -type f | wc -l)
if (( n_sales > 0 )); then
    cp -al -- "$SALES_STORE" "$WORK/sales"
    ( cd "$WORK/sales" && find . -type f -print0 | sort -z | xargs -0 sha256sum -- ) > "$WORK/SALES.sha256"
fi
log "    $n_new فایل تازه یا با نام تازه، $n_gone نام قدیمی برداشته شد، $n_orph فایل کنار گذاشته شد ($SALES_ORPHANS)، جمعاً $n_sales فایل فروش"

STEP="(3) ثبت checksum و جایگزینی"
log "$STEP"     # T-038: step 3 is logged too (the log went from (2) to (4))
# T-044: explicit list (the old «*.gz» glob would fail when uploads.tar.gz is missing and the dump is db.dump)
( cd "$WORK" && files=(db.dump); [[ -f uploads.tar.gz ]] && files+=(uploads.tar.gz); sha256sum -- "${files[@]}" > SHA256SUMS )
# A re-run on the same day replaces that day's folder only after the new one is complete and verified.
if [[ -d "$DEST" ]]; then
    mv -- "$DEST" "$WORK.old"
    mv -- "$WORK" "$DEST"
    rm -rf -- "$WORK.old"
else
    mv -- "$WORK" "$DEST"
fi
WORK=""
# T-044: pointer to the newest complete folder (written atomically; read by dorin-backup-export)
printf '%s
' "$DAY" > "$NIGHTLY/.LATEST.tmp" && mv -f -- "$NIGHTLY/.LATEST.tmp" "$NIGHTLY/LATEST"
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
