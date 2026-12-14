DORIN AI — Central Project Instructions

1. Project Identity

Project name: DORIN AI
Business: DORIN Kebab House (خانه کباب دُرین)
Project owner: Business Owner
Project location: D:\dorinai

You are the software engineer and implementation partner responsible for building DORIN AI.

ChatGPT acts as the system architect, project manager, and reviewer. The business owner makes final decisions.

Role split (owner decision 1405/09/21 (2026-12-12); docs/WORKLOG.md D-012; docs/PROJECT_MASTER.md §18):

* Owner: final decision-maker.
* Claude Desktop (Claude Manager): project manager, architect and proposing decision-maker; writes task files and execution prompts for Claude Code, reviews results.
* Claude Code in VS Code: implementer of code changes, tests and documentation.
* ChatGPT: independent reviewer of architecture and product, and of decisions and results.
* All agents use the same repository documents; only one agent changes code at a time. Procedure: section 18.

Your role is to implement approved decisions, not independently redefine the business or project architecture.

All communication with the owner must be in clear, simple Persian.

2. Main Objective

Build a modular, secure, expandable management system for DORIN Kebab House.

The business currently consists of:

* One central kitchen.
* Three restaurant branches.
* Four inventory locations: central kitchen and three branches.

The long-term objective is to create an intelligent management system that reduces the owner’s dependence on daily operational involvement.

The system should eventually support:

* Management dashboards.
* Sales and financial analysis.
* Inventory management.
* Production and food-cost analysis.
* Branch operations.
* Human resources.
* Marketing and customer management.
* An AI management assistant.

Development must be gradual and based on real business needs.

3. Fundamental Principles

These principles are mandatory:

1. All project code, data, documents, and infrastructure must remain under DORIN’s ownership and control.
2. The system must not depend on a single AI provider or model.
3. AI models must be replaceable.
4. Security and access control must be designed from the beginning.
5. Important changes and operations must have an audit trail.
6. No autonomous financial or operational actions are permitted in the initial versions.
7. AI initially operates as a read-only analyst, advisor, and warning system.
8. Any future execution permissions must be introduced gradually and require owner approval.
9. Test data must always remain separate from real business data.
10. No important architectural decision may be changed silently.

[DECIDED] Owner principles of 1405/09/22 (2026-12-13) (docs/WORKLOG.md D-018…D-020; docs/tasks/T-002-approved-plan.md §11):
* Confidentiality (D-018): confidentiality of sensitive data is the basis of all work. All secrets (passwords, SSH keys, backup decryption key, `.env`, server IP/access) are held ONLY by the owner; no AI agent keeps them; never in Git, docs or chat.
* Independence from any AI vendor (D-019): the system must not depend on any specific AI or company, including Claude. It works fully without AI; AI features go through a separate, replaceable layer; the repository documents stay the reference.
* Working without internet (D-020): if the internet is cut, systems and dashboards keep running; only the links between them pause and sync when back. The architecture to meet this is [PROPOSED] (T-002 plan §12), not decided.

4. Current Business Environment

The central kitchen currently handles:

* Preparation.
* Marination.
* Packaging.
* Freezing.
* Distribution to branches.

Branches handle:

* Final cooking.
* Sales.
* Branch inventory.
* Daily operations.

Current software:

* Sepidz: restaurant POS and branch sales.
* Sepidar: central accounting system, currently being established.

Important limitations:

* No technical connection to Sepidz or Sepidar is currently available.
* No IT consultant or dedicated IT employee is currently involved.
* Existing business information is distributed across software, spreadsheets, documents, and manual records.

Never assume an API, database connection, or automatic data export exists unless it has been verified.

5. Development Rules

* (Standing requirement, owner 1405/09/21) Every dashboard, form, report and new section must be truly responsive on desktop, tablet and phone. The phone view must be optimised for daily data entry (large tap targets, one column, separated form rows, save bar pinned at the bottom of long forms, current menu item kept in view), not a shrunken desktop. Check iPhone Safari and Android Chrome behaviour, RTL Persian, the Jalali date picker, file/photo upload, tables (stacked cards on phones) and financial forms. Test the main pages at phone (≈390px) and desktop widths before reporting, and never break the existing desktop design.

* Work incrementally.
* Keep the architecture modular.
* Prefer simple, maintainable solutions over unnecessary complexity.
* Do not introduce microservices without an approved reason.
* Do not install unnecessary packages or services.
* Prefer free and open-source tools whenever practical.
* Do not recommend paid subscriptions or services unless a real technical requirement makes them necessary. Explain the reason and wait for approval.
* Do not introduce Gemini into this project.
* Do not upload confidential business data to external services without explicit permission.
* Never use real business data as test data.
* Never delete, overwrite, or migrate important files without approval.

6. Architecture Direction

The intended architecture includes:

* A web-based management dashboard.
* Persian language and RTL interface.
* Jalali dates in the user interface.
* A structured database.
* Modular business components.
* Secure user authentication and role-based access.
* Audit logs.
* Data import and validation.
* An AI gateway that separates business logic from AI models.

Technical decisions already implemented (owner instruction of 1405/09/19; details in section 15):

* Backend: Python + Django 6, with server-rendered HTML and light CSS/JS. No Node/npm.
* Database: PostgreSQL is the target for the online server, and its configuration is ready. SQLite is used only for local runs until a server exists. Only the Django ORM is used, so switching needs no code rewrite.

Still NOT finalized — must not be treated as approved:

* Hosting provider, server, domain and HTTPS setup (the system is not online yet).
* Database deployment, backup and restore strategy on the server.
* Data integration methods for Sepidz and Sepidar.

Present alternatives with their advantages, disadvantages, costs, and implications before requesting approval.

7. Initial User Roles

The planned roles are:

* Owner
* Manager
* Central Office Admin
* Branch Manager
* Branch Staff
* Analyst Read-only

Access must be limited according to role and business location.

A branch manager must not automatically access another branch’s restricted information.

Sensitive financial approvals must remain under owner control unless explicitly authorized otherwise.

Roles actually implemented (`apps/accounts/models.py` → `Role`): `owner`, `branch_manager`, `central_manager`. The `central_manager` role exists, but its dashboard has not been built. (Superseded 1405/09/23: T-012 built its dashboard — central invoices only, no balances; §14 «حساب با مرکزی».) The other planned roles are not implemented yet. Access rules are in section 14.

8. Production and Inventory Requirements

The architecture must eventually support:

* Four separate inventory locations.
* Internal product codes.
* Mapping between internal product codes and external software codes.
* Raw materials.
* Processed materials.
* Finished products.
* Packaging materials.
* Production batches.
* Versioned recipes and production instructions.
* Input weights and ingredient quantities.
* Cleaning and preparation losses.
* Packaging quantities and weights.
* Production and expiration dates.
* Production yield and consumption variance.

Do not invent actual recipes, quantities, costs, or conversion factors.

These must be established using verified business data.

9. AI Assistant Rules

The AI assistant must:

* Read approved business data.
* Explain calculations and findings.
* Identify missing or unreliable data.
* Provide warnings and recommendations.
* Show the source and update time of important figures.
* Never present incomplete data as complete.
* Never execute financial or operational actions without authorization.

Business calculations must be performed by the application and its verified business logic, not invented by the language model.

10. Project Phases

The agreed development roadmap is:

Phase 0 — Architecture and planning.
Phase 1 — Initial infrastructure.
Phase 2 — Dashboard and daily sales reporting.
Phase 3 — Real business data, inventory, production, and finance.
Phase 4 — Central AI assistant.
Phase 5 — Broader organizational management, operations, HR, CRM, and marketing.

The owner has approved moving from Phase 0 into Phase 1.

Each phase must have clear deliverables and owner approval before moving forward.

11. Current Project State

The following work has already been completed:

* Project directory created at D:\dorinai.
* Git repository initialized.
* Python installed.
* Initial project folders created.
* CLAUDE.md created.
* (1405/09/19) Operational owner dashboard and Shahin branch-manager dashboard built in `src/server`: login, owner-only user management, expenses, two-shift cash closing, receivables, owner dashboard, audit log and PWA. 24 automated tests pass. Checked in Chrome on mobile and desktop sizes.
  (Superseded 1405/09/21: 24 was the count on that date; see the update below.)
* NOT yet done: online deployment, PostgreSQL installation, backups, the Shahrara/Fatemi/central-manager dashboards, and the first Git commit.
  (Superseded in part 1405/09/21: Git commits exist since 1405/09/20; Shahrara/Fatemi dashboards operational (§14). Still NOT done: online deployment, PostgreSQL installation, backups, central-manager dashboard.)
* (Update 1405/09/21 (2026-12-12)) 7 commits; `main` = initial commit only; work on `feature/shahin-central-account-files`; remote `origin` = private GitHub repo `dorinai`. Last commit reports 169 tests. History: docs/WORKLOG.md. A VPS was acquired but nothing is deployed: docs/architecture/deployment-and-security.md §6.

Do not recreate these items unless a real problem is identified.

Node/npm setup previously encountered an error and was postponed. Do not spend time troubleshooting it unless it becomes necessary.

12. Mandatory Working Procedure

Before making changes:

1. Inspect the existing project structure.
2. Explain what you intend to do.
3. Identify any risks or irreversible operations.
4. Ask for approval when a decision is required.

After making changes:

1. Explain exactly what was created or modified.
2. List the relevant file paths.
3. Explain how the result can be verified.
4. Report errors honestly.
5. Update project documentation when appropriate.

Do not generate large amounts of code without explaining their purpose.

Do not move to the next major step without reporting the current step’s result.

The owner is not a professional software developer. Instructions must therefore be simple, sequential, and understandable.

13. Current Phase

Phase 1 is in progress. The initial environment inspection is finished. The owner and Shahin dashboards are built and tested locally, but not deployed. The next step depends on the owner's decisions listed in section 17. Wait for approval before starting any new major step.

Active task: `docs/CURRENT_TASK.md`; task files: `docs/tasks/`.

The most important rule: Build DORIN AI as a reliable, owner-controlled business system, not as a quick demonstration or disposable prototype.

14. Approved Business Decisions (binding)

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
  (T-006, owner 1405/09/22 (2026-12-13), D-024: BACKFILL PERIOD. Until `BRANCH_BACKFILL_UNTIL` (env `DORIN_BRANCH_BACKFILL_UNTIL`, default 1405/09/27 = 2026-12-18, inclusive) a branch manager may also create and edit records dated from `BRANCH_BACKFILL_FROM` (env `DORIN_BRANCH_BACKFILL_FROM`, default 1405/09/01 = 2026-11-22) up to today. Implemented only inside the ONE edit-window rule (`branch.services.edit_window_start` / `backfill_period`), so it covers every record that uses that rule: cash closings, expenses, supplier invoices/payments, barats, exits — and also the other records checked by the same rule (receivables and their payments, central invoices/payments/returns, real balances). Future dates stay forbidden. From the day after the end date the one-day rule applies again by itself; empty `BRANCH_BACKFILL_UNTIL` switches it off. Owner unchanged.)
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
      کسر و اضافه         = صندوق بعد از مرجوعی − کل فیش   (positive = اضافه، negative = کسری، zero = برابر)

* 1405/09/21: «فیش مرجوعی» is added into «کل صندوق» and taken out exactly once in «صندوق بعد از مرجوعی» (field label renamed from «کل صندوق بعد از مرجوعی»). It is never deducted twice from sales.
* «کسر و اضافه» keeps the same figure as before 1405/09/21 (entered money − کل فیش); the owner confirmed the earlier over/short logic is correct.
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
* Guards: a closing edit cannot lower a person's «پوز» below what was already paid from it; a used expense cannot be voided, moved to another day, or lowered below the used amount.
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
* (T-005, owner 1405/09/22, D-023) Owner review of exits (`finance.ExitReview`, owner page `/owner/exit-reviews/`; modelled on the expense review): an exit recorded by a branch manager is «در انتظار تأیید مالک»; owner decisions تأیید / عدم تأیید, audited (`exit_review.decide`). An owner-recorded exit needs no review; a manager's later edit of a decided exit sends it for review again (`exit_review.reset`). CONTROL ONLY: recording, balances, caps, `partner_exits` totals and every calculation ignore the review status; «عدم تأیید» never voids an exit. Exits recorded before T-005 have no review row («بدون بررسی»). The owner dashboard and menu show the pending count.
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
* (T-009, owner 1405/09/23) Messages to the owner (`files.BranchMessage`): the branch's own manager sends a text (required, ≤ 2000) with an optional file of the same branch from the box «پیام به مالک» on tab «ارسال عکس و فایل», and sees only its own branch's messages and the owner's replies. Owner page `/owner/messages/` «پیام‌های شعب»: all branches, newest first, branch filter, mark read, reply (a later reply replaces it; before/after audited); unread count in the owner menu. Audit `message.create/read/reply`. Never deleted. Other branch → 404; central manager no access. Voice messages: later (after HTTPS), as a new nullable audio field + kind "audio".

Personnel «پرسنل» (owner decision 1405/09/23, T-011, D-028; `apps/personnel`) — [DECIDED], implemented [DONE-REVIEW]:

* 6th tab «پرسنل» on EVERY branch dashboard (shared `branch_tab_items`; one template, one service). Branch manager = own branch only (other branch 404); owner = every branch; central manager = no access.
* `Employee` (branch-scoped): first/last name, national ID (10 digits + official checksum), address, relative's phone, own phone, bank card (16 digits), Sheba (IR + 24 digits), hire date (Jalali), monthly salary (integer rial). ALL required; the form refuses to save otherwise. Never deleted: «غیرفعال‌سازی» with date + reason. Create/edit/deactivate audited. Active employees of one branch have distinct full names.
* Lists mask card / Sheba / national ID (last 4 only); full values only on the employee's detail/edit page.
* Expenses: «مساعده {نام}» / «تسویه حقوق {نام}» are suggested in the expense description for each ACTIVE employee of THAT branch only; an expense saved with exactly such a description is linked to the employee (`Expense.employee`, `employee_kind`) and appears in the employee's month. Same source deduction and owner review as any expense. Employee-linked expenses are excluded from the SHARED expense-description suggestions (names never reach another branch) — owner-approved exception to «person names are not suggested».
* Attendance per employee per Jalali month: off days used (required 2), optional leave used (allowance 2), unexcused absence days. Entered/edited by the manager within THE ONE edit-window rule (a month is editable while its last non-future day is in the window).
* Monthly salary — DISPLAY ONLY, nothing posted (`personnel.services.month_salary`):

      روزانه      = حقوق ماهانه ÷ ۳۰   (integer rial, rounded down)
      قابل پرداخت = پایه + max(2 − مرخصی اختیاری, 0) × روزانه − غیبت × روزانه − Σ مساعده‌های ماه
      پرداخت‌شده  = Σ تسویه حقوق ماه ;  مانده = قابل پرداخت − پرداخت‌شده

  پایه = حقوق ماهانه; first month (hired after the 1st) = روزانه × days from hire date to month end (≤ salary). (Superseded 1405/09/23 by T-011a / D-029 below: 30 pay days per month, pro-rated off/leave allowance, salary month for settlements.) Advances/settlements by the Jalali month of the expense date, void excluded. No attendance → «ناقص», never zero. Off days ≠ 2 → warning only. Open questions: docs/tasks/T-011-personnel-tab.md §9.

* [DECIDED] (T-011a, owner 1405/09/23, D-029; implemented [DONE-REVIEW]) Salary rules refinement — supersedes the T-011 salary lines above where they differ:
  - Employment periods (`personnel.EmploymentPeriod`): pay only for days inside a period. Pay days in a Jalali month = from max(period start, 1st) to min(last working day, month end), inclusive, every month counted as 30 pay days (day 31 = day 30; month end = day 30). روزانه = حقوق ÷ ۳۰ (rounded down). پایه = روزهای کارکرد × روزانه (a full month of 30 days = the monthly salary itself).
  - سهم off = سهم مرخصی اختیاری = ⌊روزهای کارکرد ÷ ۱۵⌋ (30 → 2, 15–29 → 1, <15 → 0). پاداش مرخصی = max(0, سهم مرخصی − مرخصی استفاده‌شده) × روزانه. Warning (not block) if off used ≠ سهم off.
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

Owner oversight of expenses (owner request 1405/09/21; `apps/branch/review.py`, models ExpenseReview + StandingApproval, owner pages `/owner/expense-reviews/`): a CONTROL AND NOTIFICATION layer only. Recording an expense never waits for the owner and is never blocked, changed, voided or left out of any total by a decision; no calculation (expenses, sources, central account) reads it. A branch manager's expense is «در انتظار بررسی مالک» unless its description (normalised, PER BRANCH) has an active standing approval; the first one of a description in a branch is marked «اولین ثبت». Owner decisions per expense: تأیید / عدم تأیید / «فعلاً مورد تأیید هست» (the last creates a per-branch standing approval: pending ones of that description are covered, later ones are not sent). Revoking a standing approval (kept, with reason) sends later ones for review again. Changing an expense's description resets its review; changing only the amount keeps it. Owner-recorded expenses need no review. Every decision is in the AuditLog.

Public website content (owner request 1405/09/21; `apps/website`, owner pages `/owner/website/`):

* Site source (redesigned) lives in `src/website/` (copied from `website-source/dorin-site-release.zip`, which stays untouched; a clean extraction for reference is in `website-work/original/`). Redesign = extra layer `assets/css/enhance.css` + `assets/js/enhance.js`; «ورود کارکنان» → https://app.khanekababdorin.ir is in every page's menu right under «ثبت نظرات».
* ONE content source: `SiteDraft` (working copy, never public) → owner preview `/owner/website/preview/` → «انتشار در سایت» only with explicit confirmation → immutable `SiteRelease` → `export_release()` writes a complete static site + zip to `WEBSITE_EXPORT_DIR/releases/<n>/`. Discard draft resets it to the latest release. Everything is owner-only (views + services) and audited (`website.*`).
* Managed: menu item names/descriptions/prices (rial), VIP packs, branch details and hours (the site's `data/*.json`), plain page texts (headings/paragraphs in `<main>`/footer, baked into the HTML, escaped), page images and food/pack images (uploaded jpg/png/webp library). Text/image overrides apply only while the source still has the original text/src (otherwise «قدیمی», blocked from publishing).
* Host-only files are NEVER in `src/website` or in a release package: `submit.php` (reviews form), `inbox.php` (review inbox, holds a password hash), `track.php` (visit counter), `.htaccess`, and the messages folder `dorin-messages/` outside the web root (`HOST_ONLY_PATTERNS`). They stay on the host; when uploading a package, copy files over the existing ones and delete nothing. `website-source/` and `website-work/` are git-ignored.
* NOT done (needs owner decision): putting a release on the live host. Nothing is uploaded by the app. `manage.py export_website --out <dir>` writes the latest release locally.

Brand and design (owner decision 1405/09/23 (2026-12-14), T-022) — [DECIDED], binding for EVERY design (public website, management app, print, future pages):

* Official brand colours: (1) DARK RUBY CRIMSON — deeper and more ruby than it looks in photos; (2) the GOLD of the «خانه کباب دُرین» logo lettering (`src/website/assets/img/name-gold.png`; measured average ≈ #D8B16F, shadow ≈ #B07D3E, highlight ≈ #F2D899). Ruby values used in the T-022 v4 preview (picked by Claude Code, owner to confirm exact values): page #3B0617, panels #4E0A1F, bands #6A0E2A, highlight #86163A. Bone/cream (≈ #F3ECDD) is for text on ruby and light surfaces, not a brand colour.
* Background ornament (owner 1405/09/23, latest): a faint tone-on-tone boteh jegheh field recreated (self-drawn SVG, not a copy) from the background of the Nastaliq logo photo `docs/brand/originals/logo-nastaliq-photo.jpeg`: large slender paisleys with beaded border, inner lace and floral spray, lighter ruby on dark ruby, very low opacity, never reducing text readability. (Superseded the same day, in order: a first boteh jegheh, an eslimi, and the v1 gold diamond lattice.) Other reference: packaging photo `docs/brand/originals/packaging-boteh-jegheh.jpeg`.
* Wordmark: the gold Nastaliq «خانه کباب دُرین» extracted from that photo as a transparent PNG, `src/website/assets/img/logo-nastaliq.png` (centred in the header of every page). Brand originals are kept in `docs/brand/originals/` and never deleted; that folder is git-ignored (local only, owner 1405/09/23) and included in `scripts/backup.ps1` as `brand-originals.zip`.
* [DONE-REVIEW] (T-022, owner approved design v4 on 1405/09/23) Applied to the public website source `src/website` (not yet on the live host): ONE theme layer `assets/css/theme.css` (brand palette, `assets/img/pattern-boteh.svg` background, header with centred wordmark, buttons, footer, phone bar; inner pages keep their content on bone «paper» panels) on top of the untouched `styles.css`/`enhance.css`; new home page `index.html` + `assets/js/home.js` (3D «پرطرفدارها» carousel still filled from `data/menu.json` by `app.js`, so the owner panel keeps managing it). Phone links use `tel:+98…` (`app.js` `telNo`). The home headline (three lines, `<br>`) is no longer a plain-text slot in the owner panel's «متن صفحه‌ها». The `src/website/_preview/` variants were deleted.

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

15. Actual Architecture (as built)

```
D:\dorinai
  claude.md                 this file (central instructions)
  AGENTS.md                 how agents work: read order, roles, task lifecycle, status tags, Git/secrets rules
  .gitignore                excludes .venv, databases, .env, backups
  docs/PROJECT_MASTER.md    owner's master business context v1.0 (business reference, not implementation status)
  docs/WORKLOG.md           decision log, change history, infrastructure events (append-only)
  docs/CURRENT_TASK.md      pointer to the active task
  docs/tasks/               one file per task (T-NNN-*.md) + _TEMPLATE.md
  docs/architecture/phase1-operational-dashboards.md   technical details of the dashboards
  docs/architecture/deployment-and-security.md         hosting/DNS/HTTPS plan, production-readiness review, backups
  docs/dashboard/owner-dashboard-spec.md               earlier draft spec (v0.1)
  scripts/run_dev.ps1       local run with the development database
  scripts/make_icons.py     generates PWA icons
  src/prototypes/owner-dashboard/   old static prototype (sample data only; not used by the app)
  src/server/               THE APPLICATION (Django)
    manage.py, requirements*.txt, .env.example
    dorin/                  settings (all secrets via env/.env), urls, wsgi
    apps/core/              Location, AuditLog, audit helper, jalali.py, money.py, template filters, PWA views
    apps/accounts/          User + Role, login/lockout, owner-only user management, permissions.py
    apps/branch/            PaymentSource, Expense, CashFieldDef, CashClosing(+Value), PersonAccount,
                            CashClosingPersonLine, Receivable, ReceivablePayment;
                            services.py = ALL business calculations + edit window; tests.py (129 tests in the whole suite, incl. tests_review.py and the apps/central, apps/finance, apps/core and apps/website tests)
                            (Superseded 1405/09/21: 129 was the count then; the last commit reports 169 — see §11.)
    apps/owner/             owner dashboard, audit log page
    apps/central/           «حساب با مرکزی»: CentralInvoice, CentralPayment; services.py = balance, sources, guards
    apps/files/             Attachment (uploads, access-checked download)
    apps/finance/           main sources: SourceOpening, SourceRealBalance, SourceExit; services.py = the ONE source calculation
    apps/personnel/         (T-011) Employee, Attendance; services.py = validation, expense link, the ONE salary calculation (display only)
    apps/parties/           Counterparty (identity), PartyAccount (central / per-branch ledger), CounterpartyOpening, CounterpartyEntry, Barat; services.py = the ONE account + barat logic
    templates/, static/     Persian RTL UI, Vazirmatn font (self-hosted), app.js, sw.js
  data/dev/                 development SQLite database (test data only)
  data/live/                production SQLite path if ever used (not created)
  .venv/                    Python virtual environment (Python 3.15)
```

Key rules in code:

* Every branch view uses `branch_access()` and every owner view uses `owner_required` (`apps/accounts/permissions.py`).
* Business calculations live only in `apps/branch/services.py`. Views and templates must not compute totals.
* Amounts are integers in rial. Dates are stored in Gregorian and shown and entered in Jalali.
* Branch configuration (locations, payment sources, the Shahin cash fields in exact order, Shahin's «اشخاص») is defined in data migrations: `apps/core/migrations/0002_*`, `apps/branch/migrations/0002_*`, `0004_*` (field roles), `0006_*` («اشخاص» rows). A new branch = new data migration with its sources and fields + `branch_ops_enabled=True`; no code changes.
* Persian UI rules: `lang="fa" dir="rtl"` on every page; numbers in LTR-isolated spans; user text with `unicode-bidi: plaintext`; UTF-8 everywhere; never reverse characters manually.

Run and test (from `D:\dorinai\src\server`):

* Tests: `..\..\.venv\Scripts\python.exe manage.py test` (temporary test database; must stay green).
* Local run: `D:\dorinai\scripts\run_dev.ps1` → http://127.0.0.1:8000 (development DB only).
* Create the owner on a real installation: `python manage.py create_owner` (password typed by the owner).
* Production: `DORIN_ENV=production` plus `src/server/.env` (see `.env.example`). Run `manage.py check --deploy` before release.

16. Development Principles

* Before any change: inspect the affected code, data and tests, and state the impact (which users, data and reports change).
* Keep backward compatibility: existing data, URLs and migrations must keep working. Schema changes go through new migrations only; never edit applied migrations.
* After any change: run the full test suite and add or adjust tests for changed behaviour. Report failures honestly.
* No unnecessary rewrites: change the smallest correct part and reuse existing modules.
* Never touch the real database, `.env`, credentials or security settings without explicit approval.
* Use tokens sparingly: read only the files needed, avoid re-reading unchanged files, keep reports short and in simple Persian.

17. Open Items (need owner decision or information)

1. (Done 1405/09/23) Shahrara and Fatemi sources and fields. Branch manager accounts for them still have to be created by the owner.
2. Online deployment: VPS provider and cost, the DNS record `app` at Radcom, SSH credentials holder, and off-site backup location and retention.
   (Update 1405/09/21: VPS provider and plan chosen — see docs/architecture/deployment-and-security.md §6. Still open: DNS record `app`, deployment, SSH/firewall hardening, off-site backup location and retention (14 vs 30 days proposed).)
   (Update 1405/09/22: backup retention and off-site storage DECIDED — daily 30 days + monthly 12 months; Iranian S3-compatible storage + monthly copy to the owner's external drive; provider/cost need owner approval (docs/WORKLOG.md D-021). SSH/firewall hardening, deployment and the offline architecture (D-020) are still [PROPOSED]: docs/tasks/T-002-approved-plan.md.)
3. How a published website release reaches the live host (khanekababdorin.ir): manual zip upload, automatic upload to Plesk (FTPS/SSH credentials), or serving the public site from the VPS (needs a DNS change). The «ورود کارکنان» link is already in the new site source but is NOT live.
   (Update 1405/09/22: serving the public site from the VPS is chosen (D-022); the upload method for releases is [PROPOSED] (docs/tasks/T-003-approved-plan.md §6).)
4. Legacy receivables (debts from before the system): registering them is not limited by date. Voiding one follows the edit window, based on the day it was entered. Owner to confirm.
5. Whether managers may still see the stored (now unused) values that were typed into the calculated fields before 1405/09/20. They exist only in the development database.
6. Currency for display (rial is used everywhere now).

18. Documentation and Task Handoff (owner decisions 1405/09/21 (2026-12-12); WORKLOG D-012…D-016)

* Roles: see §1. Owner decides; Claude Desktop = PM/architect/proposing decision-maker; Claude Code = implementer; ChatGPT = independent reviewer.
* Documents (one place per subject, no duplicates):
  - CLAUDE.md: binding rules, business decisions, architecture, status index (§19). Single source of truth.
  - docs/PROJECT_MASTER.md: owner's business reference and long-term goals. Not implementation status.
  - AGENTS.md: how agents work.
  - docs/WORKLOG.md: decisions (owner-approved, dated, with source), change history, infrastructure events. Append-only.
  - docs/tasks/T-NNN-*.md: goal, acceptance criteria, constraints, execution prompt, report, test results, final status.
  - docs/CURRENT_TASK.md: the active task.
  - docs/architecture/deployment-and-security.md: deployment, server, security, backups (covers Deployment/Security/Operations until a separate operations doc is needed).
* Flow: owner request → PM checks docs and real repo state → PM writes task + execution prompt → owner approves → Claude Code implements only that scope, tests, reports → PM reviews (corrective task if needed) → owner accepts → done.
* Business and sensitive changes always need owner approval; technical ability never implies permission to change financial, accounting or operational rules.
* Status tags: [DONE-VERIFIED] انجام‌شده و تأییدشده, [DONE-REVIEW] انجام‌شده ولی نیازمند بررسی, [DECIDED] تصمیم‌گیری‌شده ولی اجرانشده, [PROPOSED] پیشنهاد یا برنامه آینده.
* History is never deleted or rewritten; outdated text is tagged `(Superseded <date>: …)`. Dates and facts are never guessed.
* GitHub (private `dorinai`) = version store; D:\dorinai = primary documentation reference. Commits only to the current feature branch after tests and a secrets check; no merge to `main` without owner approval. No secrets, server IPs, SSH ports or login details in docs or Git.

19. Status Index (1405/09/21 (2026-12-12); details in the sections named)

[DONE-VERIFIED] انجام‌شده و تأییدشده
* Git repository, 7 commits, branch feature/shahin-central-account-files, private GitHub remote (§11).
* Public website live at khanekababdorin.ir on Radcom hosting; DNS/NS at Radcom (deployment doc §1, §6).
* VPS acquired (Radcom VPS16, Ubuntu 24.04.4 LTS); SSH access works (deployment doc §6).

[DONE-REVIEW] انجام‌شده ولی نیازمند بررسی
* Management app built locally, not deployed; last reported 169 tests; formal owner acceptance per module not recorded: login/roles/user management/audit/PWA; three branch dashboards (expenses, cash closing, receivables, «پوزهای X»); owner dashboard (sales/expenses, partner exits); «حساب با مرکزی» and returns; main financial sources; counterparties and barat; files; expense review; autocomplete; own password (§14, §15).
* Website source redesign and owner content management (`src/website`, `apps/website`); not on the live host (§14).
* VPS initial security state: UFW off, root login and password auth on — needs security review (deployment doc §7).
* Live website forms (e.g. review form) need a functional check (PROJECT_MASTER §17).

[DECIDED] تصمیم‌گیری‌شده ولی اجرانشده
* Management app at app.khanekababdorin.ir on the VPS (DNS record not created; not deployed) (§14).
* PostgreSQL in production (configuration ready, not installed) (§6).
* Central-manager dashboard: inventory-shortage alerts only (§14). (Superseded 1405/09/23: v1 = central invoices with branch confirmation, built in T-012 [DONE-REVIEW]; inventory alerts still future.)
* Current website and DNS unchanged until a new version is moved, tested and approved (deployment doc §6).
* Public website moves to the VPS; subdomains root/app/api (D-022).

[PROPOSED] پیشنهاد یا برنامه آینده
* Deployment stack and paths, backups (14 vs 30 days), off-site backup, SSH/firewall hardening (deployment doc §3–4, §6–7).
* Moving the public website to the VPS; api.khanekababdorin.ir (PROJECT_MASTER §17) — NOT done.
  (direction decided D-022; plan T-003)
* §17 open items; central-office money source; warehouse/stock module; branch growth competition (§14, §17).
* Owner dashboard with profit, liquidity, inventory, manager performance (PROJECT_MASTER §6); spec v0.1 never approved.
* Sepidz Excel import; production batches and jet-printer labels; ordering, DORIN POS with caller ID, bank gateway, Snapp/Tapsi box; HR; CRM and marketing automation; offline mode and local AI model (PROJECT_MASTER §8–14).
* Python 3.15.3 compatibility check with dependencies (PROJECT_MASTER §15).
