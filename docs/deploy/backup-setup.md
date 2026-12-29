# پشتیبان سرور و دریافت آن روی ویندوز — راه‌اندازی یک‌باره و آزمایش بازگردانی (T-044)

وضعیت: [DONE-REVIEW] — اسکریپت‌ها نوشته و روی ویندوز آزمایش شده‌اند؛ **هنوز روی سرور اجرا نشده‌اند**.
در این فایل هیچ رمز، IP، پورت یا کلید خصوصی نیست و نباید اضافه شود (D-018).

| فایل | کار |
|---|---|
| `scripts/server/dorin-backup.sh` | پشتیبان شبانه روی سرور (T-030؛ از T-044 دیتابیس با فرمت custom: `db.dump`) |
| `scripts/server/dorin-backup-export.sh` | آخرین پشتیبان شبانه را برای ویندوز می‌فرستد (فقط همین، بدون هیچ ورودی) |
| `scripts/server/install-backup.sh` | نصب یک‌بارهٔ موارد بالا + کلید محدود دریافت پشتیبان |
| `scripts/pull-server-backup.ps1` | روی ویندوز: آخرین پشتیبان را در `D:\dorinai\backups\server` می‌گذارد (۳۰ تا نگه می‌دارد) |

**نگه‌داری روی سرور (تصمیم مالک، T-044 = همان D-021):** ۳۰ پشتیبان روزانهٔ آخر + آخرین پشتیبان هر ماه برای ۱۲ ماه،
هر شب ساعت ۰۳:۰۰ به وقت تهران. هر پوشه: `db.dump` (کل دیتابیس) + `uploads.tar.gz` (فایل‌های بارگذاری‌شده) +
`SHA256SUMS`. پوشه‌های قبل از T-044 به‌جای `db.dump` فایل `db.sql.gz` دارند. `dorin-update` هم پیش از هر
به‌روزرسانی از دیتابیس و فایل‌های بارگذاری‌شده پشتیبان می‌گیرد (`/opt/dorin/backups/pre-update-*`).

**فایل‌های فروش (T-093c):** فایل‌های اصلی فروش بعد از ثبت هرگز تغییر نمی‌کنند؛ پس هر فایل فقط **یک بار** در
`/opt/dorin/backups/sales-files` کپی می‌شود و هر شب فقط فایل‌های تازه اضافه می‌شوند. پوشه‌ی هر شب یک `sales/` کامل دارد که
با hard link به همان نسخه وصل است (جای اضافه نمی‌گیرد) و `SALES.sha256` درستی آن را نشان می‌دهد. پاک شدن پوشه‌ی یک شب
قدیمی چیزی از `sales-files` پاک نمی‌کند. روی ویندوز هم همین‌طور است (`backups\server\sales-files`).
**بازگردانی کامل** = `db.dump` + باز کردن `uploads.tar.gz` + کپی پوشه‌ی `sales` همان شب به داخل پوشه‌ی بارگذاری
(`<uploads>/sales`). برای این بخش **هیچ کار دستی روی سرور لازم نیست**: `dorin-update` نسخه‌ی تازه‌ی اسکریپت را نصب می‌کند.

**T-093f — نام و پوشه‌ی خوانا، هر فایل یک بار تا این رایانه:** هر فایل فروش در
`<uploads>/sales/<شعبه>/<سال-ماه شمسی>/<شعبه>_<تاریخ شمسی>.xlsx` ذخیره می‌شود (مثلاً `sales/fatemi/1405-10/fatemi_1405-10-04.xlsx`؛
فایل ماه: `fatemi_1405-10_month.xlsx`؛ فایل بعدی همان شب: `_v2`). روی این رایانه همان پوشه‌ها در
`D:\dorinai\backups\server\sales-files\` هستند (پوشه‌ی معمولی، فشرده نیست). سرور هر شب فقط فایل‌های ۱۴ روز اخیر را می‌فرستد؛
بقیه از نسخه‌ی خود این رایانه برداشته و با SHA-256 بررسی می‌شوند، پس پوشه‌ی هر تاریخ برای بازگردانی کامل است. اگر این رایانه
بیش از ۱۴ روز خاموش بوده (یا رایانه‌ی تازه است)، در `pull.log` کلمه‌ی WARNING و در پوشه‌ی آن تاریخ فایل `SALES-MISSING.txt`
می‌آید؛ آن وقت یک بار بزنید: `.\scripts\pull-server-backup.ps1 -Manual -AllSales`. کار دستی روی سرور: هیچ.

**T-105 — نام هر فایل = تاریخ فروشش (جایگزین نام‌های T-093f):** فایل در `<uploads>/sales/<شعبه>/1405-10-02.xlsx` است
(فایل ماه `1405-08.xlsx`، فایل دوم زنده‌ی همان روز `1405-10-02-2.xlsx`، فایل جایگزین‌شده یا باطل‌شده
`<شعبه>/old/1405-10-02_f<شماره>.xlsx`). چون برنامه حالا نام فایل را عوض می‌کند، `/opt/dorin/backups/sales-files` **آینه‌ی**
همین پوشه است؛ فایلی که فقط آنجا بود و در برنامه پیدا نشد پاک نمی‌شود و به `/opt/dorin/backups/sales-files-orphans` می‌رود.
روی این رایانه همان نام‌ها در `D:\dorinai\backups\server\sales-files\<شعبه>\` (فایل معمولی، نه فشرده، نه در git). فایلی که روی
سرور تغییر نام داده، این‌جا با SHA-256 پیدا و تغییر نام داده می‌شود (دانلود دوباره لازم نیست)؛ نام قدیمی فقط وقتی پاک
می‌شود که همان فایل با نام تازه این‌جا باشد؛ هر فایل دیگری که سرور فهرست نکرده به `sales-files\_not-on-server\` می‌رود.
فایل‌های قبلی یک بار با `manage.py sales_files_tidy` مرتب می‌شوند (مراحل دقیق در فایل T-105 §5).


---

## بخش ۱ — روی سرور (با root، یک بار)

ابتدا مثل همیشه وارد سرور شوید: `ssh dorin`. به ترتیب انجام دهید؛ اگر مرحله‌ای خطا داد، ادامه ندهید.

**۱-۱. کد تازه:**
```bash
dorin-update
```
همین دستور `dorin-backup` و `dorin-backup-export` را نصب می‌کند و اگر زمان‌بندی شبانه نبود، آن را فعال می‌کند.

**۱-۲. (اختیاری، فقط اگر زمان‌بندی را دستی تغییر داده بودید یا می‌خواهید دوباره نصب شود):**
```bash
bash /opt/dorin/repo/scripts/server/install-backup.sh
```

**۱-۳. یک اجرای آزمایشی همین حالا:**
```bash
systemctl start dorin-backup && tail -n 20 /var/log/dorin-backup.log
```
باید آخرش `✅ پشتیبان شبانه موفق بود` بیاید و خطی شبیه `db.dump (… مورد در فهرست) — pg_restore --list سالم`.
بعد: `systemctl list-timers dorin-backup.timer` (زمان اجرای بعدی) و `cat /opt/dorin/backups/nightly/LATEST`.

---

## بخش ۲ — دریافت خودکار پشتیبان روی ویندوز: پیشنهاد و مقایسه

کلید SSH فعلی شما رمز (passphrase) دارد؛ پس یک برنامهٔ زمان‌بندی‌شده نمی‌تواند بدون حضور شما با آن وصل شود.
سه راه هست:

| راه | چطور | خطر اگر لپ‌تاپ/کامپیوتر دزدیده یا آلوده شود |
|---|---|---|
| **الف (پیشنهادی)** کلید جدا و محدود فقط برای دریافت پشتیبان | یک کلید تازهٔ **بدون رمز** روی ویندوز؛ روی سرور یک کاربر جدا `dorinpull` که این کلید **فقط** می‌تواند دستور `dorin-backup-export` را اجرا کند (بدون خط فرمان، بدون فایل دیگر، بدون نوشتن یا پاک کردن) | فرد فقط **آخرین پشتیبان** را می‌تواند بگیرد (همان چیزی که از قبل روی همین کامپیوتر هست). سرور، سایت و برنامه را نمی‌تواند تغییر دهد. با یک دستور (`--remove-pull`) قطع می‌شود. |
| ب. کلید اصلی (root) را در ssh-agent ویندوز گذاشتن | رمز یک بار وارد می‌شود و ویندوز نگهش می‌دارد | هر برنامه‌ای که با حساب ویندوز شما اجرا شود، **دسترسی کامل root به سرور** می‌گیرد. توصیه نمی‌شود. |
| ج. بدون زمان‌بندی؛ دستی | هر چند روز یک بار `pull-server-backup.ps1 -Manual` و وارد کردن رمز | امن‌ترین، ولی اگر فراموش شود، نسخهٔ خارج از سرور قدیمی می‌ماند. |

**نکته‌های راه الف:**
- کلید خصوصی بدون رمز فقط روی همین کامپیوتر می‌ماند و دسترسی فایلش به حساب شما محدود می‌شود (مرحلهٔ ۲-۱).
- پشتیبان‌ها اطلاعات واقعی کسب‌وکار هستند؛ پوشهٔ `D:\dorinai\backups\server` فقط برای حساب شما، SYSTEM و
  Administrators باز است و هرگز در Git نمی‌رود. رمزگذاری دیسک ویندوز (BitLocker) را اگر روشن نیست، روشن کنید.
- fail2ban: اگر این کلید چند بار پشت سر هم رد شود (مثلاً بعد از `--remove-pull`)، IP شما ۱ ساعت مسدود می‌شود و
  ورود عادی شما هم یک ساعت ممکن نیست. اسکریپت در هر اجرا فقط **یک** بار تلاش می‌کند.
- تنظیمات SSH سرور (`sshd_config`) تغییر نمی‌کند. فقط یک کاربر، یک فایل `authorized_keys` و یک قانون sudo برای
  همان یک دستور اضافه می‌شود.

**تا مالک تأیید نکرده، زمان‌بندی ویندوز (مرحلهٔ ۲-۴) ثبت نمی‌شود.** مراحل ۲-۱ تا ۲-۳ را هم فقط اگر راه الف را
انتخاب کردید انجام دهید؛ برای راه ج فقط مرحلهٔ ۲-۳ با `-Manual`.

### ۲-۱. ساخت کلید دریافت روی ویندوز (PowerShell عادی، نه Administrator)
```powershell
ssh-keygen -t ed25519 -N '""' -C "dorin-backup-pull" -f "$HOME\.ssh\dorin_pull_ed25519"
icacls "$HOME\.ssh\dorin_pull_ed25519" /inheritance:r /grant:r "${env:USERNAME}:F"
```
اگر `ssh-keygen` رمز پرسید، فقط Enter بزنید (دو بار). دو فایل ساخته می‌شود: `dorin_pull_ed25519` (خصوصی، از این
کامپیوتر بیرون نمی‌رود) و `dorin_pull_ed25519.pub` (عمومی).

### ۲-۲. فرستادن کلید **عمومی** به سرور و نصب دسترسی محدود
روی ویندوز (رمز کلید اصلی‌تان را می‌پرسد):
```powershell
scp "$HOME\.ssh\dorin_pull_ed25519.pub" dorin:/root/dorin_pull.pub
```
روی سرور (`ssh dorin`):
```bash
bash /opt/dorin/repo/scripts/server/install-backup.sh --pull-key /root/dorin_pull.pub
rm /root/dorin_pull.pub
```
باید آخرش `✅ تمام.` بیاید. اگر هشدار AllowUsers/AllowGroups داد، ادامه ندهید و به مدیر پروژه خبر دهید.

### ۲-۳. آزمایش دریافت (ویندوز)
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File D:\dorinai\scripts\pull-server-backup.ps1
```
باید خطی مثل `OK (pull-key): 2026-12-18 -> D:\dorinai\backups\server\2026-12-18 (… MB; checked: db.dump, uploads.tar.gz)`
بیاید. هر اجرا یک خط در `D:\dorinai\backups\server\pull.log` می‌نویسد. اگر `FAILED` آمد، همان خط را بفرستید.
(راه ج / بدون کلید جدا: همان دستور با `-Manual` در آخر؛ رمز کلید اصلی را می‌پرسد.)

**مدارک پرسنل (T-067، D-087):** مدارک در پوشه‌ی بارگذاری سرور زیر «پرسنل» هستند و داخل `uploads.tar.gz` پشتیبان شبانه می‌آیند (تغییری روی سرور لازم نیست). اسکریپت دریافت، پوشه‌ی «پرسنل» را هم باز می‌کند: `D:\dorinai\backups\server\<تاریخ>\پرسنل\<نام کامل>\` — در Explorer نام شخص را جستجو کنید و پوشه‌اش را باز کنید. این پوشه‌ها اطلاعات شخصی دارند؛ مثل بقیه‌ی `backups\` هرگز در Git یا جای عمومی گذاشته نشوند.

### ۲-۴. زمان‌بندی روزانه — فقط بعد از تأیید مالک
کامپیوتر ساعت ۰۳:۰۰ معمولاً خاموش است؛ پس روزی یک بار ساعت ۱۰:۰۰ صبح، و اگر آن موقع خاموش بود، به محض روشن شدن:
```powershell
$a = New-ScheduledTaskAction -Execute "powershell.exe" -Argument '-NoProfile -ExecutionPolicy Bypass -File D:\dorinai\scripts\pull-server-backup.ps1'
$t = New-ScheduledTaskTrigger -Daily -At 10:00
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName "DORIN AI server backup pull" -Action $a -Trigger $t -Settings $s
```
کنترل: `Get-ScheduledTaskInfo -TaskName "DORIN AI server backup pull"` (LastTaskResult باید 0 باشد) و آخرین خط
`pull.log`. حذف زمان‌بندی: `Unregister-ScheduledTask -TaskName "DORIN AI server backup pull" -Confirm:$false`.

### قطع دسترسی کلید دریافت (مثلاً اگر لپ‌تاپ گم شد)
روی سرور: `bash /opt/dorin/repo/scripts/server/install-backup.sh --remove-pull` — کاربر `dorinpull` قفل می‌شود و
کلیدش دیگر کار نمی‌کند. برای کلید تازه، مراحل ۲-۱ و ۲-۲ را دوباره انجام دهید (کلید قبلی جایگزین می‌شود).

---

## بخش ۳ — آزمایش بازگردانی (ماهی یک بار؛ به دیتابیس اصلی دست نمی‌زند)

هدف: مطمئن شویم پشتیبان واقعاً برمی‌گردد. در یک دیتابیس **جدا و موقت** (`dorin_restore_test`) روی سرور انجام
می‌شود؛ برنامه متوقف نمی‌شود. با root:

```bash
# ۱. آخرین پشتیبان و کنترل سالم بودن
B=/opt/dorin/backups/nightly/$(cat /opt/dorin/backups/nightly/LATEST)
cd $B && sha256sum -c SHA256SUMS

# ۲. دیتابیس موقت و بازگردانی در آن
runuser -u postgres -- createdb -O dorin dorin_restore_test
runuser -u postgres -- pg_restore --exit-on-error -d dorin_restore_test < $B/db.dump

# ۳. مقایسه با دیتابیس اصلی (دو عدد هر سطر باید برابر یا خیلی نزدیک باشند؛ اصلی از ساعت ۰۳:۰۰ تا الان جلوتر است)
for q in "select count(*) from django_migrations" \
         "select count(*) from information_schema.tables where table_schema='public'" \
         "select count(*) from auth_user"; do
  echo "$q :  test=$(runuser -u postgres -- psql -tAd dorin_restore_test -c "$q")  live=$(runuser -u postgres -- psql -tAd dorin -c "$q")"
done

# ۴. فایل‌های بارگذاری‌شده: فقط فهرست، استخراج نمی‌شود
tar -tzf $B/uploads.tar.gz | grep -vc '/$'

# ۵. پاک کردن دیتابیس موقت (فقط همین؛ نام را دقیق بنویسید)
runuser -u postgres -- dropdb dorin_restore_test
```
نتیجه (تاریخ، نام پوشه، اعداد مرحلهٔ ۳ و ۴) را برای مدیر پروژه بفرستید تا در WORKLOG (بخش C) ثبت شود.
اگر نام دیتابیس در `.env` چیز دیگری است (`DORIN_DB_NAME`)، به‌جای `dorin` همان را بنویسید (نه `dorin_restore_test`).
برای پوشه‌های قدیمی که `db.sql.gz` دارند، مرحلهٔ ۲ این است:
`gzip -dc $B/db.sql.gz | runuser -u postgres -- psql --quiet --set ON_ERROR_STOP=1 dorin_restore_test`.

**آزمایش نسخهٔ ویندوز:** هر پوشه در `D:\dorinai\backups\server` هنگام دریافت با `SHA256SUMS` کنترل شده است. برای
اطمینان بیشتر می‌توان همان پوشه را با `scp -r` به `/root/` سرور برد و مراحل ۲ تا ۵ بالا را با `B=/root/<تاریخ>` اجرا کرد.

---

## بخش ۴ — بازگردانی واقعی (فقط در حادثه، با هماهنگی مدیر پروژه)

⚠ هر چیزی که **بعد از** آن پشتیبان ثبت شده از بین می‌رود. همان مراحل «برگرداندن یک پشتیبان شبانه» در
[update-setup.md](update-setup.md) است؛ فقط در مرحلهٔ ۳، برای پوشه‌های دارای `db.dump`:
```bash
runuser -u postgres -- dropdb dorin
runuser -u postgres -- createdb -O dorin dorin
runuser -u postgres -- pg_restore --exit-on-error -d dorin < $B/db.dump
```
(پوشه‌های دارای `db.sql.gz` همان دستور `gzip -dc … | psql` قبلی را دارند.)

## بخش ۵ — پشتیبان روی فلش (T-062، D-075)

* فلش را وصل کنید؛ نام (Label) آن باید **DorinAI** باشد.
* در پوشه‌ی پروژه روی **`flash-backup.cmd`** دو بار کلیک کنید.
* کپی می‌شود در `<فلش>:\DorinAI-backup\<تاریخ>\dorinai\`: کل پوشه‌ی پروژه (با `.git` و `.env`) به‌جز `.venv`،
  `node_modules`، `__pycache__`، `docs\brand\originals\picker` و ویدیوهای برند (`docs\brand\originals\videos` و هر
  `mp4` / `mov` در `originals`)؛ از `backups\server` و `backups\keep` فقط جدیدترین پوشه. حدود ۰٫۱ گیگابایت.
* نسخه‌ی کامل با فایل `_backup-ok.txt` علامت می‌خورد. فقط **بعد از کپی موفق** نسخه‌های قدیمی پاک می‌شوند و **۴ نسخه‌ی
  آخر** می‌ماند. اگر جا کم باشد، قدیمی‌ترین نسخه یکی‌یکی پاک می‌شود تا جا شود — آخرین نسخه‌ی سالم هیچ‌وقت پاک نمی‌شود.
  اگر کپی خطا بدهد، هیچ نسخه‌ی قدیمی پاک نمی‌شود. اجرای دوباره در همان روز همان نسخه را به‌روز می‌کند.
* در پایان خلاصه نشان داده می‌شود (حجم، تعداد فایل، OK / ERROR) و منتظر یک کلید می‌ماند.
* اگر فلش پیدا نشود یا جای خالی کافی نباشد، چیزی کپی نمی‌شود و پیام فارسی می‌آید.
* آزمایش بدون کپی: `powershell -ExecutionPolicy Bypass -File scripts\flash-backup.ps1 -DryRun`
* فلش شامل `.env` و دیتابیس است: آن را مثل کلید نگه دارید.

