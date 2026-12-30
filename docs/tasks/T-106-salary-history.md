# T-106 — A salary change never touches earlier months

| Field | Value |
|---|---|
| Owner prompt | 1405/10/09 (2026-12-30) (owner travelling: no questions, safest option, listed below) |
| Decision | D-124 — docs/BUSINESS_RULES.md, WORKLOG |
| Change history | W-134, W-135 |
| Branch | feature/shahin-central-account-files |
| Status | review |

## 1. Goal (owner prompt, short)
A monthly salary changed on any day of a Jalali month counts from the 1st of that same month and for all later months;
earlier months never change (changed on 29 Dey = from 1 Dey; Azar stays). Same for the three branches and the central
staff. Earlier months already wrong are corrected only by the owner, per person.

## 2. Already built? (checked before changing)
- T-106, D-124, W-134 were free. No salary history existed (WORKLOG / BACKLOG / code): `Employee.monthly_salary` was one
  number, read live by `personnel.services.month_salary` for every month — the cause in the prompt is confirmed (also
  `adjustment_amount`, `describe`, and «حقوق ماهانه» inside each month of `templates/personnel/detail.html`). Nothing
  duplicated.

## 3. What was built
1. `personnel.SalaryRate` (employee, from_month = 1st of a Jalali month or NULL «از ابتدا», amount rial > 0 or NULL,
   source, who / when; conditional unique constraints for the month row and the «از ابتدا» row) and
   `personnel.SalaryReview` (the owner's decision on a correction).
2. `personnel.services`: `salary_rates`, THE ONE reader `salary_for`, THE ONE writer `set_salary` (first entry = «از
   ابتدا»; later = current Tehran month, corrected in place; clear = NULL row; same amount = nothing; D-093 check;
   AuditLog `employee.salary` with old, new, month), `_sync_salary_copy` (only writer of the copy), `correct_salary_history`
   (owner-only, audited per row `employee.salary_correction`), `salary_change_hint`, `month_pay_missing`.
   `month_salary` (`MonthSalary.salary`), `adjustment_amount`, `describe`, `employee_balance`, `final_settlement` read
   the salary of each month (rates read once per person). Everything that goes through `month_salary` follows:
   warnings, `open_previous_month`, `plan_staff_payment`, `link_expense`, settled / full_paid / bonus_unpaid, balance,
   opening, final settlement, status, owner / branch / central lists, `owner.restart`, `cashier_full_day_report`.
3. Writers: `create_employee`, `update_employee`, ✎ `owner.record_edit.save_edit` (puts the stored value back before its
   plain save, then `set_salary`). No other writer found (search of `monthly_salary` in all apps; guard test).
4. Person page: «حقوق ماهانه‌ی {ماه}» per month, current salary in the profile, «سابقه‌ی حقوق» (who sees the page sees
   it), owner link «اصلاح حقوق ماه‌های قبل» under «بیشتر». Form: «از ۱ {ماه جاری} حساب می‌شود؛ ماه‌های قبل تغییر
   نمی‌کند» beside the field (only for who may change it; «اولین حقوق از شروع کار حساب می‌شود.» for a first entry); the
   same month in the message after saving (form and ✎).
5. Migrations `personnel/0017_t106_salary_rate` (schema only) and `personnel/0018_t106_salary_rate_data` (data only).
6. `personnel/salary_fix.py` + owner pages `owner:salary_fix` (list) and `owner:salary_fix_person` (one person: log
   changes, months now / after, payments after the change with ✎, choice, preview, token, confirm); one line with a count
   in «منتظر شما».
7. Registries: `core/links_registry.py` (SalaryRate LIVE, SalaryReview FIXED, Employee copy SYNC), `core/prewarn_registry.py`
   (correction page = OWN: its own preview).

## 4. Safe choices taken (owner away)
- Only this task's two migrations applied to the PC dev DB (after a backup); the 6 older pending migrations of
  T-101 / T-104 / T-105 left for the owner as listed in CURRENT_TASK.
- «A person whose salary went back to the old amount» = within the SAME month (the last change of a month wins, so
  nothing differs). A change in one month and back in a later month leaves the month between with a real difference;
  it IS listed — the owner can choose «همین بماند».
- After clearing a salary and entering it again, the new amount is a change of the current month (not «از ابتدا»),
  so the cleared months stay «ناقص» and earlier months stay as they were.
- The correction page prefills a row written by a normal change after T-106 with its own amount (never the log's), and
  can also add a row for another month («افزودن ماه دیگر») for a wrongly typed salary.
- A decided difference = (month, log amount, amount used); the person comes back only for a new triple.

## 5. Proof that the update changes no figure
- Test `MigrationTests` (invented data, 3 branches + central, paid / partly paid / «کامل» / left person / empty
  salary): every month's figures, balance and final settlement identical before (old live read) and after the data
  migration; running it again creates nothing; no row for an empty salary.
- PC dev DB (counts only): 3 people, 27 figures compared, 0 different; second run created nothing.
- PostgreSQL: not tested (none on this PC).

## 6. Tests
`personnel/tests_t106.py`: 30 tests (24 before /task-close) (reader / writer, earlier months identical in every state with form and ✎, access,
correction page, migration, guards, pages). Checked against the old behaviour: the earlier-months tests fail with the
old live read. Full suite: 1378 OK on fee376d, 1384 OK on the final code (W-135) (`manage.py test --parallel`; the T-105 PowerShell test needs the process-only execution policy `PSExecutionPolicyPreference=RemoteSigned` in this shell, as the owner's own venv command sets). `manage.py check`: no issues; `makemigrations --check`: no changes.

## 7. finance-reviewer
PASS, no blocker. 5 WARNs: audit inside `correct_salary_history` (fixed), clearing a copy without history (fixed:
audited NULL row of the current month), token checked in the service too (fixed), unused `Employee.pay_missing`
(removed), owner home speed (BACKLOG §5, proposed).

Second review (at /task-close, 1405/10/09 (2026-12-30), of commit fee376d, because the fixes above were made after the first
review): BLOCKER — with the correction page open in one tab and the salary changed normally in another, two confirmations in
the first tab cleared the new salary (a field missing from the form was read as empty, and the preview did not list the
current month). Fixed: a missing field keeps the stored amount; the preview includes the current month; rows already
corrected or decided are no longer prefilled from the log; `confirm` reads person and log again under the lock; after a
cleared salary the next entry counts from its own month (`is_first_entry`). Third look: PASS; its 2 WARNs fixed after it (an old
form with rows that no longer exist is refused; the preview shows a changed current salary also without a worked month).
6 tests added.

## 8. Owner after the server update
`dorin-update` applies the 2 migrations; then «منتظر شما» → «اصلاح حقوق ماه‌های قبل», one person at a time; payments
shown there that were really a «مساعده» of the next month: fix by hand with ✎. Look: BACKLOG §2 (T-106 line).
