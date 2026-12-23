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

### شمارهٔ نسخهٔ برنامه (T-039، D-049)

شمارهٔ نسخه در فایل `src/server/VERSION` است (`version=1.0` و `pilot=true`) و پایین هر صفحه کوچک نوشته می‌شود («نسخه ۱.۰ آزمایشی»). **فقط وقتی مالک روی سرور نصب می‌کند عوض می‌شود، نه با هر تسک:**

1. پیش از نصب، در شاخهٔ کاری `version=` را یک پله بالا ببرید (مثلاً `1.0` ← `1.1`) و در `docs/CHANGELOG.md` بخش همان نسخه را بنویسید؛ کامیت با پیام `vX.Y: …`.
2. تگ git بزنید و push کنید: `git tag -a vX.Y-pilot -m "…"` سپس `git push origin vX.Y-pilot` (تا وقتی `pilot=true` است پسوند `-pilot`).
3. روی سرور `dorin-update` (یا `dorin-update vX.Y-pilot`). در خروجی «نسخه‌ی برنامه: X.Y (آزمایشی)» چاپ می‌شود.
4. کلمهٔ «آزمایشی» (`pilot=false`) فقط با تأیید مالک برداشته می‌شود.

## نکته‌ها

- اولین اجرا «نسخهٔ قبلی» از Git ندارد؛ اگر همان بار خراب شد، کد را از کپی مرحلهٔ ۷ برگردانید (`.env` هم داخل همان کپی است):
  ```bash
  systemctl stop dorin
  mv /opt/dorin/server /opt/dorin/server.failed
  tar -xzf /opt/dorin/backups/server-code-before-T023.tar.gz -C /opt/dorin
  systemctl start dorin
  ```
- پشتیبان `pre-update` فقط دیتابیس است؛ فایل‌های بارگذاری‌شده (`DORIN_UPLOAD_DIR`، پیش‌فرض `/opt/data/live/uploads`) در آن نیست. پشتیبان روزانهٔ کامل سرور جداست (T-002، D-021).
  (Superseded 1405/09/24 (2026-12-15) by T-030: پشتیبان `pre-update` حالا پوشهٔ فایل‌های بارگذاری‌شده را هم در `pre-update-<زمان>-uploads.tar.gz` کنار همان دیتابیس دارد؛ پشتیبان شبانه پایین است.)
- اسکریپت‌ها هیچ رمز یا IP ندارند؛ نام دیتابیس از `DORIN_DB_NAME` در `/opt/dorin/server/.env` خوانده می‌شود (پیش‌فرض `dorin`) و `pg_dump` با کاربر سیستمی `postgres` اجرا می‌شود.

### نام‌های تازهٔ `.env` روی سرور (T-081، D-098؛ ثبت در T-083)

فقط **نام**‌ها اینجاست؛ مقدارها فقط دست مالک است (D-018) و فقط در `/opt/dorin/server/.env` نوشته می‌شود، نه در Git یا `.env.example`:

| نام | چه چیزی | اگر خالی باشد |
|---|---|---|
| `DORIN_SITE_FEED_URL` | نشانی کامل `https://…` فایل خوراک سایت (`site-feed.php`، قرارداد `src/website/host-only/SITE-FEED-CONTRACT.md`) | بخش سایت در داشبورد مالک «هنوز وصل نشده» |
| `DORIN_SITE_FEED_KEY` | همان کلیدی که در فایل کلید هاست گذاشته شده (فقط در سربرگ درخواست فرستاده می‌شود) | همان «هنوز وصل نشده» |

بعد از نوشتن هر دو: `systemctl restart dorin` و سپس آزمایش فقط‌خواندنی `manage.py site_feed_check` (کلید را چاپ نمی‌کند).

---

## پشتیبان شبانه (T-030)

وضعیت: [DONE-REVIEW] — هنوز روی سرور اجرا نشده است.
اسکریپت: `scripts/server/dorin-backup.sh` · زمان‌بندی: `scripts/server/systemd/dorin-backup.service` و `dorin-backup.timer`

**نصب:** کار جداگانه‌ای لازم نیست؛ همان `dorin-update` کافی است. `dorin-update` فایل `dorin-backup` را در
`/usr/local/bin` نصب می‌کند و اگر زمان‌بندی وجود نداشت، `dorin-backup.timer` را نصب و فعال می‌کند (هر شب ساعت
۰۳:۰۰ به وقت تهران؛ اگر سرور آن ساعت خاموش بود، بعد از روشن شدن اجرا می‌شود — `Persistent=true`).

**چه چیزی ذخیره می‌شود:** هر شب یک پوشه `/opt/dorin/backups/nightly/<تاریخ میلادی>/` (مثلاً `2026-12-15`) با:
- `db.sql.gz` — کل دیتابیس (`pg_dump`، فشرده)
  (Superseded 1405/09/26 (2026-12-17), T-044: پوشه‌های جدید به‌جای آن `db.dump` (فرمت custom، با `pg_restore` برمی‌گردد) دارند؛ نصب دستی، دریافت روی ویندوز، آزمایش بازگردانی و دستور بازگردانی `db.dump`: [backup-setup.md](backup-setup.md).)
- `uploads.tar.gz` — پوشهٔ فایل‌های بارگذاری‌شده (`DORIN_UPLOAD_DIR` از `.env`، پیش‌فرض `/opt/data/live/uploads`)
- `SHA256SUMS` — برای کنترل سالم بودن فایل‌ها

هر فایل پیش از ذخیره آزمایش می‌شود (`gzip -t` / `tar -t`). نگه‌داری (D-021): ۳۰ پشتیبان روزانهٔ آخر + آخرین
پشتیبان هر ماه برای ۱۲ ماه؛ قدیمی‌ترها خودکار پاک می‌شوند. هم‌زمان با `dorin-update` / `dorin-rollback` اجرا نمی‌شود
(قفل مشترک؛ اگر به‌روزرسانی در حال اجرا باشد، تا ۲ ساعت صبر می‌کند). گزارش: `/var/log/dorin-backup.log`.
پشتیبان خارج از سرور (فضای ابری ایرانی + هارد مالک، D-021) جداست و هنوز انجام نشده است.

| کار | دستور |
|---|---|
| یک بار اجرای آزمایشی همین حالا | `systemctl start dorin-backup && tail -n 20 /var/log/dorin-backup.log` |
| زمان اجرای بعدی | `systemctl list-timers dorin-backup.timer` |
| فهرست پشتیبان‌ها | `ls -l /opt/dorin/backups/nightly/` |
| کنترل سالم بودن یک پشتیبان | `cd /opt/dorin/backups/nightly/2026-12-15 && sha256sum -c SHA256SUMS` |

### برگرداندن یک پشتیبان شبانه

⚠ هر چیزی که **بعد از** آن پشتیبان ثبت شده از بین می‌رود. اول با مدیر پروژه هماهنگ کنید. همه با **root**، به ترتیب؛
اگر مرحله‌ای خطا داد، ادامه ندهید. به‌جای `2026-12-15` تاریخ پشتیبان دلخواه را بنویسید. نام دیتابیس اگر در `.env`
چیز دیگری است (`DORIN_DB_NAME`)، به‌جای `dorin` همان را بنویسید.

```bash
# ۱. انتخاب پشتیبان و کنترل سالم بودن
B=/opt/dorin/backups/nightly/2026-12-15
cd $B && sha256sum -c SHA256SUMS

# ۲. توقف برنامه و یک پشتیبان از وضع فعلی (برای احتیاط)
systemctl stop dorin
NOW=$(date +%Y%m%d-%H%M%S)
runuser -u postgres -- pg_dump dorin | gzip > /opt/dorin/backups/before-restore-$NOW.sql.gz

# ۳. برگرداندن دیتابیس
runuser -u postgres -- dropdb dorin
runuser -u postgres -- createdb -O dorin dorin
gzip -dc $B/db.sql.gz | runuser -u postgres -- psql --quiet --set ON_ERROR_STOP=1 dorin
# (T-044) اگر پوشه به‌جای db.sql.gz فایل db.dump دارد، خط بالا به این تبدیل می‌شود:
# runuser -u postgres -- pg_restore --exit-on-error -d dorin < $B/db.dump

# ۴. برگرداندن فایل‌های بارگذاری‌شده (پوشهٔ فعلی کنار گذاشته می‌شود، پاک نمی‌شود)
mv /opt/data/live/uploads /opt/data/live/uploads.before-restore-$NOW
tar -xzf $B/uploads.tar.gz -C /opt/data/live
chown -R dorin:dorin /opt/data/live/uploads

# ۵. راه‌اندازی دوباره
systemctl start dorin
systemctl status dorin --no-pager
```

اگر `DORIN_UPLOAD_DIR` در `.env` مسیر دیگری است، در مرحلهٔ ۴ به‌جای `/opt/data/live/uploads` همان مسیر و به‌جای
`/opt/data/live` پوشهٔ بالاتر آن را بنویسید. اگر پشتیبان فایل `uploads-MISSING.txt` به‌جای `uploads.tar.gz` دارد،
آن شب پوشهٔ بارگذاری وجود نداشته؛ مرحلهٔ ۴ را اجرا نکنید. پشتیبان‌های `pre-update-<زمان>.sql.gz` و
`pre-update-<زمان>-uploads.tar.gz` (پیش از هر به‌روزرسانی) هم با همین دستورها برمی‌گردند.
