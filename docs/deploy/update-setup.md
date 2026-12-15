# به‌روزرسانی یک‌دستوری برنامه روی سرور — راه‌اندازی یک‌باره (T-023)

وضعیت: [DONE-REVIEW] — فایل‌ها در کامپیوتر محلی آماده شده‌اند؛ هنوز روی سرور اجرا نشده‌اند.
اسکریپت‌ها: `scripts/server/dorin-update.sh` و `scripts/server/dorin-rollback.sh`

> قانون محرمانگی (D-018): IP سرور، رمزها، پورت SSH و کلید خصوصی فقط نزد مالک است. هیچ‌وقت در Git، سند یا چت نوشته نشوند. کلید deploy فقط **خواندنی** است.

مسیرهای فعلی سرور (همان که دستی نصب شده): کد `/opt/dorin/server` (با `.env` همان‌جا)، venv `/opt/dorin/venv`، دیتابیس PostgreSQL `dorin`، فایل‌های ثابت `/opt/data/staticfiles`، سرویس systemd `dorin` (کاربر `dorin`)، nginx + certbot.

همهٔ دستورها با **root** روی سرور اجرا می‌شوند (بعد از ورود با SSH). به ترتیب انجام دهید و اگر مرحله‌ای خطا داد، ادامه ندهید.

---

## ۱. نصب git و rsync

```bash
apt update
apt install -y git rsync
```

## ۲. ساخت کلید deploy (ed25519، فقط برای این سرور)

```bash
ssh-keygen -t ed25519 -N "" -C "dorin-vps-deploy" -f /root/.ssh/dorin_deploy
cat /root/.ssh/dorin_deploy.pub
```

خطی که با `ssh-ed25519` شروع می‌شود را کپی کنید (این کلید **عمومی** است؛ فایل بدون `.pub` خصوصی است و از سرور بیرون نمی‌رود).

## ۳. افزودن کلید در GitHub (فقط خواندنی)

1. در GitHub به مخزن خصوصی `dorinai` بروید.
2. Settings ← Deploy keys ← **Add deploy key**.
3. Title: `dorin-vps` · Key: خط کپی‌شده از مرحلهٔ ۲.
4. تیک **Allow write access** را **نزنید**. ← Add key.

## ۴. شناختن GitHub و آزمایش کلید

```bash
ssh-keyscan -t ed25519 github.com >> /root/.ssh/known_hosts
ssh -i /root/.ssh/dorin_deploy -o IdentitiesOnly=yes -T git@github.com
```

باید پیامی شبیه `Hi …/dorinai! You've successfully authenticated, but GitHub does not provide shell access.` ببینید.

## ۵. کلون مخزن در `/opt/dorin/repo`

به‌جای `<GITHUB-USER>` نام حساب GitHub مالک مخزن را بنویسید (همان که در آدرس مخزن هست).

```bash
GIT_SSH_COMMAND="ssh -i /root/.ssh/dorin_deploy -o IdentitiesOnly=yes" \
  git clone git@github.com:<GITHUB-USER>/dorinai.git /opt/dorin/repo
git -C /opt/dorin/repo config core.sshCommand "ssh -i /root/.ssh/dorin_deploy -o IdentitiesOnly=yes"
git -C /opt/dorin/repo checkout --detach origin/feature/shahin-central-account-files
git -C /opt/dorin/repo log --oneline -1
```

## ۶. نصب دو دستور در `/usr/local/bin`

```bash
install -m 750 -o root -g root /opt/dorin/repo/scripts/server/dorin-update.sh   /usr/local/bin/dorin-update
install -m 750 -o root -g root /opt/dorin/repo/scripts/server/dorin-rollback.sh /usr/local/bin/dorin-rollback
```

(Superseded 1405/09/24 (2026-12-15) by T-029b — از این به بعد خودکار است، پایین را ببینید: اگر بعداً خود اسکریپت‌ها در Git تغییر کردند، همین دو خط را بعد از `dorin-update` دوباره اجرا کنید.)

**به‌روزرسانی خودکار خودِ دستورها (T-029b):** از نسخه‌ای که T-029b را دارد، `dorin-update` بعد از دریافت کد (مرحلهٔ b)
فایل‌های `scripts/server/dorin-update.sh` و `dorin-rollback.sh` همان نسخه را با `/usr/local/bin/dorin-update` و
`/usr/local/bin/dorin-rollback` مقایسه می‌کند؛ اگر فرق داشتند، با `install -m 750 -o root -g root` نصبشان می‌کند. اگر
خودِ `dorin-update` عوض شده بود، **یک بار** نسخهٔ جدید را برای همان کامیت دوباره اجرا می‌کند (پرچم
`DORIN_UPDATE_REEXEC=1` جلوی حلقه را می‌گیرد؛ قفل و پشتیبان مرحلهٔ a همان اجرای اول است و پشتیبان دوم گرفته نمی‌شود).
**فقط یک بار** لازم است این دو خط بالا را دستی اجرا کنید تا نسخهٔ دارای T-029b روی سرور نصب شود (نسخهٔ قدیمی نصب‌شده
این قابلیت را ندارد):

```bash
dorin-update
install -m 750 -o root -g root /opt/dorin/repo/scripts/server/dorin-update.sh   /usr/local/bin/dorin-update
install -m 750 -o root -g root /opt/dorin/repo/scripts/server/dorin-rollback.sh /usr/local/bin/dorin-rollback
```

از آن به بعد فقط `dorin-update` کافی است.

## ۷. پیش از اولین اجرا: نسخهٔ امن از کد فعلی و دیدن تغییرات

اولین اجرا فایل‌هایی از `/opt/dorin/server` را که در Git نیستند **پاک می‌کند** (به‌جز `.env` و `data/`). پس اول یک کپی بگیرید و فهرست را ببینید:

```bash
mkdir -p /opt/dorin/backups && chmod 700 /opt/dorin/backups
tar -czf /opt/dorin/backups/server-code-before-T023.tar.gz -C /opt/dorin server
rsync -ani --delete --exclude='/.env' --exclude='/data/' --exclude='__pycache__/' --exclude='*.pyc' --exclude='*.sqlite3' \
  /opt/dorin/repo/src/server/ /opt/dorin/server/ | grep '^\*deleting' || echo "هیچ فایلی پاک نمی‌شود"
```

اگر در فهرست `*deleting` فایلی مهم دیدید (غیر از کد قدیمی)، اجرا نکنید و اطلاع دهید.

## ۸. اولین اجرا

```bash
dorin-update
```

در پایان باید یکی از این دو خط را ببینید:
- `✅ به‌روزرسانی موفق بود — نسخه … اجرا می‌شود …`
- `❌ به‌روزرسانی ناموفق بود — مرحله: …` (همراه با راهنمای بعدی)

---

## استفادهٔ روزانه

| کار | دستور |
|---|---|
| نصب آخرین نسخهٔ شاخهٔ کاری | `dorin-update` |
| نصب نسخهٔ مشخص (شاخه/تگ/کامیت) | `dorin-update origin/main` یا `dorin-update 0f7ed4f` |
| برگشت به نسخهٔ قبلی (فقط کد) | `dorin-rollback` |
| نسخهٔ نصب‌شدهٔ فعلی / قبلی | `cat /opt/dorin/state/current_commit /opt/dorin/state/previous_commit` |
| پشتیبان‌های پیش از به‌روزرسانی | `ls -lt /opt/dorin/backups/` |

کار `dorin-update` به ترتیب: (a) پشتیبان `pg_dump` در `/opt/dorin/backups/pre-update-<زمان>.sql.gz` (اگر نشد، هیچ کاری انجام نمی‌شود؛ ۱۰ پشتیبان آخر نگه داشته می‌شود) · (b) `git fetch` و رفتن به نسخهٔ خواسته‌شده · (b2، T-029b) نصب نسخهٔ تازهٔ `dorin-update`/`dorin-rollback` در `/usr/local/bin` اگر فرق داشتند و یک بار اجرای دوبارهٔ `dorin-update` جدید · (c) ثبت نسخهٔ قبلی برای برگشت · (d) کپی `src/server` به `/opt/dorin/server` (بدون `.env`، `data`، `__pycache__`) · (e) `pip install` · (f) `migrate`، `collectstatic`، `check --deploy` · (g) مالکیت فایل‌ها برای کاربر `dorin`، راه‌اندازی دوبارهٔ سرویس و بررسی `https://app.khanekababdorin.ir/` (۲۰۰ یا ۳۰۲).

`dorin-rollback` فقط **کد** را برمی‌گرداند و به دیتابیس دست نمی‌زند. اگر مایگریشن نسخهٔ خراب داده‌ها را به هم زده باشد، خودش دستورهای برگرداندن پشتیبان دیتابیس را چاپ می‌کند (هر چیزی که بعد از آن پشتیبان ثبت شده از بین می‌رود؛ اول با مدیر پروژه هماهنگ کنید).

## نکته‌ها

- اولین اجرا «نسخهٔ قبلی» از Git ندارد؛ اگر همان بار خراب شد، کد را از کپی مرحلهٔ ۷ برگردانید (`.env` هم داخل همان کپی است):
  ```bash
  systemctl stop dorin
  mv /opt/dorin/server /opt/dorin/server.failed
  tar -xzf /opt/dorin/backups/server-code-before-T023.tar.gz -C /opt/dorin
  systemctl start dorin
  ```
- پشتیبان `pre-update` فقط دیتابیس است؛ فایل‌های بارگذاری‌شده (`DORIN_UPLOAD_DIR`، پیش‌فرض `/opt/data/live/uploads`) در آن نیست. پشتیبان روزانهٔ کامل سرور جداست (T-002، D-021).
- اسکریپت‌ها هیچ رمز یا IP ندارند؛ نام دیتابیس از `DORIN_DB_NAME` در `/opt/dorin/server/.env` خوانده می‌شود (پیش‌فرض `dorin`) و `pg_dump` با کاربر سیستمی `postgres` اجرا می‌شود.
