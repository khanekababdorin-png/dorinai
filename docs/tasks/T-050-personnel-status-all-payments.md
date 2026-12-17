# T-050 — Personnel: central staff in the owner's central dashboard, all payments in the person's window, «ترک کار — تسویه‌نشده»

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/26 (2026-12-17) (the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-060 (new); D-058 / T-049, D-051 / T-042, D-049 / T-039, T-011a, D-055 |

## 1. Goal (owner prompt, short)
Apply to all 3 branches + central:
1. Owner dashboard → central dashboard must have «add / manage central personnel»; check the central manager's too.
2. Each person's window shows ALL payments, newest first, while working and after leaving.
3. Deactivate a person only on full settlement, not when they leave work: leaving = «left, unsettled» until settled.
4. Inspect the off / leave entry and report in Persian what is wrong or confusing — do NOT change it.
5. AGENTS.md must contain the approved speed rules (D-055); add briefly if missing.

Duplicate check (WORKLOG / BACKLOG / code): item 5 was already done (AGENTS.md §4a, D-055) — nothing changed.
Item 1 was half built by T-049: the central manager had «پرسنل مرکزی» in the main menu, but the owner's in-page tabs of
the central dashboard filtered it out (`office_views.branch`, `u.startswith("/central-office/")`). Items 2–3 were new.

## 2. Acceptance criteria
- [x] Owner and central manager: «پرسنل مرکزی» reachable from the central dashboard; «+ کارمند جدید» there.
- [x] Person's window: section «همه‌ی پرداخت‌ها (جدیدترین اول)» — every month / period, voided rows struck through.
- [x] «ترک کار» → «ترک کار — تسویه‌نشده» (own group in the list, with the remaining); fully settled → «غیرفعال».
- [x] Status computed (never stored); voiding the final payment brings «تسویه‌نشده» back.
- [x] Off / leave entry inspected, Persian report (§7), no code change.
- [x] Tests; finance-reviewer; full suite once with `--parallel`.

## 5. Implementation report (Claude Code)
- `personnel/services.py`: `Status`, `final_settled` (= D-051 settled test on the final settlement), `employment_status`
  (THE ONE rule for the shown status), `all_payments`.
- `personnel/views.py`: list grouped active / left-unsettled / inactive; detail gets status + all payments; owner list
  status label; owner sees the central-dashboard tabs on the central staff list (`_office_tabs`); resign texts.
- `central/office_views.py`: all office tabs (incl. «پرسنل مرکزی») on the dashboard pages.
- `core/context_processors.py`: owner menu tab «داشبورد مرکزی» active on the central staff pages.
- Templates `personnel/list.html`, `detail.html`, `owner_list.html`; two CSS lines in `static/css/app.css`.
- No model, migration or money-math change. `Employee.is_active` keeps meaning «currently working».

## 6. Test results
New `apps/personnel/tests_t050.py` (4). Related during work: `apps.personnel apps.central` 120 OK. Full suite once,
`manage.py test apps --parallel`: **487 tests OK**; `check`: no issues; `makemigrations --check --dry-run`: no changes.
finance-reviewer: PASS; WARN «owner list greys out a left-unsettled person» fixed (status-based muting + warn pill);
WARN performance (final settlement per departed person on list pages) accepted for the pilot; WARN long line = style.

## 7. Item 4 — off / leave entry: what looks wrong or confusing (owner report, no change made)
1. عددها «کل ماه» هستند، نه «اضافه کردن»: اگر قبلاً ۱ روز مرخصی ثبت شده و مدیر برای مرخصی جدید دوباره ۱ بزند، عدد قبلی
   جایگزین می‌شود (۱ می‌ماند، نه ۲). روی فرم این گفته نشده.
2. فقط تعداد روز ثبت می‌شود، نه تاریخ روزها؛ بعداً معلوم نیست کدام روز مرخصی / آف / غیبت بوده.
3. «آف» هیچ اثری روی حقوق ندارد، حتی بیشتر از سهم (فقط هشدار)؛ پس مرخصی را می‌شود به‌جای آن «آف» زد تا از حقوق کم
   نشود. «سهم آف» نمایش داده می‌شود ولی کاربردی ندارد.
4. اگر چیزی ثبت نشود، ماه «کامل و بدون مرخصی» حساب می‌شود و پاداش مرخصی استفاده‌نشده (تا ۲ روز حقوق) خودکار اضافه
   می‌شود؛ یعنی فراموش کردن ثبت = پرداخت بیشتر (همان سؤال باز T-042 در BACKLOG).
5. غیبت فقط روز کامل است، ولی آف و مرخصی نیم‌روز دارند — ناهماهنگ.
6. فرم برای ماهی است که در کارت «حقوق ماه» باز است (پیش‌فرض ماه جاری) و نام ماه کوچک کنار دکمه است؛ خطر ثبت در ماه
   اشتباه، به‌خصوص برای ماه قبل که تا ۱۰ام تسویه می‌شود.
7. جمع روزها فقط با طول ماه مقایسه می‌شود (هشدار)، نه با روزهای کارکرد واقعی (کسی که وسط ماه شروع کرده).
8. بعد از پایان پایلوت: ماه قبل فقط تا وقتی قابل ویرایش است که آخرین روزش در بازه‌ی مجاز مدیر باشد؛ ممکن است مدیر
   روزهای اول ماه بعد نتواند مرخصی ماه قبل را اصلاح کند، در حالی که تسویه تا ۱۰ام است (در پایلوت فعلاً هشدار است).

## 8. Open issues / next step
- Owner: phone + desktop check of the three screens (central dashboard tab, person window payments, list groups).
- Owner: decide which of §7 points to fix (new task; BACKLOG item added).
- A person who left with missing hire date / salary (T-049) stays «تسویه‌نشده» until the data is completed (remaining
  unknown = not settled, never zero).
