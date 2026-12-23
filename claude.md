DORIN AI — Central Project Instructions (short form)

Business: DORIN Kebab House (خانه کباب دُرین): central kitchen + 3 branches (شهرآرا، فاطمی، شاهین). Repo: D:\dorinai.
Since T-027 this file holds only the every-session essentials; the full former text was MOVED VERBATIM (nothing
deleted). An older reference «CLAUDE.md §N» resolves via the table in [AGENTS.md §7](AGENTS.md) (moved there in T-035).

Binding order: this file + docs/BUSINESS_RULES.md + WORKLOG D-entries. Rules as they apply NOW, with the one
function that implements each: [docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md) (if it disagrees, fix the guide).

## 1. Roles (D-012)
* Owner: final decision-maker. All communication with the owner in clear, simple Persian.
* Claude Desktop: PM/architect, writes task files and prompts. Claude Code (you): implements ONLY the approved task
  scope, tests, documents. ChatGPT: independent reviewer. One agent changes code at a time.
* Never redefine business rules, money logic, permissions, security, server/DNS/hosting on your own.

## 2. Where things live
* How agents work, read order, task lifecycle: [AGENTS.md](AGENTS.md). Active task: [docs/CURRENT_TASK.md](docs/CURRENT_TASK.md) → `docs/tasks/T-NNN-*.md`.
* All open items with status: [docs/BACKLOG.md](docs/BACKLOG.md) — every task ticks the items it finishes (T-045).
* Decisions (D-NNN) and change history (W-NNN), append-only: [docs/WORKLOG.md](docs/WORKLOG.md).
* Business reference / long-term goals: [docs/PROJECT_MASTER.md](docs/PROJECT_MASTER.md). Deployment, security, backups: [docs/architecture/deployment-and-security.md](docs/architecture/deployment-and-security.md).
* [DECIDED] UI redesign v2 (owner, T-027): [docs/architecture/ui-redesign-v2.md](docs/architecture/ui-redesign-v2.md) — not built.

## 3. Safety rules (mandatory)
* Secrets (passwords, keys, `.env`, server IP/ports/login) are held ONLY by the owner (D-018): never in Git, docs or chat.
* No real business data as test data; dev DB only (`data/dev/`). Never touch the real DB, `.env`, credentials or security settings without explicit approval.
* Never delete, overwrite or migrate important files without approval. Never edit applied migrations; schema changes = new migrations only.
* No autonomous financial/operational actions; AI is read-only advisor. No dependence on one AI vendor (D-019); do not introduce Gemini.
* Do not modify the live website, DNS or hosting without explicit approval. No paid services/packages without approval.
* Before changes: inspect, state impact and risks, ask when a decision is needed. After: list files, how to verify, report errors honestly.
* Every final report starts with the tag `[APP]` alone on its first line, followed by the task number (e.g. `T-059`).

## 4. Git and commits (D-015)
* Work and commit ONLY on the current feature branch (now `feature/shahin-central-account-files`). Never merge into `main`, never force-push, never `--no-verify`.
* Stage by explicit path (no `git add -A`); commit message `T-NNN: …`; tests + secrets scan of the staged diff first.
* Never commit `data/`, `backups/`, `.env*` (except `.env.example`), databases, `website-source/`, `website-work/`, `.claude/settings.local.json`.
* Close a task with `/task-close`.

## 5. Money, data and access rules (summary; full text docs/BUSINESS_RULES.md)
* Amounts are integers in RIAL (Toman = rial ÷ 10, display only). Dates stored Gregorian, shown/entered Jalali (Asia/Tehran); dates written `1405/MM/DD (YYYY-MM-DD)`.
* Business calculations live only in the apps' `services.py` (one function per rule); views/templates never compute totals. The app/AI never changes or "fixes" stored figures on its own.
* Records are never deleted: void with reason / deactivate / supersede. Every important action → append-only `AuditLog` (user, time, IP, before/after).
* Money is counted ONCE (no double counting). Missing data = «داده ثبت نشده» / «ناقص», never zero.
* All three branches share ONE template and ONE engine; branch differences are data (migrations/config), never per-branch code (D-023).
* Access enforced on the server: owner = everything; branch manager = own branch only (other branch 404); central
  manager = only its own pages; edit window = ONE rule (function in DEVELOPER_GUIDE). Pilot policy D-040: owner never
  blocked, managers get warnings, double-use guards stay blocking (details: docs/BUSINESS_RULES.md D-040).
* Every page is responsive (desktop, tablet, phone ≈390px, RTL Persian, Jalali picker); never break the desktop design.

## 6. Stack and commands
* Python + Django 6, server-rendered HTML, light CSS/JS, no Node/npm. Django ORM only; SQLite locally, PostgreSQL target. App in `src/server/`.
* From `D:\dorinai\src\server`: tests `..\..\.venv\Scripts\python.exe manage.py test` (must stay green), `manage.py check`, `manage.py makemigrations --check --dry-run`. Report exact numbers.
* Standing work rules (D-055): related tests while working, full suite ONCE at the end with `--parallel`, finance-reviewer only for money logic, max 3–4 items per task: [AGENTS.md §4a](AGENTS.md).
* Shell commands (owner): use simple single commands; avoid complex pipes and quoting.
* Local run: `D:\dorinai\scripts\run_dev.ps1` → http://127.0.0.1:8000 (dev DB).
* Not deployed yet; deployment/backups status: docs/STATUS.md and the deployment doc.

## 7. Documentation rules
* Status tags: [DONE-VERIFIED] [DONE-REVIEW] [DECIDED] [PROPOSED]. A plan is never written as done.
* History is never deleted or rewritten; outdated text gets `(Superseded <date>: …)`. Never guess dates or facts.
* A new owner decision → WORKLOG D-entry + docs/BUSINESS_RULES.md (and DEVELOPER_GUIDE).
* Every permission/limit relaxed for the pilot → a row in [docs/PILOT_RELAXATIONS.md](docs/PILOT_RELAXATIONS.md) «موارد پایلوت» (same commit); restricting it again needs owner approval. Keep this file under ~8 KB: add details to docs/, not here.
