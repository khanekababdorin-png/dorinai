#!/usr/bin/env bash
# DORIN AI — one-time installer for the nightly server backup and the pull-only backup key (T-044).
#
# Run as root on the server, from the read-only clone that dorin-update keeps:
#   bash /opt/dorin/repo/scripts/server/install-backup.sh                       # install / refresh the nightly backup
#   bash /opt/dorin/repo/scripts/server/install-backup.sh --pull-key FILE.pub   # + allow ONE key to pull the newest backup
#   bash /opt/dorin/repo/scripts/server/install-backup.sh --remove-pull         # take the pull key's access away again
#
# Part 1 (always): installs dorin-backup and dorin-backup-export to /usr/local/bin (750 root) and the systemd units
#   dorin-backup.service / dorin-backup.timer (03:00 Asia/Tehran, Persistent=true — schedule kept from T-030 / D-021),
#   then enables the timer. dorin-update does the same automatically (T-030); this script is for installing it now,
#   without an app update, and for re-installing the units if they were changed by hand.
#
# Part 2 (--pull-key): a separate, restricted way for the owner's Windows PC to fetch the newest backup unattended:
#   - system user «dorinpull» (no password, cannot log in with a password; home /var/lib/dorinpull owned by root)
#   - /var/lib/dorinpull/.ssh/authorized_keys (owned by root, so the user cannot change it) with ONE key, limited by
#       restrict,command="sudo -n /usr/local/bin/dorin-backup-export"
#     = whatever the client asks, only the export runs; no shell, no port/agent/X11 forwarding, no terminal, no scp/sftp.
#   - /etc/sudoers.d/dorin-pull (440, checked with visudo before it is used): dorinpull may run exactly
#       /usr/local/bin/dorin-backup-export as root, no arguments, nothing else.
#   The SSH server settings (sshd_config) are NOT changed. If they contain AllowUsers / AllowGroups, a warning says so.
#   Running --pull-key again REPLACES the allowed key (only one pull key at a time).
#
# No secrets or IPs in this file. The public key file (.pub) is not secret.
set -Eeuo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
BIN=/usr/local/bin
SYSTEMD=/etc/systemd/system
PULL_USER=dorinpull
PULL_HOME=/var/lib/dorinpull
SUDOERS=/etc/sudoers.d/dorin-pull
FORCED='restrict,command="sudo -n /usr/local/bin/dorin-backup-export"'

[[ $EUID -eq 0 ]] || { echo "❌ این دستور را با root اجرا کنید."; exit 1; }

MODE=install; KEYFILE=""
case "${1:-}" in
    "") ;;
    --pull-key) MODE=pull; KEYFILE="${2:-}"; [[ -n "$KEYFILE" ]] || { echo "❌ مسیر فایل کلید عمومی (.pub) را بدهید."; exit 1; } ;;
    --remove-pull) MODE=remove ;;
    *) echo "استفاده: install-backup.sh [--pull-key FILE.pub | --remove-pull]"; exit 1 ;;
esac

trap 'echo "❌ نصب ناموفق بود (خط $LINENO). چیزی که تا اینجا نصب شده سر جایش است؛ پیام بالا را برای مدیر پروژه بفرستید."' ERR

# ---------------------------------------------------------------- remove the pull access
if [[ $MODE == remove ]]; then
    rm -f -- "$SUDOERS"
    if id "$PULL_USER" >/dev/null 2>&1; then
        rm -f -- "$PULL_HOME/.ssh/authorized_keys"
        usermod --lock --expiredate 1 "$PULL_USER"
    fi
    echo "✅ دسترسی کلید دریافت پشتیبان برداشته شد (کاربر $PULL_USER قفل شد؛ پاک نشد)."
    exit 0
fi

# ---------------------------------------------------------------- part 1: nightly backup
echo "==> (1) نصب پشتیبان شبانه"
for name in dorin-backup dorin-backup-export; do
    src="$REPO/scripts/server/$name.sh"
    [[ -f "$src" ]] || { echo "❌ $src پیدا نشد؛ اول dorin-update را اجرا کنید تا کد تازه شود."; exit 1; }
    bash -n "$src"
    install -m 750 -o root -g root "$src" "$BIN/$name"
    echo "    $BIN/$name نصب شد."
done
for unit in dorin-backup.service dorin-backup.timer; do
    install -m 644 -o root -g root "$REPO/scripts/server/systemd/$unit" "$SYSTEMD/$unit"
done
systemctl daemon-reload
systemctl enable --now dorin-backup.timer
echo "    زمان‌بندی فعال است (هر شب ۰۳:۰۰ تهران). اجرای بعدی: $(systemctl show -p NextElapseUSecRealtime --value dorin-backup.timer)"
command -v pg_restore >/dev/null || echo "    هشدار: pg_restore پیدا نشد (بستهٔ postgresql-client)؛ پشتیبان شبانه بدون آن خطا می‌دهد."
mkdir -p /opt/dorin/backups/nightly
chmod 700 /opt/dorin/backups /opt/dorin/backups/nightly

if [[ $MODE == install ]]; then
    echo "✅ تمام. یک اجرای آزمایشی:  systemctl start dorin-backup && tail -n 20 /var/log/dorin-backup.log"
    exit 0
fi

# ---------------------------------------------------------------- part 2: pull-only key
echo "==> (2) کلید مخصوص دریافت پشتیبان (فقط خواندن آخرین پشتیبان)"
[[ -f "$KEYFILE" ]] || { echo "❌ فایل $KEYFILE وجود ندارد."; exit 1; }
KEYLINE=$(grep -v '^[[:space:]]*\(#\|$\)' "$KEYFILE" | tr -d '\r' || true)
[[ $(printf '%s\n' "$KEYLINE" | wc -l) -eq 1 ]] || { echo "❌ فایل باید دقیقاً یک کلید عمومی داشته باشد."; exit 1; }
[[ "$KEYLINE" == ssh-ed25519\ * ]] || { echo "❌ فقط کلید ed25519 پذیرفته می‌شود (خط باید با ssh-ed25519 شروع شود)."; exit 1; }
[[ "$KEYLINE" != *PRIVATE* ]] || { echo "❌ این فایل کلید خصوصی است! فقط فایل .pub را بفرستید."; exit 1; }
printf '%s\n' "$KEYLINE" | ssh-keygen -l -f - >/dev/null || { echo "❌ کلید عمومی معتبر نیست."; exit 1; }
# only the key type and the key itself are kept; the comment is replaced by a fixed label
KEYLINE="$(printf '%s' "$KEYLINE" | awk '{print $1" "$2}') dorin-backup-pull"

if ! id "$PULL_USER" >/dev/null 2>&1; then
    useradd --system --home-dir "$PULL_HOME" --no-create-home --shell /bin/sh --comment "DORIN backup pull (T-044)" "$PULL_USER"
    echo "    کاربر $PULL_USER ساخته شد."
fi
usermod --expiredate '' "$PULL_USER" 2>/dev/null || usermod --expiredate -1 "$PULL_USER"
# no usable password, ever (SSH key only). «*» rather than «passwd --lock» («!»): with UsePAM=no OpenSSH also
#   refuses KEY logins of «!»-locked accounts, «*» only rules out passwords.
usermod --password '*' "$PULL_USER"
install -d -m 755 -o root -g root "$PULL_HOME" "$PULL_HOME/.ssh"
printf '%s %s\n' "$FORCED" "$KEYLINE" > "$PULL_HOME/.ssh/authorized_keys.new"
chown root:root "$PULL_HOME/.ssh/authorized_keys.new"
chmod 644 "$PULL_HOME/.ssh/authorized_keys.new"
mv -f -- "$PULL_HOME/.ssh/authorized_keys.new" "$PULL_HOME/.ssh/authorized_keys"

TMP_SUDO=$(mktemp)
cat > "$TMP_SUDO" <<EOS
# DORIN AI (T-044): the pull-only user may run exactly this one command as root, without arguments.
# Remove with: install-backup.sh --remove-pull
Defaults:$PULL_USER !requiretty
$PULL_USER ALL=(root) NOPASSWD: $BIN/dorin-backup-export ""
EOS
visudo -cf "$TMP_SUDO" >/dev/null || { rm -f -- "$TMP_SUDO"; echo "❌ فایل sudoers معتبر نبود؛ نصب نشد."; exit 1; }
install -m 440 -o root -g root "$TMP_SUDO" "$SUDOERS"
rm -f -- "$TMP_SUDO"
echo "    دسترسی محدود نصب شد: $SUDOERS و $PULL_HOME/.ssh/authorized_keys"
echo "    اثر انگشت کلید: $(ssh-keygen -l -f "$PULL_HOME/.ssh/authorized_keys" | awk '{print $2}')"

# warn (never change) when sshd only lets listed users in
if sshd -T 2>/dev/null | grep -qiE '^(allowusers|allowgroups) '; then
    echo "    ⚠ تنظیمات SSH فهرست AllowUsers/AllowGroups دارد؛ تا $PULL_USER به آن اضافه نشود، ورود کلید رد می‌شود."
    echo "      (این اسکریپت تنظیمات SSH را تغییر نمی‌دهد — با مدیر پروژه هماهنگ کنید.)"
fi
echo "✅ تمام. حالا روی ویندوز:  powershell -ExecutionPolicy Bypass -File D:\\dorinai\\scripts\\pull-server-backup.ps1"
