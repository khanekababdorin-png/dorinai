#!/usr/bin/env bash
# DORIN AI — return to the previously deployed version (CODE ONLY) on the VPS (T-023).
#
# Usage (as root):   dorin-rollback [COMMIT]
#   COMMIT = commit to redeploy; default = the one saved by dorin-update in /opt/dorin/state/previous_commit
#
# The database is NOT changed (no migrate, no restore). If a migration of the failed version broke the data or
# the old code does not work with the new tables, restore the pre-update dump: the steps are printed at the end.
set -Eeuo pipefail

REPO=/opt/dorin/repo
APP=/opt/dorin/server
WEBSITE=/opt/dorin/website   # T-029: public-site source for the owner's website pages (settings: WEBSITE_SOURCE_DIR = APP/../website)
VENV=/opt/dorin/venv
STATE=/opt/dorin/state
STATIC=/opt/data/staticfiles
SERVICE=dorin
APP_USER=dorin
HEALTH_URL=https://app.khanekababdorin.ir/

STEP="شروع"
fail() {
    echo
    echo "❌ برگشت ناموفق بود — مرحله: ${STEP}"
    echo "   وضعیت سرویس:  systemctl status $SERVICE   گزارش:  journalctl -u $SERVICE -n 50"
    exit 1
}
trap fail ERR

[[ $EUID -eq 0 ]] || { echo "❌ این دستور را با root اجرا کنید (sudo dorin-rollback)."; exit 1; }
exec 9>/run/dorin-deploy.lock
flock -n 9 || { echo "❌ یک به‌روزرسانی، برگشت یا پشتیبان شبانهٔ دیگر در حال اجراست. چند دقیقهٔ دیگر دوباره اجرا کنید."; exit 1; }

TARGET="${1:-}"
if [[ -z "$TARGET" ]]; then
    [[ -s "$STATE/previous_commit" ]] || { echo "❌ نسخهٔ قبلی ثبت نشده است (فایل $STATE/previous_commit نیست)."; exit 1; }
    TARGET=$(cat "$STATE/previous_commit")
fi
CURRENT=""
[[ -s "$STATE/current_commit" ]] && CURRENT=$(cat "$STATE/current_commit")

STEP="آماده‌سازی کد نسخهٔ قبلی"
TARGET=$(git -C "$REPO" rev-parse --verify "${TARGET}^{commit}")
echo "==> برگشت از ${CURRENT:0:7} به $(git -C "$REPO" log --oneline -1 "$TARGET")"
git -C "$REPO" checkout --quiet --force --detach "$TARGET"

STEP="کپی کد"
rsync -a --delete \
    --exclude='/.env' --exclude='/data/' --exclude='__pycache__/' --exclude='*.pyc' \
    --exclude='*.sqlite3' \
    "$REPO/src/server/" "$APP/"
mkdir -p "$WEBSITE"
rsync -a --delete "$REPO/src/website/" "$WEBSITE/"   # T-029: without it the owner website menu gave Server Error 500
echo "$TARGET" > "$STATE/current_commit"
[[ -n "$CURRENT" && "$CURRENT" != "$TARGET" ]] && echo "$CURRENT" > "$STATE/previous_commit"

STEP="نصب کتابخانه‌ها"
"$VENV/bin/pip" install --quiet --disable-pip-version-check \
    -r "$APP/requirements.txt" -r "$APP/requirements-postgres.txt"

STEP="collectstatic"
(cd "$APP" && "$VENV/bin/python" manage.py collectstatic --noinput --verbosity 0)

STEP="راه‌اندازی دوباره"
chown -R "$APP_USER:$APP_USER" "$APP" "$WEBSITE" "$STATIC"
chmod 600 "$APP/.env"
systemctl restart "$SERVICE"

STEP="بررسی سلامت سایت"
CODE=000
for _ in $(seq 1 15); do
    sleep 2
    CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$HEALTH_URL" || true)
    [[ "$CODE" == "200" || "$CODE" == "302" ]] && break
done
trap - ERR

# Migrations added by the version we left: the database may still have their tables/columns.
NEWER_MIGRATIONS=""
if [[ -n "$CURRENT" ]] && git -C "$REPO" cat-file -e "$CURRENT^{commit}" 2>/dev/null; then
    NEWER_MIGRATIONS=$(git -C "$REPO" diff --name-only --diff-filter=A "$TARGET" "$CURRENT" -- 'src/server/apps/*/migrations/*.py' || true)
fi
BACKUP=$(cat "$STATE/last_backup" 2>/dev/null || echo "/opt/dorin/backups/pre-update-<زمان>.sql.gz")
DB_NAME=$(sed -n 's/^[[:space:]]*DORIN_DB_NAME[[:space:]]*=[[:space:]]*//p' "$APP/.env" | tail -n1 | tr -d "\"'\r")
DB_NAME=${DB_NAME:-dorin}

echo
if [[ "$CODE" == "200" || "$CODE" == "302" ]] && systemctl is-active --quiet "$SERVICE"; then
    echo "✅ برگشت انجام شد — نسخه ${TARGET:0:7} اجرا می‌شود (پاسخ سایت: $CODE). دیتابیس تغییری نکرد."
else
    echo "❌ کد برگشت داده شد ولی سایت درست پاسخ نمی‌دهد (پاسخ: $CODE). احتمالاً دیتابیس باید برگردانده شود (پایین)."
fi

if [[ -n "$NEWER_MIGRATIONS" ]]; then
    echo
    echo "⚠ نسخه‌ای که از آن برگشتید این مایگریشن‌ها را داشت (ممکن است روی دیتابیس اجرا شده باشند):"
    echo "$NEWER_MIGRATIONS" | sed 's/^/    /'
fi
cat <<EOF

اگر مایگریشن داده‌ها را خراب کرده یا برنامه با این نسخه خطا می‌دهد، دیتابیس را به پیش از به‌روزرسانی برگردانید.
توجه: هر چیزی که بعد از آن پشتیبان ثبت شده از بین می‌رود. دستورها (با root، به ترتیب):

    systemctl stop $SERVICE
    runuser -u postgres -- pg_dump $DB_NAME | gzip > /opt/dorin/backups/before-restore-\$(date +%Y%m%d-%H%M%S).sql.gz
    runuser -u postgres -- dropdb $DB_NAME
    runuser -u postgres -- createdb -O $APP_USER $DB_NAME
    gzip -dc $BACKUP | runuser -u postgres -- psql --quiet --set ON_ERROR_STOP=1 $DB_NAME
    systemctl start $SERVICE

(فهرست همهٔ پشتیبان‌ها:  ls -lt /opt/dorin/backups/)
EOF
