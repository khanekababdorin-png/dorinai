#!/usr/bin/env bash
# DORIN AI — one-command app update on the VPS (T-023).
#
# Usage (as root):   dorin-update [REF]
#   REF = git branch/tag/commit to deploy; default origin/feature/shahin-central-account-files
#
# Steps: (a) pg_dump backup (stop on failure) -> (b) git fetch + checkout REF in the read-only clone
#        -> (c) remember the previously deployed commit for rollback -> (d) rsync code (keeps .env, data)
#        -> (e) pip install -> (f) migrate, collectstatic, check --deploy -> (g) chown, restart, health check.
# T-029b self-update: right after (b), if scripts/server/dorin-update.sh or dorin-rollback.sh in the checked-out
#        commit differs from the copy in /usr/local/bin, it is installed there (install -m 750 -o root -g root);
#        if dorin-update itself changed, the NEW dorin-update is re-exec'd ONCE for the same commit
#        (env flag DORIN_UPDATE_REEXEC=1 stops a loop; the lock and the step (a) backup are handed over).
# T-030: (a) also saves the uploads folder (pre-update-<time>-uploads.tar.gz); (b2) also installs dorin-backup and,
#        when /etc/systemd/system/dorin-backup.timer is missing, installs + enables the nightly 03:00 backup timer.
# No secrets, IPs or passwords in this file: the database name is read from the app's .env.
set -Eeuo pipefail

REF="${1:-origin/feature/shahin-central-account-files}"

REPO=/opt/dorin/repo
BIN=/usr/local/bin           # T-029b: installed commands dorin-update / dorin-rollback
APP=/opt/dorin/server
WEBSITE=/opt/dorin/website   # T-029: public-site source for the owner's website pages (settings: WEBSITE_SOURCE_DIR = APP/../website)
VENV=/opt/dorin/venv
BACKUPS=/opt/dorin/backups
STATE=/opt/dorin/state
STATIC=/opt/data/staticfiles
SERVICE=dorin
APP_USER=dorin
HEALTH_URL=https://app.khanekababdorin.ir/
KEEP_BACKUPS=10
SYSTEMD=/etc/systemd/system  # T-030: dorin-backup.service / dorin-backup.timer

STEP="شروع"
fail() {
    echo
    echo "❌ به‌روزرسانی ناموفق بود — مرحله: ${STEP}"
    if [[ -n "${NEW_COMMIT_DEPLOYED:-}" ]]; then
        echo "   کد جدید کپی شده است. برای برگشت به نسخهٔ قبلی:  dorin-rollback"
    else
        echo "   کد برنامه تغییری نکرده است؛ نسخهٔ قبلی هنوز در حال اجراست."
    fi
    [[ -n "${BACKUP_FILE:-}" ]] && echo "   پشتیبان دیتابیس پیش از به‌روزرسانی: ${BACKUP_FILE}"
    [[ -n "${UPLOADS_BACKUP:-}" ]] && echo "   پشتیبان فایل‌های بارگذاری‌شده: ${UPLOADS_BACKUP}"
    exit 1
}
trap fail ERR

[[ $EUID -eq 0 ]] || { echo "❌ این دستور را با root اجرا کنید (sudo dorin-update)."; exit 1; }
for d in "$REPO/.git" "$APP" "$VENV"; do
    [[ -e "$d" ]] || { echo "❌ مسیر پیدا نشد: $d (راهنما: docs/deploy/update-setup.md)"; exit 1; }
done
[[ -f "$APP/.env" ]] || { echo "❌ فایل $APP/.env پیدا نشد."; exit 1; }

# Only one update/rollback at a time.
# T-029b: after a self-update re-exec, fd 9 (already locked by the previous run) is inherited; keep it.
if [[ "${DORIN_UPDATE_REEXEC:-}" == "1" ]] && { true >&9; } 2>/dev/null; then
    :
else
    exec 9>/run/dorin-deploy.lock
fi
flock -n 9 || { echo "❌ یک به‌روزرسانی، برگشت یا پشتیبان شبانهٔ دیگر در حال اجراست. چند دقیقهٔ دیگر دوباره اجرا کنید."; exit 1; }

mkdir -p "$BACKUPS" "$STATE"
chmod 700 "$BACKUPS" "$STATE"

manage() { (cd "$APP" && "$VENV/bin/python" manage.py "$@"); }

# Database name from .env (DORIN_DB_NAME, default "dorin"), same rule as settings.py.
DB_NAME=$(sed -n 's/^[[:space:]]*DORIN_DB_NAME[[:space:]]*=[[:space:]]*//p' "$APP/.env" | tail -n1 | tr -d "\"'\r")
DB_NAME=${DB_NAME:-dorin}
# T-030: uploads folder, same rule as settings.py (DORIN_UPLOAD_DIR, default PROJECT_ROOT/data/live/uploads = /opt/data/live/uploads).
UPLOAD_DIR=$(sed -n 's/^[[:space:]]*DORIN_UPLOAD_DIR[[:space:]]*=[[:space:]]*//p' "$APP/.env" | tail -n1 | tr -d "\"'\r")
UPLOAD_DIR=${UPLOAD_DIR:-$(dirname "$(dirname "$APP")")/data/live/uploads}
UPLOAD_DIR=${UPLOAD_DIR%/}

# ---------------------------------------------------------------- (a) database backup
STEP="(a) پشتیبان دیتابیس"
echo "==> $STEP: $DB_NAME"
PREV_BACKUP="${DORIN_UPDATE_BACKUP_FILE:-}"
if [[ "${DORIN_UPDATE_REEXEC:-}" == "1" && "$PREV_BACKUP" == "$BACKUPS"/pre-update-*.sql.gz && -s "$PREV_BACKUP" ]]         && gzip -t "$PREV_BACKUP"; then
    # T-029b: re-exec after a self-update — the backup taken seconds ago by the previous run is reused.
    BACKUP_FILE="$PREV_BACKUP"
    echo "    پشتیبان همین اجرا (پیش از نصب اسکریپت جدید): $BACKUP_FILE"
else
    STAMP=$(date +%Y%m%d-%H%M%S)
    BACKUP_FILE="$BACKUPS/pre-update-$STAMP.sql.gz"
    ( umask 077; cd / && runuser -u postgres -- pg_dump --no-password "$DB_NAME" | gzip -9 > "$BACKUP_FILE.part" )
    gzip -t "$BACKUP_FILE.part"
    [[ $(gzip -dc "$BACKUP_FILE.part" | head -c 4096 | wc -c) -gt 0 ]] || { echo "پشتیبان خالی است."; false; }
    mv "$BACKUP_FILE.part" "$BACKUP_FILE"
    echo "    $BACKUP_FILE ($(du -h "$BACKUP_FILE" | cut -f1))"
fi
echo "$BACKUP_FILE" > "$STATE/last_backup"
# keep only the newest $KEEP_BACKUPS pre-update dumps
ls -1t "$BACKUPS"/pre-update-*.sql.gz 2>/dev/null | tail -n +$((KEEP_BACKUPS + 1)) | xargs -r rm -f --

# T-030: uploads folder next to the dump (same time stamp); reused in a re-exec when already made and readable.
STEP="(a) پشتیبان فایل‌های بارگذاری‌شده"
echo "==> $STEP: $UPLOAD_DIR"
UPLOADS_FILE="${BACKUP_FILE%.sql.gz}-uploads.tar.gz"
if [[ -s "$UPLOADS_FILE" ]] && tar -tzf "$UPLOADS_FILE" > /dev/null 2>&1; then
    UPLOADS_BACKUP="$UPLOADS_FILE"
    echo "    پشتیبان همین اجرا: $UPLOADS_BACKUP"
elif [[ -d "$UPLOAD_DIR" ]]; then
    rc=0
    ( umask 077; tar -czf "$UPLOADS_FILE.part" --warning=no-file-changed \
        -C "$(dirname "$UPLOAD_DIR")" "$(basename "$UPLOAD_DIR")" ) || rc=$?
    [[ $rc -le 1 ]] || { echo "    tar خطا داد (کد $rc)."; false; }   # 1 = a file changed while read; archive usable
    tar -tzf "$UPLOADS_FILE.part" > /dev/null
    mv "$UPLOADS_FILE.part" "$UPLOADS_FILE"
    UPLOADS_BACKUP="$UPLOADS_FILE"
    echo "    $UPLOADS_BACKUP ($(du -h "$UPLOADS_BACKUP" | cut -f1))"
else
    echo "    هشدار: پوشهٔ $UPLOAD_DIR وجود ندارد (هنوز فایلی بارگذاری نشده؟) — فقط دیتابیس ذخیره شد."
fi
ls -1t "$BACKUPS"/pre-update-*-uploads.tar.gz 2>/dev/null | tail -n +$((KEEP_BACKUPS + 1)) | xargs -r rm -f --

# ---------------------------------------------------------------- (b) fetch + checkout
STEP="(b) دریافت کد از GitHub"
echo "==> $STEP: $REF"
git -C "$REPO" fetch --prune --tags origin
NEW_COMMIT=$(git -C "$REPO" rev-parse --verify "${REF}^{commit}")
git -C "$REPO" checkout --quiet --force --detach "$NEW_COMMIT"
echo "    $(git -C "$REPO" log --oneline -1 "$NEW_COMMIT")"

# ---------------------------------------------------------------- (b2) self-update of the two commands (T-029b)
STEP="(b2) به‌روزرسانی خودِ دستورها"
SELF_CHANGED=""
for name in dorin-update dorin-rollback dorin-backup dorin-backup-export; do   # T-044: + dorin-backup-export
    src="$REPO/scripts/server/$name.sh"
    dst="$BIN/$name"
    [[ -f "$src" ]] || { echo "    هشدار: $src در این نسخه نیست؛ $dst دست نخورد."; continue; }
    if ! cmp -s "$src" "$dst"; then
        install -m 750 -o root -g root "$src" "$dst"
        echo "    $dst از نسخهٔ ${NEW_COMMIT:0:7} نصب شد."
        [[ "$name" == "dorin-update" ]] && SELF_CHANGED=1
    fi
done
if [[ -n "$SELF_CHANGED" ]]; then
    if [[ "${DORIN_UPDATE_REEXEC:-}" == "1" ]]; then
        echo "    هشدار: dorin-update پس از اجرای دوباره هم تغییر کرد؛ برای جلوگیری از حلقه، ادامه با همین اجرا."
    else
        echo "==> اجرای دوبارهٔ dorin-update جدید برای همین نسخه (${NEW_COMMIT:0:7})"
        trap - ERR
        DORIN_UPDATE_REEXEC=1 DORIN_UPDATE_BACKUP_FILE="$BACKUP_FILE" exec "$BIN/dorin-update" "$NEW_COMMIT"
    fi
fi

# T-030: nightly backup timer — installed and enabled only when missing (an existing timer is never changed).
STEP="(b2) نصب زمان‌بندی پشتیبان شبانه"
if [[ ! -e "$SYSTEMD/dorin-backup.timer" ]]; then
    if [[ -x "$BIN/dorin-backup" && -f "$REPO/scripts/server/systemd/dorin-backup.timer" ]]; then
        install -m 644 -o root -g root "$REPO/scripts/server/systemd/dorin-backup.service" "$SYSTEMD/dorin-backup.service"
        install -m 644 -o root -g root "$REPO/scripts/server/systemd/dorin-backup.timer" "$SYSTEMD/dorin-backup.timer"
        systemctl daemon-reload
        systemctl enable --now dorin-backup.timer
        echo "    پشتیبان شبانه فعال شد (هر شب ساعت ۰۳:۰۰ تهران): $(systemctl show -p NextElapseUSecRealtime --value dorin-backup.timer)"
    else
        echo "    هشدار: dorin-backup یا فایل زمان‌بندی در این نسخه نیست؛ پشتیبان شبانه نصب نشد."
    fi
fi

# ---------------------------------------------------------------- (c) remember previous commit
STEP="(c) ثبت نسخهٔ قبلی"
OLD_COMMIT=""
[[ -s "$STATE/current_commit" ]] && OLD_COMMIT=$(cat "$STATE/current_commit")
if [[ -n "$OLD_COMMIT" && "$OLD_COMMIT" != "$NEW_COMMIT" ]]; then
    echo "$OLD_COMMIT" > "$STATE/previous_commit"
    echo "    نسخهٔ قبلی برای برگشت: ${OLD_COMMIT:0:7}"
elif [[ -z "$OLD_COMMIT" ]]; then
    echo "    اولین اجرا: نسخهٔ قبلی از Git ثبت نشده است (برگشت با Git برای این بار ممکن نیست)."
fi
if [[ -n "$OLD_COMMIT" ]] && git -C "$REPO" cat-file -e "$OLD_COMMIT^{commit}" 2>/dev/null; then
    NEW_MIGRATIONS=$(git -C "$REPO" diff --name-only --diff-filter=A "$OLD_COMMIT" "$NEW_COMMIT" -- 'src/server/apps/*/migrations/*.py' | wc -l)
    echo "    مایگریشن‌های تازه در این نسخه: $NEW_MIGRATIONS"
fi

# ---------------------------------------------------------------- (d) copy code
STEP="(d) کپی کد"
echo "==> $STEP"
NEW_COMMIT_DEPLOYED=1
rsync -a --delete \
    --exclude='/.env' --exclude='/data/' --exclude='__pycache__/' --exclude='*.pyc' \
    --exclude='*.sqlite3' \
    "$REPO/src/server/" "$APP/"
mkdir -p "$WEBSITE"
rsync -a --delete "$REPO/src/website/" "$WEBSITE/"   # T-029: without it the owner website menu gave Server Error 500
echo "$NEW_COMMIT" > "$STATE/current_commit"
# T-039 (D-049): the app version that is being installed (src/server/VERSION: version=…, pilot=true/false)
app_version() { local v p; v=$(sed -n 's/^version=//p' "$APP/VERSION" 2>/dev/null | tr -d '\r'); p=$(sed -n 's/^pilot=//p' "$APP/VERSION" 2>/dev/null | tr -d '\r')
    [[ -n "$v" ]] && printf '%s%s' "$v" "$([[ "$p" == "true" ]] && echo ' (آزمایشی)')" || printf 'نامشخص (فایل VERSION نیست)'; }
echo "    نسخه‌ی برنامه: $(app_version)"

# ---------------------------------------------------------------- (e) dependencies
STEP="(e) نصب کتابخانه‌ها"
echo "==> $STEP"
"$VENV/bin/pip" install --quiet --disable-pip-version-check \
    -r "$APP/requirements.txt" -r "$APP/requirements-postgres.txt"

# ---------------------------------------------------------------- (f) migrate, static, checks
STEP="(f) migrate"
echo "==> $STEP"
manage migrate --noinput
STEP="(f) collectstatic"
echo "==> $STEP"
manage collectstatic --noinput --verbosity 0
STEP="(f) check --deploy"
echo "==> $STEP"
manage check --deploy

# ---------------------------------------------------------------- (g) ownership, restart, health
STEP="(g) مالکیت فایل‌ها و راه‌اندازی دوباره"
echo "==> $STEP"
chown -R "$APP_USER:$APP_USER" "$APP" "$WEBSITE" "$STATIC"
chmod 600 "$APP/.env"
systemctl restart "$SERVICE"

STEP="(g) بررسی سلامت سایت"
echo "==> $STEP: $HEALTH_URL"
CODE=000
for _ in $(seq 1 15); do
    sleep 2
    CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$HEALTH_URL" || true)
    [[ "$CODE" == "200" || "$CODE" == "302" ]] && break
done
systemctl is-active --quiet "$SERVICE" || { echo "    سرویس $SERVICE فعال نیست:  journalctl -u $SERVICE -n 50"; false; }
[[ "$CODE" == "200" || "$CODE" == "302" ]] || { echo "    پاسخ سایت: $CODE (انتظار 200 یا 302)"; false; }

trap - ERR
echo
echo "✅ به‌روزرسانی موفق بود — نسخه‌ی برنامه $(app_version)، کامیت ${NEW_COMMIT:0:7} اجرا می‌شود (پاسخ سایت: $CODE). پشتیبان: $BACKUP_FILE"
if [[ -n "${UPLOADS_BACKUP:-}" ]]; then echo "   پشتیبان فایل‌های بارگذاری‌شده: $UPLOADS_BACKUP"; fi
