# DORIN AI — Developer Guide

Status: current as of T-016 (1405/09/22). Written in T-015, updated in T-016.
Audience: any engineer (human or AI) who must understand and change the system without the chat history.

Binding sources: `CLAUDE.md` + `docs/BUSINESS_RULES.md` (former CLAUDE.md §14, rules and decision history, binding; moved in T-027) and `docs/WORKLOG.md` (decisions D-NNN).
This guide states the rules **as they apply now** and points to the code. If this guide and CLAUDE.md §14 / a
D-entry disagree, CLAUDE.md and the D-entry win; fix this guide. How agents work: `AGENTS.md`. Active task:
`docs/CURRENT_TASK.md`.

---

## 1. System map

Django 6 monolith, server-rendered HTML, no Node. Code: `src/server/`. Settings: `dorin/settings.py` (all secrets
from env / `.env`). Persian RTL UI, self-hosted font, one JS file `static/js/app.js`, one CSS `static/css/app.css`.

| App | Owns | Key models | The ONE logic module |
|---|---|---|---|
| `core` | locations, audit log, Jalali, money formatting, autocomplete, PWA, tab list | `Location`, `AuditLog` | `core/audit.py`, `core/jalali.py`, `core/money.py`, `core/suggest.py`, `core/context_processors.py` |
| `accounts` | users, roles, login lockout, passwords | `User` (`Role`), `LoginAttempt` | `accounts/permissions.py` |
| `branch` | cash closing, expenses, receivables, «پوز X», sources config, expense review | `PaymentSource`, `CashFieldDef`, `CashClosing`(+`Value`, `PersonLine`), `PersonAccount`, `Expense`, `Receivable`(+`Payment`), `ExpenseReview`, `StandingApproval` | `branch/services.py`, `branch/review.py` |
| `finance` | main-source balances, openings, real balances, partner exits, exit review | `SourceOpening`, `SourceRealBalance`, `SourceExit`, `ExitReview` | `finance/services.py` |
| `parties` | suppliers/counterparties, their accounts, entries, barats | `Counterparty`, `PartyAccount`, `CounterpartyOpening`, `CounterpartyEntry`, `Barat` | `parties/services.py` |
| `central` | branch ↔ central account; central manager dashboard | `CentralInvoice`, `CentralPayment`, `CentralReturn`, `CentralOpening` | `central/services.py` |
| `personnel` | employees, employment periods, attendance, salary (display only) | `Employee`, `EmploymentPeriod`, `Attendance` | `personnel/services.py` |
| `files` | uploads, messages between people (T-093c), old branch → owner messages | `Attachment`, `Message`(+`Recipient`, `File`), `BranchMessage` (old, look only) | `files/services.py`, `files/messaging.py` |
| `salesfiles` | Sepidz sales files (T-093c); no effect on any account | `SalesDraft`, `SalesFile`, `SalesRow` | `salesfiles/services.py`, `salesfiles/analysis.py`, readers `sepidz.py` / `xlsx.py` |
| `owner` | owner dashboard, audit page, review pages | — (views only) | uses the services above |
| `website` | public-site content, releases (owner only) | `SiteDraft`, `SiteRelease`, `SiteImage` | `website/services.py` |

Rule: business calculations live in the app's `services.py`; views and templates never compute totals.

---

## 2. Roles and access

Enforced on the server (`accounts/permissions.py`: `owner_required`, `branch_access(write=)`,
`central_office_required`) AND re-checked in services for writes.

Partner «شریک» (T-059, D-071): = branch manager of EVERY branch + central manager (column «Branch manager» for each
branch, «Central manager» on `/central-office/` and central staff); never owner pages. Tests of «manager of this
branch» use `User.manages_branch(loc)`; «central side» uses `User.acts_central` (never `is_central_manager` alone).

| Area | Owner | Branch manager | Central manager |
|---|---|---|---|
| Users, passwords of others, activation | yes | no | no |
| Own password `/accounts/password/` | yes | yes | yes |
| Branch pages `/branch/<b>/…` | every branch (read + write, any date) | own branch only (other branch → 404); writes within the edit window | 404 |
| Owner pages `/owner/…` | yes | 403 | 404 |
| Central office `/central-office/` | — | 404 | yes (central invoices only, NO balances) |
| Supplier accounts: open, activate, opening balance | yes (all) | no (403) | no |
| Supplier invoices/payments | every account | own-branch accounts only; central accounts never | no |
| Central purchases from suppliers (invoice on a central account) | yes | no | no |
| Branch → central balance | yes | own branch | never |

Edit window (THE ONE rule, `branch.services.edit_window_start` / `can_edit_day` / `check_edit_day`):
manager = today and `BRANCH_EDIT_WINDOW_DAYS` (default 1) earlier; during the backfill period
(`BRANCH_BACKFILL_FROM`..`BRANCH_BACKFILL_UNTIL`, default 1405/09/01..1405/09/27, `backfill_period`) also every day
from the start. (Superseded 1405/09/28 (2026-12-19), D-079: default `BRANCH_BACKFILL_UNTIL = "open"` = no end date,
`backfill_period` → (start, None), until the owner sets an end date or empty = off.) Future dates: never, for anyone. Owner: any past date. Personnel months: `personnel.services.can_edit_month`.
Details: CLAUDE.md §14 «Access separation», D-023, D-024.

Login lockout (THE ONE rule, `accounts.services.login_lock_minutes_left`, T-035 / D-045): `LOGIN_MAX_FAILURES` (5)
wrong passwords for one username **from one IP** within `LOGIN_LOCK_MINUTES` (15) lock that username+IP pair for 15
minutes after the last failure (attempts while locked are not counted); the same user — also the owner — signs in
from another device/network; a successful sign-in resets the pair; 20 failures from one IP for any usernames lock
the IP. Env `DORIN_LOGIN_MAX_FAILURES`, `DORIN_LOGIN_LOCK_MINUTES`. Own-password change: own limit in `accounts.views.password_change`.

---

## 3. Dashboards, URLs, templates

Branch dashboard: 6 tabs, ONE list for all branches in `core/context_processors.branch_tab_items`.
(Superseded 1405/09/24 (2026-12-15) by T-028 / D-043, table below kept as history.) **Now** the 6 menu items of
ui-redesign-v2.md §2: «گزارش صندوق» `/branch/<b>/cash/` → `branch.views.cash_report` / `cash_save` →
`branch/cash.html`, read model + save in `branch/cash.py` (`cash_grid`, `save_cash_grid` → `services.save_closing`;
`day_total`, `past_days`, `mark_final` = «ثبت نهایی» audit row only, `edit_log`); «کارت‌ها» `/sources/`; «حساب با
مرکزی» `/central/`; «تأمین‌کنندگان» `/suppliers/`; «پرسنل»; «ارسال فایل». Owner: heading «گزارش صندوق» →
`/owner/cash/` (`owner.views.cash_pick`) → the same branch page. Old cash pages (`/branch/<b>/`, `closings/…`) are
hidden from menus, URLs kept; new/edit of a cash report only on `cash/`.

| Tab | URL | View → template |
|---|---|---|
| گزارش صندوق | `/branch/<b>/` (+ `closings/…`, `receivables/…`) | `branch.views.dashboard` → `branch/dashboard.html`; closing form `closing_form.html` |
| خرج‌کردها و موجودی کارت‌ها | `/branch/<b>/sources/` (+ `expenses/…`, `exits/…`) | `finance.views.sources_home` → `finance/sources.html` (per-source card: expense form, exit, real balance, «پرداخت به تأمین‌کننده») |
| طرف‌حساب‌ها | `/branch/<b>/suppliers/`, `pos-x/` (`barats/` removed in T-038) | `parties.views.*` → `parties/*.html`; `finance.views.persons` |
| حساب {branch} با مرکزی | `/branch/<b>/central/` | `central.views.home` → `central/home.html` |
| ارسال عکس و فایل | `/branch/<b>/files/` | `files.views.branch_files` → `files/branch_list.html` |
| پرسنل | `/branch/<b>/personnel/` (central staff: `/branch/<central_kitchen>/personnel/`, T-049) | `personnel.views.employee_list` → `personnel/list.html` |

Owner: `/owner/` dashboard (`owner/dashboard.html`: sales + expenses per branch, partner exits, central expenses),
`/owner/central/`, `/owner/sources/`, `/owner/parties/` (+ `balances/`; `barats/` removed in T-038), `/owner/pos-x/`,
`/owner/personnel/`, `/owner/files/`, `/owner/messages/`, `/owner/expense-reviews/`, `/owner/exit-reviews/`,
`/owner/audit/`, `/owner/website/`, `/accounts/users/`.
Central manager: `/central-office/` and `/central-office/<b>/` (`central/office_views.py`, `central/office_branch.html`).

---

## 4. Money-flow rules (one page)

All amounts are integer rial. «→ fn» = the single function that implements the rule.

**Cash closing** (CLAUDE.md §14 «Cash-closing calculations»; D-numbers of 1405/09/20–21)
- `کل صندوق = Σ پوز + Σ واریزی + نقدی + وجه مانده − پرداختی وجه مانده + فیش مرجوعی`;
  `صندوق بعد از مرجوعی = کل صندوق − فیش مرجوعی`; `کسر و اضافه = بعد از مرجوعی − کل فیش` (Superseded 1405/09/25 (2026-12-16), D-047: `کسر و اضافه = کل صندوق − کل فیش`). Formulas work on field
  ROLES (`CashFieldDef.role`). → `branch.services.compute_totals` / `closing_figures`.
- Day sales = Σ shifts («کل شیفت» alone, or shift 1 + 2; never both → `shift_conflict`). Missing shift = «ناقص».
  → `day_summary`, `month_sales`.
- Saving → `branch.services.save_closing` (rows superseded, never deleted; audit).

**Main sources** (CLAUDE.md §14 «Main financial sources»)
- `موجودی محاسباتی = افتتاحیه + Σ closing fields linked to the source − Σ expenses − Σ exits − Σ supplier payments`
  → `finance.services.computed_balance` / `source_totals`; status, real balance, Shaparak fee → `source_status`.
- Many days of one card on ONE page (T-071, D-090: speed only, same figures) → `finance.services.SourceLedger`
  (one grouped read per table, then a running sum: day N = closing balance of day N-1 + day N's movements; never
  restarts at a month start; nothing stored, built fresh per page so an edit of an old day shows at once) /
  `ledgers_for(sources)` (all cards of a branch in one read). Pass the ledger to `card_day`, `card_balance`,
  `card_month_to_date`, `finance.cards.past_days`, `month_to_date(…, ledgers, window)`. Never
  add a second balance formula: the ledger uses the filters of `source_totals`. Verify (read only):
  `manage.py check_balances [--days N]`.
- NO money-out entry is blocked by the source balance (expense, partner exit, «خروج مرکزی», supplier payment):
  it is saved and the view shows a warning when `available_balance` (min of that day and today) is negative
  (D-034, T-016a) → `finance.services.source_balance_warning`. A barat/central payment can still never use more than
  its POS row or expense (double-use guard).

**Expenses / exits**
- Expense = one outflow of its source. Owner review is control only → `branch/review.py`.
- Partner exit (`SourceExit`) = outflow of the source, NEVER an expense; owner totals → `finance.services.partner_exits`.
- «خروج مرکزی» (title C, Fatemi) = central expense paid by the branch: out of partner totals, counted as a payment in
  branch → central (D-027) → `central.services.central_expense_exits`, `finance.services.central_expense_exits`.
- **Day expense total** (owner + branch) → `branch.services.day_summary`:
  `Σ expenses − plain central payments (no barat) + Σ «اشخاص» rows + Σ own-branch supplier payments`.
  Every payment that reaches a supplier is a branch expense, ONCE (D-032, D-033).

**Suppliers** (CLAUDE.md §14 «Counterparties…», D-025, D-026, D-033)
- One identity (`Counterparty`) can have SEPARATE accounts (`PartyAccount`): one per branch and/or one central
  (`location NULL`). Never merged. Owner decides which exist.
- `مانده = افتتاحیه + Σ invoices − Σ payments` (no opening → «ناقص») → `parties.services.account` / `ledger`.
- Payments of an account = current «اشخاص» rows whose `CashClosingPersonLine.account` is that account + its PAYMENT
  entries + barats paid from an expense (central).
- One «پوز X» (`PersonAccount`) per supplier per branch where it has an own or central account →
  `parties.services.sync_supplier_pos`. Its `account` is only the DEFAULT; each row stores its own account.
- Choice «بابت حساب شعبه» (default) / «بابت حساب مرکزی» when both exist → `parties.services.resolve_account`.

**Barat = payment to a CENTRAL supplier by a branch** (D-032)
- One real payment, two effects: supplier −X (the POS row or the expense barat row) and branch → central −X (its
  `CentralPayment`). Create → `parties.services._make_barat`; void both → `_void_barat_record`.
- Closing rows «بابت حساب مرکزی» get ONE automatic barat per (closing, POS), kept in step on edit →
  `parties.services.sync_closing_barats` (only closings with `auto_barat=True`, i.e. created after T-014).
- Source-card form «پرداخت به تأمین‌کننده» (`finance.views.supplier_payment`) → `parties.services.pay_supplier`
  (central → `pay_central_supplier` = expense + barat; branch → `save_entry` PAYMENT from the source). Both paths are
  idempotent by the form's `client_token` (`Barat.client_token`, `CounterpartyEntry.client_token`).

**Branch ↔ central** (D-030)
- `مانده = افتتاحیه + Σ CONFIRMED invoices − Σ payments (incl. barats) − Σ returns − Σ «خروج مرکزی»`
  → `central.services.balance` / `ledger`. Invoice workflow (recording side ≠ confirming side) →
  `save_invoice`, `confirm_invoice`, `reject_invoice`, `void_invoice`. Plain payments from same-day expenses →
  `save_payments`. Guards on closing/expense edits → `check_closing_person_amounts`, `check_expense_change`.

**Central ↔ supplier**: the supplier's central account (above). Invoices: owner only (`save_entry` on a central account).

**«شروع از صفر» (owner only, D-037)** → `apps/owner/restart.py`: `restart` / `undo_restart` / `archived_records` /
`can_undo` over the three opening kinds (source, supplier account, branch↔central); pages `/owner/restart/…`.
A restart is just a new opening version with a start date; nothing is deleted.

**Likely duplicate expense** (T-036, D-046, warning only) → `branch.services.likely_duplicate_expenses`: same branch +
date + payment source + amount, any user, not void. Used by `branch.views.expense_create` and `finance.views.card_save`;
the form asks «باز هم ثبت شود» (`confirm_duplicate=1`) and never blocks. (Superseded 1405/10/02 by T-087, D-102: no
exit review — `on_exit_saved` removed; which exits count = `finance.services.counted_exits`.)

**Future dates** (T-040, D-050) → `branch.services.future_allowed` / `check_future_day`: owner only (warning),
managers refused; used by `can_edit_day`, `check_edit_day`, central `_check_day` / `can_edit_invoice_day`, personnel
and the day pages. **«پرداختی وجه مانده» without a «وجه مانده»** (T-040) → `PaymentLine(None, amount, name)` →
`save_closing` makes a `Receivable(origin=legacy, auto_from_payment=True)`; `open_receivables` skips those.

(Superseded 1405/10/04 (2026-12-25), T-090 / D-106: the hard delete and `can_hard_delete_expense` / `deletable` are removed — see «Owner delete» in §11.) **Hard delete of an expense** (T-037, D-047, «for now») → `branch.services.hard_delete_expense` (preview:
`expense_delete_preview`): owner or the branch's manager; linked central payments and barats go with it; audit
`expense.hard_delete`. Who/which date (T-038, D-048) → `branch.services.can_hard_delete_expense`: owner any date,
manager only today / yesterday (Asia/Tehran), blocking (T-042 pilot: any past day, future = owner only); template filter `deletable` hides the 🗑. Three shift columns
(T-038) → `branch.cash._three_columns_match`: accepted when ناهار + شام = جمع (the matching shift is not stored).
«برات» has no page any more (T-038): barats are made only by `sync_closing_barats` (cash report) and `pay_supplier`
(«بابت حساب مرکزی»); label in the UI «تسویه مرکزی». **کسر و اضافه** = کل صندوق − کل فیش (`branch.services.compute_totals`, D-047).

**Personnel salary** (display only, D-028, D-029) → `personnel.services.month_salary` / `worked_days` /
`final_settlement`: real Jalali month length `month_days` (T-048 / D-057; was 30 pay days), full month = fixed salary, `روزانه = حقوق ÷ روزهای همان ماه`, allowance = grace rule `leave_allowance` (<11 → 0,
11–25 → 1, 26+ → 2; T-047 / D-056 — was ⌊days/15⌋), half-day start / end of a period (`EmploymentPeriod.start_half` /
`end_half`, «بعدازظهر» start / «صبح» end = 0.5 day) inside `worked_days`, advances by payment month,
settlements by chosen salary month. Advances/settlements are ordinary expenses linked by description. Recording one from the cards
page «پرسنل» or the person's page (T-039, D-049) → `personnel.services.record_staff_payment` (person who left: only
«تسویه حقوق» in the final month; overpay → `overpay_warning`, never blocks). App version (D-049) → `apps.core.version`
(`src/server/VERSION`), footer via context processor `app_version`. `pilot=false` from 1.6 (D-103): only the label loses «آزمایشی»; nothing reads this flag for rules.
**Central staff + missing personnel data** (T-049, D-058) → who a branch may pay: `personnel.services.payee_employees` /
`can_pay` (own staff + central-kitchen staff when `Location.pays_central_staff`, data: Fatemi); central pages =
the same personnel views with `branch_access(allow_kitchen=True)` (central manager + owner, `User.can_view_location`);
the payment's debt effect → `central.services.central_staff_payments` (in `balance` / `ledger`, never a source in
`sources_for_day`), out of expense totals → `branch.services.central_settlement_total` / `with_central_used`.
Required fields → `clean_employee_data` (name + national ID; اتباع name only); no hire date / salary →
`MonthSalary.pay_missing` (payable None = «ناقص»). Cash report counterparty picker (defined counterparties only) →
`branch.cash._grouped` (`GridRow.selectable` from `branch.services.active_persons`).
**Off / leave per date** (T-051, D-061) → rows `personnel.AttendanceDay`; month totals for the pay math =
`personnel.services.month_off_leave` (dates win over an older Attendance count); off rule = `off_rule_conflicts`
(manager refused, owner `override` → `rule_override` + audit); save / delete = `save_attendance_day` /
`void_attendance_day`; page `personnel.views.attendance_days`. Absence stays `Attendance.absence_days` (`AbsenceForm`). (Superseded 1405/09/26 (2026-12-17): T-052 / D-062 — absence per date → `month_absence`; `AbsenceForm` removed.)
**Supplier payment side** (T-057, D-067) → `parties.services.pay_supplier(target=«central»|«branch», required)` with
`account_for_target` (strict; `resolve_account` keeps its fallback only for cash-report «پوز X» rows); person list per
side `supplier_sides` (`data-acc`; T-075: `app.js` `filterPayParty` rebuilds the list on every side change).
**«مرجوعی بار»** (T-088, D-104: goods central returns to its SUPPLIER) → `CounterpartyEntry` kind `supplier_return`
(SIGN −1, central accounts only, optional `weight_kg` / `return_of`) via `parties.services.save_entry` (`_check_return`,
same writers / window / void as the purchase invoice: `CENTRAL_WRITE_KINDS`); counted once in `account()` as
`returns` (never a payment: `Row.is_return`, `Ledger.returns`); form `parties.forms.SupplierReturnForm` on
`central.office_views.purchases` / `purchase_edit` / `purchase_void`. Not `central.CentralReturn` (branch → central).
**Home windows** (T-088) → every `data-sheet` / `.win__open` target must have its `.sheet` on the page
(`apps/home/tests_t088.WindowsOpenTests`); `home.js` `drawn` / `inline` fallback; never `flex: 1` inside the dialog.
**Service worker cache** (T-041 / T-071 / T-088) → name from `core.assets.assets_version` (asset hashes + app version).
**Counterparty wording** (T-075, D-094) → `PartyAccount.direction_label` / `direction_choices` («فاطمی به X بدهکار
است» …, labels only), `parties.services.balance_label(value, acc)`. **No deactivation with an open balance** →
`parties.services.open_balance_problem` / `_check_can_deactivate` (in `set_active`, `set_account_active`, owner
included); **owner write-off** (soft settlement: §17) → `write_off` / `write_off_and_deactivate` (kinds `writeoff_down` / `writeoff_up`,
`CounterpartyEntry.SIGN`, counted in `account()` as `writeoffs`). **Central purchase invoice** (central manager +
owner) → ONE record `CounterpartyEntry` kind invoice on a central account via `save_entry`; who: 
`can_write_central_purchase` / `_check_central_write`; similar warning `similar_purchases` (same supplier + invoice
date, within 10 %, never blocks); double click `client_token` + `already_saved`; page `central.office_views.purchases`
(`/central-office/purchases/`). Owner list two boxes `parties.views.party_list`. **پاداش / جریمه / اضافه‌کاری** (T-057, D-068 / D-069) → rows
`personnel.SalaryAdjustment`; month totals `month_adjustments`; overtime money `overtime_pay` (only `Employee.is_cashier`);
save / delete `save_adjustment` / `void_adjustment`; page `personnel.views.adjustments`. (Superseded T-058: `JobRole` /
`save_role` / owner page removed.) **Job role** (T-058, D-070) → free text with dated history `personnel.RoleChange`;
`set_role` (from the employee form, `update_employee(role_from)`), role on a date `role_on`, overtime eligibility
`is_cashier_title(role_on(day).title)` inside `save_adjustment`; suggest key `employee.role`.
**Bonus approval** (T-073, D-092) → counted only when `SalaryAdjustment.counts` (live + `approval == approved`), read in
`month_adjustments` (`bonus` counted, `bonus_pending` shown); status on save = `personnel.services.bonus_approval`;
owner decision = `decide_bonus` (view `bonus_decide`, URL `owner:bonus_decide`); owner dashboard list `pending_bonuses`;
bonus approved after a «تسویه حقوق کامل» = `late_bonus_after_full` (`MonthSalary.bonus_unpaid`, used by `settled` and
`final_settled`). **«علت ترک کار»** = `EmploymentPeriod.end_reason` (`ResignForm.reason`). **«وضعیت تأهل» / «بیمه»** =
`Employee.marital_status` / `insurance` (info only, `clean_employee_data`).
**T-074 (D-093)** → **Exits per user**: setting `User.exit_access` (`ExitAccess` full / own / none) + `exit_letter`,
owner's user form (`accounts.forms._ExitAccessMixin`); THE rule `finance.services.exit_scope` (+ `can_see_exit`,
`shows_exits_total`, `check_exit_write`, `visible_exits`, `hidden_exits_total` «خروج درین», `exit_titles(…, user)`,
`restrict_exit_rows` for the `exit.note` suggestions via `SuggestField.restrict`); used by `finance.views`
(sources, card, exit edit / void → 404), `finance.cards.entries(…, user)`,
`owner.record_edit.can_edit_record` / `save_edit`. Balances never use it. **Cashier full day**:
`personnel.services.CASHIER_FULL_DAY_FROM`, `cashier_full_day`, `overtime_halves_of` (`month_adjustments`,
`adjustment_amount`), `month_days_rows` (`counted`, `half_shown`), `save_attendance_day`; read-only list
`manage.py cashier_full_day_report`. **Salary owner-only**: `personnel.services.can_change_salary` /
`check_salary_change` (`update_employee`, `EmployeeForm(salary_locked)`, `record_edit.lock_fields` / `save_edit`). T-106 (D-124): the salary of a MONTH = `salary_for`, the writer = `set_salary` — see §14.
**One live real balance**: constraint `uniq_live_real_balance` (migration finance/0005 dedupes safely),
`finance.services.save_real_balance` (lock + supersede + retry).
**Absence per date** (T-052, D-062) → `AttendanceDay.Kind.ABSENCE`; month total = `personnel.services.month_absence`
(per kind: absence dates replace only the old absence count). **Compact cash / card pages** (T-052, UI only) → date
chip `templates/branch/_datechip.html`; card past days `finance.cards.past_days` (`real`, `diff` = `CardDay.diff`).
**Cash shortage alert** (T-054, D-065) → threshold `branch.services.shortage_threshold` (setting
`CASH_SHORTAGE_ALERT_RIAL`); day figure `day_shortage`; alert rows `branch.CashShortageAlert` kept in step by
`refresh_shortage_alert` (from `refresh_day`, `set_override`, `void_payment`, `void_receivable` — a new write path that
changes a day's figures must call `refresh_day` or it); owner list / «دیدم» = `open_shortage_alerts` / `mark_shortage_seen`.
(Superseded 1405/09/27 (2026-12-18), T-060 / D-073: the daily **Card shortage alert** of T-055 — `card_shortage` /
`refresh_card_shortage_alert` / `refresh_card_alerts` — is removed; no write path needs a card refresh any more.)
**Shortage allowance** (T-060, D-074) → `branch.services.daily_allowance(location, source=None)` = THE ONE daily
allowance (owner's `branch.ShortageAllowance`, else `default_allowance()` = `CASH_SHORTAGE_ALERT_RIAL`); cash threshold
`shortage_threshold(location)`; owner edits only via `set_allowance` (audited). **Month-to-date strip / card alert**
(T-060, D-072, D-073) → `branch.services.cash_month_to_date`, `finance.services.card_month_to_date` (chained real
balances — never sum `CardDay.diff` across a gap), `month_to_date`, `card_mtd_alerts`, `card_mtd_warning`; computed on
read, nothing stored; still MONTHLY (restarts on the 1st) after T-071 — only the reading is shared; partial `templates/finance/_mtd_strip.html`. **Which sources the card-shortage rule covers**
(T-061, D-077) → `finance.services.card_shortage_applies(source)` (kind ≠ CASH: «کارت نقدی» is cash, cash report only).
**Who sees the old shortage alerts** (T-066, D-085: manager warnings D-065 / D-073 and the red / green month-strip
colour) → `accounts.User.sees_shortage_alerts` (owner + partners; never managers). **Cash-report day tools** (T-066,
D-086) → `branch.services.move_cash_column` (move / swap a saved column, same records), `clear_cash_day` /
`undo_clear_cash_day` / `cleared_closings` (soft delete via `void_closing`, restore via `restore_closing`).
**Personnel documents** (T-067, D-087) → `personnel.documents` (`folder_for`, `save_document`, `save_uploads`, `void_document`, `sync_folder` after a rename); download `personnel.views.document_file` (branch_access). **Owner menu branch picker** (T-067) → `core.context_processors.owner_groups(section)` (keeps the current branch section). Heading «شعب و مرکزی» → branch «حساب با مرکزی» and partners = managers for documents (D-088).
**«مصرف ذغال»** (T-068, D-089, kilograms, never money) → `branch.services.charcoal_complete` (THE ONE rule), `parse_kg`, `save_charcoal`; model `branch.CharcoalUsage`.
**Confirmed central invoice: edit / void request** (T-066, D-084) → `central.services.propose_change` /
`propose_void` / `approve_change` / `reject_change`; direct edit / void of a CONFIRMED invoice = owner only. Date chip for every single-day page → `templates/branch/_datechip.html`
(`_daynav.html` includes it).
**Page header with a date** (T-056, UI only) → `.titlebar` = title (right) + `_datechip.html` (left) ONLY — no arrows,
no «امروز»; other buttons in `.head-tools` below. Shown dates `|jdate` use non-breaking spaces (never wrap).
**Cash report row order** (T-056, display only) → `branch.cash._ordered` (`ROW_ORDER`): own POS, واریزی, نقدی,
counterparty POS شعبه, counterparty POS مرکزی, وجه مانده, پرداختی وجه مانده, rest; one row per inflow — receivable
entries / new lines (`dg-sub`) and the counterparty picker open from icons in the row (`app.js` `posSync`).
**Person panel month** (T-056) → `personnel.views._month_choices` (hire month … current, max 36).
**Staff payment title on the cards** (T-053) → `personnel.services.staff_payment_title` (name + type + salary month).
Auto-created cash report (T-029a) fields show empty, not «۰» (T-053) → `branch.cash.cash_grid` (`input_cell` show_zero).
**Personnel status / all payments** (T-050, D-060) → shown status «فعال» / «ترک کار — تسویه‌نشده» / «غیرفعال» =
`personnel.services.employment_status` (settled test `final_settled`, same as D-051; computed, never stored); the
person's full payment list = `all_payments` (newest first, voided included, display only).
**Salary cycle / three types / split** (T-042, D-051) → `personnel.services.plan_staff_payment` (THE ONE rule; last month
not settled → its settlement, split above the remaining; «تسویه حقوق کامل» = remaining) + `record_staff_payment`;
settled → `MonthSalary.settled`; 5-day advance warning → `low_advance_warning` (block after the pilot); half days and
leave deduction → `month_salary` / `half_day_pay`; missing attendance = full month. **Manager ✎ edit / delete**
(T-042) → `owner.record_edit.can_edit_record` (`/record/<key>/<pk>/`; owner keeps `/owner/record/…`), expense hard
delete date → `branch.services.can_hard_delete_expense` (removed in T-090 / D-106: owner-only «حذف مالک», `owner.delete`). Owner ✎ on a central payment (T-043) →
`central.services.check_payment_caps` (same cap as creating). Pilot relaxations checklist → `docs/PILOT_RELAXATIONS.md`.
**UI pattern** (T-047, D-056): entity lists = `.name-list` (one large row, name only → the item's window); the window
starts with `.actions-panel` (each `<details class="act">` opens its form in place; other actions in `.act-links`),
details below; every `<select>` with 2–3 real options becomes choice buttons in `app.js` `enhanceChoices` (the select
stays the value holder; opt out with `data-no-choice`; selects inside tables are skipped).

---

## 5. Per-branch configuration (data, never per-branch code)

- `Location.branch_ops_enabled` switches a branch dashboard on; `Location.exit_titles` = partners of the branch.
- `PaymentSource` (kind pos/deposit/cash/other) + `exit_titles`; `CashFieldDef` (order, kind, role, `source`).
  Owner adds sources on `/owner/sources/` (also adds the closing row).
- Initial data: migrations `core/0002`, `core/0004`, `branch/0002`, `0004`, `0006`, `0008`, `0012`, `0014`, `0015`,
  `parties/0004`, `0009`, `0010`, `0012` (merge of duplicate supplier identities, T-019).
- New branch = a data migration with its sources/fields + `branch_ops_enabled=True`.

---

## 6. Conventions

- Money: integer rial everywhere; display Toman words only as a helper (`core/money.py`). Empty amount input = 0.
- Dates: stored ISO/Gregorian, shown and entered Jalali (`core/jalali.py`, read-only picker in `app.js`).
- Shared helpers: `core/db.py` (`lock_location` = serialise money writes of one branch; `sum_amount`),
  `core.jalali.month_start` (T-016).
- Never delete business records: void with reason, supersede versions, deactivate config. Audit every write:
  `core.audit.log(request, action, obj=…, before=…, after=…)`; `AuditLog` is append-only.
- Missing data is «داده ثبت نشده» / «ناقص», never zero.
- One shared template/engine for all branches; never hard-code a branch in shared code (D-023).
- Persian UI: `lang="fa" dir="rtl"`, numbers in LTR spans, `<bdi>` for user text; responsive (phone ≈390px).
- Autocomplete: one REGISTRY in `core/suggest.py` + `data-suggest` attribute.
- Schema changes only by new migrations; never edit applied ones. Data migrations must be reversible where possible.

---

## 7. Run, test, migrate

From `D:\dorinai\src\server`:
- Tests: `..\..\.venv\Scripts\python.exe manage.py test` (temporary DB; must stay green).
- Checks: `manage.py check`, `manage.py makemigrations --check --dry-run`.
- Local run (dev DB `data/dev/`, test data only): `D:\dorinai\scripts\run_dev.ps1` (runs `migrate` first).
- Try a migration on a copy: set `DORIN_SQLITE_PATH` to a copied `.sqlite3` in a scratch folder.
- Production: `DORIN_ENV=production` + `.env` (see `.env.example`); `manage.py check --deploy`. Not deployed yet.
- Tests per task: `apps/<app>/tests_tNNN*.py`; shared helpers in `apps/branch/tests.py` (`make_users`,
  `closing_post`, `legacy_closings` = historic closings without automatic barat) and `apps/parties/tests_t013_flow.py`
  (money-flow scenario base).

---

## 8. Where to start for common changes

| Change | Start in |
|---|---|
| New source or closing field for a branch | owner page `/owner/sources/` or a data migration (`branch/`) |
| New money rule | the app's `services.py` + a `tests_tNNN.py`; record D-entry and CLAUDE.md §14 |
| New branch tab | `core/context_processors.branch_tab_items` |
| New form field with suggestions | `core/suggest.py` REGISTRY + `data-suggest` |
| Supplier/account behaviour | `parties/services.py` (accounts, barat, POS sync) |
| What counts as expense | `branch.services.day_summary` (and `central_settlement_total`, `supplier_payments_total`) |

Known cleanup items: `docs/reviews/T-015-code-cleanup-report.md`.

---

## 9. Claude Code automation (T-017, committed in `.claude/`)

| Item | File | What it does |
|---|---|---|
| Hook: file guard | `.claude/settings.json` PreToolUse → `.claude/hooks/guard_files.py` | Refuses Claude's Write/Edit of `.env*` (except `.env.example`), anything under `data/`, and an existing `apps/*/migrations/0*.py` that Git TRACKS. A new migration (untracked, current task) may be created and corrected (T-020). |
| Hook: model check | PostToolUse → `.claude/hooks/check_models.py` | After any `models.py` edit runs `manage.py check` and `makemigrations --check --dry-run` (venv Python) and reports failures back to Claude. |
| Skill `/task-close` | `.claude/skills/task-close/SKILL.md` (manual only) | Full tests + checks → finance-reviewer → WORKLOG / task file / CURRENT_TASK → secrets/IP scan of the staged diff → commit + push on the current feature branch (never `main`) → short Persian report. |
| Skill `/migration-dry-run` | `.claude/skills/migration-dry-run/` (manual only; T-018) | Migrates a COPY of the dev DB, snapshots key figures (`snapshot.py`: counts, branch→central, sources, supplier accounts) before / after / after rollback and compares. Refuses to run on a DB under `data/`. |
| Subagent `finance-reviewer` | `.claude/agents/finance-reviewer.md` | Read-only review of the diff against CLAUDE.md §14 and this guide: double counting, delete instead of void, missing audit, branch-specific code, cross-branch access leaks. Verdict PASS / BLOCKER. |

Limits: the hooks guard Claude's file tools only (not shell commands, not people); review them with `/hooks`.
Personal settings stay in `.claude/settings.local.json` (git-ignored). The hooks need the project venv at `.venv/`.

---

## 10. Local backups of the development data (T-018)

All in `scripts/`, standard-library Python (`backup_tools.py`) called by PowerShell; output in `backups/` (git-ignored).

| Command (PowerShell, from `D:\dorinai`) | What it does |
|---|---|
| `.\scripts\backup.ps1` | SQLite ONLINE backup of `data\dev\dorin-dev.sqlite3` (safe while the app runs) + `data\dev\uploads` as `uploads.zip` (no video file; (Superseded 2026-12-20, T-070 owner: no `brand-originals.zip` any more — it held the ~15 GB brand videos; `verify` / restore skip it in older backups)) into `backups\daily\<ISO>_<Jalali>_dorin-dev\` with `manifest.json` (integrity_check, key-table counts, SHA-256). Keeps 30 daily; the FIRST backup of each Jalali month is also copied to `backups\monthly\` (12 kept). One line per run in `backups\backup.log`. A failed check deletes the partial folder and logs FAILED. |
| `.\scripts\restore.ps1` | Verifies the latest (or `-Backup <folder>`) backup and restores it into a SEPARATE test DB `backups\restore-test\dorin-restore-test.sqlite3` (+ uploads next to it). Never touches the live DB. |
| `.\scripts\restore.ps1 -Backup <folder> -OverwriteLive` | Only with the owner's approval and the app stopped: safety copy of the live DB first, then restore over it. |
| `python scripts\backup_tools.py verify --backup <folder>` | Re-checks checksums, integrity and counts of one backup. |

Daily run: a Windows scheduled task registered by the owner (not by an agent), daily 23:30:
`schtasks /Create /SC DAILY /ST 23:30 /TN "DORIN AI dev backup" /TR "powershell.exe -NoProfile -ExecutionPolicy Bypass -File D:\dorinai\scripts\backup.ps1" /F`.
Check: `schtasks /Query /TN "DORIN AI dev backup" /V /FO LIST` (Last Result 0) and the last line of `backups\backup.log`.
Production backups (server, off-site, D-021) are a separate, not yet built plan: `docs/tasks/T-002-approved-plan.md`.
(Superseded 1405/09/26 (2026-12-17): server nightly backup = T-030 `scripts/server/dorin-backup.sh` (db.dump since T-044); copy to this PC = T-044 `scripts\pull-server-backup.ps1` → `backups\server\` (30 kept); owner steps and restore test: `docs/deploy/backup-setup.md`. Off-site cloud storage (D-021) still not built.)
One-time dev reset (T-020): `python manage.py reset_test_data` prints what would be removed; `--confirm` removes every
test transaction and keeps the setup (users, branches, sources, «پوز X», counterparties/accounts, personnel), then zero
openings. Refused in production and for any DB outside `data/dev/`. Take a backup first.

## 11. T-029 rules → the one function (D-044)

| Rule | Function |
|---|---|
| Card day (base, inflow, outflow, computed, real, diff) | `finance.services.card_day`; past days `card_balance` (T-089, D-105: a day continues from the LAST real balance — `expected_balance` / `last_real_balance`, `SourceLedger.expected`) |
| Owner «شروع از این موجودی» for every account (T-089, D-105) | `owner.restart.start_preview` / `start_from_balance` / `undo_restart`; employee `personnel.services.set_opening` / `employee_balance` |
| Owner bulk clear of unconfirmed central invoices (T-089, D-105) | `central.services.bulk_clear` / `undo_bulk_clear` |
| Owner delete «حذف مالک» of an expense / exit / card supplier payment + restore (T-090, D-106; owner only, void + hide, linked records with it) | `owner.delete.can_delete` / `delete_record` / `restore` / `linked`; lists `core.deleted.hide_deleted` (never inside a total) |
| Card summary order and «مجموع خرج‌کرد» as the user may see it (T-090, D-106) | `finance.services.CardDay.outflow_for`, `INFLOW_LABELS`, `base_label` (template `finance/card.html` `#summary`) |
| Warehouse «انبار» preview: who opens which page, who may enter, which part is on (T-091, D-107) | `warehouse.access.can_open` / `can_enter` / `places_for`; switches `warehouse.parts.PARTS` (all off); server gate `warehouse.views.warehouse_view` |
| Warehouse item price: selling price per ready kg / piece / pack, line amount, rounding (T-092, D-108) | `warehouse.pricing.price_of` / `compute_line` / `total_of` / `version_for` |
| Items and price versions, «شروع رسمی» (owner only; T-092) | `warehouse.services.save_item` / `add_version` / `set_official_start` / `official_start`; owner list of changed item invoices `changed_invoices` |
| Item invoice «فروش به شعبه»: lines + computed + final amount together (T-092) | `central.services.save_item_invoice` / `propose_item_change` / `approve_change` / `final_amount` / `price_lines`; who sees which price `line_rows`; ✎ guard `check_item_record_edit`; live lines for stages 2–3 `central.models.CentralInvoiceLine.live` |
| Home «حساب با مرکزی» tile day (T-092): today unless a date is chosen | `home.services.build` (`debt_day`) |
| Central debt shown to a branch manager — only the central counterparties the owner ticked, name + current debt, own branch; the «more than the debt» note (T-092b, D-109) | `parties.services.manager_central_debts` / `central_debt_text` / `central_debt_overpaid`; ticks `accounts.views._save_debt_ticks` (`User.central_debt_accounts`) |
| Shown names of people and exits (T-093c, D-111). In Python use `named(...)` / `OWNER` / `exit_label`, in templates write the plain word — the loader converts it; never hard-code a person's name | `core.names`; exit names `finance.services.set_exit_names`; crawler test `core/tests_t093c_names.py` |
| Messages: who may write to whom, who sees a message and its files, reply, unread (T-093c) | `files.messaging.allowed_recipients` / `visible_to` / `can_see` / `send` / `reply` / `unread_count` |
| Sales files: upload, confirm + replace, void, missing nights (T-093c) | `salesfiles.services.can_upload` / `add_draft` / `confirm` / `void` / `missing_nights` |
| T-105 (D-121): upload WITHOUT a date (page and box), duplicates, held files | `salesfiles.services.upload` (→ `dating.decide`), `duplicate_of`; counted = `live_files` (`held=False`) |
| T-105: the sales date of a file (main proof «کل فیش», collected money, time until 12:00, invoice numbers) | `salesfiles.dating.decide` (one function, all branches); cash side read only `dating.cash_days` |
| T-105: recheck after a cash report is entered / edited; owner list; owner confirm / restore | `salesfiles.services.recheck` (from `branch.services.refresh_day`, on_commit), `owner_waiting`, `set_date`, `restore` |
| Sales file of one night from «گزارش صندوق»: the box (T-093f, D-113; T-105: no notes, no choice) | `salesfiles.services.night_file`; box `salesfiles.views.day_box` (`day_warnings` / `save_for_day` removed in T-105) |
| T-105 (D-122): a purchase line in packages (content per line, qty, exact amount), price per base unit, lock | `warehouse.purchases.plan` / `package_amount` / `count_package`; `PurchaseLine.base_money`; `pricing.latest_purchase` |
| T-105: buying package of an item, «نیاز به تکمیل», quick list, unit lock | `warehouse.services.save_package` / `needs` / `need_list` / `quick_fill`; `warehouse.stock.has_records` |
| T-105: liter items (words, dish grams), «زغال» from «مصرف ذغال» | `warehouse.stock.unit_flag` / `unit_word` / `_charcoal_moves`; `warehouse.dishes.amount_in_unit` / `needs_grams` |
| Where an original sales file is stored, its name (T-105 replaces T-093f) | `salesfiles.models.sales_name` / `old_name`; moves ONLY via `salesfiles.names.place` inside `services._run`; existing files → `manage.py sales_files_tidy` |
| Sold goods of nights — THE source for warehouse stage 3 (T-093c) | `salesfiles.services.night_rows` |
| «تحلیل فروش»: which files count (month file never with night files), ranks, pairs, sudden change (T-093c) | `salesfiles.analysis.sources` / `build` / `trend` |
| A shortage is always red (T-093c); the limit only decides the alert | class `is-bad` / `pill--bad`; limit `branch.services.shortage_alert_due`, `finance.services.card_month_to_date` |
| Free space of the server (T-093c) | `core.disk` |
| Warehouse purchase price and additives cost of a cold item on a day (T-093a, D-110) — the one calculation for page and stored line | `warehouse.pricing.inputs_for` / `latest_purchase` / `additives_cost_for`; 25 % lock `beyond_lock` |
| «ثبت خرید»: one purchase = one supplier invoice entry, rows, packs, second output, send to owner (T-093a) | `warehouse.purchases.plan` / `save_purchase` / `void_purchase` / `send_to_owner` / `approve_draft`; guard `parties.services.is_goods_entry` (save_entry / void_entry `goods`) |
| Stock of central (T-093b, D-112) — THE one calculation, nothing stored: stock of a day, «در راه», shortage / surplus, history | `warehouse.stock.load` → `ItemStock.state` / `expected` / `diff` / `transit`; lists `overview` / `history`; reminder `count_reminder` |
| Count, waste, «شروع از این موجودی» of central: who and how (T-093b) | `warehouse.stock.can_write` / `save_counts` / `save_waste` / `start_preview` / `start_from` / `undo_start`; item of a return `return_qty`; switch per place `warehouse.parts.is_on(part, place)` |
| Warehouse groups (T-093g, D-114): who changes them, count method / rhythm, reminder, the remembered group | `warehouse.groups.save_group` / `delete_group` / `reminder` / `choose`; move of an item `warehouse.services.check_move`; simple price rule `warehouse.pricing.price_of` (`ItemVersion.simple`), `per_pack`, `owner_buy_price`; simple stock row `warehouse.purchases.count_simple` |
| Branch stock and the owner switch per place (T-094, D-115) | `warehouse.parts.place_on` / `set_place_on`; `warehouse.stock.load` (branch moves), `ItemStock.night_gaps` / `sales_open`; count extras `stock.asks_extras` |
| Sales use of a branch from the night files (T-094) | `warehouse.use.moves` (reads `salesfiles.services.night_rows`), dish analysis `warehouse.dishes.Book.on` / `amount_in_unit` |
| «دسترسی باز پایلوت» (T-094): 25 % lock warning, central manager's item changes | `warehouse.purchases.pilot_open` / `plan` / `lock_warnings`; `warehouse.services.set_pilot_open` / `pilot_version` |
| Switching branch keeps the page; the owner's heading stays (T-095, D-116) | `core.navstate.same_page` / `remember_group`; `core.context_processors._owner_active_group`, `place_switch` |
| Dish inside dish, loops refused (T-095) | `warehouse.dishes.Book.on` (recursion), `check_loop`; shown name / hide / by hand `set_dish_info`; one koobideh size `save_koob` |
| Additives stocked and counted (T-095) | `warehouse.groups.stock_groups`, `warehouse.stock.stock_items` |
| Interchangeable items, «پشت‌چرخی» (T-095) | `warehouse.swap.shares` / `split_nights` / `group_report` / `save_back_waste`; `stock.diff_view` («شمرده شد») |
| «+ تعریف جدید» in place (T-095) | `warehouse.quick.can_define` / `endpoint` (→ `services.save_item`) |
| «بدون هزینه» (T-095, owner only) | `central.services.save_item_invoice(no_charge=)`, `_apply_invoice`, `check_item_record_edit` |
| Forgotten-load hint (T-095, display only) | `warehouse.hints.missing_loads` / `count_matches` |
| POS of one day = one card (T-095, display only) | `core.templatetags.ledger_merge.pos_days_central` / `pos_days_party` |
| The selected date stays on every page, every role (T-100, D-117; except the main dashboard, T-102 / D-120) | `core.dayselect` (`SelectedDayMiddleware`, `remembered` / `remember`, `is_dashboard`); test `core/tests_t100_day.py` walks every page |
| Central expenses a branch paid (window on the home page) (T-100) | `central.services.paid_central_costs` → `home.services.central_costs` |
| Who sees every message (owner + partners) (T-100) | `files.messaging.sees_all` (in `visible_to`, `others`); unread = own `MessageRecipient` only |
| Cash report «توضیحات» of a night (T-100) | `branch.services.cash_note` / `save_cash_note` / `sees_cash_note`; view `branch.views.cash_note_save` |
| Goods exits: where from, who records, price, who sees (T-100) | `finance.goods.place_for` / `can_record` / `unit_price` / `visible` / `save` / `void`; stock `warehouse.stock._goods_moves`; exits window `finance.services.home_exits` (`_goods_rows`); delete `owner.delete` |
| Share opening = TOTAL already withdrawn, added (never «مانده»); live preview = the same `view`; exits before a mid-month start; «شروع از اول ماه» (T-102, D-120) | `finance.shares.view(opening=)` / `preview` / `start_gap` / `start_from_month_first`; views `finance.exit_views.share_preview` / `_preview_ctx`; partial `templates/finance/_share_sides.html`; `static/js/shares.js` (fetch only) |
| Share balance of exits, groups, opening, weights (T-100, display only) | `finance.shares.groups_for` / `withdrawn` / `view` / `set_opening` / `undo_opening` / `set_weights`; pages `finance.exit_views` |
| Warehouse menu item / short phone words (T-099, D-118) | `core.context_processors` `OWNER_MAIN`, `SHORT_LABELS`, manager item in `nav`; central `central.office_views.central_menu` / `more` |
| Count = stock at the end of its day; empty bain / skewers = none (T-099) | `warehouse.stock.open_fields`, `inside_count`; message `warehouse.stock_views.waste_message`; page help `static/js/countwiz.js` |
| Owner warehouse home, all-places stock, shortage / surplus (rial: owner + partners) (T-099) | `warehouse.home_views.owner_home` / `review_rows` / `all_stock` / `diffs`; access `warehouse.access.can_open` («all», «diffs», «settings») |
| Dish row unit, implausible amount, koobideh dishes (T-099) | `warehouse.dishes.unit_of` / `odd_rows` / `save_dish` (secret log); `warehouse.dish_views._options` / `parse_rows`; conversion `warehouse/migrations/0014_t099_dish_convert.grams` |
| Home charts: amount axis column, one fixed colour per branch, combined set for owner / partners (T-092b) | `home.charts._layout` / `branch_css` / `weekday_chart` / `money_charts`; set built in `home.services._part2` |
| One minimum text size and the shared look (T-089) | `static/css/app.css` `--t-min` + the T-089 design layer; rules in `docs/architecture/ui-redesign-v2.md` and `docs/UI_RULES.md` (T-091) |
| Many days of cards / cash reports on one page (T-071, D-090) | `finance.services.SourceLedger` / `ledgers_for`; cash `branch.cash.CashWindow` / `page_window` (same formula `branch.services.figures_from` as `closing_figures`) |
| «مصرف ذغال» unit (kg / حلب = 3.5 kg, stored in kg, 2 decimals) (T-072, D-091) | `branch.services.charcoal_from_post` / `to_kg` / `CHARCOAL_UNITS`; the sum rule stays `charcoal_complete` |
| Menus keep the chosen day (cash report / cards, any branch) (T-072, D-091) | `core.context_processors.selected_day_query` / `with_day` (`DAY_PAGES`) |
| Card label / cash-report label of one source | `PaymentSource.card_label` / `cash_label` (display only) |
| Card-page expense (mandatory category) | `finance.cards.create_expense` |
| Direct payment to central (card / POS) | `central.services.pay_direct`; edit `edit_direct`; void `void_direct` |
| Card expense ↔ its central payment stay one document | `central.services.sync_auto_payment` (called after every expense edit / void) |
| Owner deletes a counterparty (preview, hard delete, audit) | `parties.services.deletion_preview` / `hard_delete_counterparty` |
| Return to the page that opened an edit | `core.nexturl.follow_next` (local `?next=` only) |
| «مانده حساب کل» sign from the branch's side (display only) (T-076, D-096) | `central.services.Balance.branch_signed` / `tone`; the balance itself stays `central.services.balance` |
| Goods loans: who may record / approve / edit / cancel (giver records, receiver approves; owner views only) (T-076, D-096) | `loans.services.can_act`, `can_review`, `can_edit_pending`, `can_request_change`, `can_review_change` |
| Website feed: fetch (HTTPS, key from .env only, 10-minute limit, last good copy) (T-081, D-098) | `sitefeed.services.refresh` / `fetch`; charts `chart`; new count `unseen_count`; test on the server `manage.py site_feed_check` |
| Host PHP only in `src/website/host-only/`, never exported (T-081) | `website.services.DEV_ONLY_PATTERNS` |
| Accountant: view only, which pages (T-077, D-097) | `accounts.middleware.AccountantGuard` / `ACCOUNTANT_PAGES`; `User.is_accountant`; pages `apps/accountant` |
| Accountant: exits only as ONE total «مجموع خروج‌ها» (T-077) | `finance.services.hidden_exits_total` / `exits_total_label` / `shows_exits_total` |
| Write-off direction in words, shown apart from payments / invoices (T-077) | `parties.services.writeoff_direction`, `Account.writeoffs_label`, `Ledger.writeoffs` |
| Goods loan remaining quantity / settled (quantity only, never money) | `loans.services.remaining` / `returnable` / `is_settled`; page boxes `loans.services.boxes`; badge `waiting_count` |
| Home page: which day is shown (until 15:00 Tehran = yesterday, from 15:00 = today) (T-084, D-099) | `home.services.report_day` (tests: hour 0 for all tests via `core.test_runner` — settings `TEST_RUNNER`, T-083; the rule's own tests use `real_report_hour()`) |
| Main dashboard = current state: never a chosen day; which card uses today and which the 15:00 rule (T-102, D-120) | `home.services.build` (docstring lists the cards); `core.dayselect.is_dashboard` (the middleware skips the two addresses); card links carry `?date=` in `templates/home/*.html`; tests `home/tests_t102.py` (dashboard tests stand the clock on a day: `home.tests.on_day`) |
| Home page: who sees which branch / window (owner, partner = 3 branches; manager = own; others none) (T-084) | `home.services.home_locations` / `sees_home` / `build`; card warnings `User.sees_shortage_alerts` |
| Home «فروش» of a day (= `day_summary.sales`, from a cash window) (T-084) | `branch.cash.DayTotal.sales` (`day_total`, `past_days`) |
| Home counterparty lists, largest debt first (T-084) | `parties.services.branch_supplier_debts` / `central_supplier_debts` + `largest_debt_first` |
| Home exits window by the T-074 rules (partner: own exits, letter from the user form) (T-084; T-087: no approval) | `finance.services.home_exits`; letter form rule `accounts.forms._ExitAccessMixin` |
| Which exits count in every exit total: live, all statuses except an old owner REJECTED (T-087, D-102) | `finance.services.counted_exits`; the rejected list `rejected_exits` |
| «خرج‌های نیاز به بررسی»: ≤ 5 a week, the 5 rules, owner + partners only, «دیدم» per user (T-087, D-102) | `branch.expense_flags.week_flags` (rules `score_expenses`, constants at the top; an item whose only reason is «late» is sorted last — `Flag.late_only`, T-083 / D-103); «دیدم» `home.views.flag_seen` |
| Contest growth: base average, live (complete days, missing), final (month ÷ days) (T-085, D-100) | `home.contest.base_month` / `base_average`, `live_standing`, `final_standing`, `growth`, `winners`; data `daily_sales` |
| Manager sales target (bar, weekday pattern, usual ≤ target ≤ 1.1 × usual, «هدف امشب») + last night / streak (T-085) | `home.contest.plan_targets` / `plan_for` / `night_result` / `streak` |
| Contest owner actions (month totals, new period, «اعلام نتیجه», void) — AuditLog (T-085) | `home.contest.set_month_sales` / `start_period` / `announce` / `void_announcement`; page `home.views_contest` |
| Home part 2: who gets contest vs target, charts, central costs (T-085) | `home.services._part2` / `_part2_range` / `central_costs`; charts `home.charts` |
| Branch daily expenses over a range (= day_summary.expenses) (T-085) | `branch.services.daily_expenses` / `daily_expenses_many` |
| Menus (owner bar of 4 + «بیشتر», branch items of 4, manager badge) (T-086, D-101) | `core.context_processors.nav` / `owner_groups` (`OWNER_MAIN`) / `branch_tab_items` / `branch_more_items` / `central_waiting`; pages `owner:more`, `branch:more` (`templates/core/more.html`) |
| Minimum sizes for the working pages (14px text, 44px controls; not the home) (T-086) | `static/css/app.css` block «T-086» (`--t-min`, `--tap`) |
| Real exit amounts of persons = owner only; everyone else ÷ the share («به نسبت سهم») (T-104, D-123) | `finance.exitshare.real` / `Units.unit` / `per_share`; shares `finance.shares.public_view` (template `finance/_share_sides_public.html`), owner records `shares.records`; home window `finance.services.home_exits` → `_as_share`; goods `finance.exit_views.goods_page` |
| Central manager records A / F / M goods from central, no value shown (T-104, D-123) | `finance.goods.is_central_recorder` / `shows_value` / `can_record` / `visible` / `_check_day` (central window `central.services._check_day`) |
| ✎ on a confirmed invoice: which fields are not in the proposal (T-104) | `owner.record_edit.proposal_only` / `proposal_dropped` / `proposal_fields_note`; message in `owner.views.record_edit` |
| Dish shown name ✎ (fetch, no reload) and in «تحلیل فروش» (display only, by code) (T-104) | `warehouse.dish_views.dish` (action «name», `X-Requested-With: fetch`), `static/js/dish.js`; `salesfiles.analysis.shown_names` / `_named` |
| «زغال» ↔ «مصرف ذغال» by the fixed key «charcoal» (T-104) | `warehouse.stock.charcoal_item_ids` (`CHARCOAL_KEY`); data migration `warehouse/0017_t104_charcoal_key` |
| Warning before saving (one window, warn only, server checked) (T-104, D-123) | `core.prewarn` (`LIMITS`, `Gate`, `far_from_usual`, `old_day`, `changed`, `unseen_count`, `mark_seen`, `warned_ids`); window `templates/core/_prewarn.html`; form checks `finance.prechecks`, `finance.goods.prechecks`; registry + guard `core.prewarn_registry` / `core/tests_t104_prewarn.py`; owner list `owner.views.warnings_page` — table §13 |

## 12. One event, one source record (T-101, D-119)

Rule (owner, 1405/10/07 (2026-12-28)): one event has one source record. Other places read it live. If a copy is
unavoidable, one sync function updates it in the same transaction on every path. A figure that is fixed on purpose is
on the list below, with the reason. Every model with an amount, a quantity or a business date is in
`apps/core/links_registry.py` (LIVE / SYNC / FIXED + why); `apps/core/tests_t101.py` fails when one is missing, and
every SYNC entry names its table test there.

| Rule | The one function |
|---|---|
| Which central payments follow their expense (auto payment; «پرداخت به تأمین‌کننده‌ی مرکزی» = expense + barat + central payment, part = expense − other live payments, refused ≤ 0; a plain payment of the WHOLE expense) and which stay as typed (partial) | `central.services.expense_links` |
| Expense edited / voided → its followers (amount, date, void), under the branch lock | `central.services.sync_auto_payment` (`_follow_barat`) |
| ✎ on a follower payment or its barat → the expense follows | `central.services.sync_auto_expense` (`payment_follows_expense`) |
| Guard before an expense change (fixed payments; an old mismatched document is refused until the owner picks) | `central.services.check_expense_change` |
| The same guard in the reverse direction: ✎ on a central payment / barat, central page edit of a card payment (T-102) | `owner.record_edit._check_stored_doc` (before `form.save`); `central.services.edit_direct` (DIRECT_CARD calls `check_expense_change`) |
| Old mismatched document: owner picks the right figure (expense page; home «سند ناهمسان») | `central.services.resolve_options` / `resolve_doc` / `mismatched_documents` |
| Central page edit / void of a supplier payment (no dead end) | `central.services.direct_kind` «supplier», `edit_direct`, `void_direct` → `parties.services.void_barat` |
| Cash report moved: automatic settlement, hand-made payments / barats, customer debts / payments take its date | `parties.services.sync_closing_barats` (`_follow_closing_date`), `branch.services._follow_report_date` (both from `refresh_day`) |
| Staff payment link holds by employee id; ✎ = the expense page | `personnel.services.link_expense(stored=…)`; list label `branch_tags.staff_title` |
| End of work only through the normal path (✎ delete too) | `personnel.services.deactivate_employee` / `resign_employee` (`record_edit.SKIP_FOR`) |
| Manager ✎ on a confirmed invoice = proposal; owner ✎ closes an open proposal | `central.services.propose_change` / `_close_open_change` (from `record_edit.save_edit`) |
| Purchase request made from an older purchase never overwrites it | `warehouse.purchases.close_stale_drafts` / `draft_is_stale` |
| Goods loan with an item moves stock (approved only, live) | `warehouse.stock._loan_moves` |
| Goods exit «بدون قیمت» takes the price once valid; a set value never changes | `finance.goods.fill_unpriced` |
| READ-ONLY check of old records (exit 1 when found) | `manage.py check_links` (= `check_central_links` + `core.link_check`) |

FIXED ON PURPOSE (these do not follow later changes):
- the price on an issued invoice line (a later purchase price or price version never changes it);
- the value of a goods exit once it has a price;
- a recorded real count and a recorded real card balance;
- «شروع از این موجودی» and every other opening amount and its date;
- an edit that waits for the other side: the confirmed figures count until approval;
- dish analysis «از امروز به بعد» (earlier days keep the earlier analysis);
- an announced contest result, and an owner figure typed over a computed one.

## 13. Warning before saving (T-104, D-123)

Rule (owner, 1405/10/09 (2026-12-30)): ONE mechanism for the whole app, every role, three branches and central —
`apps/core/prewarn.py`. PILOT: it only warns, never blocks; blocks that existed before stay. One window after «ثبت»
(`templates/core/_prewarn.html`, placed inside the form) lists every warning of that form; «اصلاح می‌کنم» goes back to
the field (nothing typed is lost), «درست است، ثبت شود» sends the same values with `warn_ok` = a signature of exactly
these warnings and figures (`Gate`). Nothing is saved before it; a changed figure checks again. A record saved in
spite of a warning gets an AuditLog line `warning.accepted` (which warnings, who, when) — the row mark («⚠ با هشدار»)
and the owner's «منتظر شما» line «ثبت با وجود هشدار» (list `owner:warnings`, «دیدم» = `warning.seen`) read it.
**The owner's page (T-111, D-131, request 38)**: `owner.warned.rows` builds it; `describe` / `DESCRIBE` say what a record is, `OPEN` /
`url_of` where it opens (`owner:warning_open`; the way back is kept in the session, `core.context_processors.warn_back`). The figures
of a warning are `Warn.facts` ((label, value) pairs, made in the prechecks) and are kept with the record as it was entered in the
owner-only table `core.WarningDetail` (`core/0011`), NEVER in the audit log, which other roles may read. No stored figures = «آن زمان
ثبت نشده», never worked out afterwards. «درست است، دیدم» = one `warning.seen` line per item (`mark_seen`); an older whole-list
«دیدم» still counts. A new warning with a figure must give `facts`; a new kind of record needs a line in `DESCRIBE` and `OPEN`.
Setting `PREWARN_ENABLED` (env `DORIN_PREWARN`): on in every real database, off in the test database (older tests post
old days without the second tap); warning tests use `override_settings(PREWARN_ENABLED=True)`.
Standing rule: every NEW form that writes data uses this mechanism; `apps/core/prewarn_registry.py` lists every writing
page with its state and `apps/core/tests_t104_prewarn.py` fails when one is missing.

Limits (one place, `prewarn.LIMITS`; starting values chosen so normal work gives no window):

| Limit | Value |
|---|---|
| `times` — amount far from the usual | ≥ 8 × the usual, or ≤ the usual ÷ 8 |
| `min_history` — records needed for «usual» | 5 (fewer = only the fixed checks) |
| `history_days` / `history_max` | the newest 40 of the last 120 days, same kind and place |
| `old_days` — unusually old day | more than 30 days before today |
| `qty_times` — warehouse quantity far | ≥ 8 × the usual quantity of the same item and place |
| `price_times` — price per unit far from the last purchase | ≥ 3 × or ≤ ÷ 3 (reserved for stage 2) |

Warnings in stage 1 (place · condition · limit · sentence):

| Place | Condition | Limit | Sentence (shape) |
|---|---|---|---|
| Card page — «+ هزینه» | amount far from the usual of the same category in this branch | `times`, `min_history` | «مبلغ «نان» (… ریال) حدود ۱۰ برابر همیشه (… ریال) است؛ شاید تومان به‌جای ریال یا یک صفر اضافه.» |
| Card page — «+ هزینه» | probable duplicate: same branch, day, card and amount (T-036 rule, moved here) | exact | «احتمالاً این هزینه قبلاً ثبت شده است: … ریال، همان روز و همان کارت، ثبت …» |
| Card page — expense / exit / supplier payment | more than the card's balance (card with an opening; the card page's own figure) | balance − amount < 0 | «این هزینه (… ریال) بیشتر از موجودی «…» (… ریال) است؛ موجودی منفی می‌شود.» |
| Card page — «+ خروج» | amount far from the usual of the same person in this branch | `times`, `min_history` | owner: with figures; everyone else WITHOUT figures: «مبلغ این خروج خیلی بیشتر از همیشه است …» |
| Card page — every form | unusually old day | `old_days` | «این تاریخ بیش از ۳۰ روز پیش است؛ تاریخ درست است؟» |
| «خروج کالا» | stock of that place would become negative | stock − qty < 0 | «با این خروج موجودی «…» منفی می‌شود (موجودی …).» |
| «خروج کالا» | quantity far above the usual of the item and place | `qty_times`, `min_history` | «این مقدار (…) خیلی بیشتر از همیشه (…) است؛ شاید بسته به‌جای واحد نوشته شده.» |
| «خروج کالا» | unusually old day | `old_days` | as above |

(Superseded 1405/10/11 (2027-01-01), T-107d: the older own warnings moved into the same window and nothing is PENDING; stage 2 below.)

### Stage 2 — every writing form (T-107d, D-129, 1405/10/11 (2027-01-01))

How a form is connected: the record is saved inside `transaction.atomic()`, then `prewarn.saved(request, obj, warns, location)`
looks at the SAVED record; not confirmed = `Held`, everything is rolled back and the one window opens. So the warning reads the
same calculation as the page and nothing is counted twice. The browser asks first with the header `X-Prewarn-Check: 1`.
The confirmation is a one-time token: a second tap makes no second record and no second warning.
Checks live in `finance.prechecks` (money) and `warehouse.prechecks` (goods). Buttons: «اصلاح» / «ثبت با همین مقدار».
The history summary never holds a figure or a recipe; the full sentence is kept only in the row's `after` data.
States in the registry: USES (window), OWN (its own preview before saving: names while typing, start pages, salary
correction), NONE (no typed figure; reason beside it), PENDING (none left).

| More limits (`prewarn.LIMITS`) | Value |
|---|---|
| `cash_part` — «کل صندوق» against «کل فیش» | differ by ≥ 1/4 of «کل فیش» |
| `salary_times` — monthly salary against the one before | ≥ 3 × or ≤ ÷ 3 |
| `price_times` — price against the last one | ≥ 3 × or ≤ ÷ 3 |
| `size_times` — package size, yield, skewers per kilo | ≥ 3 × or ≤ ÷ 3 |
| `name_alike` — similar name | ≥ 0.88 alike |
| `dish_gram_low` / `dish_gram_high` / `dish_count_high` | under 5 g, over 5000 g, more than 30 pieces |
| `count_part` / `count_min` / `count_empty_max` | ≥ half of the stock and ≥ 5; written 0 while the stock is above 5 |
| purchase price (owner's T-094 rule, `pricing.LOCK_PERCENT`) | above 25 % |

| Place | Warned when | Function |
|---|---|---|
| Cash report (page and form) | a changed column's «کل صندوق» is far from «کل فیش» (typed or of the file); first report of an old day | `finance.prechecks.cash_report` |
| Expense page and ✎ | far from usual, duplicate, card balance, old day | `expense` |
| Exits, supplier payments (page and ✎) | far from usual, card balance, more than the debt, supplier on the wrong side | `partner_exit`, `supplier`, `supplier_side` |
| Staff payment | what the payment service says about the person's account, far from the salary, old day | `staff` |
| Salary, new person, adjustments | far from the one before (first one: from colleagues, no figure), a bonus / fine as large as a salary, twice in a day | `salary`, `new_person`, `adjustment` |
| Central invoice (typed), supplier invoice | far from usual, the same document twice | `central_invoice`, `supplier_invoice` |
| Payment to central, returns | more than the debt; far from usual | `central_payment`, `central_debt`, `central_return` |
| Openings, transfer, override | far from the one replaced, debtor changes side | `opening` |
| «موجودی واقعی» | far from the computed figure | `real_balance` |
| ✎ of any record | a figure far from the one it replaces; date moved to an old day | `record_edit` |
| Item, group, dish definitions | similar name; unit or package changed with records; size, price, factor far; sale below purchase; odd dish row | `warehouse.prechecks.item`, `factor`, `dish_rows`, `pack_rows` (bags and containers), `dish_name`, `group` |
| «ثبت خرید» | price beyond 25 %, quantity far, packages as units, same document twice | `purchase` |
| «فروش به شعبه» | quantity far, central's stock, typed total far from the prices, same document twice | `sale` |
| «شمارش», «ضایعات», «پشت‌چرخی», «قرض کالا», «مرجوعی بار» | far from stock or usual, leaves a negative stock, twice | `counts`, `waste`, `back_waste`, `loan`, `supplier_return` |

Hidden figures: when the user may not see a figure (computed stock for anyone but the owner, central debt, exits, salary of
others) the same warning comes WITHOUT it. «کل فیش» ≠ file is said by the warning of §18, never again in the window.
The same item twice in a dish or purchase stays a block, as before.

## 14. Salary history (T-106, D-124)

Rule (owner, 1405/10/09 (2026-12-30)): a salary changed on any day of a Jalali month counts from the 1st of that month
and for later months; earlier months never change. Three branches + central, one engine.

| Rule | The one function |
|---|---|
| Salary of a month | `personnel.services.salary_for(employee, jy, jm, rates=None)` — latest `SalaryRate` with from_month ≤ the 1st, else «از ابتدا», else None. Never `Employee.monthly_salary`. |
| Read the history once | `salary_rates(employee)` (uses a `prefetch_related("salary_rates")`; loops pass `rates=`) |
| Normal entry / change | `set_salary(request, employee=, amount=)` — first ever = «از ابتدا»; later = row of the current month (Tehran), corrected in place; clear = NULL row; same amount = nothing; D-093 check; AuditLog `employee.salary` (old, new, month). Callers: `create_employee`, `update_employee`, `owner.record_edit.save_edit`. |
| The copy | `_sync_salary_copy` — the ONLY writer of `Employee.monthly_salary` (= latest row; forms, lists, `can_change_salary`, snapshot). Guard: `personnel/tests_t106.py GuardTests`. |
| A month lacks pay data | `month_pay_missing(employee, salary)` → `MonthSalary.pay_missing`; `MonthSalary.salary` = that month's salary |
| Form line / message | `salary_change_hint(employee)` |
| Earlier months already wrong | `personnel/salary_fix.py`: `log_changes` (AuditLog employee.create / employee.update / owner.record_edit, `monthly_salary` in before/after), `differences`, `waiting` («منتظر شما»), `form_rows`, `preview`, `token`, `confirm` → `services.correct_salary_history` (owner only). Pages `owner:salary_fix`, `owner:salary_fix_person`. Never automatic. |

Tests that create an `Employee` directly (not through `create_employee`) need a `SalaryRate` row, or the months are «ناقص».
Migrations: `personnel/0017_t106_salary_rate` (schema), `personnel/0018_t106_salary_rate_data` (one «از ابتدا» row = the
stored amount; safe twice).

## 15. Public website: how a text or photo becomes editable (T-108, D-125)

**One builder.** `website.build.Site(saved)` = current source (`src/website`) + the owner's values → `fields` (registry of every
editable value), `page()`, `build(path)`, `left_out`, `notes`. Edit view, preview, lists, change list, zip: all use it.

| Rule | Function |
|---|---|
| Every change of the draft | `website.services.save_values` (checks with `fields.clean`; owner only; audited) |
| Owner values on the current source, by id / price label | `website.merge` |
| Branch name, address, phone, hours in every sentence | `website.facts.Facts` |
| Static blocks (`data-render`), same markup as `app.js` | `website.blocks.Blocks` |
| Search data (JSON-LD) | `website.jsonld.rebuild` |
| New address when a file changes | `website.versions` (`?v=<hash>`, `DATA_V`) |
| Zip rebuilt when the source is newer | `website.services.release_zip`, `source.fingerprint` |

**متن یا عکس تازه‌ی سایت — a new text or photo:**
1. `h1 h2 h3 p` with plain text inside `<main>` / footer: editable by itself (position key). **Adding or removing one shifts the
   position keys after it** on that page, and the owner's old values there become «جایی روی سایت ندارد». So give new texts a key instead,
   in an element that is not one of these four, or put them after the last one.
2. Any other text: `data-edit="page.place.name"` on the element, or `<!--e:page.place.name-->text<!--/e-->` for a part of one.
   `<br>`, links and marked words inside are kept. The same key on several pages = one value (label in `fields.SHARED`).
3. Placeholder: `data-edit-placeholder="key"`. Photo: position key by itself + `data-edit-alt="key"` for its description. Picture that is
   the same everywhere: `data-photo="logo.main"` on `<picture>`; video: `data-photo="video.name"` (+ a name in `build.VIDEO_LABELS`).
4. A word written by `app.js`: only in its `W` block (`word.<name>`). A new block: the same markup in `app.js` AND `blocks.py`.
5. Never rename or reuse a key. `tests_t108_all.CompletenessTests` fails for a text or photo without a key; a real exception goes in its
   list with a reason.

**Host cache rule:** the host lets browsers keep `data/` 14 days and `assets/` one year. **A file whose address does not change is seen
old for days**, even after F5. The export gives every js / css its hash; a photo gets a new file name (uploads: `assets/img/u/<id>`).
A file replaced under the same name by hand is NOT seen.

## 16. Staff settlement, rounding, one form = one record (T-107a, D-126)

| Rule | Function |
|---|---|
| Amount of «تسویه حقوق کامل», shown and saved | `personnel.services.full_settlement` (JSON: `payment_views.full_quote`) |
| Is it still full after an edit? | `personnel.services._full_after_edit` (called by `link_expense`, every path) |
| Edit / void page of a staff payment | `personnel/payment_views.py` (split pair = one payment) |
| Rounding up to 500,000 rial, once | `personnel.services.salary_rounding` inside `month_salary`; `settled_before_rounding` |
| One form = one record | `core/once.py` (token unique in the DB, checked after the branch lock; `Expense.form_hash`) |
| Read-only counts | `manage.py staff_settlement_report` |

## 17. Counterparties and central corrections (T-107b, D-127)

| Rule | Function |
|---|---|
| Soft settlement: who, limit, direction, save, void | `parties/soft.py` (`may_use`, `refusal`, `settle`, `check_void`, `manager_limit`); entry `soft=True` |
| Who sees a unit price | `warehouse.returns.sees_unit_price` (same rule as `central.services.line_rows`) |
| Total of a return | `warehouse.returns.total`; checks: `parties.services._return_amount`, `central.services.return_figures` |
| Starting price of a return | `warehouse.returns.supplier_price` / `branch_price` |
| Rows inside the history | `warehouse.returns.history_rows` |
| Prices side by side | `warehouse.returns.compare` |
| New plain invoice: owner only | `central.office_views._plain_allowed`, `purchase_amount` |
| «+ تعریف جدید» | windows `{% quickdef %}`, `{% quickparty %}`, `{% quickperson %}` + `static/js/quickdef.js`; a list joins with `data-quick`, `data-quick-party`, `data-quick-person` or a chip `data-quick-chip`; similar names: `warehouse.quick.rank` |

## 18. Sales file from a phone, «کل فیش» from the file, «دیده شد» (T-107c, D-128)

| Rule | Function |
|---|---|
| Is this upload a sales workbook (content, zip with one workbook, refusal sentences) | `salesfiles.intake.unwrap`; reader limits stay in `salesfiles/xlsx.py` |
| Log of refused uploads (write / owner's list) | `salesfiles.services.log_refusal` / `refusals` |
| Where a saved file went, in words | `salesfiles.services.placed_text`, `duplicate_text` |
| Sending from the phone (read fully, progress, retry, one message per failure) | `static/js/app.js`, block «T-093f / T-107c»; only an answer with the header `X-Dorin-Box` goes into the box |
| Total of the night file per day, from the update on | `salesfiles.services.night_totals` (`slips_since` = AppSetting `file_slips_since`) |
| When the file's total is «کل فیش» | `branch.cash._use_file_slips` inside `day_total` (THE ONE rule); pages of one report: `branch.cash.closing_view`; recorded figures: `services.closing_figures` |
| Typed «کل فیش» ≠ file: warning, exact difference, «عدد فایل را بگذار» (T-107d, D-129) | `branch.cash.DayTotal.slips_diff`, `take_file_slips` (refuses when the figures changed meanwhile); home: `home.services` |
| Only one of two shifts typed = the file is the day's total (T-107d) | `branch.cash._use_file_slips`, `DayTotal.one_shift` |
| Shortage alert after a file change | `salesfiles.services._cash_follows` |
| Older days without «کل فیش» (read only) | `manage.py days_without_slips [--days]` |
| «دیده شد» | `files.messaging.seen` |
| New invoice without goods: owner only | `central.services.can_record_plain` (since T-107d also when the item forms are off) |
| Paid per expense title in a month (T-107d) | `branch.expense_month` → `/home/expense-month/` (owner, partners; read only) |

## 19. A page without per-row queries (T-109)

Rule: a page reads each thing ONCE, in batches; nothing with a figure lives longer than the page. The batch holds the formula,
the single function calls it, never a second formula.

| Need for a list | Batch | Single |
|---|---|---|
| Supplier accounts on a date | `parties.services.accounts` / `overviews` / `branches_supplier_debts` | `account` / `overview` / `branch_supplier_debts` |
| Branch ↔ central balance | `central.services.balances` | `balance` |
| Figures of saved cash reports | `branch.services.figures_many` | `closing_figures` |
| Many days of cash reports | `branch.cash.cash_windows` | `CashWindow` |
| Card balances | `finance.services.ledgers_for` → `source_status(s, day, ledger)` | `SourceLedger` |
| Prices of goods | `warehouse.pricing.priced_many` / `versions_for` / `reference_prices`; `finance.goods.unit_prices` | `priced` / `version_for` / `reference_price` / `unit_price` |
| Stock of several places | one `warehouse.stock.Reader(items, day)`, passed on as `reader=` | `stock.load` |
| Goods with records / still incomplete | `stock.with_records` / `warehouse.services.needs_many` | `has_records` / `needs` |
| Night file totals | `salesfiles.services.nights_totals` | `night_totals` |

New page: (1) list first, then ONE batch call, then loop over the dict; (2) `select_related` for all a row's text reads (`describe`,
`location_of`, the owner's pencil read `location`, `barat`, `created_by`); (3) never keep a batch result after a write in the same
request, never in a module, session or `lru_cache`; (4) `.order_by()` only where no caller reads the order; (5) add the page to
`PAGES` in `core/tests_t109.py` (ceiling + no growth).

## 20. Goods invoices of a branch (T-110 part A, D-130)

| Rule | The one function (`warehouse/bought.py`) |
|---|---|
| who may enter / change / decide the money | `can_enter`, `can_change`, `can_decide` |
| rows and total | `plan`, `total_of` |
| money state (never stored) | `state_of`; waiting = `waiting_q`; confirmation after an accountant's edit = `needs_confirm` |
| records that may hold the money | `eligible`, `candidates`, `preselected` |
| never twice | `check_number`, `check_entry_number`; warnings `warehouse.prechecks.branch_invoice` |
| made money follows its invoice | `_make`, `_follow_money`, `_void_made`; everywhere else `refuse_made` |
| stock | `warehouse.stock._bought_moves` |
| «هنوز نهایی نیست» | `final_of` |

Pages `bought_views.py`; every URL of another branch is 404. `check_links` reads `bought.problems`.

## 21. Missing invoice numbers (T-110 part B)

`salesfiles/gaps.py`: `find` = the one rule (used by «تحلیل فروش» too), `in_force` = which answers count now (decided on every
read), `cooked` → added to the sold dishes in `warehouse.use.moves`, `answer` = the only writer, `by_month` = owner's counts.

## 22. The accountant's control (T-110 part C, D-130)

`accountant/checks.py`: `figures_of` (same readers as the pages), `changes`, `mark` / `unmark`, `days` (list = tile), `central_open`.
`accountant/questions.py`: `resolve`, `receivers`, `ask`, state = `with_state`, `link_for`. Tags `accountant/templatetags/acct.py`
put both on the existing pages. The one access list stays `accounts.middleware` (`ACCOUNTANT_PAGES`, `ACCOUNTANT_POSTS`).

## 23. «تحلیل فروش» (T-110 part D, D-130)

| Rule | The one function |
|---|---|
| what a sale is (rows and receipts) | `salesfiles/sums.work_out` |
| stored small sums per file (one writer, with the rows) | `sums.write`; check: `manage.py sales_sums`, fill: `--write` |
| which files count, a month without double counting | `services.live_files`, `analysis.sources` |
| period, nights, nights on both sides, prices, big receipts | `report.Data` |
| median, half up, most frequent price, drinks / sides by code | `report.median`, `half_up`, `common`, `is_drink`, `is_side` |
| big-order limit, sections that are off | `report.big_limit`, `off_keys`, `save_settings` (`core.AppSetting`) |
| missing invoice numbers | `gaps.find` |
| skewers of one dish (numbers only) | `warehouse/skewers.py`, asked through `WarehouseConfig.skewers()` |
| the 16 sections and their order | `sections_more.ALL` (1–8 in `sections.py`) |
| drawings | `plots.py`; page parts `_section.html`, `_blocks.html`, `_row.html`, `static/js/salesparts.js` |

A new section = one function returning `blocks.Section` + one line in `ALL`; it is on by itself. A file whose `summed` is False is
worked out from its rows, so a missing sum never changes a figure.

## 24. Bags and containers of a receipt (T-110 part F, D-130)

| Rule | The one function |
|---|---|
| containers of n skewers (steps, repeat above the last) | `warehouse/packs.pack` |
| what a row's note means | `packs.note_of` |
| use of the nights (joined in `use.moves`) | `packs.nights`; live versions: `packs.Rules` |
| dish that already has its container | `packs.own_container` |
| new version, «از امروز به بعد» / «از اول» | `packs.save` (rows are never edited) |
| «تخمینی» and the usual range | `stock.ItemStock.estimate`, `stock._usual` |

## 25. «مقایسهٔ شعبه‌ها» (T-110 part G, D-130)

`warehouse/compare.py`: `ready_places` (who takes part), `rates` (THE three percentages), `item_periods` / `group_periods` (read
`ItemStock.diff` / `swap.group_report`, never an own shortage), `choose` (adds the periods up, rial value), `differences`, `build`.

## 26. 3D sales display of the home page (T-110 part H, D-130)

`home/stage.py` builds every figure, rounding and comparison (`compared` = percentage or amount by role, `total` = nights complete on both
sides); `templates/home/_stage.html` is its frame; `static/js/salestage.js` only draws (own WebGL, no library, nothing while at rest) and
leaves the tiles when WebGL is missing or lost. Sample: `docs/design/sales-3d-sample/`. New branch: a colour in `stage.COLOURS`.
