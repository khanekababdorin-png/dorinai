# موارد پایلوت — DORIN AI (Pilot relaxations)

Created 1405/09/25 (2026-12-16), T-043 (owner). **Every permission or limit that was relaxed for the pilot**, so it
can be restricted again after the pilot — **each one only with the owner's approval** (one decision per item or per
group). Binding rules stay in `docs/BUSINESS_RULES.md`; this file is the checklist of what is temporary.

**Rule for every future task:** a task that relaxes a permission, a limit or a check for the pilot ADDS a row here (same
commit), with the decision id, the code that implements it and how it is switched back. Removing a row = the owner
approved the restriction (write the date and decision, never delete the history: mark the row `(Restricted <date>,
D-NNN)`).

Main switch: `settings.PILOT_SOFT_RULES` (env `DORIN_PILOT_SOFT_RULES`, default on; tests run with it off). Off =
every rule that calls `branch.services.soft()` blocks managers again, the normal edit window comes back
(`can_edit_day` / `in_edit_window`) and the D-048 expense-delete limit returns (`can_hard_delete_expense`) (Superseded 1405/10/04 (2026-12-25), D-106: that function is removed — see A2 / A9). The owner
is never blocked by `soft()` (D-040). Items marked «separate» are NOT covered by the switch and need their own change.

## A. Who may edit / delete what

| # | Relaxation (now) | Since | Code | After the pilot (proposal, owner decides) | Switch |
|---|---|---|---|---|---|
| A1 | Branch manager may create / edit / void records of **any past day** of the own branch (normal rule: today + `BRANCH_EDIT_WINDOW_DAYS` earlier, + backfill period) | T-024 / D-040 | `branch.services.can_edit_day`, `check_edit_day` (warning), central `can_edit_invoice_day` | back to today + 1 day | main switch |
| A2 | (Restricted 1405/10/04 (2026-12-25), D-106 / T-090: **no longer relaxed** — the expense hard delete is removed; the owner's «حذف مالک» (`owner.delete`) is owner only, managers keep «ابطال».) Branch manager may **hard-delete an expense of any past day** (D-048 limit today / yesterday removed) | T-042 / D-051(e) | `branch.services.can_hard_delete_expense` | today / yesterday (D-048) or owner only | main switch |
| A3 | Branch manager may **void (and restore) a whole cash report** of any past day | T-042 / D-051(e) | `branch.services.void_closing` / `restore_closing` (`_owner_or_branch_writer`) | owner only | permission: separate; day range: main switch (`can_edit_day`) |
| A4 | Branch manager has the **generic ✎ editor** (edit every stored field, soft delete) on own-branch records: expenses, cash reports and their rows, receivables, exits, real balances, employees, attendance, files, the branch's own central invoices / returns | T-042 / D-051(e) | `owner.record_edit.can_edit_record` / `MANAGER_KEYS`, route `/record/<key>/<pk>/` | owner only, or a shorter list | permission: separate; day range: main switch (`can_edit_day`) |
| A5 | (Restricted 1405/10/02 (2026-12-23), D-093 / T-074: **no longer relaxed** — salary = owner only, also through ✎ and the person form; a manager enters only the first salary of a new person; `personnel.services.can_change_salary`.) Through ✎ the branch manager can **change an employee's monthly salary** (and every other employee field) | T-042 | same as A4 (`employee` in `MANAGER_KEYS`) | owner only for `monthly_salary` | separate |
| A6 | **✎ edits skip the form checks** (e.g. national-ID check digit, phone / card / Sheba format, nationality rules); only model constraints and the kept double-use guards run — for the owner AND, since T-042, the branch manager | T-024 #14 / T-042 | `owner.record_edit.save_edit` (`full_clean` on the plain fields only) | run the same service validation as the forms | separate |
| A6b | **Editing or voiding an old staff payment can reopen a month already settled** (its remaining changes; a warning is shown on that month, and new payments then go against it again) — for the owner and, through ✎ / expense edit, the branch manager | T-042 / D-051 | `personnel.services.month_salary` (`settled`, warning after «کامل»), `open_previous_month`, `link_expense`, `plan_staff_payment` | lock a settled month (edits only by the owner) | separate |
| A7 | **Owner ✎ edits ALL stored fields** of every registered record; delete reason optional (filled automatically) | T-024 #14, #15 / D-040 | `owner.record_edit` | keep for the owner (owner decision) | — |
| A8 | Owner counterparty actions without a reason (reason filled automatically) | T-024 #15 | `parties` views / services | reason required | separate |
| A9 | (Restricted 1405/10/04 (2026-12-25), D-106 / T-090: **no longer a hard delete** — the owner's delete voids + hides, keeps the rows and can be restored.) **Expense hard delete at all** (exception to «records are never deleted»; linked central payments / barats go with it) | T-037 / D-047(d) «for now» | `branch.services.hard_delete_expense` | void only | separate |
| A10 | **Personnel saved with missing data**: only name (+ national ID for «ایرانی»; «اتباع»: name only); no hire date / salary = pay not computed («ناقص» + warning), «اطلاعات ناقص» badge | T-049 / D-058 | `personnel.services.clean_employee_data`, `month_salary` (`pay_missing`) | owner decides which fields are required again | separate |

## B. Warnings instead of blocks (record is saved)

| # | Relaxation (now) | Since | Code | After the pilot | Switch |
|---|---|---|---|---|---|
| B1 | Advance that leaves **less than 5 days' pay** of the month's salary with the company = warning | T-042 / D-051(c) | `personnel.services.low_advance_warning` | **hard block** [DECIDED] — not yet coded as a block | separate |
| B2 | Staff payment above the remaining salary = warning («منفی به تسویه‌ی بعدی می‌رود») | T-039 / D-049(c) | `personnel.services.overpay_warning` | owner decides | separate |
| B3 | **Withdrawal / expense / payment above the source's balance** = warning (no money-out entry is ever blocked) | D-034 / T-016a | `finance.services.source_balance_warning`, `expense_balance_warning` | owner decides | separate |
| B4 | **«پرداختی وجه مانده» without an earlier «وجه مانده»** = saved with a warning (carried by an automatic «طلب قبلی»); paying more than a debt's remainder = warning | T-040 / D-050(b) | `branch.services.save_closing` (payments), `Receivable.auto_from_payment` | owner decides | separate |
| B5 | Voiding a receivable that has payments (receivable overpayment: see B4, always a warning) | T-024 #5 | `branch.services.void_receivable` (`soft`) | block | main switch |
| B6 | Partner exit by a person not allowed for that source (Restricted 1405/10/03 (2026-12-24), D-105, T-089: blocks everyone but the owner); entry on an inactive source / card | T-024 #10 | `finance.services` (`soft`), `finance.cards.create_expense`, central `pay_direct` | block | main switch |
| B7 | Negative real balance; negative source / supplier opening | T-024 #11 | `finance.services`, `parties.services` (`soft`) | block | main switch |
| B8 | Entry on an inactive supplier account / counterparty / inactive supplier | T-024 #12 | `parties.services` (`soft`) | block | main switch |
| B9 | Personnel dates (deactivation / resignation / restart before hire or period start), salary month after the payment month or not a closed month, attendance outside the work period or above the month length | T-024 #13 / T-042 | `personnel.services` (`soft`) | block | main switch |
| B10 | Likely duplicate expense (same day + source + amount) = warning, «باز هم ثبت شود» | T-036 / D-046 | `branch.services.likely_duplicate_expenses` | owner decides | separate |
| B11 | «کل شیفت» vs shift 1 / 2 conflicts removed (cumulative rows); only the same shift twice is refused | T-024 #3 / D-040 | `branch.services.refresh_day`, `counted_q` | owner decides (design, not only pilot) | separate |
| B12 | Expense category optional | T-037 / D-047(c) «for now» | `finance.cards.create_expense`, expense form | required (T-029) | separate |

## C. Workflow / control that never waits

| # | Relaxation (now) | Since | Code | After the pilot | Switch |
|---|---|---|---|---|---|
| C1 | Expense review and partner-exit review by the owner are **control only**: saving never waits, the amounts count at once | T-036 / D-046(b) | `branch.review.on_expense_saved`, `finance.services.on_exit_saved` | owner decides | separate |
| C2 | Backfill period: managers may enter from 1405/09/01 up to today | T-006 / D-024 | `BRANCH_BACKFILL_FROM` / `BRANCH_BACKFILL_UNTIL` (default until 1405/09/27 (2026-12-18)) | ends by itself after the date | env |
|  | (Superseded 1405/09/28 (2026-12-19), owner D-079 / T-063: the period has **no end date** — managers may record and edit past days from `BRANCH_BACKFILL_FROM` (1405/09/01) until the owner explicitly closes it. Code: `branch.services.backfill_period` (`BRANCH_BACKFILL_UNTIL = "open"`, the new default). Close again (owner approval): set `DORIN_BRANCH_BACKFILL_UNTIL` to an end date, or empty = off; tests that rely on old days open the period themselves.) | | | | env |

## W. Warehouse — ONE owner switch «دسترسی باز پایلوت» (T-094, D-115)

Switch: `warehouse.WarehouseSetting.pilot_open` (owner only, «کالاها و قیمت‌ها»; ON since 1405/10/05 (2026-12-26)).
Off = both rows below are restricted again at once; nothing saved is changed. «شروع رسمی» is separate and stays off.

| # | Relaxation (now) | Since | Code | After the pilot | Switch |
|---|---|---|---|---|---|
| W1 | **25 % price lock warns instead of refusing** for the central side: the purchase is saved normally (in the debt), marked `lock_warned` and listed for the owner («در انتظار شما» → «بیش از ۲۵٪»). Purchases already waiting (`PurchaseDraft`) are not changed | T-094 / D-115 | `warehouse.purchases.plan`, `lock_warnings`, `mark_lock_seen` | refuse again (send to owner) | `pilot_open` |
| W2 | **Central manager** sets the purchase price of «ثابت» items, the pack size, and adds a goods item — a new version from TODAY (later records only), logged, listed for the owner. Never yield, additives, overhead share, screw, «آنالیز غذاها» or a selling price | T-094 / D-115 | `warehouse.services.pilot_version`, `save_item(pilot=True)`, page `warehouse:cm_items` | owner only | `pilot_open` |
| W3 | **Central manager** defines a goods item IN PLACE («+ تعریف جدید» on purchase / sale / waste lists): name, group, unit only (never an additive); the same writer as W2 | T-095 / D-116 | `warehouse.quick.can_define` / `endpoint`, `{% quickdef %}` | owner only | `pilot_open` |

## D. Sessions and access

| # | Item | Now (in code) | After the pilot (owner) | Switch |
|---|---|---|---|---|
| D1 | **Login sessions** | `SESSION_COOKIE_AGE` = 12 hours, `SESSION_EXPIRE_AT_BROWSER_CLOSE = False` (a session survives closing the browser); no «خروج از همه‌ی دستگاه‌ها» | owner (T-043): longer sessions **at most 30 days** + an owner button «log out all devices» [PROPOSED, not built] | settings + new feature |
| D2 | **Central manager and branch debt to central** | NOT relaxed in code: the central manager sees only its invoice pages (`/central-office/`), no balance or debt (T-012 owner correction); branch central pages are 404 for it (`branch_access`) | listed by the owner as a pilot item; if the central manager should see the debt, it needs an owner decision and a task | — |
|  | (Superseded 1405/09/26 (2026-12-17), T-055 / D-066: the central manager now sees each branch's debt to central — amount + status, read only, on its branch tab. Permanent owner decision, not a pilot relaxation.) | | | |
| D3 | Future dates | owner only, managers refused — **not** relaxed (D-050) | unchanged | — |
| D4 | **Goods invoices of a branch** (T-110, D-130) | both the branch manager and the accountant may record them | owner switch per branch on «فاکتورهای خرید شعبه‌ها»: both / only manager / only accountant | `warehouse.bought.can_enter` |

## E. Kept everywhere (never relaxed, for reference)

Double-use guards (central payment / barat above its «پوز X» row or expense — also the owner's ✎ since T-043:
`central.services.check_payment_caps`), branch isolation (another branch = 404), owner-only pages, audit log (before /
after), one live cash report per branch + day + shift, two-sided central-invoice confirmation (a manager's ✎ edit
sends the branch's invoice back to «در انتظار تأیید»), automatic barats change only through their report, file
type / size checks.
