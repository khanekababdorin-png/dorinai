# T-053 — No guessed numbers on a new day, staff payment titles on the cards

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/26 (2026-12-17) (the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | T-029a (auto-created report), BACKLOG «T-029 WARN (a)»; T-052; D-049 / D-051 (staff payments) |

## 1. Goal (owner prompt, short)
All 3 branches + central where relevant:
1. When a new day starts in cash / card, some fields sometimes show guessed / prefilled numbers. Find every place,
   report in Persian, remove the guesses: fields start empty unless the value is a real carried-over balance (list the
   carry-overs).
2. Card past entries: staff expenses show person name + type (advance / salary settlement / final settlement) +
   salary month.
3. Owner confirmed: the cash past-days box keeps «کل صندوق» as the big number — note in WORKLOG only.

Duplicate check: BACKLOG «T-029 WARN (a)» named the auto-created report with all amounts 0 (owner question, not built);
nothing else built before.

## 2. Acceptance criteria
- [x] Every prefill place inspected (cash grid, legacy report form, card page forms, JS).
- [x] Auto-created report: untyped fields empty (not «۰»); stored values and the «ناقص» status unchanged.
- [x] Card entries of staff payments: «{نام} — {نوع} — ماه حقوق {ماه}».
- [x] WORKLOG note for item 3 (W-068).

## 5. Implementation report (Claude Code)
- `branch/cash.py` `cash_grid`: field cells of an auto-created column do not show a stored 0.
- `branch/views.py` `closing_form` (legacy edit form): same for an auto-created report.
- `personnel/services.py` `staff_payment_title`; `finance/cards.py` `entries` uses it as the row subject.
- No model, migration or money-math change.

## 6. Test results
New `apps/finance/tests_t053.py` (3). Related during work: `apps.branch apps.finance apps.personnel apps.central`
339 OK. Full suite once, `manage.py test apps --parallel`: **498 tests OK**; `check`: no issues;
`makemigrations --check --dry-run`: no changes.

## 9. finance-reviewer (PASS)
- Added (W3): save round-trip of an auto-created report keeps every stored amount; title cases «تسویه حقوق کامل» and
  an older settlement without a salary month.
- Owner question (W1, older T-029a behaviour, not changed): saving the cash report (any column) also saves an
  auto-created column as it is and removes its «ناقص» mark — «saved = confirmed by the branch». Now that its cells look
  empty, the manager may confirm it without noticing. Keep, or keep «ناقص» until something is typed in that column?
- Noted (W2): calculated cells of an auto-created shift still show the computed figure (a real calculation, not a guess).
- Noted (W4): the «تسویه‌ی نهایی» label follows the person's current status (after a rehire an older final settlement
  shows «تسویه حقوق»; still correct, less specific).

## 7. Item 1 — inspection report (Persian, for the owner)
**جایی که عدد حدسی دیده می‌شد (رفع شد):**
- اگر برای روزی که هنوز گزارش صندوق ندارد از صفحه‌ی «حساب با مرکزی» «پرداخت با پوز طرف‌حساب» ثبت شود، سیستم گزارش
  صندوق آن روز را خودکار می‌سازد و همه‌ی خانه‌ها با «۰» ذخیره می‌شوند؛ مدیر صبح روز بعد خانه‌های پر از «۰» می‌دید.
  حالا این خانه‌ها خالی نشان داده می‌شوند (عدد ذخیره‌شده دست نخورد؛ خالی گذاشتن هم مثل قبل یعنی صفر). روز تا ذخیره‌ی
  گزارش «ناقص» می‌ماند. همین در فرم قدیمی گزارش.

**جاهایی که بررسی شد و عدد حدسی نداشت:** خانه‌های گزارش صندوق روز تازه (خالی)، فرم‌های «+ هزینه / پرداخت به مرکزی /
پرسنل / خروج» در کارت‌ها (مبلغ خالی؛ فقط تاریخ و ساعت امروز و ماه حقوق پیش‌فرض = ماه قبل)، خانه‌ی «موجودی واقعی»
(خالی)، کد صفحه (JavaScript هیچ عددی حدس نمی‌زند؛ فقط ستون محاسبه‌ای را از ستون‌های واردشده حساب می‌کند).

**انتقال‌های واقعی از روز قبل (می‌مانند):**
1. «موجودی دیشب» هر کارت = موجودی واقعی که دیشب ثبت شده.
2. روز شروع: «مانده افتتاحیه»ی کارت (ثبت مالک).
3. «واریز از گزارش صندوق» در کارت = همان عدد گزارش صندوق همان روز (خودکار، یک بار).
4. طلب‌های مشتری («وجه مانده») باز از روزهای قبل در فهرست «پرداختی وجه مانده» (با مانده‌ی هرکدام).

**سؤال از مالک (تغییر داده نشد، چون قاعده‌ی مالی است):** اگر دیشب «موجودی واقعی» کارت ثبت نشده باشد، روز بعد از
«موجودی محاسبه‌ی سیستم» شروع می‌شود (با برچسب «واقعی ثبت نشده؛ محاسبه‌ی سیستم»). این عدد واقعی نیست ولی خانه‌ی ورودی
هم نیست. بماند، یا تا ثبت موجودی واقعی «ناقص» نشان داده شود؟

## 8. Open issues / next step
- Owner: the question in §7; preview.
