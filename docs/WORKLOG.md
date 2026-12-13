# DORIN AI — Work log

Append-only: never edit or delete an entry; correct with a new entry referencing the old one.
Dates: Jalali (Gregorian). Status tags: see AGENTS.md §5.

## Part A — Decision log

Owner-approved decisions only. The binding text is in the CLAUDE.md section named.

| ID | Date | Decision | Source | Where |
|---|---|---|---|---|
| D-001 | before 1405/09/18 (date not recorded) | Move from Phase 0 to Phase 1 | Owner | CLAUDE.md §10 |
| D-002 | 1405/09/19 | Django 6 + server-rendered UI; PostgreSQL target, SQLite local only | Owner | §6, §15 |
| D-003 | 1405/09/20 | Cash-closing and daily-sales formulas, first version (partly superseded by D-005) | Owner | §14 |
| D-004 | 1405/09/21 | Responsive design is a standing requirement | Owner | §5 |
| D-005 | 1405/09/21 | «فیش مرجوعی» inside «کل صندوق» once; empty amounts = 0; «کل شیفت» | Owner | §14 |
| D-006 | 1405/09/21 | «حساب با مرکزی»; central payment = settlement, not expense | Owner | §14 |
| D-007 | 1405/09/21 | Main financial sources, one calculation, Shaparak warning, owner-only source management | Owner | §14 |
| D-008 | 1405/09/21 | Files; owner expense review (control only); smart autocomplete; own password change | Owner | §14 |
| D-009 | 1405/09/21 | Website content managed by owner, draft → publish; nothing uploaded automatically | Owner | §14 |
| D-010 | 1405/09/22 | Counterparty identity vs account; shared autocomplete across branches | Owner | §14 |
| D-011 | 1405/09/23 | Shahrara/Fatemi sources; barat; returns to central; partner exits; manual supplier payment needs a source | Owner | §14 |
| D-012 | 1405/09/21 (2026-12-12) | Roles: owner = final decision-maker; Claude Desktop = PM, architect, proposing decision-maker; Claude Code = implementer (code, tests, documentation); ChatGPT = independent reviewer of architecture, product, decisions and results. CLAUDE.md §1 ChatGPT line kept unchanged. | Owner | §1, §18 |
| D-013 | 1405/09/21 (2026-12-12) | Documentation system: AGENTS.md, WORKLOG, CURRENT_TASK, tasks/, PROJECT_MASTER; four status tags; history never deleted | Owner | §18, §19 |
| D-014 | 1405/09/21 (2026-12-12) | PM prepares execution prompts for Claude Code, reviews results, defines corrective tasks; business and sensitive changes still need owner approval | Owner | §18 |
| D-015 | 1405/09/21 (2026-12-12) | Commit/push only to the current feature branch after tests and secrets check; no merge to `main` without owner approval; no secrets, server IPs, SSH ports or login details in docs or Git | Owner | §18 |
| D-016 | 1405/09/21 (2026-12-12) | Current website and its DNS stay unchanged until a new version is fully moved, tested and approved; VPS work = infrastructure preparation and documentation only | Owner | deployment doc §6 |
| D-017 | 1405/09/23 (2026-12-13, as given by the owner) | Shahin is a normal branch, not the center, headquarters or a reference/master; it was only the first prototype, and the Shahrara and Fatemi dashboards were copied from it. The Git branch name does not imply Shahin is central (branch not renamed). | Owner | CLAUDE.md §14 (Branches) |
| D-017 (date correction) | (اصلاح: 1405/09/22 — خطای مدیر پروژه) | Date of D-017 is 1405/09/22 (2026-12-13); the decision text is unchanged | Owner | — |
| D-018 | 1405/09/22 (2026-12-13) | Confidentiality of sensitive data is the basis of all work. All secrets (passwords, SSH keys, backup decryption key, `.env`, server IP/access) are held ONLY by the owner; no AI agent keeps them; never in Git, docs or chat. | Owner | CLAUDE.md §3 (block after principle 10); T-002 plan §9.4, §11 |
| D-019 | 1405/09/22 (2026-12-13) | The system must not depend on any specific AI vendor (including Claude). It works fully without AI; AI features go through a separate, replaceable layer; repo docs stay the reference. | Owner | CLAUDE.md §3; T-002 plan §11 |
| D-020 | 1405/09/22 (2026-12-13) | The system must keep working without internet: systems and dashboards keep running; only the links between them pause and sync when back. Architecture to meet this is [PROPOSED] (T-002 plan §12), not decided. | Owner | CLAUDE.md §3; T-002 plan §11–12 |
| D-021 | 1405/09/22 (2026-12-13) | Backups: daily kept 30 days + monthly kept 12 months; off-site = Iranian S3-compatible storage (automatic, daily, encrypted) + monthly copy to the owner's external drive. Provider/cost need owner approval before purchase. (Owner delegated the choice to the PM.) | Owner | CLAUDE.md §17 item 2; deployment doc §4, §5, §8; T-002 plan §9.1–9.2 |
| D-022 | 1405/09/22 (2026-12-13) | Direction: the public website moves from Radcom shared hosting to the project VPS. khanekababdorin.ir = public site (www redirects to it), app.khanekababdorin.ir = DORIN AI, api.khanekababdorin.ir = API (DNS record created only when a real API exists). Technical details are [PROPOSED] in T-003. D-016 still applies: the current site, hosting and DNS stay until the new one is tested and approved. The current live version moves first; the redesigned `src/website` is published later as a separate step. The owner has no domain email. | Approved by the PM on the owner's delegation (owner condition: only essential caution, keep project speed) | CLAUDE.md §14 (Website and domains), §17 item 3, §19; deployment doc §2, §6.3, §9; docs/tasks/T-003-approved-plan.md |
| D-023 | 1405/09/22 (2026-12-13) | Owner controls (T-005): (1) owner edits ANY day's cash closing of any branch, no edit window, with the existing audit; (2) owner creates a cash closing for any branch and date, also before the manager, who then edits it within the normal window; (3) owner review of partner exits (تأیید / عدم تأیید, audited), control only — no calculation reads it; owner exits need no review; (4) creating, deactivating/deleting supplier/counterparty accounts and opening balances are owner only (views and services); managers keep invoices/payments/barats; (5) owner's new-account form has a required choice «طرف حساب مرکزی» / «طرف حساب خود شعبه» (existing account kind). Standing rule: every branch change applies to all three branches via the shared template/engine. | Owner | CLAUDE.md §14 (Branches, Access separation, «خروج شرکا», Counterparties); docs/tasks/T-005-owner-controls.md |
| D-024 | 1405/09/22 (2026-12-13) | Backfill and balances (T-006): (1) until a configurable end date (default 1405/09/27 = 2026-12-18, inclusive) branch managers may create/edit records dated 1405/09/01 (2026-11-22) to today (closings, expenses, supplier invoices/payments/barats, exits), inside the one edit-window rule; future dates forbidden; owner unchanged; (2) after the end date the one-day rule applies automatically; (3) manager sees balances of its own branch's accounts only, owner sees all accounts on one page with a branch filter; (4) owner corrects a balance only via the versioned opening (reason, audited); no formula change. | Owner | CLAUDE.md §14 (Access separation, Counterparties); docs/tasks/T-006-backfill-and-balances.md |
| D-025 | 1405/09/22 (2026-12-13) — the task message says "1405/09/23"; the system date 2026-12-13 = 1405/09/22, so the date is kept as the system date and the difference is noted (no date guessed) | T-006a answers to the T-005/T-006 questions: (1) cash-closing edit «reason» stays optional — no change; (2) the wider backfill scope (also receivables, central account, real source balances) accepted — no change; (3) a manager-edited exit returning to «در انتظار تأیید مالک» accepted — no change; (4) the owner's «طرف‌حساب جدید» form on the owner page (`/owner/parties/new/`) uses the same REQUIRED choice «طرف حساب مرکزی» / «طرف حساب خود شعبه» as the branch form, replacing the old checkbox; «خود شعبه» needs a branch; existing records unchanged; (5) backfill dates 1405/09/01–1405/09/27 accepted. | Owner | docs/tasks/T-006-backfill-and-balances.md §6, §12; CLAUDE.md §14 (Counterparties) |
| D-026 | 1405/09/23 as given by the owner (system date 2026-12-13 = 1405/09/22) | T-010: (1) the owner edits any counterparty (central or branch): name (reason required, audited, earlier names kept and shown) and opening balance only via the existing versioned opening; branch managers unchanged; (2) Fatemi only gets exit title «خروج مرکزی» (code C) through the per-branch exit-titles config; it behaves like the other exits (deducted from its source, owner review) and appears in the owner's «خروج شرکا» section and Fatemi's total. | Owner | CLAUDE.md §14 (Counterparties, «خروج شرکا»); docs/tasks/T-010-counterparty-edit-fatemi-central-exit.md |

Note on dates (owner decision 1405/09/21: no date is changed or guessed): D-010 and D-011 keep the dates written in CLAUDE.md (1405/09/22, 1405/09/23). The commit that implemented them (W-007) is dated 2026-12-12 Tehran time = 1405/09/21, and the earlier commits 2026-12-11 = 1405/09/20. The reason for the difference is unknown.

## Part B — Change history

| ID | Date | Task | Change | Commit | Tests (as reported) |
|---|---|---|---|---|---|
| W-001 | 1405/09/20 (2026-12-11) | — | Initial operational dashboards and business rules (`main`) | a621e31 | 24 (CLAUDE.md §11) |
| W-002 | 1405/09/20 (2026-12-11) | — | Shahin dashboard: full shift, returns formula, central account, files, own password, mobile | f2839b8 | not recorded |
| W-003 | 1405/09/20 (2026-12-11) | — | Main financial sources: balances, exits, real balance, Shaparak fee, openings, POS X | 2c30143 | not recorded |
| W-004 | 1405/09/20 (2026-12-11) | — | Smart autocomplete | e036bdc | not recorded |
| W-005 | 1405/09/20 (2026-12-11) | — | Owner oversight of expenses | 2ef8b9f | not recorded |
| W-006 | 1405/09/20 (2026-12-11) | — | Website redesign layer and owner content management | a07b555 | 129 (CLAUDE.md §15) |
| W-007 | 1405/09/21 (2026-12-12) | — | Multi-branch accounting: suppliers, barat, returns, Shahrara/Fatemi, partner exits | 2fec6df | 169 (commit message) |
| W-008 | 1405/09/22 (2026-12-13) | T-001 | Documentation system created; CLAUDE.md, deployment doc and phase1 doc annotated (add-only) | 940406c | 169 run, 169 passed, 0 failed; check: no issues; makemigrations: no changes |
| W-009 | 1405/09/23 (2026-12-13, as given by the owner) | T-001a | Docs correction: Shahin is a prototype branch, not central (CLAUDE.md §14 note + annotation; WORKLOG D-017; T-001 note) | see git log (T-001a commit) | 169 run, 169 passed, 0 failed; check: no issues |
| W-009 (date correction) | (اصلاح: 1405/09/22 — خطای مدیر پروژه) | T-001a | Date of W-009 is 1405/09/22 (2026-12-13) | see git log | — |
| W-010 | 1405/09/22 (2026-12-13) | T-002 | Docs only: T-002 task file; decisions D-018…D-021; CLAUDE.md principles block, §17 update, T-001a date fix; PROJECT_MASTER notes; deployment doc Superseded notes, public-site IP removed (D-018), new §8 | see git log (T-002 commit) | 169 run, 169 passed, 0 failed; check: no issues; makemigrations: no changes |
| W-011 | 1405/09/22 (2026-12-13) | T-003 | Docs only: T-003 task file and approved plan; decision D-022; event I-008; CLAUDE.md §14/§17/§19 notes; deployment doc §2 and §6.3 notes, new §9; PROJECT_MASTER §17 note | see git log (T-003 commit) | 169 run, 169 passed, 0 failed; check: no issues; makemigrations: no changes |
| W-012 | 1405/09/22 (2026-12-13) | T-004 | T-004: branch-manager users created for Shahrara and Fatemi in the dev DB (no passwords recorded) | see git log (T-004 commit) | not run (no code change) |
| W-013 | 1405/09/22 (2026-12-13) | T-005 | Owner controls: exit review (`finance.ExitReview`, migration finance/0003, `/owner/exit-reviews/`), supplier accounts owner-only with central/branch choice, tests for owner closings any day; CLAUDE.md §14 notes; D-023 | see git log (T-005 commit) | 179 run, 179 passed, 0 failed; check: no issues; makemigrations: no changes |
| W-014 | 1405/09/22 (2026-12-13) | T-006 | Backfill period in the one edit-window rule (settings `BRANCH_BACKFILL_FROM/UNTIL`); owner page of all account balances `/owner/parties/balances/`; tests; CLAUDE.md §14 notes; D-024 | see git log (T-006 commit) | 186 run, 186 passed, 0 failed; check: no issues; makemigrations: no changes |
| W-015 | 1405/09/22 (2026-12-13) | T-006a | Owner «طرف‌حساب جدید» form: required choice central / own branch (+ branch) replaces the checkbox (`parties/forms.py` CounterpartyForm, `services.create_counterparty(scope, location)`, `views.party_new`); new tests `apps/parties/tests_t006a.py`; existing owner test updated; T-006 file §6/§12; CLAUDE.md §14 note; D-025. No migration. | see git log (T-006a commit) | 193 run, 193 passed, 0 failed; check: no issues; makemigrations: no changes |
| W-016 | 1405/09/22 (2026-12-13) | T-007 | Layout only: branch dashboard in 5 tabs for all three branches (one list `core.context_processors.branch_tab_items`; manager menu = tabs, owner gets the tab bar on branch pages); tab 1 = closing + month daily sales, tab 2 = one panel per source + expense form; titles of tabs 3–5 pages; no model/service/permission/migration change; gaps listed in the T-007 file §9 | see git log (T-007 commit) | 198 run, 198 passed, 0 failed; check: no issues; makemigrations: no changes |
| W-017 | 1405/09/22 (2026-12-13) | T-008 | All three branches: tab «گزارش صندوق» Jalali date picker + month daily sales and month-to-date total (`branch.services.month_sales`, read only; missing/partial days → «ناقص»); per-source expense form in each card of tab 2 (shared form removed, nothing depended on it); inline «ثبت فاکتور» per account on tab 3 (existing `save_entry`). No rule/permission/window/model change. T-007 gap 3 (branch confirms central invoices) on standby until the central dashboard exists. | see git log (T-008 commit) | 206 run, 206 passed, 0 failed; check: no issues; makemigrations: no changes |
| W-018 | 1405/09/22 (2026-12-13) | T-009 | Text messages from branch managers to the owner, all three branches: `files.BranchMessage` (migration files/0002, never deleted, ready for a later nullable audio field), box «پیام به مالک» on tab «ارسال عکس و فایل», owner page `/owner/messages/` «پیام‌های شعب» (branch filter, mark read, reply, unread badge in the menu); create/read/reply audited; other branch 404, central manager no access. Voice messages not in scope. | see git log (T-009 commit) | 212 run, 212 passed, 0 failed; check: no issues; makemigrations --check: no changes (new migration files/0002 included) |
| W-019 | 1405/09/22 (2026-12-13) | T-010 | Owner counterparty edits: «سابقه‌ی نام» from the audit log (`parties.services.name_history`) on the owner counterparty page and account pages, «ویرایش نام» on account pages (owner only); Fatemi exit title «خروج مرکزی» (`SourceExit.Title.C`, migrations finance/0004, core/0005, branch/0015 — config only); owner dashboard shows exit titles by label. No permission/formula change. | see git log (T-010 commit) | 218 run, 218 passed, 0 failed; check: no issues; makemigrations --check: no changes |

W-002…W-008 are on `feature/shahin-central-account-files`. Counts W-001…W-007 are as reported at the time, not re-run.

## Part C — Infrastructure events

Details: `docs/architecture/deployment-and-security.md` §6–7. No IPs, ports or login details here.

| ID | Date | Event | Status |
|---|---|---|---|
| I-001 | تاریخ دقیق نامشخص | Public website prepared by Claude; Netlify plan cancelled; hosted on Radcom | [DONE-VERIFIED] |
| I-002 | تاریخ دقیق نامشخص (owner, 2026-12-12: less than a week on Radcom) | Nameservers/DNS of khanekababdorin.ir changed at IRNIC to Radcom; site reachable after propagation | [DONE-VERIFIED] |
| I-003 | before 1405/09/20 (exact date unknown) | app.khanekababdorin.ir designated for the management app; not created | [DECIDED] |
| I-004 | تاریخ دقیق نامشخص (before 2026-12-12) | VPS acquired: Radcom VPS16, Ubuntu 24.04.4 LTS | [DONE-VERIFIED] |
| I-005 | تاریخ دقیق نامشخص | SSH login as root succeeded | [DONE-VERIFIED] |
| I-006 | تاریخ دقیق نامشخص | Initial check: UFW off; root login and password authentication on — initial state, needs security review | [DONE-REVIEW] |
| I-007 | 1405/09/21 (2026-12-12) | Not done: app deployment, website move to VPS, any DNS change. Current stage: preparation and documentation only | status note |
| I-008 | 1405/09/22 (2026-12-13) | Website migration plan prepared (T-003); no server, DNS or hosting change made | status note |
