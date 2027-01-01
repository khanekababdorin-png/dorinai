# DORIN AI — Approved business decisions, binding (former CLAUDE.md §14)

> Moved verbatim from CLAUDE.md in T-027 (1405/09/24 (2026-12-15)); section numbers kept, so an older reference
> «CLAUDE.md §N» means «§N» in this file. Binding status unchanged. Nothing was deleted; the short CLAUDE.md
> keeps only the every-session essentials and links here.

## §14. Approved Business Decisions (binding)

> Current rules summary (T-015, 1405/09/23): this section keeps the full decision history, including superseded lines. For the rules AS THEY APPLY NOW, with the one service function that implements each, read docs/DEVELOPER_GUIDE.md first; where the two differ, this section and the WORKLOG D-entries are binding and the guide must be corrected.

Branches and dashboards:

* Three branches: Shahrara (شهرآرا), Fatemi (فاطمی) and Shahin (شاهین). There is also one central kitchen (`central_kitchen`).
  (Note T-001a, owner 1405/09/23: Shahin is a normal branch, NOT the center, headquarters or a reference/master branch. It was only the first prototype; the Shahrara and Fatemi dashboards were copied from it. The Git branch name `feature/shahin-central-account-files` does not imply that Shahin is central. The only center is the central kitchen.)
  (اصلاح تاریخ: تاریخ صحیح این یادداشت 1405/09/22 (2026-12-13) است، نه 1405/09/23 — خطای مدیر پروژه.)
* Five dashboards are planned: owner, central manager, and one per branch manager (Shahrara, Fatemi, Shahin).
* All branch-manager dashboards use ONE shared template and ONE shared calculation engine. Never build separate apps per branch or hardcode a branch's sources or fields in shared code.
  (Standing rule, owner 1405/09/22 (2026-12-13), D-023: every branch change applies to ALL THREE branches through the shared template/engine; never per-branch code.)
* Each branch's data and configuration are separate: payment sources and cash-closing fields are defined per branch.
* Shahrara and Fatemi payment sources were provided by the owner on 1405/09/23 (see below). Their cash-closing fields copy Shahin's structure.
  (جایگزین‌شده — شاهین فقط نمونهٔ اولیه است، نه مرکز؛ T-001a)
* (1405/09/23) All three branch dashboards are operational on the SAME template and engine; Shahrara and Fatemi were configured only by data migration `apps/branch/migrations/0012_*` (own sources and cash-closing fields, `branch_ops_enabled=True`). A branch's dashboard is switched on with `Location.branch_ops_enabled`.
* Sources (owner 1405/09/23): شاهین: پوز EO، پوز PM شاهین، واریزی آقا امید، واریزی آقا میثم، منبع نقدی. شهرآرا: پوز PM شهرآرا، واریزی BS، منبع نقدی. فاطمی: پوز GF، واریزی BH، انتقال تنخواه (kind deposit)، منبع نقدی. «پوز PM شهرآرا» and «پوز PM شاهین» are separate rows and never mix. Branch manager users are created by the owner in user management.
* «اشخاص» / «پوزهای X» (personal POS of individuals) started for Shahin as قاسمی، حامدی، حیرانی، ارش، توکلی (`PersonAccount`, data migration `apps/branch/migrations/0006_*`); since 1405/09/21 they are managed in the app (see «Main financial sources»). The cash-closing form starts with one «اشخاص» row; the manager adds rows and picks the person for each. The rows' sum is a deposit (field kind `person_lines`, role `deposit`). Edited rows are kept as superseded, never deleted. The old four fixed fields `acct_*` are deactivated, not deleted.
* «واریزی آقا امید» and «واریزی آقا میثم» are two separate sources and must never be merged.

Owner dashboard:

* Shows only sales and expenses per branch, plus the total of the three branches.
* No balance, profit or profit-and-loss figures, no charts and no AI analysis until the owner approves them.
* Missing data is shown as «داده ثبت نشده», never as zero. Partial data (one shift, or not all branches) is labelled «ناقص».

Access separation (enforced on the server, not only in the UI):

* Owner: views and edits ALL information in all branches (create, edit, void), with no date limit. The owner is the only role that manages users, passwords and account activation.
  (T-005, owner 1405/09/22, D-023 — confirmed and tested: the owner edits ANY day's cash closing of any branch and CREATES a cash closing for any branch and any past date, also before the manager has entered it; every edit keeps the audit record with before/after. The manager then sees and edits that report within the normal window. The manager's window is unchanged. Future dates stay blocked for everyone, as before. A closing edit still has no separate «reason» field — see docs/tasks/T-005-owner-controls.md §6.)
* Branch manager: only their own branch. Another branch's URL returns 404. The manager can create and edit records dated today and one calendar day earlier, and nothing older or in the future. The limit is configurable via `BRANCH_EDIT_WINDOW_DAYS` (env `DORIN_BRANCH_EDIT_WINDOW_DAYS`, default 1). The manager cannot create users or change access.
  (T-006, owner 1405/09/22 (2026-12-13), D-024: BACKFILL PERIOD. Until `BRANCH_BACKFILL_UNTIL` (env `DORIN_BRANCH_BACKFILL_UNTIL`, default 1405/09/27 = 2026-12-18, inclusive) a branch manager may also create and edit records dated from `BRANCH_BACKFILL_FROM` (env `DORIN_BRANCH_BACKFILL_FROM`, default 1405/09/01 = 2026-11-22) up to today. Implemented only inside the ONE edit-window rule (`branch.services.edit_window_start` / `backfill_period`), so it covers every record that uses that rule: cash closings, expenses, supplier invoices/payments, barats, exits — and also the other records checked by the same rule (receivables and their payments, central invoices/payments/returns, real balances). Future dates stay forbidden. From the day after the end date the one-day rule applies again by itself; empty `BRANCH_BACKFILL_UNTIL` switches it off. Owner unchanged.) (Superseded 1405/09/28 (2026-12-19), D-079 / T-063: no end date — default `BRANCH_BACKFILL_UNTIL = "open"`; the period stays open until the owner explicitly closes it.)
* Central manager: NO access to sales, cash, expenses or any financial data. The only planned feature is inventory-shortage alerts (not built). Do not expand this role without owner approval.
  (Superseded 1405/09/23 by T-012 / D-030: the central manager records central invoices for each branch and confirms branch-recorded ones; still NO balance, sales, cash or expenses. See «حساب با مرکزی».)
* No public sign-up. Passwords are stored only as PBKDF2 hashes.
* Every edit (by anyone) keeps an immutable audit record: user, date/time, previous value and new value.
* [DONE-REVIEW] (T-024, owner 1405/09/24, D-039) Owner pencil «✎»: the owner edits any stored field of a record and soft-deletes it (void with reason / deactivate / supersede; never a database delete) through ONE generic editor `apps/owner/record_edit.py` (`/owner/record/<key>/<pk>/`, owner only), audited `owner.record_edit` / `owner.record_delete` with before/after. Calculated figures are not stored: their pencil opens the inputs. (Superseded 1405/09/24 by D-040: the pencil edits ALL stored fields, keeping linked records in step; a calculated figure of a cash report gets an OWNER OVERRIDE (`ClosingOverride`, calculated value kept, audited `closing.override`).) Counterparty notes (opening «توضیح») are owner only. The owner sees personnel data unmasked. The owner creates «مدیر مرکزی» users (no branch) in «کاربران».

Financial data integrity:

* The application and AI must never change, recalculate or "fix" stored financial figures on their own. Only an authorized user changes data, through the UI.
* [DONE-REVIEW] PILOT POLICY (owner 1405/09/24, D-040): the owner is never blocked; for managers former blocking validations are WARNINGS (record saved) while `PILOT_SOFT_RULES` (env `DORIN_PILOT_SOFT_RULES`, default on) is set — `branch.services.soft()`, `apps/core/pilot.py`. Edit window, future dates, overpayment of receivables, inactive source/account entries, negative openings and personnel date rules are softened (double-use guards on POS rows / expenses / barats stay BLOCKING); the full list and what stays blocking: docs/tasks/T-024-pilot-fixes.md §11. Kept: access separation, audit log, soft delete, one live report per shift, no double counting. Owner menu = 6 headings with tabs (`core.context_processors.owner_groups`).
* Records are never deleted. Expenses, receivables and payments are voided with a reason.
* Every important action is written to the append-only `AuditLog` with user, time, IP and before/after values. No code path may edit or delete audit records.
* The two shifts of a day are separate records (unique per branch + date + shift) and must never overwrite or mix with each other.
* «کل شیفت» (shift = 3, owner request 1405/09/21): one cashier closes the whole day in one report. A day is closed EITHER as شیفت اول + شیفت دوم OR as «کل شیفت», never both. Enforced on the server (`services.shift_conflict`, checked in `save_closing`) and shown in the UI (the other mode's boxes are disabled).
  (Superseded 1405/09/24 by T-024 / D-039: «کل شیفت» is ALWAYS available, also after a shift. With «کل شیفت» + ONE shift, the other shift = کل شیفت − that shift, calculated (`branch.services.derived_shift`, never stored); both shifts + «کل شیفت» is refused. On such a day every money flow counts only the full report (`day_summary`, `sales_rows`, source inflows via `covered_split_q`), and receivable / «اشخاص» lines may be only on the full report (`_check_lines_with_full`; interpretation, owner to confirm). [DONE-REVIEW])
  (Superseded 1405/09/24 by T-024 continue / D-040: rows are CUMULATIVE per row — the missing shift = کل شیفت − entered shift for every row (fields, «اشخاص», payments, remainders), `derived_shift`; no blocking (only the same shift twice → edit it); a shift beside a live «کل شیفت» is `covered` and every money total counts only `counted_q()` reports (not deleted, not covered). Owner soft delete / restore of a whole report (`void_closing` / `restore_closing`). [DONE-REVIEW])

Receivables (وجه مانده):

* Customer name and phone are optional. Missing identity never blocks a cash-closing report.
* «وجه مانده» = new customer debts recorded in the shift. «پرداختی وجه مانده» = payments of earlier debts recorded in the shift; each payment reduces that customer's remaining balance. Partial and full settlement are supported; overpayment is rejected.

Cash-closing calculations (owner decisions 1405/09/20 and 1405/09/21; implemented in `apps/branch/services.py`):

* The manager ENTERS: all POS amounts, all deposits (including Shahin's four personal accounts, which count as deposits), cash receipts, receivable lines, «فیش مرجوعی» and «کل فیش» (taken from the POS system).
* The software CALCULATES, and nobody can type these in:

      کل صندوق            = Σ پوزها + Σ واریزی‌ها + دریافتی نقدی + وجه مانده − پرداختی وجه مانده + فیش مرجوعی
      صندوق بعد از مرجوعی = کل صندوق − فیش مرجوعی
      کسر و اضافه         = صندوق بعد از مرجوعی − کل فیش   (positive = اضافه، negative = کسری، zero = برابر)   (Superseded 1405/09/25 (2026-12-16), D-047: = کل صندوق − کل فیش; see end of file)

* 1405/09/21: «فیش مرجوعی» is added into «کل صندوق» and taken out exactly once in «صندوق بعد از مرجوعی» (field label renamed from «کل صندوق بعد از مرجوعی»). It is never deducted twice from sales.
* «کسر و اضافه» keeps the same figure as before 1405/09/21 (entered money − کل فیش); the owner confirmed the earlier over/short logic is correct. (Superseded 1405/09/25 (2026-12-16), D-047: کسر و اضافه = کل صندوق − کل فیش, مرجوعی not taken out.)
* Empty amount inputs count as ZERO (1405/09/21) and never block saving. A «اشخاص» or payment row with an empty/zero amount is ignored. Exception: a new-debt row with a customer name/phone but no amount is still an error, so a debt is not lost silently.
* «فیش مرجوعی» may be 0 when the POS already deducted it; otherwise it is entered.
* Formulas work on field ROLES (`CashFieldDef.role`: pos, deposit, cash, receivable_created, receivable_paid, returned, total_slips, total_register, total_after_returns, over_short, info), so every branch reuses them with its own field list.

Daily sales (owner decision 1405/09/20):

    فروش شیفت = صندوق بعد از مرجوعی ;  فروش روز = شیفت اول + شیفت دوم  (or «کل شیفت» alone)

* «وجه مانده» and «پرداختی وجه مانده» are already inside «کل صندوق». They must NOT be added or subtracted again.
* (Superseded: the earlier formula `کل صندوق بعد از مرجوعی − پرداختی وجه مانده + وجه مانده` would count them twice.)

Branch dashboard UI (owner request 1405/09/20):

* The branch dashboard shows a «کل فروش روز» card after the two shifts. If a shift is missing it shows «ناقص» and names the missing shift, never treating it as zero.
* Amount inputs are formatted with thousands separators while typing. Below each one, the Toman equivalent (rial ÷ 10) is shown in Persian words. Stored values and all calculations stay in rial.
* Every branch page has a «بازگشت» button. Leaving a page with unsaved form data asks for confirmation first.
* (1405/09/21) Date fields are read-only and picked only from a Jalali calendar (icon inside the field; `static/js/app.js`). The server still validates the date.
* (1405/09/21) The top bar shows a live Jalali date and clock in Iran time (Asia/Tehran), driven by the server's time.
* (1405/09/21) «مطالبات» has no separate menu item; it is a box on the «گزارش صندوق» page (all receivable pages and functions are unchanged).
* (Update T-011, owner 1405/09/23: a 6th tab «پرسنل» follows «ارسال عکس و فایل»; see «Personnel».)
* (T-007, owner request 1405/09/23, layout only) Every branch dashboard has 5 tabs, right to left: «گزارش صندوق» (closing + month daily sales) · «خرج‌کردها و موجودی کارت‌ها» (one panel per main source + expense form; `/branch/<b>/sources/`) · «طرف‌حساب‌ها» · «حساب {branch} با مرکزی» · «ارسال عکس و فایل». ONE list for all branches: `apps/core/context_processors.branch_tab_items`; the manager's menu = the tabs, the owner sees the same tab bar on branch pages. All URLs unchanged. Gaps not built: docs/tasks/T-007-branch-dashboard-tabs.md §9.
* (T-008, owner 1405/09/23) Tab «گزارش صندوق»: Jalali date picker (default today) + daily sales from the 1st of that Jalali month to the picked day and the month-to-date total (`branch.services.month_sales`, read only; missing or one-shift days → «ناقص», never zero); the shift boxes stay for today. Tab 2: each active source card has its own expense form (source pre-set, same `ExpenseForm`/expense_create/owner review; the shared form was removed). Tab «طرف‌حساب‌ها»: inline «ثبت فاکتور» per active account (existing `save_entry`, account in the URL). Branch confirmation of central invoices: STANDBY until the central-manager dashboard exists. (Done in T-012, D-030.)
* (1405/09/21) Shahin expense payment sources: «سایر موارد» deactivated (kept for older expenses), «منبع نقدی» added (migration `0007_*`).

«حساب با مرکزی» (owner request 1405/09/21; `apps/central`):

* Menu item «حساب با مرکزی» takes the former place of «مطالبات». Data is per branch (`location`), ready for a future central-manager dashboard; `external_ref` keeps a Sepidar/warehouse document number for a future connection.
* Incoming invoices from central (date, type, description, amount, note, optional file) increase the branch debt. Entered by hand for now; edit (within the edit window) and void with audit.
* Payments to central: each row = source + amount + note, dated the selected day. Since 1405/09/23 the ordinary payment form accepts ONLY expenses recorded that same day; «پوزهای X» rows reach central ONLY through a barat (apps/parties). Earlier ordinary payments from «پوز X» stay valid and still count against the row's amount (one cap per source). NOT allowed: the aggregate POS fields (EO/PM), cash, deposits, unrecorded items, other days. (Superseded in part 1405/09/23 by T-014/T-014a, D-032/D-033: rows «بابت حساب مرکزی» of a central supplier's «پوز X» create their barat AUTOMATICALLY on new closings; manual barats remain for historic closings. Current rules: docs/DEVELOPER_GUIDE.md §4.)
* The total used from a source can never exceed its amount (checked again on save inside a locked transaction). Payments are not edited: void (frees the source) and re-enter.
* Missing cash closing / no expenses for the day show warnings; they do not block a payment.
* Guards: a closing edit cannot lower a person's «پوز» below what was already paid from it; a used expense cannot be voided, moved to another day, or lowered below the used amount. (Superseded in part 1405/10/07 (2026-12-28) by T-101 / D-119 for the payments that FOLLOW their expense — the «پرداخت به تأمین‌کننده‌ی مرکزی» (expense + barat + central payment = one document), the auto payment of «پرداخت به مرکزی از کارت», and a plain payment that is the only live payment and equals the whole expense: they change and void together with the expense, both ways, and «void the payment first» no longer applies to them. A PARTIAL payment keeps this guard. Rule and function: docs/DEVELOPER_GUIDE.md, `central.services.expense_links`.)
* Formula: مانده بدهی شعبه = Σ فاکتورها − Σ پرداخت‌ها (incl. barats) − Σ برگشت کالا (void excluded). (T-010a, D-027: − Σ هزینه‌های مرکزی پرداخت‌شده از منابع شعبه = exits with a central-expense title, «خروج مرکزی».) «برگشت کالا به مرکزی» (`CentralReturn`, R-00001, owner 1405/09/23) reduces the debt WITHOUT a payment or source; same date rules as invoices, edit with audit, void with reason. Owner-only «ثبت حواله‌ی مرکزی» page `/owner/central/<b>/transfer/` (one transfer number per branch only once); no warehouse module. >0 «شعبه به مرکزی بدهکار»، 0 «تسویه»، <0 «مرکزی به شعبه بدهکار». Balance can be viewed as of any date; the history shows a running balance.
* Owner: `/owner/central/` (all branches) + full access to each branch page. Central manager: NO access; the owner decides this when the central dashboard is designed (confirmed 1405/09/21). (Superseded 1405/09/23 by T-012 below.)
* [DECIDED] (T-012, owner 1405/09/23, D-030; implemented [DONE-REVIEW]) Central manager dashboard v1 + two-sided confirmation of central invoices. Supersedes «Central manager: NO access …» above:
  - Central manager (`/central-office/`, `apps/central/office_views.py`): ONE dashboard, one tab per branch generated from the database (active branches with a dashboard; never a hard-coded list). Per branch: «ثبت فاکتور» (date, integer-rial amount, optional number and note; no categories yet), the invoices the central office recorded with status (در انتظار تأیید شعبه / تأییدشده / نیاز به اصلاح) and the branch's correction reason, and the branch-recorded invoices waiting for central confirmation. It shows NO balance or debt (owner correction): balances only for the branch (own) and the owner. Every other page (branch tabs, owner pages): 404. Layout ready for a future warehouse tab (itemised invoices); no warehouse code.
  - Workflow (`CentralInvoice.status`, `created_side`, `review_note`): the side that records an invoice is NOT the side that confirms it. Central-recorded -> «در انتظار تأیید شعبه», the branch manager confirms («تأیید») or asks for correction with a required reason («نیاز به اصلاح», visible to central); branch-recorded -> the central manager confirms / asks for correction the same way. Only the recording side (or the owner) edits or cancels (with reason); an edit sends it back to pending (previous values in the audit log). Owner-recorded invoices are confirmed at once. Never deleted. Invoices recorded before T-012 were migrated as confirmed (`central/0006_*`): no historic balance change.
  - Balance: ONLY confirmed invoices count; `central.services.balance` / `ledger` remain THE ONE calculation for the branch tab and the owner pages (pending / needs-correction invoices are listed but not counted).
  - Edit window: both managers use THE ONE rule (today + `BRANCH_EDIT_WINDOW_DAYS` earlier, plus the backfill period) for creating/editing/cancelling by invoice date; owner unlimited. Confirming / asking for correction is not limited by the invoice date.
  - Audit: `central_invoice.create/update/confirm/reject/void`.
* A payment to central is a SETTLEMENT, not an operating expense (owner decision 1405/09/21): the part of an expense used as a payment source is left out of the branch's daily expenses and the owner's expense figures (`services.day_summary`), and shown only in «حساب با مرکزی». Voiding the payment puts it back. (Superseded in part 1405/09/23, D-032/D-033: only PLAIN central payments without barat stay out of expenses; every payment that reaches a supplier — barat, «اشخاص» row, supplier payment — IS a branch expense. See docs/DEVELOPER_GUIDE.md §4.)

Main financial sources (owner decision 1405/09/21; `apps/finance`, sources = `apps.branch.PaymentSource`):

* Initial sources per branch: پوز EO، پوز PM، واریزی آقا امید، واریزی آقا میثم، منبع نقدی (Shahin data migration `branch/0008_*`, kinds pos/deposit/cash; linked to the cash-closing fields by `CashFieldDef.source`). The legacy «سایر موارد» stays inactive with kind `other`.
* ONE calculation (`apps/finance/services.py`) used by the branch page `/branch/<b>/sources/`, the branch dashboard card and the owner page `/owner/sources/`:

      موجودی محاسباتی = موجودی افتتاحیه + Σ ورودی گزارش صندوق (field.source) − Σ هزینه‌ها (payment_source) − Σ خروج‌ها − Σ پرداخت دستی به تأمین‌کنندگان
      اختلاف = موجودی واقعی − موجودی محاسباتی     (no real balance -> «موجودی واقعی ثبت نشده», never zero)

* Records dated before the opening's start date are inside the opening and are not counted again (kept in history). Openings and real balances are versioned (earlier versions kept, superseded).
* Shaparak fee (POS kind): the day's NEW difference = today's difference − difference on the last earlier day with a real balance. New shortfall ≤ 1,500,000 rial (150,000 toman) × elapsed days -> «کسری احتمالی کارمزد شاپرک»; more -> «هشدار مغایرت». Non-POS shortfall -> mismatch. Surplus shown separately. The fee is NEVER booked automatically.
* «خروج شرکا» (owner 1405/09/23): a partner's withdrawal = ONE `SourceExit` from ONE main source of the branch; deducted only from that source; never an operating expense (not in day_summary, expenses or the owner's expense totals). Letters are the same person in every branch (A, F, M shared; O only Shahin; H only Fatemi). Who may withdraw from a source = `PaymentSource.exit_titles` ∩ the branch's `Location.exit_titles` (owner page «افراد مجاز خروج» per source; migration `branch/0014_*` started every source with all its branch's partners). OWNER DASHBOARD ONLY: section «خروج شرکا» = one box per branch (its own partners) + a combined box of the partners shared by all branches (A+F+M; O and H excluded), from the 1st of the chosen day's Jalali month to that day, by exit date, void excluded (`finance.services.partner_exits`); no exits → «خروجی ثبت نشده», never zero. Branch pages show no exit totals (the «خروج» column is owner-only); the manager still sees the day's individual exits.
* (Superseded 1405/10/02 (2026-12-23) by D-102 / T-087: no owner approval of exits — see the T-087 entry below.) (T-005, owner 1405/09/22, D-023) Owner review of exits (`finance.ExitReview`, owner page `/owner/exit-reviews/`; modelled on the expense review): an exit recorded by a branch manager is «در انتظار تأیید مالک»; owner decisions تأیید / عدم تأیید, audited (`exit_review.decide`). An owner-recorded exit needs no review; a manager's later edit of a decided exit sends it for review again (`exit_review.reset`). CONTROL ONLY: recording, balances, caps, `partner_exits` totals and every calculation ignore the review status; «عدم تأیید» never voids an exit. Exits recorded before T-005 have no review row («بدون بررسی»). The owner dashboard and menu show the pending count.
* (T-010, owner 1405/09/23, D-026) Fatemi only: exit title «خروج مرکزی» (code C, `SourceExit.Title.C`) added by config (data migrations `core/0005_*`, `branch/0015_*`); same logic as every exit (source deduction, cap, owner review); shown by its label in the owner's «خروج شرکا» and in Fatemi's total. Not in the combined box (shared partners only; rule unchanged). Fatemi titles are now A F M H C.
  (Superseded 1405/09/23 by T-010a / D-027: «خروج مرکزی» is NOT a partner withdrawal and is not in Fatemi's partner total; see the next item.)
* [DECIDED] (T-010a, owner 1405/09/23, D-027; implemented, [DONE-REVIEW]) «خروج مرکزی» = a CENTRAL EXPENSE paid from a Fatemi source, NOT a partner withdrawal and unrelated to other branches. (1) Still deducted from its source like every exit (cap, edit/void, owner review unchanged). (2) Left out of EVERY «خروج شرکا» total (each branch box and the 3-branch box); the owner dashboard shows it in a separate box «هزینه‌های مرکزی (پرداخت از فاطمی)» (`finance.services.central_expense_exits`). (3) Counted automatically in «حساب فاطمی با مرکزی» as a payment on behalf of central: `central.services.balance`/`ledger` READ these exits (never copied; an exit edit/void is reflected at once), same sign as a payment. Flag on the title: `SourceExit.CENTRAL_EXPENSE_TITLES` (= {C}); which branch has the title stays config (`Location`/`PaymentSource.exit_titles`). No migration.
* [DECIDED] (T-016, owner 1405/09/22, D-034; implemented [DONE-REVIEW]) An ordinary expense larger than its source's computed balance is SAVED and never blocked; the manager sees only a WARNING (`finance.services.expense_balance_warning`, shown after create/edit; only for a source with an opening). Note: exits and supplier payments are still CAPPED (blocked) as before — the owner's wording «same as exits» was taken to mean «like the existing source check», not to unblock exits; PM to confirm.
  - [DECIDED] (T-016a, owner 1405/09/22, D-034 extended; implemented [DONE-REVIEW]) The rule applies to EVERY money-out entry of all three branches: partner exits, «خروج مرکزی», and supplier payments (own-branch or central account; bank form «پرداخت به تأمین‌کننده» or a payment entry on the «طرف‌حساب‌ها» tab) are NEVER blocked by the source's balance; they are saved and show the same warning (`finance.services.source_balance_warning`). Removed: `finance._check_exit_amount` and the balance checks in `parties.services._check_payment_source` / `pay_central_supplier`. Unchanged: a barat or central payment still cannot use more than its POS row / expense (double-use guard, not a balance rule).
* [DECIDED] (T-020, owner 1405/09/22, D-037; implemented [DONE-REVIEW]) «شروع از صفر» per account, OWNER ONLY, all three branches + central: a branch main source, a supplier account (central or branch) or a branch↔central account restarts from an owner-chosen START DATE with balance 0 or an owner-entered opening. It is a new version of the account's existing opening (`apps/owner/restart.py` → `finance` / `parties` / `central` `set_opening`); records dated before the start stay untouched, are excluded from the current balance by the existing opening rule, and are shown read-only as «سوابق قبلی». Typed confirmation «شروع از صفر»; audited (`account.restart`); undo by the owner with «برگشت» (`account.restart_undo`) restores the previous opening as a new version, only while the restart's opening is still current. Pages `/owner/restart/`, `/owner/restart/<kind>/<pk>/` (menu «شروع از صفر حساب‌ها»). Future dates refused.
* (T-020, owner 1405/09/22) One-time clean start of the DEV database: `manage.py reset_test_data` (dry-run summary unless `--confirm`; refused in production and outside `data/dev/`; never automatic) removed all test transactions and kept the setup; every balance restarted at 0 (zero openings from 1405/09/01). Run once on 1405/09/22 after a kept backup (`backups/keep/`).
* Exits «خروج» (`SourceExit`): titles per branch are configuration (`Location.exit_titles`, data migration `core/0004_*`; owner 1405/09/23): شاهین A F M O، شهرآرا A F M، فاطمی A F M H. One shared form/logic (`finance.services.exit_titles`, checked in `save_exit`). Branch manager within the edit window, or owner; capped at the source's computed balance on that day and today; edit/void with audit; never counted as operating expenses. (Superseded 1405/09/22 by T-016a / D-034 extended: the source balance never blocks it; saved + warning.)
* An expense used as a central-payment source is ONE outflow of its source (the central payment is not deducted again). Central payments from «پوز X», «اشخاص», returns (فیش مرجوعی) and receivables never affect main sources.
* OWNER ONLY (checked in views AND services): add a source (with kind; pos/deposit/cash also adds a cash-closing input row for that branch only, with the matching role, no code change), rename, activate/deactivate, delete (only with no financial record), set/correct opening balances, set/correct the central-account opening. Every change requires a reason and is audited. Deactivation keeps history; earlier closings keep counting the stored amounts (`closing_fields_for`).
* Central account opening (`CentralOpening`): direction (شعبه بدهکار / مرکزی بدهکار / تسویه), amount, start date, note; owner only. مانده = مانده افتتاحیه + Σ فاکتورها − Σ پرداخت‌ها from the start date; corrections never touch invoices or payments.
* «پوزهای X» (`PersonAccount`, with optional `pos_name`) are NOT main sources. Branch manager manages own branch at `/branch/<b>/pos-x/` (add, edit, deactivate, list); owner sees all at `/owner/pos-x/` and manages via each branch page. A deactivated «پوز X» is not offered for new cash-closing rows or new central payments; its history stays visible and an earlier report that already has it can still be edited. Never deleted.

Counterparties, supplier accounts and barat (owner requests 1405/09/22 and 1405/09/23; `apps/parties`; owner pages `/owner/parties/`, branch pages `/branch/<b>/suppliers/` and `/branch/<b>/barats/`):

* IDENTITY vs ACCOUNT: `Counterparty` = the person (one row). `PartyAccount` = one ledger: `location NULL` = CENTRAL account (central kitchen/warehouse supplier), `location = branch` = account WITH THAT BRANCH (branch supplier, e.g. تره‌بار). One identity may have a central account and several branch accounts; they are NEVER merged. Openings (`CounterpartyOpening`) and entries (`CounterpartyEntry`) belong to one account (`account` FK; `counterparty` kept as the identity). Data migration `parties/0004_*` gave every existing identity its central account and attached its openings, entries and «پوز X».
* مانده = افتتاحیه + Σ فاکتورها − Σ پرداخت‌ها = بدهی دُرین به تأمین‌کننده (>0 «دُرین به تأمین‌کننده بدهکار»، <0 «تأمین‌کننده به دُرین بدهکار»، 0 «تسویه»). No opening -> «ناقص — افتتاحیه ثبت نشده», never zero. ONE calculation: `apps/parties/services.py`.
* Payments of an account: CURRENT «اشخاص» rows of every «پوز X» linked to it (`PersonAccount.account`; read from the closing tables, never copied, so a closing edit never counts twice) + its PAYMENT entries + (central) barats paid from an expense. A manual PAYMENT entry (owner 1405/09/23) MUST name an active main source of the account's branch (`CounterpartyEntry.payment_source`); apps/finance deducts it from that source («پرداخت به تأمین‌کننده» column, never an operating expense), capped at the source's balance on its day and today. Central accounts take no manual payment (central has no source): only «پوز X» rows and barats. Invoices = INVOICE entries. Entries are corrected within the edit window (owner any time) with before/after audit, voided with a reason (shown as «باطل», not counted), never deleted. Openings are versioned. (Superseded in part 1405/09/23 by T-014a / D-033: a row pays the account stored ON THE ROW (`CashClosingPersonLine.account`), chosen «بابت حساب شعبه / مرکزی»; manual payments ARE branch expenses. See docs/DEVELOPER_GUIDE.md §4.) (Superseded 1405/09/22 by T-016a / D-034 extended: the source balance never blocks it; saved + warning.)
* «پوز X» form: the manager picks the ACCOUNT the POS pays into: a central supplier's central account or a supplier account of its own branch. A POS with history keeps its account. (Superseded in part 1405/09/23 by T-014/T-014a: POS rows are created automatically, one per supplier per branch; the POS account is only the DEFAULT, each row stores its own account.)
* BARAT (`Barat`, number B-00001): a branch pays a CENTRAL supplier directly. One real payment, two effects: (1) central -> supplier debt decreases = the «پوز X» row itself (source = that day's row of a POS linked to the supplier's central account) or the barat row (source = that day's recorded expense); (2) branch -> central debt decreases = the `CentralPayment` created with the barat (`Barat.central_payment`). Sources share the central-payment cap (locked transaction); closing/expense guards of apps/central apply. `client_token` makes a resubmitted form return the existing document. Only the description is corrected; voiding the barat voids its central payment (that payment cannot be voided alone). «پوز X» rows to central suppliers without a barat are listed as «بدون برات» (control only).
* [DECIDED] (T-014, owner 1405/09/23, D-032; implemented [DONE-REVIEW]) Closing the T-013 money-flow gaps, all three branches, shared code, no new formula:
  - (C) Every amount on a CENTRAL supplier's «پوز X» in a cash closing is ALWAYS a payment of the branch's debt to central. Saving the closing creates ONE automatic barat per (closing, POS) (`Barat.origin = closing`, `parties.services.sync_closing_barats`, called in `branch.services.save_closing`): supplier −Z (the row) and branch→central −Z (its central payment). Editing a row voids the automatic barat with its payment (kept, audited) and records a new one; removing the row voids it; it cannot be voided by hand. Only closings created after T-014 (`CashClosing.auto_barat`; historic closings False by migration `branch/0018_*`, never auto-converted; their rows stay in «بدون برات» for manual barats). Supersedes ««پوزهای X» rows reach central ONLY through a barat» for new closings.
  - (E) The «پوز X» of EVERY active central supplier exists in EVERY branch with a dashboard (data migration `parties/0009_*`; new / reactivated central accounts via `parties.services.sync_central_pos`). A branch may still deactivate one; it is not recreated. Note: Shahin's personal POS (قاسمی، حامدی، حیرانی، ارش، توکلی) are linked to central accounts since `parties/0004`, so they now appear in all branches and their rows also reduce the branch's debt to central — owner to confirm they are all central suppliers.
  - (G) One form «پرداخت به تأمین‌کننده مرکزی» in each source card (`/branch/<b>/sources/<pk>/central-supplier/`; supplier, amount, date, note): ONE save = expense from the source + barat from it (`Barat.origin = supplier_payment`, `parties.services.pay_central_supplier`), capped at the source's balance. Listed with the badge «تسویه مرکزی» and COUNTED in the branch's expenses (owner decision; checked: confirmed central invoices are NOT in any cost total, so no double cost) — exception to «a payment to central is a settlement, not an expense» (`branch.services.central_settlement_total` / `with_central_used` exclude only these). Voiding the barat voids its expense too. (Superseded 1405/09/22 by T-016a / D-034 extended: the source balance never blocks it; saved + warning.)
  - Access unchanged: central purchases from suppliers = owner only; the central manager cannot record them or pay; branch managers keep their rights. An identity created by mistake (no history) can still be deleted together with its unused «پوز X» rows (audited `person.delete`).
  - (Superseded in part 1405/09/23 by T-014a / D-033: a row pays the account CHOSEN on the row, not always central; the Shahin personal-POS note above is resolved: قاسمی، حامدی، حیرانی = central; ارش، توکلی see below.)

* [DECIDED] (T-014a, owner 1405/09/23, D-033; implemented [DONE-REVIEW]) Separate supplier accounts and per-payment choice, all three branches, shared code:
  - One supplier (identity) may have SEPARATE accounts: one with each branch and/or one with central; never merged; the owner manages which exist (owner-only, unchanged). Now: «قاسمی»، «حامدی»، «حیرانی» = central only; «آرش» = central + Shahin + Shahrara + Fatemi; «توکلی» = an own account with each branch (central account deactivated: it had no history; the owner may reactivate it). Data migration `parties/0010_*` (reversible): history stays on the account it was on (آرش: central), new accounts get a zero opening from 1405/09/01.
  - Each «اشخاص» row stores the account it pays (`CashClosingPersonLine.account`, `branch/0019_*` copied the POS's account onto every existing row: no balance change). In the cash closing and in the source-card form «پرداخت به تأمین‌کننده», a supplier with BOTH an own-branch and a central account gets the choice «بابت حساب شعبه» (default) / «بابت حساب مرکزی»; with one account there is no choice (`parties.services.resolve_account`). «بابت حساب شعبه» reduces only that branch's account with the supplier; «بابت حساب مرکزی» = the T-014 barat logic (branch→central and central→supplier).
  - One «پوز X» per supplier per branch, only where the supplier has an own account with the branch or a central account (`parties.services.sync_supplier_pos`, on opening/reactivating any account; default account = the branch's own one).
  - EVERY payment to a supplier is a branch expense in cost totals, once: «اشخاص» rows, payments on own-branch supplier accounts, barats from expenses (`branch.services.day_summary`: `supplier_pos`, `supplier_bank`; `central_settlement_total` keeps out only plain central payments without barat). Supersedes «پرداخت به تأمین‌کننده … never an operating expense» and «payment entries … never an operating expense» above. Sources and the supplier/central balances are unchanged by this rule.
    (Superseded in part 1405/09/24 by T-024 / D-039: an «اشخاص» row on a CENTRAL account in a cash closing only reduces the branch's debt to central (its automatic barat) and is NOT a branch expense; `supplier_payments_total` counts only rows on the branch's own accounts. A central-supplier payment entered as an Expense stays expense + debt reduction, once. [DONE-REVIEW])

* [DECIDED] (T-019, owner 1405/09/22, D-036; implemented [DONE-REVIEW]) Duplicate supplier identities are MERGED into one identity with per-branch accounts (T-014a model): «آقای آرش» (Fatemi) → the same person as «آقای ارش», now shown with the clean name «آقای آرش»; «آقای توکلی فاطمی» → «آقای توکلی». Each duplicate account's history goes ONLY to the main identity's account with the SAME branch; duplicates are deactivated (never deleted) and renamed «… (ادغام‌شده در …)»; every step is in the AuditLog (`counterparty.merge`, `counterparty.update` → «سابقه‌ی نام»). Reversible data migration `parties/0012_*`. Future duplicates: no automatic merge; report and ask the owner.
* (T-006, owner 1405/09/22, D-024) Balances: the branch manager sees the balance of its own branch's accounts on «تأمین‌کنندگان» and the account page (as before; never central or other branches: 404). The owner sees the balance of EVERY account (central + all branches) on `/owner/parties/balances/` with a filter (all / central / one branch); no sum across accounts. A balance is corrected ONLY by a new version of the account's opening (owner, reason required, earlier version kept, audited `counterparty_opening.update`); computed balances are never overwritten and the formula is unchanged.
* (T-005, owner 1405/09/22, D-023) Opening an account, activating/deactivating it and its opening balance are OWNER ONLY for EVERY account, central or branch (views AND services; branch manager: 403 on `/branch/<b>/suppliers/new/`, `…/opening/`, `…/toggle/`, buttons hidden; a central account via a branch URL stays 404). Identity delete was already owner-only. Managers keep recording invoices/payments (and barats) on existing accounts as before. The owner's «طرف حساب جدید» form on a branch page has a REQUIRED choice «طرف حساب مرکزی» (= central account, `location NULL`) / «طرف حساب خود شعبه» (= account with that branch) — the existing account kind, no new field (`parties.services.open_account_from_branch`). This supersedes «branch manager … open account, opening» in the ACCESS line below.
* (T-006a, owner, D-025) The owner's «طرف‌حساب جدید» form on the OWNER page (`/owner/parties/new/`) has the same REQUIRED choice «طرف حساب مرکزی» / «طرف حساب خود شعبه» (+ the branch, required for «خود شعبه»); the old checkbox «تأمین‌کننده‌ی مرکزی است» is gone (`parties.services.create_counterparty(scope, location)`). Existing records unchanged. Also confirmed with no change: closing-edit reason stays optional; backfill scope and dates 1405/09/01–1405/09/27; a manager-edited exit returns to review.
* (T-010, owner 1405/09/23, D-026) The owner edits ANY counterparty, central or branch: name (`parties.services.update_counterparty`, reason required, audited; earlier names shown as «سابقه‌ی نام» from the audit log, `name_history`) and opening balance only via the versioned opening. Branch managers unchanged.
* ACCESS (views AND services): owner = every identity, central and branch account, combined view per identity (Σ branch balances, central separate) and every barat. Branch manager = only its own branch's supplier accounts (open account, opening, invoice, payment, ledger, balance) and its own barats (create/void within the edit window); a central account through a branch URL = 404, owner pages = 403; no central-supplier balance or history is shown to it. Central manager: nothing.
* Branch -> central debt stays `apps/central` (invoices +, payments and barats −, opening). `CentralInvoice.origin` (manual / transfer) + `central.services.record_transfer_invoice` (owner only, idempotent per branch + transfer number) is the entry point for FUTURE warehouse transfers (حواله). No warehouse/transfer module exists; nothing creates such invoices automatically.
* Still open: a central-office money source (so central can pay its suppliers directly); the warehouse/stock module.

Files (owner request 1405/09/21; `apps/files`):

* Branch manager uploads photos/invoices/documents (jpg, png, webp, heic, pdf, doc(x), xls(x), txt; ≤ `DORIN_UPLOAD_MAX_MB`, default 10 MB; extension + first-bytes check). Stored only on DORIN's server in `MEDIA_ROOT` (`data/<env>/uploads`, git-ignored) under random names; NO public media URL — every download goes through an access-checked view.
* Each file records branch, uploader and time, and may be linked to an expense, cash closing, central invoice or central payment of the same branch. Owner sees all branches' files at `/owner/files/`. Files are voided, never deleted.
* (T-009, owner 1405/09/23) Messages to the owner (`files.BranchMessage`): the branch's own manager sends a text (required, ≤ 2000) with an optional file of the same branch from the box «پیام به مالک» on tab «ارسال عکس و فایل», and sees only its own branch's messages and the owner's replies. Owner page `/owner/messages/` «پیام‌های شعب»: all branches, newest first, branch filter, mark read, reply (a later reply replaces it; before/after audited); unread count in the owner menu. Audit `message.create/read/reply`. Never deleted. Other branch → 404; central manager no access. Voice messages: later (after HTTPS), as a new nullable audio field + kind "audio". (Changed 1405/09/28 (2026-12-19), D-078 / T-063: the box «پیام به مالک» is removed from the branch page; stored messages and the owner page stay.) (Superseded 1405/10/05 (2026-12-26), D-111 / T-093c: new messages between people; the old ones stay, look only.)

Personnel «پرسنل» (owner decision 1405/09/23, T-011, D-028; `apps/personnel`) — [DECIDED], implemented [DONE-REVIEW]:

* 6th tab «پرسنل» on EVERY branch dashboard (shared `branch_tab_items`; one template, one service). Branch manager = own branch only (other branch 404); owner = every branch; central manager = no access.
* `Employee` (branch-scoped): first/last name, national ID (10 digits + official checksum), address, relative's phone, own phone, bank card (16 digits), Sheba (IR + 24 digits), hire date (Jalali), monthly salary (integer rial). ALL required; the form refuses to save otherwise. Never deleted: «غیرفعال‌سازی» with date + reason. Create/edit/deactivate audited. Active employees of one branch have distinct full names.
* Lists mask card / Sheba / national ID (last 4 only); full values only on the employee's detail/edit page.
* Expenses: «مساعده {نام}» / «تسویه حقوق {نام}» are suggested in the expense description for each ACTIVE employee of THAT branch only; an expense saved with exactly such a description is linked to the employee (`Expense.employee`, `employee_kind`) and appears in the employee's month. Same source deduction and owner review as any expense. Employee-linked expenses are excluded from the SHARED expense-description suggestions (names never reach another branch) — owner-approved exception to «person names are not suggested».
* Attendance per employee per Jalali month: off days used (required 2), optional leave used (allowance 2), unexcused absence days. Entered/edited by the manager within THE ONE edit-window rule (a month is editable while its last non-future day is in the window).
* Monthly salary — DISPLAY ONLY, nothing posted (`personnel.services.month_salary`):

      روزانه      = حقوق ماهانه ÷ ۳۰   (integer rial, rounded down) (Superseded 1405/09/26 (2026-12-17) by T-048 / D-057: real Jalali month lengths, روزانه = حقوق ÷ روزهای همان ماه.)
      قابل پرداخت = پایه + max(2 − مرخصی اختیاری, 0) × روزانه − غیبت × روزانه − Σ مساعده‌های ماه
      پرداخت‌شده  = Σ تسویه حقوق ماه ;  مانده = قابل پرداخت − پرداخت‌شده

  پایه = حقوق ماهانه; first month (hired after the 1st) = روزانه × days from hire date to month end (≤ salary). (Superseded 1405/09/23 by T-011a / D-029 below: 30 pay days per month, pro-rated off/leave allowance, salary month for settlements.) Advances/settlements by the Jalali month of the expense date, void excluded. No attendance → «ناقص», never zero. Off days ≠ 2 → warning only. Open questions: docs/tasks/T-011-personnel-tab.md §9.

* [DECIDED] (T-011a, owner 1405/09/23, D-029; implemented [DONE-REVIEW]) Salary rules refinement — supersedes the T-011 salary lines above where they differ:
  - Employment periods (`personnel.EmploymentPeriod`): pay only for days inside a period. Pay days in a Jalali month = from max(period start, 1st) to min(last working day, month end), inclusive, every month counted as 30 pay days (day 31 = day 30; month end = day 30). روزانه = حقوق ÷ ۳۰ (rounded down). پایه = روزهای کارکرد × روزانه (a full month of 30 days = the monthly salary itself). (Superseded 1405/09/26 (2026-12-17) by T-048 / D-057: real Jalali month lengths, روزانه = حقوق ÷ روزهای همان ماه.)
  - سهم off = سهم مرخصی اختیاری = ⌊روزهای کارکرد ÷ ۱۵⌋ (30 → 2, 15–29 → 1, <15 → 0). (Superseded 1405/09/26 (2026-12-17) by T-047 / D-056: grace rule <11 → 0, 11–25 → 1, 26+ → 2.) پاداش مرخصی = max(0, سهم مرخصی − مرخصی استفاده‌شده) × روزانه. Warning (not block) if off used ≠ سهم off.
  - قابل پرداخت = پایه + پاداش مرخصی − غیبت × روزانه − مساعده‌های همان ماه (by payment date).
  - «تسویه حقوق»: the manager picks the SALARY MONTH when saving (`Expense.salary_jyear/salary_jmonth`; default = previous Jalali month; never after the payment's month); it counts under that month. Advances stay in the month they are paid. Settlements saved before T-011a count in the month of their date.
  - Due date = 10th of the next Jalali month; «سررسید گذشته» when the month is not fully paid after it.
  - «ترک کار» (resignation; plain «غیرفعال‌سازی» stays for data errors): last working day (+ optional reason) ends the period; inactive from the next day; final settlement shown = final month by the rules above − all unsettled advances (negative balances of earlier months of the period + advances paid in months after the final month); never posted; audited (`employee.resign`); owner sees it on the branch tab and on `/owner/personnel/` «پرسنل شعب».
  - Reactivation (owner or branch manager): a NEW period from a new start date after the last period; earlier periods and history unchanged; audited (`employee.reactivate`).
  - Open interpretation points: docs/tasks/T-011-personnel-tab.md §12.

* [DECIDED] (T-011b, owner 1405/09/23, D-031; implemented [DONE-REVIEW]) Foreign-national employees «اتباع» — refines «ALL required» above. Required field «تابعیت» (`Employee.nationality`): ایرانی (default) / اتباع, same shared form/service for all three branches.
  - ایرانی: unchanged (national ID 10 digits + checksum, card, Sheba, phones, address — every field required).
  - اتباع: required only first name, last name, hire date, monthly salary (branch from the URL). National ID not asked (stored empty). Optional: document type (کارت آمایش / گذرنامه / کد فراگیر / سایر), document number, country, phone, relative's phone, address, card, Sheba; a missing optional field never blocks saving; an ENTERED value must have the right format (same card/Sheba/phone rules; document number = Latin letters/digits). Lists show a soft «اطلاعات ناقص» badge on incomplete اتباع records (`Employee.missing_info`).
  - Masking (lists show the last 4 of national ID / document number, card, Sheba) and audit (snapshot incl. nationality and document fields) as before. Existing employees = ایرانی by migration `personnel/0004_*` (no data change). Salary, attendance and expense link do not depend on nationality.

(Superseded 1405/10/02 (2026-12-23) by D-102 / T-087: no owner approval of expenses; the marker stays as «بررسی‌نشده».) Owner oversight of expenses (owner request 1405/09/21; `apps/branch/review.py`, models ExpenseReview + StandingApproval, owner pages `/owner/expense-reviews/`): a CONTROL AND NOTIFICATION layer only. Recording an expense never waits for the owner and is never blocked, changed, voided or left out of any total by a decision; no calculation (expenses, sources, central account) reads it. A branch manager's expense is «در انتظار بررسی مالک» unless its description (normalised, PER BRANCH) has an active standing approval; the first one of a description in a branch is marked «اولین ثبت». Owner decisions per expense: تأیید / عدم تأیید / «فعلاً مورد تأیید هست» (the last creates a per-branch standing approval: pending ones of that description are covered, later ones are not sent). Revoking a standing approval (kept, with reason) sends later ones for review again. Changing an expense's description resets its review; changing only the amount keeps it. Owner-recorded expenses need no review. Every decision is in the AuditLog.

Public website content (owner request 1405/09/21; `apps/website`, owner pages `/owner/website/`):

* Site source (redesigned) lives in `src/website/` (copied from `website-source/dorin-site-release.zip`, which stays untouched; a clean extraction for reference is in `website-work/original/`). Redesign = extra layer `assets/css/enhance.css` + `assets/js/enhance.js`; «ورود کارکنان» → https://app.khanekababdorin.ir is in every page's menu right under «ثبت نظرات».
* ONE content source: `SiteDraft` (working copy, never public) → owner preview `/owner/website/preview/` → «انتشار در سایت» only with explicit confirmation → immutable `SiteRelease` → `export_release()` writes a complete static site + zip to `WEBSITE_EXPORT_DIR/releases/<n>/`. Discard draft resets it to the latest release. Everything is owner-only (views + services) and audited (`website.*`).
* Managed: menu item names/descriptions/prices (rial), VIP packs, branch details and hours (the site's `data/*.json`), plain page texts (headings/paragraphs in `<main>`/footer, baked into the HTML, escaped), page images and food/pack images (uploaded jpg/png/webp library). Text/image overrides apply only while the source still has the original text/src (otherwise «قدیمی», blocked from publishing).
* Host-only files are NEVER in `src/website` or in a release package: `submit.php` (reviews form), `inbox.php` (review inbox, holds a password hash), `track.php` (visit counter), `.htaccess`, and the messages folder `dorin-messages/` outside the web root (`HOST_ONLY_PATTERNS`). They stay on the host; when uploading a package, copy files over the existing ones and delete nothing. `website-source/` and `website-work/` are git-ignored.
* [DONE-REVIEW] (owner 1405/10/10 (2026-12-31), D-125, T-108) EVERY visible text, photo, caption and photo description is editable, also directly on the draft of the site; exceptions with reasons are listed in `website/tests_t108_all.py`. The export = the CURRENT site source + the owner's values (matched by id; prices by label): a newer change of the source is never undone and an owner value without a place is shown, never dropped silently. (Superseded: «blocked from publishing» for old overrides above — they are listed and left out.) One value has one place: branch name / address / phone / hours, dish and page names change everywhere, also in the search data. Link targets, form field names and values never change.
* NOT done (needs owner decision): putting a release on the live host. Nothing is uploaded by the app. `manage.py export_website --out <dir>` writes the latest release locally.

Brand and design (owner decision 1405/09/23 (2026-12-14), T-022) — [DECIDED], binding for EVERY design (public website, management app, print, future pages):

* Official brand colours: (1) DARK RUBY CRIMSON — deeper and more ruby than it looks in photos; (2) the GOLD of the «خانه کباب دُرین» logo lettering (`src/website/assets/img/name-gold.png`; measured average ≈ #D8B16F, shadow ≈ #B07D3E, highlight ≈ #F2D899). Ruby values used in the T-022 v4 preview (picked by Claude Code, owner to confirm exact values): page #3B0617, panels #4E0A1F, bands #6A0E2A, highlight #86163A. Bone/cream (≈ #F3ECDD) is for text on ruby and light surfaces, not a brand colour.
* (Superseded 1405/09/26 (2026-12-17), D-059: background = v1 gold lattice, boteh removed.) Background ornament (owner 1405/09/23, latest): a faint tone-on-tone boteh jegheh field recreated (self-drawn SVG, not a copy) from the background of the Nastaliq logo photo `docs/brand/originals/logo-nastaliq-photo.jpeg`: large slender paisleys with beaded border, inner lace and floral spray, lighter ruby on dark ruby, very low opacity, never reducing text readability. (Superseded the same day, in order: a first boteh jegheh, an eslimi, and the v1 gold diamond lattice.) Other reference: packaging photo `docs/brand/originals/packaging-boteh-jegheh.jpeg`.
* Wordmark: the gold Nastaliq «خانه کباب دُرین» extracted from that photo as a transparent PNG, `src/website/assets/img/logo-nastaliq.png` (centred in the header of every page). Brand originals are kept in `docs/brand/originals/` and never deleted; that folder is git-ignored (local only, owner 1405/09/23) and included in `scripts/backup.ps1` as `brand-originals.zip`.
* [DONE-REVIEW] (T-022, owner approved design v4 on 1405/09/23) Applied to the public website source `src/website` (not yet on the live host): ONE theme layer `assets/css/theme.css` (brand palette, `assets/img/pattern-boteh.svg` background (Superseded 1405/09/26, D-059: v1 gold lattice), header with centred wordmark, buttons, footer, phone bar; inner pages keep their content on bone «paper» panels) on top of the untouched `styles.css`/`enhance.css`; new home page `index.html` + `assets/js/home.js` (3D «پرطرفدارها» carousel still filled from `data/menu.json` by `app.js`, so the owner panel keeps managing it). Phone links use `tel:+98…` (`app.js` `telNo`). The home headline (three lines, `<br>`) is no longer a plain-text slot in the owner panel's «متن صفحه‌ها». The `src/website/_preview/` variants were deleted.

Smart autocomplete (owner request 1405/09/21; standing rule for every new form): ONE shared component. Server: `apps/core/suggest.py` (REGISTRY of field keys -> saved model fields) served by `/branch/<b>/suggest/<key>/` (branch_access write: only that branch) and `/owner/suggest/<key>/` (owner only). Browser: any input/textarea with `data-suggest="<key>"` (and `data-suggest-scope="owner"` for owner keys) gets suggestions from `static/js/app.js`. (1405/09/22) Branch-key suggestions are SHARED by all three branches (a text saved in any branch is suggested in every branch; `SuggestField.shared`); only `receivable.customer_name` (personal data) stays per branch. The endpoint still requires write access to the branch in the URL. Suggestions come only from saved, non-void records (never from typing), Persian-normalised for matching (ي/ی، ك/ک، ZWNJ، digits), ranked starts-with > most used > most recent, max 8. Free text is never blocked (Enter picks only a highlighted suggestion). A new repeated text field = one REGISTRY entry + the `data-suggest` attribute. Unique/personal fields (username, phone, invoice number, person names) are not suggested.

Accounts (1405/09/21): every signed-in role changes ITS OWN password at `/accounts/password/` (current password required, PBKDF2 hash, audit entry without the password, limited wrong attempts). Owner-only reset of other users is unchanged. «به نام خدا» is shown at the top of every signed-in page.

Future requirement (NOT to be implemented until approved):

* Branch growth competition: every branch manager may see each branch's growth percentage compared with that branch's own past performance, never other branches' actual amounts or confidential data.

Website and domains:

* The public website stays at https://khanekababdorin.ir (static site on Plesk shared hosting, DNS at Radcom). It is separate from the management app.
  (Superseded in direction 1405/09/22: the public site will move to the VPS — D-022 [DECIDED]; plan [PROPOSED]: docs/tasks/T-003-approved-plan.md. Until cutover it stays on Plesk.)
* The management app will be at https://app.khanekababdorin.ir on a separate VPS (not created yet). The public site will get a «ورود کارکنان» link to it.
  (Superseded in part 1405/09/21: a VPS has been acquired; the app is NOT deployed and app.khanekababdorin.ir is not set up. Details and status: docs/architecture/deployment-and-security.md §6–7.)
* Do not modify the live website, DNS or hosting without explicit approval. Details: `docs/architecture/deployment-and-security.md`.

UI redesign v2 (owner 1405/09/24 (2026-12-15), T-027, D-042) — [DECIDED], NOT built:

* New branch menu (6), central-manager page and owner menu, mandatory expense category, two-way linked entries, every page with a big Jalali date: docs/architecture/ui-redesign-v2.md. All money formulas above stay unchanged; only the UI changes; old pages hidden, no data deleted.
* Supersedes in part «It shows NO balance or debt (owner correction)» of T-012 / D-030 above: the central manager MAY see each branch's debt to central (on «حساب با مرکزی»). Effective when built.
* Open interpretation points (edit window vs «every field every day editable», «no alerts», card names GF/BH/AH, missing `docs/forms/*.jpg`): ui-redesign-v2.md §6.
  (Superseded 1405/09/24 (2026-12-15): answered by the owner, D-043 — see below and ui-redesign-v2.md §9.)

Owner answers and cash report page (1405/09/24 (2026-12-15), T-028, D-043):

* Cards: AH = «منبع نقدی» (cash), BH = «واریزی BH», GF = «پوز GF». [DECIDED]
* Managers may edit ANY past day; controlled by a «محدودیت» switch in owner settings, ON (allowed) during the pilot.
  [DECIDED] (switch: T-034; until then the pilot rule D-040 / `PILOT_SOFT_RULES` already allows it; owner always).
* «No alerts» = no notification to the owner only. Existing warnings and the double-count locks stay. [DECIDED]
* Shahin: «سایر موارد» hidden (deactivated, history kept and counted); «منبع نقدی» active with its cash-report row.
  Fatemi «انتقال تنخواه» stays a cash-report row (own card page in T-029). [DONE-REVIEW] (migration branch/0021)
* «گزارش صندوق» (branch menu item 1; owner: «گزارش صندوق» → branch): one box like docs/forms/cash.jpg, rows = sources,
  «پوز X», وجه مانده, پرداختی وجه مانده, فیش مرجوعی, کل صندوق, بعد از مرجوعی, کل فیش, کسر و اضافه; columns ناهار / شام /
  جمع (T-024 cumulative rule unchanged); no cold storage; every row its own edit; «ثبت نهایی» display only, NO lock;
  edit log who/when/what; past days below (کل صندوق + کسر/اضافه of «جمع»); cash-report entry only on this page.
  No money formula changed. [DONE-REVIEW] (T-028)
* (T-029, owner 1405/09/24, D-044) «کارت‌ها»: one page per card (main source); entry forms on top (expense with a
  MANDATORY category — free text, suggested; supplier payment; exit), the day's entries listed in the box with edit,
  summary below: مجموع خرج‌کرد, موجودی واقعی دیشب (else the system's computed balance of last night), ورودی from the
  cash report (POS report / deposits / cash), موجودی حقیقی = پایه + ورودی − خرج‌کرد, موجودی واقعی, کسر/اضافه. Read only
  (`finance.services.card_day`); no figure stored. Labels: one source, «پوز X» in the cash report, «کارت X» in cards.
* (T-029, D-044) Payment of the branch's debt to central can be recorded on «حساب با مرکزی» directly. «هزینه از کارت»
  creates the card expense (category «پرداخت به مرکزی») and the payment as ONE document (`CentralPayment.auto_expense`):
  card −amount once, debt −amount once; editing / voiding either side changes both. «پوز طرف‌حساب» writes the
  counterparty's «پوز X» row «بابت حساب مرکزی» into that day's cash report (into «کل شیفت» when it exists); the automatic
  barat is the payment. Double-use guards stay blocking. A direct payment never creates a «کل شیفت» (it would cover
  the day's real shift reports). On a day without a report in the chosen column (ناهار / شام) a report is created
  with every amount empty = 0 and this row only [نیازمند تأیید مالک: the day then looks entered, not «ناقص»].
* (T-029, D-044) Counterparty delete (supersedes «delete only at balance 0», ui-redesign-v2 §4 / §6.6): the OWNER may
  always delete a counterparty. The page lists every linked record first; on confirm (reason + name typed again) the
  counterparty, its accounts, openings, invoices, payments, barats with their central payments and the card expense of a
  «پرداخت به تأمین‌کننده‌ی مرکزی» are HARD-deleted (exception to «records are never deleted», owner decision); one audit
  entry `counterparty.hard_delete` keeps the full before-snapshot; cash-report «پوز X» rows stay (link removed, «پوز X»
  deactivated); balances are recomputed on read. [DONE-REVIEW] (T-029)
* [DECIDED] (owner 1405/09/25 (2026-12-16), D-045, T-035) LOGIN LOCKOUT: 5 wrong passwords for one username from one
  IP → that username+IP is locked for 15 minutes (Persian message with the minutes left); the owner/user can still sign
  in from another device or network; spraying many usernames from one IP (20 failures) locks that IP. Every locked try
  is in the audit log (`auth.login_locked`). Implemented [DONE-REVIEW] — `accounts.services.login_lock_minutes_left`.
* [DECIDED] (owner 1405/09/25 (2026-12-16), D-046, T-036) (a) «گزارش صندوق»: counterparty POS rows in two groups
  «پوز طرف‌حساب شعبه» / «پوز طرف‌حساب مرکزی» (by the account the row pays); only rows with an amount or added with the
  group's searchable picker are listed, each editable / removable (removal = amount emptied, saved with «ذخیره»; rows
  superseded, never deleted). Display only, accounting unchanged. (b) EVERY partner exit shows «در انتظار تأیید» until
  the owner decides — also an owner-recorded one (supersedes T-005 «ثبت مالک بدون نیاز به بررسی» for NEW exits; older
  ones keep their status); control only, saving never waits. (c) Likely duplicate expense = same branch + date +
  payment source + amount, by ANY user (owner or manager): a Persian warning lists the existing row(s) and who saved
  them, «باز هم ثبت شود» saves anyway; never blocks. The recorder's name is shown on each expense row. (d) Cards pages:
  saved rows on one line (title + amount + small ✎); details on the edit page. Implemented [DONE-REVIEW] —
  `branch.services.likely_duplicate_expenses`, `finance.services.on_exit_saved`, `branch.cash.cash_grid` (groups).
* [DECIDED] (owner 1405/09/25 (2026-12-16), D-047, T-037) (a) **کسر و اضافه = کل صندوق − کل فیش** (positive «اضافه»,
  negative «کسری»); «فیش مرجوعی» is NOT taken out in this figure. (Superseded 1405/09/25: «کسر و اضافه = صندوق بعد از
  مرجوعی − کل فیش».) «صندوق بعد از مرجوعی» and sales are unchanged. Computed on read: past days show the new figure.
  (b) Cash report: ناهار / شام / جمع columns fixed; ناهار + شام = جمع — any two are entered, the third is calculated;
  all three typed = refused. «وجه مانده» / «پرداختی وجه مانده» are rows of the table with «+». (c) Expense category
  optional for now (supersedes the T-029 mandatory category, D-044 (1)). (d) **For now the owner and the branch's
  manager may HARD-delete an expense** (exception to «records are never deleted», like D-044) after a confirm page;
  its linked central payments («پرداخت به مرکزی») and supplier barats are deleted with it; one audit entry
  `expense.hard_delete` keeps the full before-snapshot; balances follow on read. Implemented [DONE-REVIEW] —
  `branch.services.compute_totals`, `branch.cash.save_cash_grid`, `branch.services.hard_delete_expense`.
* [DECIDED] (owner 1405/09/25 (2026-12-16), D-048, T-038) (a) **Expense hard delete: a branch manager may delete only an
  expense dated TODAY or YESTERDAY (Asia/Tehran); the owner may delete any date.** The 🗑 is hidden for managers on
  older rows and the server refuses it (blocking, also during the D-040 pilot — a permanent delete is not a warning).
  (Refines D-047(d): «owner and the branch's manager may hard-delete an expense».) (b) Shift table: when ناهار, شام and
  جمع are all entered and ناهار + شام = جمع (every field and «پوز X» row), the form is accepted and saved (the matching
  shift is stored once, as جمع − the other shift, so nothing is counted twice); an error only when they do not match.
  (Supersedes D-047(b) «all three typed = refused».) (c) **«برات» is removed from the UI** (branch and owner pages,
  buttons, labels, messages). The accounting stays: a payment to a central supplier recorded in a cash report («پوز X»
  of a central supplier) or with «بابت حساب مرکزی» on a card still lowers the branch's debt to central AND central's
  debt to that supplier, automatically, once. Shown as «تسویه مرکزی» where a label is needed. Implemented
  [DONE-REVIEW] — `branch.services.can_hard_delete_expense`, `branch.cash._three_columns_match`,
  `parties.services.sync_closing_barats` / `pay_supplier` (unchanged).
* [DECIDED] (owner 1405/09/25 (2026-12-16), D-049, T-039) (a) **Staff payments from either side**: «مساعده» and
  «تسویه حقوق» are recorded from the 4th tab «پرسنل» of the cards page or from the person's page (person, amount,
  paying card / cash; a settlement also its salary month, default the previous month, T-011a). Both create ONE record:
  an expense «مساعده {نام}» / «تسویه حقوق {نام}» on the chosen source, linked to the person — it lowers that source's
  balance and the person's salary account, counted ONCE. The salary rules of T-011 / T-011a are unchanged. (b) A person
  who left («ترک کار») can be picked ONLY for «تسویه حقوق», whose salary month is always the final month (it lowers the
  final settlement); a person deactivated by mistake is not offered. (c) Paying more than the remaining salary is
  saved with a Persian warning, never blocked. (d) **App version**: `src/server/VERSION` (starts at 1.0, pilot), shown
  small in the footer as «نسخه ۱.۰ آزمایشی»; «آزمایشی» is removed only with the owner's approval; the version is
  raised ONLY when the owner deploys to the server (not per task), with a `docs/CHANGELOG.md` section and a git tag
  (`vX.Y-pilot`). Implemented [DONE-REVIEW] — `personnel.services.record_staff_payment`, `apps.core.version`.
* [DECIDED] (owner 1405/09/25 (2026-12-16), D-050, T-040, pilot = minimal restrictions) (a) **Future dates (whole
  app): only the OWNER may record or edit anything dated after today** (Asia/Tehran) — saved, with at most a small
  warning. Branch managers and the central manager are refused, on the server too, also during the D-040 pilot.
  (Supersedes T-039's refusal of future-dated staff payments for the owner, and the «تاریخ آینده مجاز نیست» blocks
  for the owner on the cards / cash pages; older wording «future dates stay forbidden» for managers stays true.)
  (b) **«پرداختی وجه مانده» without an earlier «وجه مانده»**: saved, with a small warning. The payment is carried by a
  «طلب قبلی» of exactly that amount (marked automatic, never listed as an open debt); the accounting effect is the
  same as any «پرداختی وجه مانده» (the report's figure grows, no «وجه مانده» is created). Paying more than an existing
  debt's remainder = warning only (was a pilot soft rule). All three branches. Implemented [DONE-REVIEW] —
  `branch.services.future_allowed` / `check_future_day`, `branch.services.save_closing` (payments).

* [DECIDED] (owner 1405/09/25 (2026-12-16), D-051, T-042) (a) **Monthly salary cycle.** Each person's month is computed
  by the T-011 / T-011a rules minus that month's advances; the remaining is shown in the person's window (manager and
  owner) and is settled in the NEXT month, by the 10th. A month is **settled** when a «تسویه حقوق کامل» is recorded for
  it or its remaining is ≤ 0. While LAST month is not settled, any payment in the new month (also one picked as
  «مساعده») is NOT an advance: it is saved as «تسویه حقوق» of last month. When it is larger than last month's
  remaining it is **split into two records** on the same card / cash: «تسویه حقوق» of exactly last month's remaining +
  «مساعده» of this month for the rest (same `staff_split` token, both shown and linked in the person's window, the
  source goes down once by the paid amount). Only after last month is settled do payments count as advances of the
  current month. A partial «تسویه حقوق» above its month's remaining is split the same way. (Supersedes T-011a «advances
  stay in the month they are paid» for this case.) On the plain expense form a typed «مساعده {نام}» is moved to last
  month the same way (one record there; a part above the remaining is only warned).
  (b) **Three payment types** (person's window and the cards «پرسنل» tab): «مساعده»، «تسویه حقوق» (partial settlement
  of a closed month)، «تسویه حقوق کامل» (pays the whole remaining of that month — amount computed, not typed — and
  marks it settled; refused when nothing is left or it is already «کامل»). Each record = one expense of the chosen
  source, linked to the person (D-049 unchanged). A person who left: «تسویه حقوق» / «تسویه حقوق کامل» of the final
  month only.
  (c) **Advance leaving less than 5 days' pay** of the person's computed month salary with the company: **warning only
  during the pilot; after the pilot it becomes a HARD BLOCK** [DECIDED, switch when the pilot ends].
  (d) **Attendance**: no attendance machine — a month without any آف / مرخصی / غیبت entry counts as a **full month
  worked with no leave and no absence** (managers enter only exceptions; never «ناقص» any more). **Half-day «آف» and
  «مرخصی»**: 0.5 day everywhere (allowance, bonus, deduction); money of a half day = ⌊روزانه ÷ ۲⌋ per half.
  **«آف» never changes the pay** (warning only above the allowance). **«مرخصی» has no monthly cap**: leave above the
  allowance (2 days in a full month; pro-rated ⌊روزهای کارکرد ÷ ۱۵⌋ in a partial month, T-011a — (Superseded 1405/09/26 (2026-12-17) by D-056: grace rule `leave_allowance`)) is **deducted day for
  day** (half day = half a day's pay); the unused-leave bonus of T-011 / T-011a stays (half day = 0.5). «غیبت» deducted
  as before. (Supersedes T-011 «optional leave allowance 2 / سقف ۲» and «no attendance → ناقص».)
      قابل پرداخت = پایه + max(سهم مرخصی − مرخصی، ۰) × روزانه − max(مرخصی − سهم مرخصی، ۰) × روزانه − غیبت × روزانه − مساعده‌های ماه
  (e) **Pilot: everything shown is editable and deletable right there** by the owner and the branch's manager (own
  branch, any past day; future dates = owner only, D-050). Delete = void / deactivate with the history kept (records
  are never erased), except expenses, which keep the D-047 hard delete; the D-048 «manager: only today / yesterday»
  limit is lifted while `PILOT_SOFT_RULES` is on. Every edit / delete is audited (before / after) and balances follow on
  read. Not opened to managers: counterparties and their entries (owner-only accounts), central invoices / returns
  recorded by the central side (two-sided confirmation), owner overrides of calculated cash figures, users, passwords
  and the audit log. (Refines D-048(a) during the pilot.)
  (f) Every central invoice awaiting confirmation shows its **branch** (owner dashboard list, central manager's pages,
  the branch's central page). (g) Version label «نسخه ۱.۱ آزمایشی» (D-049 version rule; tag `v1.1-pilot`). All three
  branches. Implemented [DONE-REVIEW] — `personnel.services.plan_staff_payment` / `record_staff_payment` /
  `month_salary`, `owner.record_edit.can_edit_record`, `branch.services.can_hard_delete_expense`,
  `central.services.pending_invoices`.

* [DECIDED] (owner 1405/09/25 (2026-12-16), D-052, T-043) (a) **Pilot relaxations list**: every permission, limit or
  check relaxed for the pilot is listed in `docs/PILOT_RELAXATIONS.md` «موارد پایلوت» (what, since, code, proposal after
  the pilot, switch). After the pilot each one is restricted again ONLY with the owner's approval; a task that relaxes
  something adds its row in the same commit. Proposed by the owner for later [PROPOSED]: login sessions at most 30 days
  and an owner button «خروج از همه‌ی دستگاه‌ها». (b) **The owner's ✎ on a central payment keeps the same double-use
  protection as creating one**: all live payments of one «پوز X» row may not exceed that person's rows «بابت حساب
  مرکزی» in the report (rows on the branch's own account never count), all live payments from one expense may not exceed
  the expense (a payment that created its own expense follows it), and the payment stays on its source's day. Blocking, also for
  the owner (D-040 kept guard). Implemented [DONE-REVIEW] — `central.services.check_payment_caps` (called by
  `owner.record_edit.save_edit`).
* [DECIDED] (owner 1405/09/26 (2026-12-17), D-056, T-047; implemented [DONE-REVIEW]) (a) **Off AND leave allowance =
  grace rule** (each, per month, all three branches): روزهای کارکرد **کمتر از ۱۱ → ۰**، **۱۱ تا ۲۵ → ۱ روز**، **۲۶ و
  بیشتر → ۲ روز**. Half days count 0.5 (10.5 → 0, 25.5 → 1). Replaces ⌊روزهای کارکرد ÷ ۱۵⌋ of T-011a; the rest of D-051
  (bonus for unused leave, leave above the allowance deducted day for day, off never changes the pay) is unchanged.
  THE ONE function: `personnel.services.leave_allowance`. (b) **Half-day hire / «ترک کار» dates**: the start date
  (hire, reactivation) and the last day («ترک کار») each carry a half: «صبح» (first half) or «بعدازظهر» (second half).
  Start «بعدازظهر» and end «صبح» make that date count **0.5 day in all pay math** (روزهای کارکرد → پایه، سهم آف/مرخصی،
  تسویه‌ی نهایی); start «صبح» / end «بعدازظهر» = the whole day (default; existing records unchanged). Shown with that
  wording, e.g. «از بعدازظهر ۵ دی ۱۴۰۵ تا صبح ۱۲ دی ۱۴۰۵». پایه of a partial month = روزهای کارکرد × روزانه with each
  half day = ⌊روزانه ÷ ۲⌋ (`half_day_pay`, rounded down once). A return «بعدازظهر» on the same date the person left
  «صبح» is allowed. Functions: `personnel.services.worked_days` (fields `EmploymentPeriod.start_half / end_half`,
  `Employee.hire_half`, migration personnel/0006, additive). (c) UI pattern (no money effect): lists = one large row
  per item with only the name, tapping opens the item's window; in the window the main actions first, details below;
  a choice of 2–3 options = tap-to-select buttons. Owner dashboard: the review items (expenses, partner exits,
  central invoices waiting) in one collapsed item at the bottom of the page.
* [DECIDED] (owner 1405/09/26 (2026-12-17), D-057, T-048; implemented [DONE-REVIEW]) **Real Jalali month lengths for
  pay** (all three branches; replaces «every month = 30 pay days, روزانه = حقوق ÷ ۳۰» of T-011a / D-029): months 1–6 =
  31 days, 7–11 = 30, Esfand 29 (30 in a leap year). (a) A **full month always pays the fixed monthly salary**.
  (b) **روزانه = حقوق ماهانه ÷ روزهای همان ماه** (integer rial, rounded down), used for partial months, half days
  (⌊روزانه ÷ ۲⌋ per half), leave above the allowance, absence and the unused-leave bonus. (c) روزهای کارکرد = real
  calendar days inside the employment periods (half-day start / end of D-056 kept), at most the month's length.
  (d) The allowance grace rule of D-056 stays (<11 → 0, 11–25 → 1, 26+ → 2). This also answers the T-047 day-31
  question: leaving «صبح ۳۱» = 30.5 days, more than leaving «بعدازظهر ۳۰» = 30. Functions:
  `personnel.services.month_days`, `worked_days`, `month_salary`.
* [DECIDED] (owner 1405/09/26 (2026-12-17), D-058, T-049; implemented [DONE-REVIEW]) **Central staff, paid by Fatemi**
  and **personnel with missing data**. (a) The central manager registers and manages the central kitchen's personnel in
  the central dashboard («پرسنل مرکزی»), with the SAME personnel pages, window and rules as the branches (owner too;
  branch managers never). (b) Only in **فاطمی** (data: `Location.pays_central_staff`, never branch code) the «پرسنل»
  part of the cards (مساعده / تسویه حقوق / تسویه حقوق کامل) also offers central staff, shown as «{نام} (مرکزی)». Such a
  payment is **ONE record** (an expense of the chosen Fatemi card / cash): the card −amount once; it shows on that
  card and in the person's window in the central dashboard; and it lowers **Fatemi's debt to central** by the same
  amount (read, never copied: `central.services.central_staff_payments` → `Balance.central_staff`). It is not a Fatemi
  operating expense (left out of the expense totals like a plain central payment, `central_settlement_total`) and can
  never be used again as a «پرداخت به مرکزی» source. Edit / void / delete of the expense changes all places at once.
  (c) **Pilot relaxation** (supersedes «ایرانی = every field required», T-011, and «hire date and salary required»,
  T-011b / D-031): an employee is saved when only the full name (نام + نام خانوادگی) and, for «ایرانی», a valid
  national ID are entered; «اتباع»: only the name. Missing fields keep the «اطلاعات ناقص» badge; an entered value
  must still have the right format. Without hire date or monthly salary the pay of a month is NOT computed (shown
  «ناقص» with a warning, never 0); payments are still recorded and listed; «تسویه حقوق کامل» is refused until the
  data is complete. Row in docs/PILOT_RELAXATIONS.md (A10). Functions: `personnel.services.clean_employee_data`,
  `payee_employees`, `can_pay`, `month_salary` (`pay_missing`). (d) Cash report: «پوز طرف‌حساب شعبه» / «پوز طرف‌حساب
  مرکزی» offer ONLY defined counterparties (a «پوز X» of an active counterparty with an active account of that group)
  in a list (no free text); amounts flow as T-014 / T-014a (central account → automatic barat, lowers the debt to
  central, not an expense; branch account → supplier payment, counted once as a branch expense).
* [DECIDED] (owner 1405/09/26 (2026-12-17), D-059; applied in `src/website` [DONE-REVIEW], T-046 website session)
  **Public website background = the v1 gold diamond lattice pattern** (`--lattice` in `src/website/assets/css/theme.css`,
  the same lines as `styles.css` `.lattice`); the boteh jegheh background is removed (supersedes the background part of
  D-038). Boteh / eslimi ornaments, crown and arch frames are not used (`src/website/CLAUDE.md`). Brand colours of
  D-038 unchanged. The owner's prompt called this «D-058»; D-058 was already the T-049 decision, so it is D-059.
* [DONE-REVIEW] (owner 1405/09/26 (2026-12-17), D-060, T-050) **Personnel status and payment list**, all three
  branches + central: (a) the owner's central dashboard shows «پرسنل مرکزی» (add / manage central staff), the same
  pages as the central manager. (b) The person's window lists **all** «مساعده» / «تسویه حقوق» payments of every month
  and period, newest first, while working and after leaving; voided rows are struck through and never counted.
  (c) **«ترک کار» ≠ غیرفعال** (supersedes «inactive from the next day» of T-011a for the shown status): after «ترک کار»
  the person is «ترک کار — تسویه‌نشده» until the final settlement is complete = «تسویه حقوق کامل» of the final month
  recorded or the final remaining ≤ 0 (unknown / «ناقص» remaining = not settled, never zero); only then «غیرفعال».
  The status is computed, never stored: voiding a settlement payment makes the person «تسویه‌نشده» again.
  «غیرفعال‌سازی (اصلاح اشتباه)» stays immediate. Internally `Employee.is_active` still means «currently working» (pay
  rules, expense suggestions unchanged). Functions: `personnel.services.employment_status`, `final_settled`,
  `all_payments`.
* [DONE-REVIEW] (owner 1405/09/26 (2026-12-17), D-061, T-051) **Off and leave per DATE**, all three branches +
  central (supersedes the monthly off / leave count of T-011 / T-042 for new entries): (a) each off or leave day is
  one row with its date (half day allowed, = 0.5 as before); at most one row per person per date; «حذف» = void (kept,
  audited). (b) The month's off / leave used by the pay math = Σ of that month's date rows; the salary rules (D-051,
  D-056, D-057) are unchanged. A month that has no date rows keeps its older count-only record unchanged; a month with
  date rows counts only the dates (the older count stays stored, shown with a note). Unexcused absence stays a monthly
  count. (c) **Off rule**: two off days are never consecutive, and an off day is never the day before / after a leave
  day (half days count as days; across month ends too). A manager's entry or edit breaking it is refused with a Persian
  reason (blocking also in the pilot — owner decision, not a relaxation); only the owner may save it, with an explicit
  confirm, stored as `rule_override` and written to the audit log. (d) The form shows the month name large and lists
  the recorded dates with edit / delete. Edit window and future dates follow the usual rules. Functions:
  `personnel.services.month_off_leave`, `off_rule_conflicts`, `save_attendance_day`, `void_attendance_day`.
* [DONE-REVIEW] (owner 1405/09/26 (2026-12-17), D-062, T-052) **Unexcused absence per DATE**, all three branches +
  central (extends D-061): absence is one row per date on the same «آف / مرخصی / غیبت» page (half day allowed); the
  monthly count form is removed. The month's absence for the pay math = Σ of its absence date rows; deduction =
  `half_day_pay(days, daily)` (a whole day = the daily pay exactly as before, a half day = half). Each kind is derived
  on its own: a month with absence dates counts only those dates for absence (its older Attendance.absence_days stays
  stored, shown with a note); a month without absence dates keeps its older count. The off rule (D-061) is unchanged
  and does not involve absence. Functions: `personnel.services.month_absence`, `month_salary`.
* [DECIDED] (owner 1405/09/26 (2026-12-17), D-063, T-054) **Card carry-over unchanged**: when last night's real
  balance is missing, the next day starts from the system-computed balance with its tag «واقعی ثبت نشده؛ محاسبه‌ی
  سیستم» (`finance.services.card_day`, base_kind «computed»). No change.
  (Superseded 1405/10/03 (2026-12-24), D-105, T-089: a day now continues from the LAST real balance + entries since
  then; the pure system balance is used only while no real balance exists since the card's start.)
* [DECIDED] (owner 1405/09/26 (2026-12-17), D-064, T-054) **Empty cash-report fields never block** saving or «ثبت
  نهایی», now and after the pilot. The report is complete with whatever was entered; an empty field = not entered
  (saved as 0, owner rule 1405/09/21), never a guessed figure. A future required-field rule needs a new owner decision.
* [DONE-REVIEW] (owner 1405/09/26 (2026-12-17), D-065, T-054) **Cash shortage alert**, all three branches: shortage =
  −«کسر و اضافه» of the day's «جمع» (`branch.cash.day_total`), counted only once «کل فیش» (Sepidz receipt) is
  entered. Up to `settings.CASH_SHORTAGE_ALERT_RIAL` (200,000 rial = 20,000 toman; env `DORIN_CASH_SHORTAGE_ALERT_RIAL`)
  = acceptable, no alert. Above it: saving is never blocked; the manager sees a Persian warning after the save; the
  owner dashboard lists branch, date and amount under «کسری صندوق» until the owner presses «دیدم» (audited). If the
  amount changes later, the alert shows again; when the shortage is gone, it disappears. Surplus: no alert.
  Functions: `branch.services.day_shortage`, `refresh_shortage_alert`, `open_shortage_alerts`, `mark_shortage_seen`.
* [DONE-REVIEW] (owner 1405/09/26 (2026-12-17), D-066, T-055; changes D-065) (a) **Cash shortage acceptable up to
  1,500,000 rial (150,000 toman)** — `CASH_SHORTAGE_ALERT_RIAL` (supersedes the 200,000 rial of D-065). (b) **Cards**:
  (Superseded 1405/09/27 (2026-12-18) by D-073: the daily card alert of (b) is replaced by the month-to-date card alert.)
  a card's shortage = −(real − system balance) of the day (the card page's «کسر / اضافه», `finance.services.card_shortage`),
  only once the real balance is entered; up to the same setting acceptable; above it saving is never blocked, the
  manager sees a Persian warning after the save and the owner the same alert («کسری صندوق و کارت‌ها», labelled with
  the card name) until «دیدم». Surplus: no alert. (c) The central manager sees each branch's debt to central on its
  branch tab — amount and status only (D-042, PILOT D2 closed); ledger, details and owner actions stay hidden.
* (T-055, owner via BACKLOG) The cash-report check «a person's row may not fall below what was already paid to central
  from it» counts only the person's rows «بابت حساب مرکزی» (`central.services.check_closing_person_amounts`, the same
  row as `sources_for_day` / `check_payment_caps`); a row on the branch's own supplier account never covers it.
* [DONE-REVIEW] (owner 1405/09/27 (2026-12-18), D-067, T-057) **Cards «پرداخت به تأمین‌کننده»** (renamed from
  «پرداخت به مرکزی»; supersedes the label of D-047(5)), all three branches: FIRST «مرکزی» or «شعبه», then the person of
  that side, then amount. «مرکزی» = expense + barat: the card −amount, the branch's debt to central −amount (D-032).
  «شعبه» = a payment on the branch's OWN account with that person: the card −amount and that account only; the debt to
  central never changes. The side is required and never swapped; a side where the person has no active account is
  refused (supersedes the T-014a fallback «a supplier with one account needs no choice»). Both count once as a branch
  expense (D-033 unchanged). The cash report's «پوز X» rows keep D-032. Functions: `parties.services.pay_supplier`,
  `account_for_target`; form `finance.forms.SupplierPaymentForm`.
* [DONE-REVIEW] (owner 1405/09/27 (2026-12-18), D-068, T-057) **پاداش / جریمه and job role**, all three branches +
  central: «پاداش» and «جریمه» = amount + required description + date + salary month (`personnel.SalaryAdjustment`);
  in that salary month قابل پرداخت = … + Σ پاداش + اضافه‌کاری − Σ جریمه (display only; nothing posted to a card).
  «حذف» = void, kept and audited. Entered by the same people and edit window as off / leave dates. Job role
  (`Employee.role`) from the owner's editable list «نقش‌های شغلی» (`personnel.JobRole`; never deleted, deactivated).
  The person panel shows پاداش, جریمه and اضافه‌کاری as rows. Functions: `personnel.services.month_adjustments`,
  `save_adjustment`, `void_adjustment`, `save_role`, `month_salary`.
* [DONE-REVIEW] (owner 1405/09/27 (2026-12-18), D-069, T-057) **اضافه‌کاری** only for the role «صندوقدار»
  (`JobRole.is_cashier`, set by migration): one selectable «نیم‌روز» per date (date + optional note), no amount or hours
  typed or stored; it adds half a day's pay of its salary month (= the month of its date): `overtime_pay(n, daily)` =
  `half_day_pay(n × 0.5, daily)`, daily = ⌊salary ÷ days of that Jalali month⌋ (D-057). Every half-day entry in the app
  is a selectable option, never typed text.
  (Superseded 1405/09/27 (2026-12-18) by D-070: the role list and `JobRole.is_cashier` are gone; overtime is allowed
  on dates whose dated role is «صندوقدار».)
  (Superseded 1405/10/02 (2026-12-23) by D-093 for dates from 1405/10/01 (2026-12-22): one cashier overtime = ONE FULL
  day, never half; earlier rows keep half a day.)
* [DONE-REVIEW] (owner 1405/09/27 (2026-12-18), D-070, T-058; changes D-068(2) / D-069) **Job role = free text** typed
  by the manager in the personnel form, with suggestions from roles already used (suggest key `employee.role`); no
  owner list. The role may be changed any time while employed; each change = a dated history row («از تاریخ», default
  today; the same date corrects that row; never deleted; audited `employee.role`), listed in the person window. The
  role on a date = the latest row from on or before it (`personnel.services.role_on`). **«اضافه‌کاری» only on dates
  whose role is «صندوقدار»** (`is_cashier_title`: Arabic ي / ك → Persian, ZWNJ / spaces / tatweel ignored); overtime
  already recorded stays counted after a later role change (its note may still be edited on the same date). «Any time»
  = the role date may be any past date while employed (not limited by the edit window; future = owner only); every
  change is audited. New overtime still follows the edit window. Functions: `set_role`, `role_on`, `save_adjustment`.
* [DONE-REVIEW] (owner 1405/09/27 (2026-12-18), D-071, T-059; permission change approved by the owner) **Role «شریک»**
  (partner), created / edited by the owner: EXACTLY the branch manager's pages and rights in every branch (own-branch
  rules apply to each branch: edit window, pilot warnings, ✎ editor, supplier accounts with the branch, «پیام به مالک»)
  and the central manager's on the central side (central invoices, central staff); a switcher at the top chooses the
  branch or «مرکزی». No owner page, alert, user management or owner-only approval / edit / override (403 / 404);
  personnel data masked as for managers. Every write is audited with the partner's username and `actor_role`
  «شریک»; messages / files show «(شریک)» to the owner. Guard: a partner (both sides of a central invoice) never
  confirms an invoice they recorded or last edited. The ✎ editor: only records of a branch (never central-kitchen
  records, like the central manager). Functions: `User.manages_branch`, `User.acts_central`, `can_view_location`,
  `can_write_location`, `central.services.user_side` / `can_review`.
* [DONE-REVIEW] (owner 1405/09/27 (2026-12-18), D-072, T-060) **Month-to-date strip** (read only), all branches: one
  row from the 1st of the selected Jalali month to the selected date — cumulative «کسر / اضافه» (+ surplus, − shortage)
  of the cash report and of each card / POS; on top of the cash page and the card page (Superseded 1405/09/28
  (2026-12-19), D-080: below the entry box on both pages; Superseded 1405/10/03 (2026-12-24), D-105: removed from
  both branch pages), one row per branch on the owner
  dashboard. Days without a real figure are skipped (never 0) and the cell says «N روز ثبت نشده». Cash: a day counts
  with a live report and «کل فیش» entered (the day's «جمع» «کسر و اضافه»). Card: each counted day = its real balance −
  (the previous real balance + system movements since then) — equal to the card page's «کسر / اضافه» when last night's
  real balance exists; after a gap the previous real balance is used so a shortage is counted ONCE (the card page itself
  compares with the pure system balance there, D-063). Days before a card's opening are not counted as missing.
  Functions: `branch.services.cash_month_to_date`, `finance.services.card_month_to_date`, `month_to_date`.
* [DONE-REVIEW] (owner 1405/09/27 (2026-12-18), D-073, T-060; replaces the card part of D-066) **Card alert =
  month-to-date**: allowed = the card's daily allowance × day number of the month; cumulative shortage ≤ allowed →
  green, no alert; above → red cell, Persian warning to the manager after a card save (never blocks), owner dashboard
  alert «کسری تجمعی کارت‌ها» (card, cumulative, allowed; live, no «دیدم»). Surplus never alerts. No daily card alert.
  The cash report keeps its daily alert (D-065 / D-066(a)). Functions: `finance.services.card_mtd_warning`,
  `card_mtd_alerts`.
* [DONE-REVIEW] (owner 1405/09/27 (2026-12-18), D-074, T-060) **«سقف کسری روزانه»** (owner menu «تنظیمات»): a daily
  allowance per card / POS and per branch cash, entered / shown in toman, stored in rial (× 10); none set = 
  `CASH_SHORTAGE_ALERT_RIAL` (1,500,000 rial). The branch's cash daily alert uses its cash allowance. Applies at once
  (read live); every change audited `allowance.set` (who, when, old, new). Owner only (managers, partners, central
  manager: refused on the page and in the service). Functions: `branch.services.daily_allowance`, `set_allowance`.
* [DONE-REVIEW] (owner 1405/09/27 (2026-12-18), D-077, T-061; changes D-073 / D-074 for the cash source only)
  **«کارت نقدی» is physical cash, not a bank card**: the cash source (kind «نقدی») has no cell in the month-to-date card
  strip, no card-shortage warning / owner alert and no card allowance; cash shortage is covered only by the cash report
  (D-065). Its balance, real balance and expenses are unchanged. All branches + central (by kind). Function:
  `finance.services.card_shortage_applies`.
* [DONE-REVIEW] (owner 1405/09/28 (2026-12-19), D-078, T-063; UI only, no money rule changed) **Screen fixes**: an
  opened image closes with ✕, the back button, Esc or a tap outside (in-page viewer; a PDF opens in the device's own
  viewer); pull-to-refresh at the top of every page (never mid-page, never when the pull starts inside a form, never with
  unsaved data); the month-to-date strip shows no allowed total («مجاز») — colours and alerts unchanged (D-073);
  header: branch / dashboard name top-right (bold, larger), the user's name under it (bold, large), «خانه کباب دُرین»
  (the gold wordmark) top-centre, the version a bit smaller, no logo and no «سامانه مدیریت»; the «پیام به مالک» box is
  removed from the branch files page (changes T-009: stored messages and the owner's page «پیام‌های شعب» stay; the
  branch manager no longer writes or sees messages there). Code: `templates/base.html`, `static/js/app.js`.
* [DONE-REVIEW] (owner 1405/09/28 (2026-12-19), D-079, T-063; changes D-024) **Backfill period without an end date**:
  branch managers may record and edit past days from `BRANCH_BACKFILL_FROM` (1405/09/01) up to today until the OWNER
  explicitly closes the period (an end date, or empty = off, in `DORIN_BRANCH_BACKFILL_UNTIL`; default `"open"`).
  Future dates stay owner only (D-050). Pilot list: docs/PILOT_RELAXATIONS.md C2. Function:
  `branch.services.backfill_period` (inside THE ONE edit-window rule `edit_window_start`).
* [DONE-REVIEW] (owner 1405/09/28 (2026-12-19), D-080, T-064; UI only, no money / access change) **Layout and
  «return to the same place»**: card page saved rows show only the title (no expense category), ONE ✎, the amount at
  the far left with a small 🗑 under it; after any save / edit / delete or leaving an edit page the user is back on the
  same page, date and scroll position with the used entry box open (`static/js/app.js` `restoreReturn`; the date comes
  from the server's existing `?next=` / redirect); the month-to-date strip (D-072) now sits BELOW the entry box of the
  cash page and the card page; card selector on top of the card page; form helper text below the boxes.
* [DONE-REVIEW] (owner 1405/09/29 (2026-12-20), D-081, T-065; UI only, no money / access change) **«حساب با مرکزی»
  page**: ONE «منتظر تأیید» button with the number of invoices waiting for the viewer's confirmation (same rule as
  before: `central.services.awaiting`); it opens them with «تأیید» / «درخواست اصلاح» and the other not-yet-confirmed
  invoices (read only, with the correction reason). Below it the confirmed invoices as slim rows (items right, amount
  left, date tab on top). The account history is closed behind ONE «سوابق حساب» button at the very bottom.
  Only confirmed invoices count in the balance, unchanged.
* [DONE-REVIEW] (owner 1405/09/29 (2026-12-20), D-082, T-066) **Card reset (owner dashboard only)**: each card has
  «ریست کامل» (from an owner-chosen date, balance 0) and «ریست با ماندهٔ واقعی» (from today, opening = last night's
  real balance; missing → refused, never 0). Preview (new balance today, records that become view-only), typed
  confirmation, audit (`account.restart`, mode), undo («برگشت»). It IS «شروع از صفر» (D-037): a new version of the
  card's opening; nothing deleted or voided. Functions: `owner.restart.reset_preview` / `card_reset` / `undo_restart`.
* [DONE-REVIEW] (owner 1405/09/29 (2026-12-20), D-083, T-066) (Superseded 1405/10/05 (2026-12-26), D-111 / T-093c: removed for every role.) **Smart guess (warning only)**: only when the difference
  is above the owner's threshold (card: month-to-date figure vs daily allowance × day of month; cash: the day's
  «کسر و اضافه» vs the branch's «سقف کسری روزانه»). It searches ONE entered amount whose missing / extra zero, swapped
  neighbouring digits or (cash) lunch / dinner swap explains the difference within the normal small difference (median
  of that card's / cash's past daily differences); none or several → no hint. Shown on the entry page (manager), the
  owner dashboard and the partner's branch dashboard (with the shortage report, partner only). Never blocks, never
  changes or saves a figure. Function: `finance.guess.card_guess` / `cash_guess`. Existing manager warnings D-065 /
  D-073 unchanged (owner question open). (Superseded 1405/09/29 (2026-12-20), D-085: the manager warnings are removed.)
* [DONE-REVIEW] (owner 1405/09/29 (2026-12-20), D-084, T-066) **Edit of a confirmed central invoice**: by the branch
  or the central side = a proposal (`central.CentralInvoiceChange`); the invoice keeps its confirmed values in the
  balance until the other side or the owner approves (`approve_change` writes the values, audited); reject keeps the
  invoice. One open proposal per invoice (the same side may replace its own; the other side must decide first). The
  owner edits directly and ends an open proposal; a void ends it. Pending / needs-correction invoices: edited by the
  recording side as before. Void of a confirmed invoice: unchanged (owner question open). (Superseded 1405/09/29
  (2026-12-20), D-084 extended: the void of a confirmed invoice is a request too — see below.)
* [DONE-REVIEW] (owner 1405/09/29 (2026-12-20), D-084 extended, T-066) **Void of a confirmed central invoice**: by the
  branch or the central side = a void request (`CentralInvoiceChange` kind «ابطال», reason required); the invoice keeps
  counting until the other side or the owner approves; then it is voided (never deleted, audited). Reject keeps it.
  The owner still voids directly. A pending invoice is voided by its recording side as before.
* [DONE-REVIEW] (owner 1405/09/29 (2026-12-20), D-085, T-066) **Old shortage alerts: owner + partners only**: managers
  no longer get «هشدار کسری صندوق» (D-065) or «هشدار کسری کارت» (D-073) after a save, and the month-to-date strip has
  no red / green colour for them (figures still shown). Owner dashboard alerts and the partner box unchanged. Rule:
  `accounts.User.sees_shortage_alerts`. The smart-guess hint (D-083) is not part of it (unchanged).
* [DONE-REVIEW] (owner 1405/09/29 (2026-12-20), D-086, T-066) **Cash-report day tools (all branches, manager +
  owner, within the edit window)**: each SAVED column (ناهار / شام / جمع کل) has two buttons that move its whole report
  to either other column (one click + confirm); a saved target = the two swap. The same records only change column
  (no copy, nothing retyped, audited `cash.move_column`); undo = the move back. Refused when money would be hidden: a
  shift report with «وجه مانده» / payments or a manual central payment that would end up inside «جمع». «پاک کردن این
  روز» = every live report of the day soft-deleted (logged `cash.clear_day`, reason «پاک کردن این روز»), the day shows
  «داده ثبت نشده», and «برگشت» restores exactly those reports. Nothing is stored as a running total, so the chain of
  later days follows on read. Column heads «ناهار / شام / جمع کل» are bold (display only).
* [DONE-REVIEW] (owner 1405/09/29 (2026-12-20), D-087, T-067) **Personnel documents (all branches + central)**: on the add / edit form the manager uploads کارت ملی، کارت شناسایی، شناسنامه، عکس پرسنلی from the phone camera or gallery (photos shrunk on the phone). Files live on DORIN's server only, under the upload folder «پرسنل/<نام کامل>/<نوع مدرک>.jpg» (same name as another person → «<نام> (<id>)»; a renamed person's folder follows the new name). Never in Git, no public URL: opened only through the app by the owner and that place's manager (partners act as managers, D-071; central staff: the central manager). Never deleted — void with a reason (file kept), audited. Backed up with the upload folder every night; the Windows pull unpacks «پرسنل» into `backups\server\<date>\` so a name can be searched.
* [DONE-REVIEW] (owner 1405/09/29 (2026-12-20), D-088, answers to T-067) **Owner menu «شعب و مرکزی»**: the heading opens a branch's «حساب با مرکزی»; picking another branch there keeps the section the owner is on; the cash report is under «گزارش صندوق». **Personnel documents and partners**: partners see, upload and void personnel documents like branch managers (D-071), on every branch and central (D-087 unchanged otherwise).
* [DONE-REVIEW] (owner 1405/09/29 (2026-12-20), D-089, T-068) **«مصرف ذغال» (all branches, manager + owner)**: a row right below the cash box: ناهار / شام / جمع کل in kilograms (whole or decimal, up to 2 decimals). Two of the three filled → the third is calculated (جمع کل = ناهار + شام); three that do not add up are refused. Stored only (future warehouse module) — never part of any money figure, total or balance. Saved with the cash report, same edit-window rule, audited in the day's edit log; never deleted (an emptied field = empty).
* [DONE-REVIEW] (owner 1405/10/01 (2026-12-22), D-090, T-071) **Speed without changing any number (all branches, manager + owner + partner)**: card accounts are continuous — the closing balance of a day = the previous day's closing balance + that day's own entries; day 1 of a month continues from the last day of the previous month (never reset); a day without entries carries the balance forward. Owner choice: the daily closing balances are **computed once per page, NOT stored** (no new table, no rebuild step, nothing for dorin-update), so an add / edit / void / clear / undo / reset of an old day shows at once on every later day and a stale balance can never be shown. Unchanged: the monthly surplus / shortage strip and the card shortage alert (allowance × day of the month) stay MONTHLY and restart on the 1st; empty / incomplete day rules and owner overrides as before. Read-only proof command: `manage.py check_balances`.
* [DONE-REVIEW] (owner 1405/10/01 (2026-12-22), D-091, T-072) **«مصرف ذغال» unit + keeping the day**: the row has ONE unit selector «کیلوگرم» / «حلب» (1 حلب = 3.5 kg); typed values are converted on the server and always stored and shown in kilograms, rounded to 2 decimals (4.375 → 4.38); with both shifts known the total = lunch + dinner in kg; saved kilogram values never change; still never part of any money figure. Moving between the cash report, the card pages and the branches keeps the day the user chose; opened with no day chosen → today. Login page and header layout (D-091 in WORKLOG) are display only.
* [DONE-REVIEW] (owner 1405/10/02 (2026-12-23), D-092, T-073) **Personnel (all branches + central; manager, owner, partner)**: (1) «ترک کار» has an optional **«علت ترک کار»**, saved with that employment period, shown in the person's window and kept after reactivation. (2) **«وضعیت تأهل»** (مجرد / متأهل) and **«بیمه»** (دارد / ندارد): optional information, no effect on pay; empty = «ثبت نشده». (3) **Bonus approval**: a bonus recorded by a manager / partner / central manager is «در انتظار تأیید مالک» and counts nowhere (salary, remaining, settlement, status) until the owner approves it (owner dashboard, one click approve / reject); the owner's own bonus is approved at once; a non-owner edit of an approved bonus's amount or salary month → pending again (description / date only → stays approved); a rejected bonus stays visible, never counts, cannot be edited; bonuses from before T-073 stay counted; penalty / overtime unchanged. A bonus approved for an already settled month stays in that salary month and makes it (and a final settlement) unsettled until it is paid with a «تسویه حقوق» for that month — nothing is moved automatically.
* [DONE-REVIEW] (owner 1405/10/02 (2026-12-23), D-093, T-074; permission + money rules approved by the owner) **(1) Exits per user** (all branches; setting in the owner's user form, `User.exit_access` / `exit_letter`): a manager «فقط خروج خودش» records / sees separately only their letter (Fatemi «H», one Shahin manager «O») and the branch's «خروج مرکزی» (Fatemi, unchanged); every other exit only as ONE total «خروج درین»; a manager «هیچ» (Shahrara, Shahin's second manager) records nothing and sees no exit; owner and partners see every exit separately (partners' recording rights unchanged). Applies to cards, sources, edit / void pages, ✎ editor, smart hint, note suggestions and direct links (404 / 403). Balances, «مجموع خرج‌کرد», computed balance and «کسر / اضافه» include every exit for everyone (a day's hidden total can be derived — accepted by the owner). Functions: `finance.services.exit_scope`, `can_see_exit`, `check_exit_write`, `visible_exits`, `hidden_exits_total`, `exit_titles(…, user)`. **(2) Cashier**: from 1405/10/01 (2026-12-22), on a date whose role is «صندوقدار», one shift of اضافه‌کاری / مرخصی / آف / غیبت = ONE FULL day (no «نیم‌روز» in the cashier's window); before that date and for other staff unchanged (changes D-069). Functions: `personnel.services.cashier_full_day`, `overtime_halves_of`, `CASHIER_FULL_DAY_FROM`; read-only list: `manage.py cashier_full_day_report`. **(3) Monthly salary = owner only** (all branches + central): others read only; a manager enters only the first salary (new person, or once later if it was saved empty — D-058). Function: `personnel.services.can_change_salary` / `check_salary_change`. **(4) ONE live «موجودی واقعی» per source and day**: database constraint `uniq_live_real_balance`; a correction supersedes the old value (kept); existing duplicates handled by migration finance/0005 (newest kept, older superseded, AuditLog `source_real.dedupe`, printed). Function: `finance.services.save_real_balance`.
* [DONE-REVIEW] (owner 1405/10/02 (2026-12-23), D-094, T-075) **Counterparties (all branches + central; manager, owner, partner; server-enforced)**: **(1)** cards «پرداخت به تأمین‌کننده»: «مرکزی» = only central counterparties, «شعبه» = only that branch's; a wrong pair is refused (D-067). **(2)** Opening / balance wording uses the real names: «فاطمی به [نام] بدهکار است» / «فاطمی از [نام] طلبکار است» (and «شاهین»، «شهرآرا»، «مرکزی»); labels only — sign and stored amounts unchanged. Function: `PartyAccount.direction_label`. **(3)** «طرف‌حساب‌ها» (owner): two boxes, central and branch counterparties; first view = name + balance «با مرکزی» / «با شعبه X»; details after tapping the name. **No deactivation with an open balance** (non-zero, or records without an opening), owner included. **Owner only** may write off the leftover (either direction) with a reason and a confirmation — ONE new history entry («حذف اختلاف جزئی (مالک)», no money moves, never an expense) — then deactivate; old records never change. Deactivated = hidden from every list and form; the owner's «غیرفعال» list, reactivation possible. Delete rules unchanged (D-044). Functions: `parties.services.open_balance_problem`, `write_off`, `write_off_and_deactivate`. No amount cap (owner gave none; نیازمند تأیید if a cap is wanted). **(4)** **Central purchase invoice**: the central manager (and the owner) records supplier (central only) + invoice date + amount; central's debt to that supplier rises once; edit / void correct it with the edit log. Same record as the owner's central «+ فاکتور» (`CounterpartyEntry` invoice). Same supplier + same invoice date + amount equal or within 10 % of the earlier one → warning with «باز هم ثبت شود» / «انصراف», never blocks (owner form too). Double click = one record. The central manager edits / voids only invoices the central side recorded, within the central edit window (owner-recorded ones: owner). Functions: `parties.services.save_entry`, `can_write_central_purchase`, `similar_purchases`. Open owner question: should the central manager also see the total debt to each supplier (not built). (Superseded 1405/10/02 (2026-12-23): answered in D-095 below.) (Superseded 1405/10/10 (2026-12-31), D-127, in one point: a SOFT settlement of our own debt with the account staying active is no longer owner only; the write-off together with deactivating stays owner only.)
* [DONE-REVIEW] (owner 1405/10/02 (2026-12-23), D-095, answers to T-075) **(1)** The central manager sees central's debt to each central supplier on «خرید مرکزی», view only, the same list and numbers as the owner dashboard (`parties.services.central_supplier_debts`, template `parties/_supplier_debts.html`); branch managers never (page 404). **(2)** No cap for the owner's write-off (reason + confirmation); the confirmation shows the amount large in toman (display only, rial stored) with the direction and the counterparty name. **(3)** Approved: central manager edits / voids only central-side invoices; no opening → «اول مبلغ افتتاحیه را ثبت کنید (صفر هم مجاز است)» (`parties.services.NO_OPENING_MSG`). (Superseded 1405/10/10 (2026-12-31), D-127, in one point: a SOFT settlement of our own debt with the account staying active is no longer owner only; the write-off together with deactivating stays owner only.)
* [DONE-REVIEW] (owner 1405/10/02 (2026-12-23), D-096, T-076) **(1) «حساب با مرکزی» = 4 titles (display only, all branches; manager, partner, owner)**: «مانده حساب کل» (title + large signed amount, no click; from the branch's side: branch owes central = red «−», central owes the branch = green «+», zero neutral; the sentence «شعبه به مرکزی بدهکار است» removed; the central manager's strip uses the same sign) · «فاکتورهای دریافتی از مرکزی» (badge) · «پرداخت‌ها به مرکزی» (payments, «برگشت کالا به مرکزی», balance details, owner buttons, «سوابق حساب») · «قرض کالا» (badge). `central.services.balance` unchanged; sign only in `Balance.branch_signed` / `tone`. **(2) Goods loans «قرض کالا»** between any two of the 4 places: date, giver, receiver, goods, quantity, unit, note — **quantity only, NO amount, never touches money, balance, card, cash or debt** (`apps/loans`, read by no money code). **The giver records, the receiver approves**: loan — lender records, borrower approves / rejects with a reason (the borrower cannot record); return (partial allowed) — borrower records, lender approves; settled → «تسویه‌شده». Nothing counts before approval. Nobody approves their own record (a partner never approves what they recorded / last edited / asked). Before approval the recording side edits / cancels freely; after approval edit / cancel = request by the recording side, approved by the other side (`GoodsLoanChange`). **The owner only views** (every write refused on the server). Never deleted (cancelled with a reason), every action in the audit log, double click = one record. Date: any past day or today, never future (default, owner to confirm). Branch page: Central first (main box), the other two branches smaller; «ما بدهکاریم» / «ما طلبکاریم». Central: tab «قرض کالا» on the central dashboard; owner: «شعب و مرکزی» → «قرض کالا». Functions: `loans.services.can_act` / `can_review` / `can_edit_pending` / `can_request_change` / `can_review_change` / `remaining`.
  (Owner 1405/10/02 (2026-12-23), D-097: both defaults above approved — date any past day or today, never future;
  the parts without a title stay inside «پرداخت‌ها به مرکزی».)
* [DONE-REVIEW] (owner 1405/10/02 (2026-12-23), D-097, T-077) **Accountant «حسابدار» — VIEW ONLY** (Superseded in part 1405/10/11 (2027-01-01), D-130: records its own goods invoices of the branches, marks «بررسی شد» and asks «سؤال دارم») (role created / changed only by the owner; one accountant = all 3 branches + Central). No add / edit / void / approve / upload / delete anywhere: buttons hidden and every change refused on the server (`accounts.middleware.AccountantGuard`: non-GET → 403 except sign-out / own password; any page outside `ACCOUNTANT_PAGES` → 404). Sees, with a branch + date selector, the existing pages and the owner's numbers: cash report, cards and balances, expenses (incl. salary payments that are card expenses), **exits only as ONE total line «مجموع خروج‌ها»** (no row, name, letter, note, history, suggestion or link; `finance.services.hidden_exits_total` / `exits_total_label`), each branch's counterparty debts, Central's debt to central counterparties (`parties.services.central_supplier_debts`, the owner dashboard's list), central invoices to the branches with status (`apps/accountant`). Closed: personnel and salaries, goods loans, messages and files, website, users, resets, owner pages. **T-075 display fix**: «حذف اختلاف (مالک)» = amount + «کم‌شدن بدهی ما» / «کم‌شدن طلب ما» (`parties.services.writeoff_direction`); write-off rows in their own cell, outside the payment / invoice columns and totals (`Ledger.writeoffs`); balances unchanged.
* [DONE-REVIEW] (owner 1405/10/02 (2026-12-23), D-098, T-081) **Website comments + statistics — OWNER ONLY** (server: `owner_required`; partners, managers, central manager, accountant refused). Read from the T-080 feed (contract `src/website/host-only/SITE-FEED-CONTRACT.md`, never changed by the app). Dashboard: «نظر جدید» notice with the count (database only), the site section loaded after the page opens: comments newest first, Jalali date, «جدید» until the owner opens «نظرات مشتریان»; visit growth (1 month daily, 3 / 6 months weekly, 1 year per Jalali month) and clicks per branch (tel + Google Maps + Neshan; «unknown» clicks not counted to a branch); days before the first recorded event = no data, shown as «از تاریخ … ثبت شده». Fetch: HTTPS GET, key only in the header (from `.env` `DORIN_SITE_FEED_KEY`, address `DORIN_SITE_FEED_URL`), no redirect, 6 s timeout, answer ≤ 2 MB, at most once every 10 minutes; last good copy in the database (`sitefeed.SiteFeedState`, `SiteComment`), shown with its date on failure; not set → «هنوز وصل نشده». Comments are plain text (escaped, length-cut), never HTML or links. Functions: `sitefeed.services.refresh` / `fetch` / `chart` / `unseen_count`; server test `manage.py site_feed_check`.
* [DONE-REVIEW] (owner 1405/10/02 (2026-12-23), D-099, T-084) **New home page, part 1 — DISPLAY AND NAVIGATION ONLY** (owner, partner, branch managers of Shahin, Shahrara, Fatemi; central manager and accountant unchanged). Design `docs/design/dashboard-v2-sample.html` (its numbers are invented; tone calmer: no greetings, celebration or endless motion). Server-enforced: a manager's page never reads another branch. **Shown day** (one rule, `home.services.report_day`): until 15:00 Asia/Tehran = yesterday (also after midnight), from 15:00 = today. **Windows in order**: (a) branch sales — date, «فروش» = «کل صندوق بعد از مرجوعی» (owner answer; = `day_summary.sales`, read as `branch.cash.DayTotal.sales`), «کسر» / «اضافه» / «بدون کسر و اضافه» always in words (cash report «کسر و اضافه»), «ناقص» for one shift, no report = «داده ثبت نشده»; owner + partner the 3 branches without a total, manager own branch; tap = 30 days (date + amount) → that day's cash report; (b) account with Central as of the shown day (`central.services.balance`), red = branch owes, green = owed; tap = «حساب با مرکزی»; (c) counterparty balances, largest debt first (`parties.services.largest_debt_first`; branch lists `branch_supplier_debts`, Central `central_supplier_debts`), name + amount; owner + partner Central and each branch by a switch, manager own branch; tap = statement (partner: no statement page for Central accounts, as before); (d) exits by the T-074 rules (`finance.services.home_exits`; «خروج مرکزی» not here): owner every exit + month total + «تأیید» (existing right); partner their own APPROVED exits of the month (owner-approved, or legacy «ثبت مالک») + total + «مجموع A و F و M» (owner answer), details = every exit; the partner's own letter (A / F / M) is chosen by the owner in the user form — display only, access unchanged (owner answer); manager «فقط خودش» own letter + «خروج درین» total + «ثبت خروج» (cards page), «همه» all, «هیچ» no window; (e) card shortages above the allowed limit (D-073), owner + partners only, hidden when none. **Owner only**: one line «منتظر شما» (bonuses, central invoices + change proposals, exits, expenses to review, new site comments, cash shortages «دیدم» — the same forms, moved); old dashboard items without a window (daily expenses, month strip with «ریست» / «سقف کسری»، smart guess, central expenses, site) in a closed «سایر» part (owner answer); the former page stays at `/owner/old-dashboard/` until T-085. Managers' and partners' first page = this home (was the cash report; «داشبورد» added to their menu). No figure, balance, permission or stored record changed. Part 2 (T-085): sales contest, targets, charts, central-expenses window.
* [DONE-REVIEW] (owner 1405/10/02 (2026-12-23), D-100, T-085) **New home page, part 2 — DISPLAY ONLY** (no balance, card, cash or debt changes). **Contest «مسابقه»** (monthly prize 100 million toman, display): «فروش» = «کل صندوق بعد از مرجوعی» of a COMPLETE cash report. Growth = this month's average daily sales ÷ the average daily sales of the period's earlier months − 1 (base = Σ month totals ÷ Σ days of those months; the owner's entered total of a month wins over the app's data; a month without it = the app's complete days). During the month: complete days only, the missing days shown (today is not missing until its report is due), «موقت» until day 10. Final: whole-month total ÷ days of the month (29 / 30 / 31), only when every day of every branch is complete, announced only when the owner presses «اعلام نتیجه» (figures stored at that moment; voided only with a reason). Owner page: earlier months' totals per branch (superseded + AuditLog), «شروع دوره‌ی جدید» with confirmation (old period, numbers and results kept). Owner and partners see the three percentages live right after the branch sales. **Managers**: never a percentage, rank, lead or other branch's data (the server never puts them in the page). Their own target tonight + the next 3 nights: what the branch must sell to finish first (bar = the best growth of the other branches as of last night), spread over the remaining nights by its own weekday pattern (8 weeks of complete days; evenly when a weekday has fewer than 2), each night between the usual sales of that weekday and 1.1 × usual; when the 1.1 limit applies = «هدف امشب»; the leader «برای اول ماندن» (lead never visible); start of the month = «هدف امشب» = usual. Last night met or not + nights in a row (recomputed from the reports before that night). After the announcement: winner + three percentages for everyone during the following month. **Charts** (real data only, «داده‌ی کافی ثبت نشده» otherwise): daily sales this month beside last month; average by weekday (manager own branch, amounts only); monthly sales vs the branch's daily expenses (owner + partners). **«هزینه‌های مرکزی از فاطمی»** (owner + partners; «خروج مرکزی» exits of each branch with that title): month total, tap = per day; «در حال یادگیری الگو» until one full month (a month with a cash report on / before its 1st); then warning look when the month so far is more than 20% above the usual level (average of the same span in up to 3 full earlier months); removed from «سایر». The 16 implementer choices (owner away) are listed for confirmation in docs/tasks/T-085-dashboard-home-part2.md §7.

* [DONE-REVIEW] (owner 1405/10/02 (2026-12-23), D-101, T-086) **Look of the app — uncluttered, large, easy (standing rule).** The new home shows information; the other pages are for doing the work quickly. One main job per page: name, number and the main button first; explanations, history and rare options open with a tap. Text at least 14px on a phone (labels and amounts larger), buttons and fields at least 44px. Short menus: daily work first, the rest under «بیشتر», no duplicate links. Repeated explanations removed; warnings that prevent a mistake stay. Same classic style as the new home; the paper-form order of the cash report rows stays. Nothing the app can do is removed — it moves (and the task file says where). Owner menu = داشبورد | گزارش صندوق | شعب و مرکزی | بیشتر; branch menu = گزارش صندوق | کارت‌ها | حساب با مرکزی | بیشتر (manager: «داشبورد» first, badge on «حساب با مرکزی» = items waiting for that manager's approval). The version stays under the name in the header; «تغییر رمز» is under «بیشتر» and above the footer.

* [DECIDED] (owner 1405/10/02 (2026-12-23), D-102, T-087) **Fewer approvals — all branches; owner, partner, manager.**
  (1) Exits: NO owner approval. An exit counts and shows as soon as it is recorded, with who recorded it and when. A
  partner's own total and every exit total include every live (not voided) exit, also old ones that were pending or had
  no status (`finance.services.counted_exits`). Exits the owner had REJECTED before T-087 are not counted in the partners' exit
  totals («خروج مرکزی» boxes unchanged — open question); they are listed for the owner (home «خروج‌ها» sheet, `rejected_exits`) and the owner decides later. Card and
  cash balances never change (an exit always leaves its source). Who may record / see exits (T-074, D-093) unchanged.
  (2) Expenses: NO owner approval (queue, buttons, menu counts, notices removed from all dashboards). Old pending ones
  are NOT marked approved: they stay «بررسی‌نشده» (`ExpenseReview.status = pending`) for a later AI review; new
  expenses get the same marker. Nothing is deleted. (3) «خرج‌های نیاز به بررسی» on the owner's and partners' home (in
  the place of the old approval notice; managers never): at most 5 items per Jalali week for all branches together,
  only the strongest, never filled up; first view date + amount + branch, a tap shows description, card, who recorded
  and a one-sentence reason; optional «دیدم» hides an item for that user. Rules without AI, all in
  `apps/branch/expense_flags.py`: far above usual for that kind in the same branch; far above the other branches for the
  same kind; likely duplicate; large without description; recorded or changed long after its date; quiet with too
  little history; never salary / staff payments / «پرداخت به مرکزی» / partner exits. (4) Bonus approval (D-092),
  central invoice two-side approval (D-084) and goods-loan approval (D-096) stay as they are.

* [DECIDED] (owner 1405/10/03 (2026-12-24), D-103, T-083 step 2) **Version 1.6 and the T-087 answers.** (1) An old
  REJECTED «خروج مرکزی» stays counted for now; (2) the manager's label for an old rejected exit stays; (3) in
  «خرج‌های نیاز به بررسی» an item whose only reason is «recorded late» always ranks below the other items (unusual
  amounts and duplicates first), so the weekly cap of 5 leaves it out first; (4) the version label is «نسخه ۱.۶»
  without «آزمایشی» — label only: every pilot rule in docs/PILOT_RELAXATIONS.md stays.

* [DECIDED] (owner 1405/10/03 (2026-12-24), D-104, T-088) **«مرجوعی بار» — goods central hands back to its SUPPLIER.**
  Example: 200 kg arrives today, 5 kg is waste; tomorrow, when the supplier brings the next load, the return is recorded
  and handed back. The central manager (and the owner) records it on «خرید مرکزی» beside the new supplier invoice:
  supplier (central suppliers only), date of return, which earlier delivery it belongs to (optional), description,
  weight in kg (optional), amount. **It reduces central's debt to that supplier, is counted once, is NOT a payment and
  touches no card, cash box or source.** It is its own line «مرجوعی» in the supplier's account. Same edit, void and log
  rules as the central supplier purchase invoice (edit window, owner-recorded ones only by the owner, void with reason,
  never deleted). It is not «برگشت کالا به مرکزی» (a branch returning goods to central), which stays a separate record.
  Also in T-088 (display only): the daily «this month beside last month» chart is removed from every dashboard; the
  counterparty debt window lists every counterparty, largest debt first, scrolling inside the window; the website
  preview has an always visible «بازگشت به برنامه» (never in the public site or exported files); version 1.6.1.

* [DONE-REVIEW] (owner 1405/10/03 (2026-12-24), D-105, T-089) **Access, balances, start button, pending invoices
  (all branches + central).** (A1) The owner's user form shows and stores what a user really has: a partner =
  «همه‌ی خروج‌ها» (stored `FULL`), central manager / accountant = «هیچ», branch manager = the owner's choice
  (`accounts.views.effective_exit_access`). (A2) Recording / editing / voiding an exit without access is refused on the
  server on every path (unchanged, re-tested); an exit by a person NOT allowed for that card / source is now refused
  for everyone except the owner (owner: warning) — PILOT B6 restricted by this request. (B3) **Real balance = new
  base, cards and the cash source**: once a real balance is recorded for a day, the following days are calculated from
  it. A day's «کسر / اضافه» = its real balance − (last real balance before it + entries since then); days without a
  real balance continue from the last one; with no real balance since the start, from the computed balance (opening +
  entries). The month total = Σ of these day differences (unchanged strip rule). Replaces D-063. Functions:
  `finance.services.expected_balance`, `last_real_balance`, `card_day`, `card_balance`, `card_month_to_date`,
  `SourceLedger.expected`. (B4) An entry, edit or void on a past day changes, on read, the difference of the first
  later day that has a real balance (also across a month boundary); nothing is stored, a real balance typed by a person
  is never changed. (B5) **«شروع از این موجودی»** (owner only, `owner:start_list`, every card / cash source, each
  branch with central, each counterparty account of branches and central, each employee): the owner picks the day
  (past allowed), types the correct amount and, for debts, who owes whom in words; old and new balance are shown
  before the confirm; logged (`account.restart`, mode «start_balance») and undoable. Card / cash: the amount is the
  real balance at the END of that day (stored as the next day's opening, so that day's difference is not in the month
  strip or alerts). Debts / counterparties: the balance at the START of that day. Employees: the balance at the START
  of the day's month; it CONTAINS every earlier salary month (e.g. unpaid Azar), which is then never calculated again
  (`personnel.EmployeeOpening`, `services.employee_balance`, `MonthSalary.inside_opening`). Older records stay visible
  and unchanged. Branch and central read the same opening. Nothing starts by itself. Reuses the T-020 restart
  (`apps/owner/restart.py`: `start_preview`, `start_from_balance`). (C6) Owner-only bulk clear of UNCONFIRMED
  central invoices (branch + date range, tick, one confirm) = void with a log, undo per batch; confirmed invoices and
  debts untouched (`central.services.bulk_clear` / `undo_bulk_clear`). (D7/D9) The month-to-date strip is no longer on
  the branch cash and card pages (it stays on the owner / partner home with the card-shortage warning); the cash page
  no longer shows «سابقه‌ی ویرایش این روز» (the log is kept, owner «سوابق عملیات»). Display only.

* [DONE-REVIEW] (owner 1405/10/04 (2026-12-25), D-106, T-090) **Owner delete, card summary, comments button (all
  branches + central).** (1) **«حذف مالک»**: only the owner — every other role (branch manager, partner, central
  manager, accountant) is refused on the server on every path — can delete a recorded expense, exit or card supplier
  payment of ANY date, with one confirm showing date, amount and description. The record then leaves every list and
  every total for every role; the card / cash balances, shortage and surplus of that day and the following days, the
  branch ↔ central balance, the supplier account and the person's salary account follow on read. Records that belong
  to it go with it in the same step (central payments made from or with an expense, their barats, the other row of a
  split staff payment), so no account keeps half of it. Real balances typed by people never change. The rows are never
  erased: they are voided and hidden (`core.DeletedRecord`); a hidden log keeps who / when / what (owner «سوابق
  عملیات»); the owner can bring a delete back once («بیشتر» → «حذف‌شده‌ها» → «برگشت»). Functions: `owner.delete`
  (`can_delete`, `delete_record`, `restore`), `core.deleted.hide_deleted`. **Replaces** the T-037 hard delete of
  expenses (D-047 (d), D-048, D-051 (e): rows erased, branch managers could delete) — managers keep only «ابطال»
  (voided, still listed as «باطل‌شده»). (2) **Card summary** at the bottom of every card, always in this order:
  مجموع خرج‌کرد (expenses + exits + supplier payments; for a user who sees no exit: without exits, no note, no hidden
  amount on the page), موجودی واقعی دیشب (the D-105 base; when yesterday has no real balance the label says «آخرین
  موجودی واقعی (تاریخ) + گردش روزهای بعد»), the inflow of the day's cash report (label per card: «گزارش پوز» /
  «واریزی» / «نقدی»), موجودی حقیقی, موجودی واقعی (editable as before), کسر و اضافه (red shortage, green surplus).
  Display only — same figures as `finance.services.card_day` (`CardDay.outflow_for`). (3) The website comments: a
  «نظرات مشتریان» entry first under «بیشتر» and a window on the owner home, both with the number of new comments;
  owner only. Version 1.8.
* [DONE-REVIEW] (owner 1405/10/04 (2026-12-25), D-107, T-091) **Warehouse preview «انبار» (look only)**: every
  dashboard (owner, partner, central manager, the 3 branch managers, accountant) has a separate «انبار» window with
  every page in its final shape; every input and button is switched off, every number is «—», one label «به‌زودی».
  Nothing is recorded (no tables, no money logic); one switch per part (`apps.warehouse.parts.PARTS`), all off.
  Access (server, else 404): owner everything, ONLY the owner opens «کالاها و قیمت‌ها», «مقایسهٔ شعبه‌ها», «آنالیز
  غذاها»; central manager Central only; branch manager own branch only; partner the central and branch managers'
  pages of every place, VIEW ONLY; accountant the stock pages only, view only. Items by name only (no recipe, weight
  or price written). Standing UI rules: docs/UI_RULES.md. Version label stays 1.8.
  (Superseded in part 1405/10/04 (2026-12-25), D-108 / T-092: the parts «کالاها و قیمت‌ها» and «فروش به شعبه» are on.)
* [DONE-REVIEW] (owner 1405/10/04 (2026-12-25), D-108, T-092) **Three fixes + warehouse stage 1** (details:
  docs/architecture/warehouse.md). (A1) «شروع از این موجودی»: after the preview only the preview card (old / new
  balance, «هنوز ثبت نشده», confirm, «اصلاح»); the page stays at the top. (A2) The home «حساب با مرکزی» tiles use TODAY
  unless a date is chosen (`central.services.balance` unchanged). (Superseded in part 1405/10/07 (2026-12-28),
  D-120 / T-102: the main dashboard never reads a chosen date — always today; its link opens that day.) (A3) `check_balances`: one read-only snapshot per
  branch, both values printed, never writes. (B) Items and prices — OWNER ONLY: items added / edited / deactivated without
  code; every change = a new version with an effective date, for later invoices only (a new pack weight for new packs
  only); empty fields never block saving (then no computed price; the form names the missing field). Selling price per
  ready kg = ((100 × purchase price + additives cost) ÷ ready kg from 100 kg + overhead share) × (1 + screw %); piece
  item = that × usual kg of one piece; integer rial, rounded once half up per shown price. «فروش به شعبه» (central
  manager, 3 branches, on the branch invoice page): item, full packs, one partial pack (real kg / pieces), several
  items; computed amount at once; before «شروع رسمی» the manager may change the amount (must when an item has no
  price); computed AND final amount stored, the debt uses the final amount; the owner sees the changed invoices with the
  difference. «شروع رسمی» (owner-only switch, off): after it nobody — also not the owner — types or changes only the
  amount of an item invoice; mistakes are corrected by item, packs or kg. The branch confirms / sends back as today and
  sees item, packs, amount per pack and total, never the price per kg; the central manager may see the purchase price,
  never the screw (enforced on the server). `CentralInvoice` stays the only debt record; item lines belong to it;
  edit, send back, two-side change, void and the owner's delete / restore handle lines and debt together in one
  transaction. The old typed-amount invoice stays for everything that is not a warehouse item. No recipe or real price in
  code. Version label stays 1.8.
* [DONE-REVIEW] (owner 1405/10/04 (2026-12-25), D-109, T-092b) **Four corrections.** (1) Home charts: the amount axis
  has its own column outside the bars; owner + partners see the three branches in ONE chart (three bars per day /
  month, monthly «فروش / هزینه» switch), one fixed colour-blind-safe colour per branch in every chart + legend; a
  branch manager sees only their own branch — other branches' data is never sent to their page. (2) Owner only:
  «آمار بازدید سایت» beside «نظرات مشتریان» in «بیشتر», «نمودار بازدید سایت» on the comments page, charts above the
  comments on the full page; «آمار بازدید از سایت دریافت نشد.» when the statistics are missing. (3) The owner's exits
  window always lists A, F, M, O, H (0 = empty list); every role keeps its exits access. (4) **Central's debt shown to
  a branch manager**: the owner ticks, per branch manager, which active central counterparties' current debt they
  see (default none; owner only). Shown where the manager pays them (card «پرداخت به تأمین‌کننده» → «مرکزی», cash
  report «پوز X» on a central account) and in one list on their home page: name + current debt only — no invoice,
  history or other branch's payment; an unticked amount never reaches the page (server). The figure is the one
  counterparty balance (`parties.services.account`), equal to the owner's and central's. Paying more than the shown
  debt → a neutral note, saving allowed; no note for an unticked counterparty. No money calculation changed.
* [DONE-REVIEW] (owner 1405/10/04 (2026-12-25), D-110, T-093a) **Warehouse stage 2, first half: central purchases by
  item.** (A) Every item has a group — «سردخانه» (the 12 existing items) or «افزودنی» (more groups later) — and a buying
  unit; additives never appear in «فروش به شعبه», branch pages or cold-storage lists. The owner defines additives on
  «کالاها و قیمت‌ها» (name, buying unit, starting price); none is created by Claude. In each cold item, OWNER ONLY, a list
  of additives (additive + amount for 100 kg bought, no price typed): each row takes the additive's latest purchase
  price (or the starting price until the first purchase); the sum replaces the single additives cost; no rows = the
  typed cost; a row without any price is named (owner only) and never blocks. The list, its amounts and sum are never
  sent to the central manager, branches, partners or accountant; the log writes only «changed» for the rows; no additive
  name or amount in code, tests, docs or logs. Everything versioned with an effective date. (B) «ثبت خرید» for the
  central manager (and the owner): supplier (central counterparties), date, rows (item, quantity in its buying unit,
  price), total computed, frequent items first; **no payment field, never a payment** (payments stay exactly as today).
  One purchase = exactly ONE supplier invoice entry through the existing `save_entry`, in the same transaction; it is
  the only record of the debt; amount = Σ rows. «ثابت»: the owner's price, visible, not editable (not defined → typed +
  notice to the owner); «روز» and additives: typed on each invoice. An item not in the list: name typed, counts in the
  debt, waits for the owner (define / connect), never blocks. Ready packs from the owner's yield and the day's pack size
  (full packs + one partial pack with its real weight; pieces from the usual piece weight), shown live, correctable, both
  numbers kept; no yield / piece weight → typed, never blocks; the owner sees the average real yield from corrections
  and uses it as the new yield from a date with one tap. «Second output» (owner's general link, e.g. raw breast → plain
  breast): one extra field for the raw kg going to the second item (empty = 0), one raw price, each product its own
  yield, additives and packs. Latest purchase price: «روز» items and additives = quantity-weighted average of the latest
  purchase day on or before the invoice day, else the starting price; «ثابت» = always the owner's price; a new owner
  version never brings back an old purchase price; a new price affects later branch invoices only; each branch invoice
  line stores the purchase price and additives cost it used (also when edited); page and stored price from the same
  calculation. **25 % lock** (fixed in code): a «روز» / additive price more than 25 % from the last purchase day (or the
  starting price) cannot be saved by the central manager — correct it or send it to the owner (not in any debt until
  approved); the owner may approve a real special price; no earlier price = no check; an edited purchase is left out of
  its own comparison. The old amount-only form stays, folded. (C) Create, edit, void and the owner's full delete with
  restore change goods and debt together in one transaction; the central manager edits own purchases (edit log owner
  only), the owner any day; no other path may change only the amount of a goods-purchase entry (✎, void_entry, T-075
  edit / void pages, full delete of a counterparty refuse or lead to the purchase page); a late or changed purchase
  corrects the following days on read. «شروع رسمی» untouched. Version label stays 1.8.
* [DONE-REVIEW] (owner 1405/10/05 (2026-12-26), D-111, T-093c) **Shortages, names, messages, sales files.**
  (A) The till must never be short: every shortage, however small, is shown as it is, in red, for every role that sees
  it. No text, tolerance or learned range calls it normal or acceptable or hides it; the guess (D-083) is removed. (Superseded 1405/10/11 (2027-01-01) for the estimated bags / containers of T-110 part F only, D-130.) The
  alert limits (D-074, now called «حد هشدار کسری») and all calculations are unchanged. Counterparties and their POS
  («پوزهای X»): add and edit OWNER ONLY, also by direct address; managers keep payments and the cash report.
  (B) The owner sets a display name for every person and for the exit letters A, F, M, O, H; it shows in the whole app,
  past days included; empty = the usual label. Usernames, access, stored letters, order and calculations never change.
  (C) Messages: the sender chooses one or several recipients. Branch manager → owner, partners, central manager (never
  another branch, not even listed); central manager → owner, partners, branch managers; owner and partners → everyone;
  accountant → owner. Visible to the sender, the recipients and the owner only, files included; the owner reads the others'
  messages in «همه‌ی پیام‌ها» without an unread mark; no page says that only the recipient can see a message. A reply goes to
  the sender. Old messages stay for those who could see them. (Superseded in part 1405/10/06 (2026-12-27), D-117 / T-100:
  the partners also see every message with its replies; see D-117 (3).)
  (D) Sepidz sales files: the branch comes from the user, never from the file name; the date is confirmed by a person; the
  same night again replaces the old file and never counts twice; items by code; rial; zero-price rows apart; a wrong file changes
  nothing. Missing nights from 1405/10/01 (2026-12-22) = a neutral reminder. The rows have NO effect on stock, cash, cards or any account; a month
  file is for monthly analysis only and is never added to night files. «تحلیل فروش»: owner and partners; a branch manager
  sees only the files of the own branch. Original files: private folder, in the nightly backup, copied once each.

* [DONE-REVIEW] (1405/10/05 (2026-12-26), D-112, T-093b) **Stock, count and waste of central** (cold items only; branches stay preview).
  Stock at the end of a day = the latest real count or the owner's «شروع از این موجودی» (whichever is later) + ready goods of
  purchases − goods of every not-void item invoice (pending and sent-back too: «در راه») − returns with an item − waste of
  the days after it. A count is the stock at the END of its day. No count yet = «داده ثبت نشده»; a purchase or return
  without a known amount = «ناقص» until the next count; never zero or a guess. Packs of different sizes are kept apart.
  «کسری / اضافه» = counted − computed without that count, measured once; the first count has none. Typed counts never
  change; late or corrected entries change the later figures by themselves. An empty item is not counted;
  a half-filled one is kept as typed but «ناقص» (no base, no shortage) until the empty field is filled.
  Counts, waste and starts never create or change money. «مرجوعی بار»: the debt goes down exactly as before; with an item
  and its weight the stock goes down too. Deleting or restoring a purchase, an item invoice or a return moves goods and
  debt together. Owner: everything, any day, «شروع» + undo, full delete + restore. Central manager: enters and corrects
  central's own counts and waste (not the owner's) in the same window as its purchases; never sees yield, additives,
  overhead share or the adjusting percent here. Partner: looks only; accountant: only the stock and item pages. Branch
  managers: 404. A last count older than 7 days = a neutral reminder.
* [DONE-REVIEW] (owner 1405/10/05 (2026-12-26), D-113, T-093f) **Sales file in the cash report, tidy storage.**
  The Sepidz file of ONE night is sent from «گزارش صندوق» of that day: a box right under «مصرف ذغال» (branch manager of
  that branch and the owner upload; partners see the state and open the file; accountant and central manager: no box).
  The file is saved for the day open in the cash report, without typing a date. A different date, a month or another
  branch in the file name, a file already saved for that day, a new file without the invoices of the old one, or the same
  file already saved for another period = a neutral note; the person chooses (save for the cash day, for the date in the
  name if it is not in the future, or cancel). The same day again = replace; the old file is kept, never counted.
  A missing file never blocks the cash report. Uploading never reloads the page: unsaved cash numbers stay.
  The page «فایل فروش» stays for month files, several files at once and the list (by branch and Jalali month).
  Originals: `<uploads>/sales/<branch code>/<Jalali yyyy-mm>/<branch>_<yyyy-mm-dd>.xlsx` (month file
  `<branch>_<yyyy-mm>_month.xlsx`; a later file of the same period `_v2`, `_v3` …), outside git and any public route; a stored
  file is never overwritten, renamed in place or deleted. Backup: each file is copied once on the server and sent once to
  the owner's PC (only files of the last 14 days are sent; the complete list is always checked); on the PC the same
  readable folders in `backups\server\sales-files`, every date folder complete through links. No effect on any money
  figure, stock or balance (D-111 unchanged). «شروع رسمی» stays off.

* [DONE-REVIEW] (owner 1405/10/05 (2026-12-26), D-114, T-093g) **Warehouse groups managed by the owner.**
  Only the owner creates, renames, orders and switches off groups («انبار» → «گروه‌ها»; everyone else 404, also by direct
  address). «سردخانه» and «افزودنی‌ها» keep every rule they had (yield, additives list, second output, packs; additives
  owner only, never sold, never in branch pages, cold lists or stock); they can be renamed, never switched off or deleted.
  No group is created by code. A group with items (active or not) is never deleted; switched off = hidden from entry
  forms, old records stay visible; only an empty group may be deleted. Each group has a count method (full packs +
  partial pack / number only / weight only; number and weight fix the unit of its items) and a rhythm (weekly / end of the
  Jalali month); a change applies to later counts only — every count keeps the method it was typed with. Item form: the
  group is the first field (choose or type a new one). A simple group needs name, buying unit, pack size if any, price
  type and starting price, overhead share and screw; its price uses the SAME formula with an empty yield / additives cost
  having no effect (per piece for a piece item without a piece weight; a pack bought = price ÷ pack size per unit). The
  rule is kept on each price version, so moving an item never re-prices an old invoice line. Moving an item keeps its
  history, prices, stock and old invoices; a move that would make its stock, additives list or a link meaningless is
  stopped with a message. The buying unit no longer changes once an item has purchases. Every warehouse page with items
  shows the groups first (large buttons, choice remembered; one usable group = no choice); one supplier purchase or one
  branch invoice may hold items of several groups (one entry, one debt). New groups are stocked, counted, wasted,
  returned, started and deleted / restored at Central with the same code as cold storage; a count belongs to one group;
  the reminder follows the group's rhythm. Branch stock and counts stay preview. «شروع رسمی» untouched (off).

* [DONE-REVIEW] (owner 1405/10/05 (2026-12-26), D-115, T-094) **Branch cold storage connected to nightly sales.**
  Branch stock, count and waste use the SAME code and rules as central. An owner-only switch per place («انبار» → «روشن
  بودن انبار هر مکان»): Central and Fatemi on; Shahin and Shahrara preview until the owner switches them on. Branch stock =
  last real count + item invoices confirmed by the branch − goods returned to central (with item) − waste − sales use.
  Pending invoices = «در راه», not in stock; amount-only invoices change no stock; before the first count «داده ثبت نشده».
  A count is the stock at the END of the chosen day (same rule as central) and may be entered later; the first count needs
  no approval and creates no debt. Cold storage at a branch: full packs + partial pack, kg in the bain-marie, skewers in
  the fridge (with the item's «سیخ از هر کیلو»); raw numbers stored as typed. Waste: item, amount, reason. A return to
  central may carry item + amount: branch stock down, central stock up; the money rule of returns is unchanged. Owner only:
  «شروع از این موجودی», full delete and restore; managers edit their own place (log hidden, owner sees it).
  «آنالیز غذاها» (owner only, also by direct address): one table for all branches by dish CODE; each branch deducts from
  its own stock; rows of item (skewer / piece / grams of ready goods) or koobideh skewers; factor «سیخ از هر کیلوی آماده»
  per item (never the raw skewer weight of a dish name); new codes of the sales files appear as «بدون آنالیز»; changes
  «از امروز به بعد» or «اصلاح از اول»; an empty dish filled later counts back. Koobideh is CONFIDENTIAL: the owner types
  what one skewer of each size takes; until then it is not deducted; the log says only «تغییر کرد»; no recipe in code,
  docs, tests, logs or exports. Sales use: by itself when a night file is saved / replaced / deleted; summed by code (free
  rows count); ONLY nights after the last count; month files never; three Sepidz layouts. A missing night or an incomplete
  analysis = shown neutrally and the count difference is «ناقص», never a shortage; a night file without a staff meal =
  a neutral reminder. «دسترسی باز پایلوت» (ONE owner switch, on; docs/PILOT_RELAXATIONS.md W1–W2): the 25 % price
  difference warns and saves (listed for the owner; waiting purchases unchanged); the central manager may set the purchase
  price of «ثابت» items, add an item and set pack sizes (from today, logged, seen by the owner). Always closed: yield,
  additives, overhead share, adjusting screw, «آنالیز غذاها»; branch managers never see the price per kg; «شروع رسمی» off.
  Central waste: one form — «برگشت به تأمین‌کننده» (stock and the supplier's account) or «ضایعات جزئی» (stock only); a
  loss already inside the purchase is not entered again.

* [DONE-REVIEW] (owner 1405/10/06 (2026-12-27), D-116, T-095) **Navigation, dish analysis, warehouse groups,
  interchangeable items, loads, charts.**
  Navigation: switching branch keeps the same page and section (a record page → the list page of the other branch);
  the owner's active menu heading stays the one he came from; «بازگشت» goes one step back (same section, date, scroll).
  «آنالیز غذاها» (owner only): one row editor; the unit follows the item and can be changed; a dish may contain other dishes
  (count or fraction, several levels; a loop is refused; a change of the inner dish reaches every outer one); shown name,
  «دیگر فروخته نمی‌شود» (records stay), dishes added by hand; dishes incomplete only because of koobideh = one line.
  Koobideh: every size on one page, one save, grams the default unit; still CONFIDENTIAL and empty until the owner fills it.
  Starting values given by the owner himself in the T-095 prompt (exception to «no amount in code» of D-115, which stays
  valid for koobideh and every other recipe): «سیخ از هر کیلوی آماده» 2.9 for marinated breast and boneless thigh; code 200
  = 31 g «سینه مجاز»; code 24 = 90 g and code 27 = 180 g stew meat; code 125 = 1 bone-in chicken — written only where the
  value was still the untouched starting value or empty, from the start; a typed value is never overwritten.
  Warehouse groups: a dish may use items of every group (one item for central and the branches). Additives are stocked and
  counted at central and the branches with their own count rhythm; central processing does not deduct additives yet; the
  amounts of the additives list stay owner only; no first count = not deducted, never negative.
  Interchangeable items (owner only; staff never see a group or a share): the use of the group total is fixed, the split
  between the items is an estimate from the usual share (only when the shares of a group are complete); shortage or surplus
  is judged on the group total, never per item; after each count the real average share per place, «دور از معمول» beyond
  10 points. Branch waste «پشت‌چرخی»: kg only, on the day; lowers the ONE group the owner links one to one; stored and
  deducting nothing until linked; a later link counts back. A member taken out of a group is switched off, never deleted.
  «+ تعریف جدید» in place on the warehouse lists: name, group, unit; similar names first; only the owner and (pilot on) the
  central manager.
  «بدون هزینه» (owner only, item invoices only): the goods move, the amount is 0, no debt, marked on both sides, logged;
  the owner undoes it with his own correction. (Superseded in part 1405/10/06 (2026-12-27), D-116: T-092 rule «after
  «شروع رسمی» nobody — also not the owner — changes only the amount» has this ONE owner exception.)
  Forgotten load: «احتمالاً باری ثبت نشده» for the central manager and the owner (sales brought a branch item near or below
  zero with no load; or a central shortage equals a branch surplus of the same item); a prefilled form, nothing saved
  without confirmation, the real day kept.
  Display only: in the counterparty statement and «حساب با مرکزی» the lunch and dinner POS of one branch on one day are ONE
  card with the sum; the sales charts and their tables in million toman (stored values stay rial); the site visits chart
  and click statistics (per kind, per 100 visits, week against week).
  [DECIDED, not built] «ثبت خرید» for branches and missing invoice numbers of a branch's sales file (BACKLOG).

* [DONE-REVIEW] (owner 1405/10/06 (2026-12-27), D-117, T-100) **Selected date, central expenses, messages, cash note,
  goods exits, share balance of exits.**
  (1) Moving between pages never changes the selected date — every dashboard, every role (menus, branch switch, back,
  return after saving). One shared rule: `core.dayselect` (the chosen day lasts until the calendar day changes).
  (Superseded for the main dashboard only 1405/10/07 (2026-12-28), D-120 / T-102: the dashboard always shows the
  current state and neither reads nor changes the chosen day; between all other pages (1) stays as it is.)
  (2) The central-expenses window counts EVERY central expense paid by ANY branch — central staff, misc, rent, bills and
  the rest (= the records that already lower the branch's debt to central: «خروج مرکزی», central staff payments, a
  «پرداخت به مرکزی» made from an ordinary expense), each once; never the direct «پرداخت بدهی به مرکزی», «پوز X» or a
  barat to a central supplier. Debts and balances unchanged; the usual-pattern warning uses the corrected totals.
  (3) Messages: partners see ALL messages between owner, partners, central and branches, with every reply; a partner
  reading never changes anybody else's unread mark. Branch managers, central manager and accountant still see only their
  own. (Supersedes «only the owner sees all», D-111 (C).) The old branch messages (T-009) stay owner only.
  (4) Cash report: one optional «توضیحات» at the bottom of each night's report, saved with that day (older versions kept,
  audited), seen by the branch, the owner and the partners; never required, no effect on any amount.
  (Superseded in part 1405/10/09 (2026-12-30), D-123 / T-104: real exit amounts of persons only for the owner —
  everyone else sees them ÷ the share; the central manager also records A / F / M goods from central. See D-123.)
  (5) Goods exits: A, F, M record taking goods from CENTRAL (item, amount, date) — central stock goes down. O (Shahin)
  and H (Fatemi) take goods from THEIR OWN branch, recorded by whoever may already record that person's exits; that
  branch's stock goes down where it is in use; no new debt to central. Value = the central-to-branch sale price valid on
  that date, stored with the record; no price = the goods are saved, «بدون قیمت» is shown, never counted as zero. Shown in
  that person's exits, marked as goods; never changes cash, card balances or central / supplier debts. Delete (owner,
  restorable) and void (writer or owner, with a reason) correct stock and exits. Exit access rules unchanged, checked on
  the server.
  (6) Share balance of exits (display only, no money moves): group 1 = A, F, M over all branches plus their goods from
  central, shares A 1, F 2, M 3; group 2 = Shahin only, O 25 % ↔ Dorin (A + F + M exits in Shahin) 75 %; group 3 =
  Fatemi only, H 15 % ↔ Dorin 85 %. Per share = withdrawn ÷ share. «خروج مرکزی», deleted and rejected exits are not
  counted; goods from central count in group 1 only; a goods exit without a price is shown «ناقص», never zero. Monthly
  view; the imbalance carries into the next months (this month + «برداشت ماه‌های قبل» = «جمع برداشت»; wording
  corrected 1405/10/07 (2026-12-28), D-120 / T-102 — was «مانده از ماه‌های قبل»: the opening is money already TAKEN,
  always added to the withdrawals, never a remaining amount); the highest cumulative
  per-share is red, the others see how much more to take to be level; all level = nobody red. Opening per group, OWNER
  ONLY: a start date and the TOTAL each side had withdrawn before it (rial, never divided by the share — D-120); editable,
  logged, undoable; until it is entered only the
  withdrawals, no red, no balance. The shares are settings only the owner changes. Owner and partners see all three
  groups; O and H see only their own group, Dorin as one sum (never A, F or M separately) — enforced on the server.

* [DONE-REVIEW] (owner 1405/10/07 (2026-12-28), D-120, T-102) **«سهم خروج‌ها» = withdrawals; the dashboard = now;
  the T-101 guard in both directions.**
  (1) The opening of a share group is the TOTAL money each side had already WITHDRAWN before the start date (rial, never
  divided by the share, saved exactly as typed). It is always ADDED to the withdrawals (`finance.shares.view`, formula
  unchanged) and is never shown as «مانده». The page reads «برداشت ماه‌های قبل» + «برداشت این ماه» = «جمع برداشت»;
  a start date inside the month shown (not its 1st) reads «برداشت پیش از <date>» / «برداشت از <date>». «برای برابر
  شدن: … ریال دیگر» is the only "may still take" figure. «مانده» stays correct for cards, cash, debts and suppliers.
  (2) Start date inside a month: exits (and priced goods exits) between the 1st of that month and the day before the
  start date count only if they are inside the typed amounts. «سهم‌ها و شروع» shows each side's sum of them and offers
  «شروع از اول ماه» (the same amounts with the 1st as a new version: logged, «برگشت» works); «سهم خروج‌ها» shows the
  owner (only) one line with a link while this is so. A group without an opening gets the 1st of the current month as
  its suggested start date. Nothing is moved or changed automatically.
  (3) The opening form: each amount field says it is the TOTAL before the start date, not divided by the share; a live
  preview (owner only, writes nothing) shows per side the total, «هر سهم», who is red and «برای برابر شدن» for the
  current month — the SAME server calculation as the page (`finance.shares.preview` → `view`), no copy in JavaScript;
  an empty / invalid field is named, never a guessed zero; without JavaScript the form still saves.
  (4) The main dashboard (`home:dashboard`, `owner:dashboard`; owner, partners, the three branch managers) ALWAYS shows
  the current state: it neither reads nor changes the day chosen on other pages, also with «date» in its address.
  Up to TODAY: «خروج‌ها» with all its sheets and per-person lists (1st of this month … today), «حساب با مرکزی»,
  «هزینه‌های مرکزی از …», «بدهی به طرف‌حساب‌ها». By the 15:00 rule (`report_day`, unchanged): branch sales, contest /
  target, charts, the monthly shortage / surplus with its card warnings, the daily expenses in «سایر». No date picker on
  the dashboard. A card link to a dated page carries the card's day explicitly («حساب با مرکزی», «ثبت خروج», «خروج
  کالا», «سهم خروج‌ها», «حساب شعب با مرکزی», «صفحه‌ی کارت» of the card warnings, the sales history); such a tap counts as
  choosing that day; menu links keep the chosen day. The central manager's first page and the accountant's chooser are
  unchanged. Replaces D-117 (1) for the dashboard only and «a chosen date wins» of T-092 / D-108 (A2).
  (5) An old mismatched document (T-101) is protected in BOTH directions: the owner's ✎ on its central payment or its
  barat (any field, also only the note) and the central page edit of a card «پرداخت بدهی به مرکزی» are refused until the
  owner picked the right figure on the expense page (`resolve_doc`); the owner may still void it.

* [DONE-REVIEW] (owner 1405/10/09 (2026-12-30), D-121, T-105 part A) **Sales files: the app finds the sales date; names
  by sales date.** (Supersedes «the date is always confirmed by a person» of D-111 / T-093c and the box notes and the
  month folders / «_vN» names of D-113 / T-093f.)
  (1) Managers NEVER enter the date: no date field, no question, no warning (page «فایل فروش» and the box in «گزارش
  صندوق» = one upload; the open day of the cash page is not used as the date). The app finds it with ONE function for
  all three branches (`salesfiles.dating.decide`), strongest first:
  MAIN PROOF: the file total (Σ «جمع کل» of the rows) against «کل فیش» of the branch's complete cash report of one
  working day (all shifts). An exact match with one free day sets the date, even against the time; a group of files
  uploaded together is matched together, each day once; equal totals on two days → the invoice numbers, else doubtful.
  A small difference (≤ 5 %) is never «exact»: the nearest day and the difference are shown to the owner. A «کل فیش»
  written FROM a sales file (origin «file», filling not built — built in T-107c, D-128, read live) is never proof. Without a typed «کل فیش»: the money
  really collected (= «کل صندوق», the figure of کسر و اضافه = کل صندوق − کل فیش) — never exact; it decides only when
  one day is clearly the nearest (≤ 15 % and the second clearly farther) AND the time or the invoice numbers agree;
  otherwise doubtful with the nearest two days and their differences (never a day because a shortage looks smaller).
  TIME: a working day runs until 12:00 noon of the next day (Asia/Tehran); the date + time in the file name (Sepidz
  export moment) or else the upload time; a date without a time in the name = that night.
  INVOICE NUMBERS (layout «لیست اقلام فاکتور ها»): the file must fit between the neighbouring nights; they may prove
  the one free night (a late file, several nights uploaded at once).
  (2) The same content as a live file of the branch = a duplicate: not stored again, never deducted twice. A corrected
  re-upload of the same night (same working day of upload, or overlapping invoices) replaces it as before. A night taken
  by other sales, or evidence that disagrees: never replaced silently — both kept, the new one HELD (no stock effect,
  not in «تحلیل فروش») unless the invoice numbers prove a free night.
  (3) Only the OWNER sees doubtful files: one line «تاریخ فایل فروش» in «منتظر شما» (branch, file, suggested date,
  reason); one tap confirms or picks another day (a counted file on that day is replaced, kept); name, folder, stock and
  analysis follow at once. A file waiting for a cash report is checked again by itself when a cash report of the
  branch is entered or edited; a held file that is then proven gets its date; a counted automatic date that is
  contradicted is NOT changed — the owner sees it. A date the owner confirmed never changes by itself. Read only: this
  never changes a cash report, a sales figure or a debt.
  (4) Names: the stored file = sales/<branch>/<Jalali sales date>.xlsx (1405-10-02.xlsx; month file 1405-08.xlsx; a
  second live file of the same date «-2»); replaced / voided files sales/<branch>/old/<date>_f<id>.xlsx (never the name
  of a live file). A date change, replace, void or restore (owner, voided files only) renames at once; the database
  path and the file on disk always agree (one transaction, files put back on any error). The upload name stays in the
  record and the log. Existing files: `manage.py sales_files_tidy` (rehearsal by default; names only, never contents;
  never deletes; twice = nothing); its date check only marks a disagreement for the owner — no date with a stock effect
  changes without the owner.
  (5) Backup: the server's sales store is a mirror of these folders (a store file found nowhere else is kept aside); the
  PC gets the same plain files in backups\server\sales-files\<branch>\, a renamed file is renamed there by its SHA-256,
  an old name is removed only when its bytes are kept under the new name.

* [DONE-REVIEW] (owner 1405/10/09 (2026-12-30), D-123, T-104) **Exit amounts per share for everyone but the owner;
  central manager goods exits; ✎ messages; dish name; charcoal key; warning before saving.**
  (1) Real exit amounts of persons are the OWNER's only. Everyone else who sees shares or exits of persons (partners, O,
  H, a manager «همه» / «فقط خودش», any other role) sees every such figure ÷ the share, labelled «به نسبت سهم»: in «سهم
  خروج‌ها» each card shows only the name, «برداشت این ماه (به نسبت سهم)» = this month ÷ the share, and «برای برابر شدن:
  … ریال دیگر» or, for the highest, «بیشترین برداشت، با ماه‌های قبل» — never the earlier months, «جمع برداشت», the real
  amount, the cumulative per share or an opening. The home «خروج‌ها» window, its sheets, every per-person exit list and
  the goods exits follow the same rule (single records and totals ÷ the share). The unit = the share sides of today's
  «هر سهم» (A 1, F 2, M 3; Shahin O 25 / Dorin 75; Fatemi H 15 / Dorin 85; one function `finance.exitshare.Units`); no
  unit = «—», never the real amount. Enforced on the server: the hidden figures are never sent. The CALCULATION does not
  change (openings and earlier months stay in the comparison, in who is red and in «برای برابر شدن»). Unchanged: the
  forms where a permitted person records / edits an exit, the cash and card pages with their totals and balances, the
  accountant's single exits total. The owner sees everything and, on tap, every withdrawal and goods exit of a side
  (date, real amount, source, who recorded it), newest first. «سهم‌ها و شروع»: beside «شروع از اول ماه» the line «فقط
  وقتی این خروج‌ها در مبلغ‌ها نیامده‌اند». (Supersedes the real-amount views of D-117 (6) / D-120 for non-owners.)
  (2) A branch or central manager's ✎ on a confirmed invoice: before saving a note names the fields that go into the
  proposal; after saving a message names every changed field that was NOT changed. No rule change.
  (3) The central manager records goods exits for A, F and M from the central kitchen only (never O or H, never from a
  branch); day = the central edit window (`central.services.can_edit_invoice_day`), no future day; central stock goes
  down, the exit counts in the shares as before; no money or debt changes. They see the live goods exits of central (who,
  which goods, quantity, date — never a value), void only their own records (the owner any); the name in the central
  stock history follows the same visibility. They never see cash exits, «سهم خروج‌ها», the home exits window or a
  total per person. (Replaces that part of D-117 (5): «from central — the owner and the partners».) Accountant and
  branch managers unchanged.
  (4) Dish analysis: the dish name with a visible ✎ (saved in place, no unsaved row lost); «تحلیل فروش» shows the same
  name, display only (matching stays by code; a confidential dish keeps the file's name).
  (5) «زغال» is linked to «مصرف ذغال» by its fixed key «charcoal» (data migration warehouse/0017), not by its name.
  (6) Warning before saving (PILOT: warn only, never a new block; existing blocks unchanged): ONE mechanism
  (`core.prewarn`), one window after «ثبت» with every warning of that form, «اصلاح می‌کنم» / «درست است، ثبت شود»;
  checked on the server; nothing saved before the confirmation; the confirmation holds only for exactly the figures
  shown; an ✎ warns only about what changed; «usual» only from ≥ 5 recent own records; a warning never shows a figure the
  role may not see; a record saved in spite of a warning keeps it in the edit log with a small mark on its row; the
  owner gets one line in «منتظر شما» with a count, «دیدم» clears it. No rule, amount or balance changes because of a
  warning. Limits and the table of warnings: docs/DEVELOPER_GUIDE.md §13. Stage 1 connected the card page (expense,
  supplier payment, exit) and «خروج کالا»; the rest = BACKLOG «هشدار پیش از ثبت — مرحله ۲».

* [DONE-REVIEW] (owner 1405/10/09 (2026-12-30), D-124, T-106) **A salary change never touches earlier months.**
  (1) A monthly salary changed on any day of a Jalali month counts from the 1st of that same month and for all later
  months. Earlier months never change, settled or not (example: changed on 29 Dey = counts from 1 Dey; Azar stays as it
  was). Same rule for the three branches and the central staff. The month is the Jalali month of the day of the change
  in Asia/Tehran. Two changes in one month: the last one counts for that month.
  (2) The FIRST salary ever entered (at hiring, or later for a person saved without a salary) counts «از ابتدا», so
  months that were «ناقص» get calculated. Clearing a salary = «ثبت نشده» from the current month on (those months
  «ناقص», never zero); earlier months stay calculated. Saving other fields never changes a salary.
  (3) Each month's pay (daily pay, base, leave bonus / deduction, half days, absence, overtime, payable, remaining,
  settled, the balance, the final settlement, warnings, which month a payment settles) uses the salary OF THAT MONTH.
  (Supersedes the reading of ONE current salary for every month, T-011a / D-057.) Who may change a salary is unchanged
  (D-093: the owner; others only the first salary). Every change is audited with the old amount, the new amount and the
  month it counts from. The person form says «از ۱ {ماه جاری} حساب می‌شود؛ ماه‌های قبل تغییر نمی‌کند»; the person page
  shows the salary history (month, amount) to those who see the salary.
  (4) The update itself changes no figure: each person gets one «از ابتدا» row equal to today's stored salary.
  (5) Earlier months already wrong because of a change before this update are NEVER repaired by themselves (no
  migration, command or page view). The owner's page «اصلاح حقوق ماه‌های قبل» (one line with a count in «منتظر شما»)
  lists each person whose edit log gives an earlier worked month another salary than the one used now (not: months
  inside «شروع از این موجودی»; a salary that went back to the old amount within the same month). Per person: the
  changes from the log (date, who, old, new), each affected month now and after (payable, remaining, settled), and the
  payments recorded after the change that belong to that month — shown only, fixed by hand with ✎. The owner chooses
  «همین مبلغ درست است» (amounts prefilled from the log, editable) or «این تغییر اصلاح اشتباه بود؛ ماه‌های قبل همین
  بماند»; a preview comes first; one person at a time; if data changed since the preview it is shown again. Confirming
  writes only the salary history rows (a row of a newer normal change keeps its amount unless the owner types another);
  audited before / after; a decided difference does not come back unless a new one appears. Opened from a person
  («بیشتر», owner only) the same page is the ONLY way to correct a wrongly typed salary of an earlier month later on.

* [DONE-REVIEW] (owner 1405/10/09 (2026-12-30), D-122, T-105 part B) **Dry goods, disposables, detergents, drinks;
  buying packages with a changeable size.**
  (1) Stock is kept in a base unit: عدد, کیلو or لیتر (لیتر added: decimals like کیلو). A goods item (not cold storage)
  may have a buying package: a name (کارتون، بسته، حلب …) and its usual content in the base unit, set and changed by the
  owner any time (item page, or «نیاز به تکمیل»). It is only a starting value.
  (2) Purchase line of such an item: number of packages + loose units, the content prefilled and changeable for THAT
  line only (saved on the line); the total in the base unit is shown live. qty = packages × content + loose; the price
  typed = one package; the line amount = packages × price + loose × price ÷ content, rounded ONCE (half up) = the exact
  figure of the supplier debt. Earlier purchases, stock and the item's usual size never change. One item = one stock;
  packages of different sizes are kept apart in stock and counts (the count asks for every size in stock). An empty
  content never blocks: the quantity is then typed in the base unit.
  (3) Prices are compared, averaged and used per BASE unit (a carton of 1000 is no price jump against one of 500); the
  25 % lock compares per base unit; same lock rules as before; old purchase lines read exactly as before.
  (4) Dish analysis stays «گرم» / «عدد». A liter item in grams needs the owner's «گرم در هر لیتر» (optional; oils start
  with 920); without it the row shows «نیاز به تکمیل» and nothing is deducted (never a wrong number). Cold storage
  keeps its own versioned pack weight (unchanged).
  (5) An item's unit may be changed by the owner only until its first purchase, sale, count, waste, start or analysis
  row; then it is locked.
  (6) The owner's list (groups: ظروف و بسته‌بندی، مواد غذایی، برنج، شوینده و بهداشتی، نوشیدنی و ماست، زغال) is loaded by
  the data migration warehouse/0016: an existing group / item (name ignoring spaces, half-spaces, ي/ی ك/ک) is used, never
  duplicated or overwritten (only empty package fields filled); no price, no stock, no purchase, no debt; «؟» / uncertain
  sizes marked «نیاز به تکمیل» (owner only). An item without a price is usable for quantities.
  (7) «زغال»: the branch use is read live from «مصرف ذغال» of «گزارش صندوق» (no second record).
  (8) Owner only: filter «نیاز به تکمیل» with its count on «کالاها و قیمت‌ها» and a quick list (unit, package, content,
  grams, purchase price per base unit from today) with ONE save, all or nothing, typed values kept on an error.
  Access unchanged: branch managers never see purchase prices.

* [DONE-REVIEW] (owner 1405/10/07 (2026-12-28), D-118, T-099) **The simple warehouse.**
  (1) «انبار» is a main menu item for every role that has it, once; the phone menu stays one row (shorter words on a
  phone). Central manager: «شعبه‌ها، خرید، انبار، بیشتر» («پرسنل مرکزی», «قرض کالا» under «بیشتر»).
  (2) A count = the stock at the END of its day. Records of that day (and before it) are inside it; a waste of a counted
  day never lowers the stock again and the page says so. One item per page, a summary before saving: an EMPTY bain-marie
  or skewer box = «نداریم» (0), an item not touched = «شمرده نشد» (nothing saved, never zero); the difference with the
  system only in the summary.
  (3) Waste: item tile, one box, reason with one tap (typed text wins), «امروز / دیروز». Branch «پشت‌چرخی» on the same page.
  (4) Central purchase: one job per page — «خرید کالا» (supplier one tap, the last purchase price filled in, changeable),
  «فاکتور بدون کالا» and «برگشت به تأمین‌کننده» (ONE page; same saves as T-075 / T-088). Item invoice: branch one tap,
  packs + / −, «امروز / دیروز / پریروز».
  (5) Owner: «موجودی همه‌جا» (items × places, owner and partners), «کسری و اضافه» (latest count or this month; shortage red,
  surplus green; rial value = the central-to-branch price of that day, owner and partners ONLY; managers see the quantity
  of their own place; not the accountant), one box «برای بررسی شما» with every waiting list, «تنظیمات انبار» (place
  switches, «شروع رسمی», pilot). Nothing deleted.
  (6) Dish analysis (owner only): each row = one choice from every ACTIVE warehouse item of every group and every dish
  (also without analysis; never itself or a dish that contains it) + an amount. Unit only «گرم» (kg item) or «عدد» (piece
  item, dish), shown, never chosen; a unit change never keeps an old number; an implausible amount (under 5 g, over 5000 g,
  over 30 pieces) needs «بله، درست است». Every live skewer row became grams = skewers × 1000 ÷ «سیخ از هر کیلو», 3 decimals,
  half up (same stock within 0.001 kg); the typed count is kept; without a factor the amount is empty (not known).
  «سیخ از هر کیلو» stays only for counting skewers in a branch fridge.
  (7) Koobideh 110 / 150 / 180 = the dishes 5 / 30 / 4: the same page and rows, the rows seen by the owner ONLY (server),
  the log writes only «تغییر کرد». A dish with koobideh contains dish 5 (or 4 / 30) with the same count IN PLACE of the
  old row; a dish the owner saved himself is not overwritten (its old row reads as before until he saves it).
  Money, access, prices, debts and balances: unchanged.
* [DONE-REVIEW] (owner 1405/10/07 (2026-12-28), D-119, T-101) **One change, every place.** Every add, edit, date change,
  void, delete or restore in one place shows at the same moment in every related place (cards, cash, both central
  debts, warehouse, invoices, purchases, personnel, partner exits, home page, reports), all branches and central, every
  role that may edit; the owner never corrects the second place by hand. Standing rule: one event has one source
  record; other places read it live; if a copy is unavoidable, one sync function updates it in the same transaction on
  every path; a figure fixed on purpose is on the list (docs/DEVELOPER_GUIDE.md §12) with the reason.
  (1) A payment to a central supplier is ONE document: expense + barat + central payment always have the same amount,
  date and void state; the expense leads, the owner's ✎ on the barat / central payment changes the expense. Another live
  payment from the same expense: the document's part = expense − those; refused at zero or less. A plain central
  payment that is the only live payment and equals the whole expense follows amount, date and void; a partial one stays
  as typed (double-use guard kept). (Supersedes «void the payment first» for these payments; line «Guards:» above.)
  (2) A cash report moved to another date takes its automatic settlement, its hand-made central payments, its customer
  debts and their payments to the new date.
  (3) Old mismatched records are never repaired automatically: the read-only `manage.py check_links` lists them; the
  owner picks the right figure in the app (a manager gets «مالک باید تأیید کند»).
  (4) The ✎ gives the same result as the normal page: staff payment person / kind / salary month (a saved link holds by
  the employee id; a renamed person's payments show the new name), end of work only with last day + reason (period
  closed), a manager's ✎ on a confirmed invoice is a proposal (D-084), an owner edit closes an open proposal.
  (5) A purchase request made from an older state of the purchase is closed when the purchase is edited or voided and
  never overwrites it. (6) «قرض کالا» may name a warehouse item (kg / count): an APPROVED loan lowers the lender's
  stock and raises the borrower's, an approved return the opposite; quantity only, no money; old loans unchanged.
  (7) A goods exit «بدون قیمت» takes the price once one is valid for its day; a set value never changes.
  FIXED ON PURPOSE: issued invoice line prices; a goods exit's value once priced; recorded real counts and real card
  balances; «شروع از این موجودی» and every opening; an edit waiting for the other side (confirmed figures count until
  approval); dish analysis «از امروز به بعد»; an announced contest result and an owner figure typed over a computed one.
  No other change to money rules, access or day limits; no new approval step.
* [DONE-REVIEW] (owner 1405/10/10 (2026-12-31), D-126, T-107a) **Staff settlement, rounding, one record.**
  (1) «تسویه حقوق کامل»: the exact amount is shown before saving (server, the same function that saves); unchanged = full;
  lower = an ordinary «تسویه حقوق», the rest stays and the month is open; higher = «تسویه حقوق» + «مساعده» (D-049). If the
  remaining changed in between, nothing is saved and the new figure is shown.
  (2) One page to correct a staff payment (amount, source, date, note) and to void it with a reason: the manager of the
  PAYING branch inside the edit window, the owner always. A payment split into two rows is one payment (void both).
  (3) After an edit: equal to the remaining before that payment = stays full; lower = ordinary, month open; higher = one
  record + the overpay warning. Not full only because salary, bonus or leave changed later: the old rule stays.
  (4) Rounding: from salary month Dey 1405 the final payable (after leave, absence, bonus, penalty, overtime; before
  advances) goes UP to the next 500,000 rial, once, own line «گرد کردن»; zero or negative is not rounded; items, daily pay
  and salary stay unrounded; earlier months never change; a month settled before the update is not opened by rounding.
  (5) One form = one record (expense, exit, staff payment, goods exit). The same amount from a fresh form is allowed.
* [DONE-REVIEW] (owner 1405/10/10 (2026-12-31), D-127, T-107b) **Counterparties and central corrections.**
  (1) «تسویه کامل نرم»: closes the WHOLE remainder of OUR debt without payment; the account becomes 0 and stays active; a
  reason is required. Never when the counterparty owes us, for no role. Not a payment, invoice, expense or card / cash
  movement; never touches branch ↔ central. No opening = refused. Central accounts: owner and partners, any amount. A
  branch's accounts: owner and partners any amount, that branch's manager up to ONE limit for all branches (starts at
  10,000,000 rial; only the owner changes it; 0 = managers may not). Central manager, accountant: no. Void: owner always;
  partner / manager only their own inside the edit window. The owner sees those made by others on the home page.
  (2) The history of a counterparty shows items, weight / count, unit price, row total from the stored rows, only to who may
  see a unit price (owner and central side).
  (3) Goods returns: total = weight (or count) × unit price, or the agreed total typed. Starting price: last live purchase
  from that supplier on or before the date, else the item's last purchase; branch → central: that branch's last confirmed
  invoice (a branch user sees only the total). No price = typed, never zero. Old returns keep their amount.
  (4) A NEW «فاکتور بدون کالا» (purchase or branch): the owner only. Old ones stay counted and follow the old edit rules.
  (5) «مقایسه‌ی قیمت خرید»: last recorded price per supplier, read only, central side and owner.
  (6) «+ تعریف جدید» on money pages: only for who may already define it (counterparty = owner; employee = who may record one).
* [DONE-REVIEW] (owner 1405/10/10 (2026-12-31), D-128, T-107c) **Sales Excel from a phone, «کل فیش» from the file, «دیده شد», no invoice without goods.**
  (1) An uploaded sales file is judged by its CONTENT: a healthy xlsx under any name or type, also alone inside a zip, is
  accepted and stored as .xlsx. Old .xls, PDF, picture, other zip, macros, half or empty file, other columns: refused, each
  with its own sentence. The same file is stored once. After saving the page says for which night, or that the owner confirms
  the date; managers still never enter a date (D-121).
  (2) Refused uploads: time, branch, user, file name, size, type, reason, browser; never content; the owner only, last 30 days.
  (3) «کل فیش» from the file: when nobody typed «کل فیش» on any live report of the day and a counted night file with money exists
  (not held, void, replaced, month or short layout), its total is «کل فیش» of the WHOLE day, marked «از فایل فروش». Read live,
  never stored; no report is created. The file has no lunch / dinner split: the shift columns show «—» and only «جمع» gets the
  figure and «کسر و اضافه», once the whole day is entered. A typed figure always wins; a different one shows one neutral line;
  clearing it brings the file back. Typed only on a shift inside «کل شیفت» while «کل شیفت» has none: «کسر و اضافه» is not known.
  An owner's own «کسر و اضافه» stays; on only one of two shifts the file is not used. Only days from the day of the update.
  Never proof of the file's own date.
  (4) «دیده شد» with the time is shown to the SENDER only, per recipient by name; the owner or a partner reading other
  people's messages does not count and is not shown.
  (5) A NEW invoice without goods between central and a branch: the owner only (button, form, address). Branch managers: central
  records it with goods. Partners: the way to «فروش به شعبه» they already had. Old ones: visible, counted, edited, approved,
  refused, voided as before. While the item forms are switched off the central manager keeps the plain form (T-107b).
* [DONE-REVIEW] (owner, D-129, T-107d, 1405/10/11 (2027-01-01)) **«کل فیش» equals the sales file; one shift; plain invoice; monthly total; warnings everywhere.**
  (1) The typed «کل فیش» of a day and the total of that night's sales file must be exactly equal. Any difference, even 1 rial, is a
  mistake: a clear warning with the exact difference for the owner, the partners and that branch's manager (the neutral line of
  D-128 is Superseded). Never a silent change, never a block; only «عدد فایل را بگذار» puts the file's figure, with history.
  (2) «کل فیش» typed for only ONE shift, whole day empty: the file's total is the day's (Superseded the D-128 «only one of two
  shifts the file is not used»). Both shifts or the whole day typed = the typed figure. No file = as before.
  (3) A NEW «فاکتور بدون کالا»: the owner only, also while the item forms are off (Superseded the last sentence of D-128 (5)).
  (4) «جمع پرداختی هر هزینه در ماه»: owner and partners, read only, from recorded expenses; void ones never counted; similar titles
  under each other, never merged.
  (5) Every writing form warns before saving: one window, warn only, never a figure the user may not see (table: DEVELOPER_GUIDE §13).
* [DONE-REVIEW] (owner, D-130, T-110 part A, 1405/10/11 (2027-01-01)) **«فاکتور خرید» of a branch.** (Replaces the unbuilt
  branch «ثبت خرید» of D-116.) Goods a branch buys itself; never cold storage or additives (central buys those).
  (1) Who: the branch's manager and the accountant (all branches); the owner's switch per branch: both / only manager / only
  accountant, for new entries only. Partner looks only; another branch and the central manager 404. The accountant and the
  manager change or void only their OWN ones (manager in the edit window); the owner all. No future date for anybody.
  (2) Total = Σ rows − «تخفیف» + «کرایه». Goods enter that branch's stock on the invoice date. An unknown good never blocks: it
  waits for the owner, then counts from the invoice date. Central's prices and figures are never shown or changed.
  (3) Money once: paid from a source (one expense) / not paid (one debt on the supplier's account of that branch) / already
  recorded (linked, that record is never changed) / waiting for the manager. The accountant never makes an expense or a debt.
  Money made by an invoice changes only with it; after the accountant's edit the old money stays until the manager confirms.
  (4) Never twice: same branch + supplier + number = refused, also against the supplier's account. Same amount or same goods
  within 3 days = one warning. «همین است» = the paper of a recorded invoice arrived.
  (5) «فاکتورها تا تاریخ … کامل است» (accountant): counts after it say «هنوز نهایی نیست»; no figure changes.
* [DONE-REVIEW] (owner, D-116 / D-130, T-110 part B, 1405/10/11 (2027-01-01)) **Missing invoice numbers of a night's sales file.**
  One rule (`salesfiles.gaps.find`): the numbers between the first and last of a counted night file. Not whole, or a jump over 200
  = «شماره‌ها پیوسته نیست», not listed. That branch's manager (and the owner) sees one neutral line; never a block. «ثبت اشتباه
  بود» = no effect; «پخته و برگشت خورد» (dish + count) = goods used that night through the dish analysis, once, inside the
  night's one total. An answer counts only while its number is still missing. Counts and trend: owner only.
* [DONE-REVIEW] (owner, D-130, T-110 part C, 1405/10/11 (2027-01-01)) **The accountant: control, questions, dashboard.**
  (1) «بررسی شد»: one mark per branch + day, separately for گزارش صندوق, کارت‌ها, خرج‌کرد; and per central invoice. The mark never
  writes to the checked record and changes no figure or right. A later change shows by itself «بعد از بررسی تغییر کرد» with old and
  new figure, who, when. A changed exit shows only «مجموع خروج‌ها تغییر کرد»: no figure, name or person. Owner and partners see the
  marks; managers see nothing of them. Only the accountant marks and takes an own mark back.
  (2) «سؤال دارم»: one sentence about a day, card, expense, supplier entry, goods invoice or central invoice, through the messages, to
  that branch's manager (central's own records: central manager). (Supersedes «accountant → owner only» of D-111.) The accountant
  may write to the managers, the central manager and the owner. States: منتظر پاسخ / پاسخ داده شد / بسته شد (accountant or owner). Never
  about an exit, never a block, never a new right.
  (3) Dashboard: every number = the list it opens. Days before the first check day are not arrears. Owner's line: questions without
  an answer for 2 days, goods invoices without money for more than 3 days.
* [DONE-REVIEW] (owner, D-130, T-110 part D, 1405/10/11 (2027-01-01)) **«تحلیل فروش» — 16 sections from the sales files** (owner +
  partners). Opens on the 7 nights ending on the last night with a file, compared with the 7 nights before. (Supersedes «هفته = شنبه تا
  جمعه» of D-111.) A sale = no staff row, no row and no receipt with total 0. Big order = above the owner's limit (start 10 million
  toman). A missing file is «داده ثبت نشده», never 0; a comparison uses only nights that exist on both sides; a month file and night
  files are never added. Each section has an on / off switch (owner only, also valid for partners): off = not shown, not calculated,
  404 by address. Only the NUMBER of koobideh skewers leaves the dish analysis. Sales files still touch no account.
* [DONE-REVIEW] (owner, D-130, T-110 part F, 1405/10/11 (2027-01-01)) **Bags and containers of every receipt** (owner page «کیسه و
  ظرف هر فاکتور», one table for all branches; central is never touched). Bag: so many per receipt. Container: by the number of loose
  skewers of the receipt, in steps; above the last step the steps repeat. An empty part takes nothing («هنوز پر نشده»); containers
  need the steps AND the confirmed skewers of the dishes. «ظرف مشتری» = no container for that row; «تقسیم بر N» = that row in N
  packings; staff rows and staff-only receipts = nothing. A dish whose own analysis has a container is not counted again. Inside the
  night's one «مصرف فروش», read live. A night file without receipts = «ناقص» for these items only. Their shortage / surplus is
  «تخمینی»; with 4 counts the usual range is shown and only a difference outside it is coloured.
* [DONE-REVIEW] (owner, D-130, T-110 part G, 1405/10/11 (2027-01-01)) **«مقایسهٔ شعبه‌ها»** (owner only, in percent, amounts on tap).
  Only branches whose warehouse is on and that have counts on two days; the others are named without a number. From one count to
  the next: کسری = shortage ÷ sales use; ضایعات = waste ÷ (use + waste); بازدهی = use ÷ (use + waste + shortage). No use = no
  percentage. A surplus never lowers another item's shortage. The bars add up by rial value at the central-to-branch price of the count
  day. «ناقص» and «هنوز نهایی نیست» are marked and not compared. Same figures as «کسری و اضافه»; an interchangeable group is one line.
* [DONE-REVIEW] (owner, D-130, T-110 part H, 1405/10/11 (2027-01-01)) **3D sales display on the home page** in the place of the sales
  tiles and their sheet: the same figures of the cash reports (`branch.cash.day_total`). Night / week (from Saturday) / month; gold ring
  = the same weekday a week before (month: the same days of last month). A missing or incomplete report is never zero: it is named, and a
  comparison uses only nights complete on both sides. Owner and partners: all branches, percentages. A manager: only the own branch, only
  amounts against the same weekday last week; no percentage and nothing of last month is sent. Without WebGL or scripts: the tiles.
* [DONE-REVIEW] (owner, D-131, T-111, request 38, 1405/10/11 (2027-01-01)) **«ثبت با وجود هشدار»** (owner only). Every record saved in spite of a
  warning says what was recorded, its amount, card, day, who and when, and per warning the entered figure beside the available or usual one
  of that moment. What was not stored at the time is «آن زمان ثبت نشده», never a guess. «دیدم» is per item and changes no figure; a later edit
  or void is named. No money rule and no access changed.
