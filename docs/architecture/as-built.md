# DORIN AI — Actual architecture as built (former CLAUDE.md §15)

> Moved verbatim from CLAUDE.md in T-027 (1405/09/24 (2026-12-15)); section numbers kept, so an older reference
> «CLAUDE.md §N» means «§N» in this file. Binding status unchanged. Nothing was deleted; the short CLAUDE.md
> keeps only the every-session essentials and links here.

## §15. Actual Architecture (as built)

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
                            (Superseded 1405/09/26 (2026-12-17): deleted in T-045 with owner approval; still in git history)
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
