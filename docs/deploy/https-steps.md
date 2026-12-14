# راه‌اندازی HTTPS برای app.khanekababdorin.ir — دستورهای مرحله‌به‌مرحله

وضعیت: [PROPOSED] — آماده‌شده در کامپیوتر محلی؛ هنوز روی سرور اجرا نشده.
فایل پیکربندی: `docs/deploy/nginx-dorin-app.conf`

> قانون محرمانگی (D-018): IP سرور، رمزها و پورت SSH را فقط مالک دارد. در این فایل جای آن‌ها `<SERVER>` نوشته شده؛ هیچ‌وقت در Git یا چت نوشته نشوند.

همهٔ دستورها روی سرور (Ubuntu 24.04) و با کاربر root اجرا می‌شوند، مگر مرحلهٔ ۱.

---

## ۰. پیش‌نیاز: DNS

تا رکورد `app` در Radcom ساخته نشود و به سرور اشاره نکند، مرحلهٔ ۴ (certbot) خطا می‌دهد. بررسی:

```bash
getent hosts app.khanekababdorin.ir
```

اگر چیزی چاپ نشد یا IP دیگری چاپ شد → صبر کنید (DNS هنوز آماده نیست).

## ۱. کپی فایل nginx روی سرور (از ویندوز، در PowerShell)

```powershell
scp D:\dorinai\docs\deploy\nginx-dorin-app.conf root@<SERVER>:/etc/nginx/sites-available/dorin-app
```

## ۲. فعال‌کردن سایت و تست nginx

```bash
ln -s /etc/nginx/sites-available/dorin-app /etc/nginx/sites-enabled/dorin-app
nginx -t
systemctl reload nginx
```

`nginx -t` باید بنویسد `syntax is ok` و `test is successful`. اگر خطا داد، مرحلهٔ بعد را اجرا نکنید.

اگر فایروال روشن است، HTTP و HTTPS را باز کنید:

```bash
ufw status
# فقط اگر نوشت "Status: active":
ufw allow 'Nginx Full'
```

## ۳. نصب certbot

```bash
apt update
apt install -y certbot python3-certbot-nginx
```

## ۴. گرفتن گواهی HTTPS

```bash
certbot --nginx -d app.khanekababdorin.ir --redirect
```

ایمیل خودتان را وارد کنید و شرایط را بپذیرید. certbot خودش بخش HTTPS و انتقال خودکار HTTP به HTTPS را به فایل اضافه می‌کند. سپس:

```bash
nginx -t && systemctl reload nginx
certbot renew --dry-run
```

## ۵. پیدا کردن فایل تنظیمات سرویس dorin

```bash
systemctl cat dorin
```

در خروجی دو چیز را ببینید:
- `EnvironmentFile=` یا `WorkingDirectory=` → محل فایل `.env` (اگر EnvironmentFile نبود: فایل `.env` داخل پوشهٔ `src/server` برنامه).
- `ExecStart=` → دستور اجرای Waitress (برای مرحلهٔ ۷).

## ۶. تنظیم دامنه در `.env`

```bash
nano <مسیر فایل .env از مرحلهٔ ۵>
```

این دو خط را بگذارید (اگر هست، مقدارش را عوض کنید):

```
DORIN_ALLOWED_HOSTS=app.khanekababdorin.ir,localhost,127.0.0.1
DORIN_CSRF_TRUSTED_ORIGINS=https://app.khanekababdorin.ir
```

و این خط را **کامل پاک کنید**:

```
DORIN_SSL_REDIRECT=0
```

(بدون آن، برنامه خودش همهٔ درخواست‌ها را به HTTPS می‌برد؛ `DORIN_ENV=production` باید سر جایش بماند.) ذخیره: `Ctrl+O`، `Enter`، `Ctrl+X`.

## ۷. اعتماد Waitress به nginx (مهم — جلوگیری از چرخهٔ بی‌پایان redirect)

برنامه از هدر `X-Forwarded-Proto` که nginx می‌فرستد می‌فهمد درخواست HTTPS بوده (`SECURE_PROXY_SSL_HEADER` در `dorin/settings.py`). Waitress هدرهای `X-Forwarded-*` را از پراکسیِ «ناشناس» حذف می‌کند؛ در آن صورت برنامه فکر می‌کند درخواست HTTP است و دوباره به HTTPS می‌فرستد (چرخه). همچنین IP واقعی کاربر در گزارش ممیزی (AuditLog) ثبت نمی‌شود.

اگر در خط `ExecStart` مرحلهٔ ۵ عبارت `--trusted-proxy` **نیست**:

```bash
systemctl edit --full dorin
```

در خط `ExecStart`، بعد از `waitress-serve` این را اضافه کنید:

```
--trusted-proxy=127.0.0.1 --trusted-proxy-headers="x-forwarded-for x-forwarded-proto"
```

ذخیره کنید، سپس:

```bash
systemctl daemon-reload
```

(اگر ExecStart به‌جای `waitress-serve` یک فایل پایتون اجرا می‌کند، همین دو تنظیم باید در `serve(...)` باشد: `trusted_proxy="127.0.0.1", trusted_proxy_headers="x-forwarded-for x-forwarded-proto"`. قبل از تغییر به مدیر پروژه خبر دهید.)

## ۸. راه‌اندازی دوباره

```bash
systemctl restart dorin
systemctl status dorin --no-pager
```

باید `active (running)` ببینید.

## ۹. بررسی نهایی

```bash
curl -sI http://app.khanekababdorin.ir/ | head -3
curl -sI https://app.khanekababdorin.ir/ | head -5
curl -sI https://app.khanekababdorin.ir/accounts/login/ | head -3
```

انتظار:
1. اولی: `301` با `Location: https://app.khanekababdorin.ir/`
2. دومی: `302` به `/accounts/login/` (نه دوباره به `https://...` همان آدرس — اگر بود، مرحلهٔ ۷ انجام نشده).
3. سومی: `200`

در مرورگر (گوشی و کامپیوتر): `https://app.khanekababdorin.ir` → قفل سبز، صفحهٔ ورود فارسی با فونت و ظاهر درست (یعنی `/static/` کار می‌کند).

اگر خطای `400 Bad Request` دیدید → `DORIN_ALLOWED_HOSTS` در مرحلهٔ ۶ درست نیست. اگر هنگام ورود خطای `403 CSRF` دیدید → `DORIN_CSRF_TRUSTED_ORIGINS` را بررسی کنید.

لاگ‌ها برای عیب‌یابی:

```bash
journalctl -u dorin -n 50 --no-pager
tail -n 30 /var/log/nginx/dorin-app.error.log
```

## برگشت (اگر چیزی خراب شد)

```bash
# در .env دوباره بنویسید:  DORIN_SSL_REDIRECT=0
systemctl restart dorin
# در صورت نیاز سایت nginx را موقتاً خاموش کنید:
rm /etc/nginx/sites-enabled/dorin-app && systemctl reload nginx
```

## نکته‌ها

- HSTS: برنامه به مرورگرها می‌گوید ۳۰ روز فقط با HTTPS بیایند (`DORIN_HSTS_SECONDS`، پیش‌فرض 2592000). فقط بعد از اینکه HTTPS درست کار کرد مهم است.
- فایل‌های آپلودی مسیر عمومی ندارند (عمداً)؛ فقط از داخل برنامه و با بررسی دسترسی دانلود می‌شوند.
- پایگاه دادهٔ سرور خالی است. ساخت حساب مالک (`manage.py create_owner`، رمز را خود مالک تایپ می‌کند) و پشتیبان‌گیری سرور، کار جداگانه‌ای است و در این فایل نیست.
