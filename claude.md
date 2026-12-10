DORIN AI — Central Project Instructions

1. Project Identity

Project name: DORIN AI
Business: DORIN Kebab House (خانه کباب دُرین)
Project owner: Business Owner
Project location: D:\dorinai

You are the software engineer and implementation partner responsible for building DORIN AI.

ChatGPT acts as the system architect, project manager, and reviewer. The business owner makes final decisions.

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

Roles actually implemented (`apps/accounts/models.py` → `Role`): `owner`, `branch_manager`, `central_manager`. The `central_manager` role exists, but its dashboard has not been built. The other planned roles are not implemented yet. Access rules are in section 14.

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
* NOT yet done: online deployment, PostgreSQL installation, backups, the Shahrara/Fatemi/central-manager dashboards, and the first Git commit.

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

The most important rule: Build DORIN AI as a reliable, owner-controlled business system, not as a quick demonstration or disposable prototype.

14. Approved Business Decisions (binding)

Branches and dashboards:

* Three branches: Shahrara (شهرآرا), Fatemi (فاطمی) and Shahin (شاهین). There is also one central kitchen (`central_kitchen`).
* Five dashboards are planned: owner, central manager, and one per branch manager (Shahrara, Fatemi, Shahin).
* All branch-manager dashboards use ONE shared template and ONE shared calculation engine. Never build separate apps per branch or hardcode a branch's sources or fields in shared code.
* Each branch's data and configuration are separate: payment sources and cash-closing fields are defined per branch.
* Shahrara and Fatemi payment sources and cash fields will be provided by the owner. Never invent them.
* Currently operational: the owner dashboard and the Shahin branch dashboard only. A branch's dashboard is switched on with `Location.branch_ops_enabled`.
* The four personal accounts (قاسمی، حامدی، حیرانی، ارش) exist only for Shahin.
* «واریزی آقا امید» and «واریزی آقا میثم» are two separate sources and must never be merged.

Owner dashboard:

* Shows only sales and expenses per branch, plus the total of the three branches.
* No balance, profit or profit-and-loss figures, no charts and no AI analysis until the owner approves them.
* Missing data is shown as «داده ثبت نشده», never as zero. Partial data (one shift, or not all branches) is labelled «ناقص».

Access separation (enforced on the server, not only in the UI):

* Owner: views and edits ALL information in all branches (create, edit, void), with no date limit. The owner is the only role that manages users, passwords and account activation.
* Branch manager: only their own branch. Another branch's URL returns 404. The manager can create and edit records dated today and one calendar day earlier, and nothing older or in the future. The limit is configurable via `BRANCH_EDIT_WINDOW_DAYS` (env `DORIN_BRANCH_EDIT_WINDOW_DAYS`, default 1). The manager cannot create users or change access.
* Central manager: NO access to sales, cash, expenses or any financial data. The only planned feature is inventory-shortage alerts (not built). Do not expand this role without owner approval.
* No public sign-up. Passwords are stored only as PBKDF2 hashes.
* Every edit (by anyone) keeps an immutable audit record: user, date/time, previous value and new value.

Financial data integrity:

* The application and AI must never change, recalculate or "fix" stored financial figures on their own. Only an authorized user changes data, through the UI.
* Records are never deleted. Expenses, receivables and payments are voided with a reason.
* Every important action is written to the append-only `AuditLog` with user, time, IP and before/after values. No code path may edit or delete audit records.
* The two shifts of a day are separate records (unique per branch + date + shift) and must never overwrite or mix with each other.

Receivables (وجه مانده):

* Customer name and phone are optional. Missing identity never blocks a cash-closing report.
* «وجه مانده» = new customer debts recorded in the shift. «پرداختی وجه مانده» = payments of earlier debts recorded in the shift; each payment reduces that customer's remaining balance. Partial and full settlement are supported; overpayment is rejected.

Cash-closing calculations (owner decision 1405/09/20; implemented in `apps/branch/services.py`):

* The manager ENTERS: all POS amounts, all deposits (including Shahin's four personal accounts, which count as deposits), cash receipts, receivable lines, «فیش مرجوعی» and «کل فیش» (taken from the POS system).
* The software CALCULATES, and nobody can type these in:

      کل صندوق              = Σ پوزها + Σ واریزی‌ها + دریافتی نقدی + وجه مانده − پرداختی وجه مانده
      کل صندوق بعد از مرجوعی = کل صندوق − فیش مرجوعی
      کسر و اضافه           = کل صندوق − کل فیش   (positive = اضافه، negative = کسری، zero = برابر)

* «کسر و اضافه» uses «کل صندوق» BEFORE returns. Returned slips are never subtracted twice.
* «فیش مرجوعی» may be 0 when the POS already deducted it; otherwise it is entered and subtracted automatically.
* Formulas work on field ROLES (`CashFieldDef.role`: pos, deposit, cash, receivable_created, receivable_paid, returned, total_slips, total_register, total_after_returns, over_short, info), so every branch reuses them with its own field list.

Daily sales (owner decision 1405/09/20):

    فروش شیفت = کل صندوق بعد از مرجوعی ;  فروش روز = شیفت اول + شیفت دوم

* «وجه مانده» and «پرداختی وجه مانده» are already inside «کل صندوق». They must NOT be added or subtracted again.
* (Superseded: the earlier formula `کل صندوق بعد از مرجوعی − پرداختی وجه مانده + وجه مانده` would count them twice.)

Future requirement (NOT to be implemented until approved):

* Branch growth competition: every branch manager may see each branch's growth percentage compared with that branch's own past performance, never other branches' actual amounts or confidential data.

Website and domains:

* The public website stays at https://khanekababdorin.ir (static site on Plesk shared hosting, DNS at Radcom). It is separate from the management app.
* The management app will be at https://app.khanekababdorin.ir on a separate VPS (not created yet). The public site will get a «ورود کارکنان» link to it.
* Do not modify the live website, DNS or hosting without explicit approval. Details: `docs/architecture/deployment-and-security.md`.

15. Actual Architecture (as built)

```
D:\dorinai
  claude.md                 this file (central instructions)
  .gitignore                excludes .venv, databases, .env, backups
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
    apps/branch/            PaymentSource, Expense, CashFieldDef, CashClosing(+Value), Receivable, ReceivablePayment;
                            services.py = ALL business calculations + edit window; tests.py (35 tests)
    apps/owner/             owner dashboard, audit log page
    templates/, static/     Persian RTL UI, Vazirmatn font (self-hosted), app.js, sw.js
  data/dev/                 development SQLite database (test data only)
  data/live/                production SQLite path if ever used (not created)
  .venv/                    Python virtual environment (Python 3.15)
```

Key rules in code:

* Every branch view uses `branch_access()` and every owner view uses `owner_required` (`apps/accounts/permissions.py`).
* Business calculations live only in `apps/branch/services.py`. Views and templates must not compute totals.
* Amounts are integers in rial. Dates are stored in Gregorian and shown and entered in Jalali.
* Branch configuration (locations, payment sources, the 16 Shahin cash fields in exact order) is defined in data migrations: `apps/core/migrations/0002_*`, `apps/branch/migrations/0002_*`, `0004_*` (field roles). A new branch = new data migration with its sources and fields + `branch_ops_enabled=True`; no code changes.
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

1. Payment sources and cash-closing fields (with roles) for Shahrara and Fatemi.
2. Online deployment: VPS provider and cost, the DNS record `app` at Radcom, SSH credentials holder, and off-site backup location and retention.
3. Approval to add the «ورود کارکنان» link to the live public website.
4. Legacy receivables (debts from before the system): registering them is not limited by date. Voiding one follows the edit window, based on the day it was entered. Owner to confirm.
5. Whether managers may still see the stored (now unused) values that were typed into the calculated fields before 1405/09/20. They exist only in the development database.
6. Currency for display (rial is used everywhere now).
