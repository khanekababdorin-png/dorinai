# AGENTS.md — How agents work in DORIN AI

For any AI agent working in this repository (mainly Claude Code in VS Code).
It contains NO business rules. Binding rules: `CLAUDE.md`. Business reference: `docs/PROJECT_MASTER.md`.

## 1. Read order (every session, before any change)

1. `CLAUDE.md` — short essentials + map of the former sections (T-027): business decisions = `docs/BUSINESS_RULES.md` (former §14), architecture = `docs/architecture/as-built.md` (§15), principles/workflow = `docs/PROJECT_RULES.md` (§1–10, 12, 16, 18), state/open items/status = `docs/STATUS.md` (§11, 13, 17, 19).
2. `docs/CURRENT_TASK.md` → the active task file in `docs/tasks/`. Open items: `docs/BACKLOG.md`.
3. Last entries of `docs/WORKLOG.md`.
4. Only the docs and code the task touches. `docs/PROJECT_MASTER.md` when business context is needed.

Chat history is never the reference. If chat and the repository disagree, the repository wins; report the difference.

## 2. Roles

| Role | Who | Does | Does not |
|---|---|---|---|
| Final decision-maker | Owner | Business and financial decisions, priorities, approval of tasks, sensitive changes, deploys, merges. | — |
| Project manager, architect, proposing decision-maker | Claude Desktop (Claude Manager) | Reviews docs and real repo state, defines goal and scope, writes task files and the execution prompt for Claude Code, reviews results, defines corrective tasks, records decisions. | Write application code; approve on the owner's behalf; assume permission to change financial, accounting or operational rules. |
| Implementer | Claude Code in VS Code | Implements only the approved task scope, tests, documents (task report, WORKLOG), commits and pushes to the current feature branch. | Change anything outside the task scope; redefine business rules or architecture; deploy; merge. |
| Independent reviewer | ChatGPT | Independent review of architecture, product, decisions and results. | Change the repository directly; approve on the owner's behalf. |

- All agents use the same repository documents. There must never be two conflicting references.
- Only one agent changes code at a time.

## 3. Task lifecycle

```
draft ─(owner approves)─► approved ─► in-progress ─► review ─(owner accepts)─► done
                                          │              └─(changes needed)─► in-progress
                                          └─► blocked (exact question to PM/owner)
any state ─(owner cancels)─► cancelled
```

1. PM creates `docs/tasks/T-NNN-<name>.md` from `_TEMPLATE.md` (goal, acceptance criteria, constraints, scope, execution prompt), status `draft`.
2. Owner approves → PM sets `approved`, records who/when, points `docs/CURRENT_TASK.md` to it.
3. Claude Code runs the execution prompt: `in-progress` → implement → test → fill report → `review` (or `blocked`).
4. PM reviews against the acceptance criteria; owner accepts → `done`, final status filled.
5. Every status change: one line in `docs/WORKLOG.md` Part B.

Who writes what in a task file: PM = header, Goal, Acceptance criteria, Constraints, Scope, Execution prompt. Claude Code = Implementation report, Test results, Open issues, Next step; it never edits the PM sections, only adds questions in "Questions for PM/owner". Final status: PM after owner acceptance.

## 4. Implementer rules

- Smallest complete change inside the task scope; preserve behaviour; follow `docs/architecture/as-built.md` and `docs/PROJECT_RULES.md` §16 (former CLAUDE.md §15–16).
- At start: `git status` must show no unexpected changes; otherwise stop and report.
- No unapproved change to business rules, financial/accounting logic, permissions, security, server, DNS, hosting or the production database. No destructive operation.
- Tests (from `src\server`): `..\..\.venv\Scripts\python.exe manage.py test`, `manage.py check`, `manage.py makemigrations --check --dry-run`. Report exact numbers (passed / failed / not run + reason). Never report a result that was not produced.
- Reports to the owner: short, simple Persian.
- Backlog (T-045): every task ticks the `docs/BACKLOG.md` items it finishes (`[x]`, date, task id; never delete a
  line) and adds new open items it finds, in the same commit.
- Pilot relaxations (T-043): any task that relaxes a permission, a limit or a check for the pilot adds a row to
  `docs/PILOT_RELAXATIONS.md` «موارد پایلوت» in the same commit (decision id, code, how it is switched back). Restricting
  a row again only with the owner's approval; the row is marked, never deleted.
- Migrations (owner, 1405/10/06 (2026-12-27)): data changes (RunPython) and schema changes go in SEPARATE migrations,
  because the server is PostgreSQL — rows written in the same transaction block a later CREATE INDEX («pending trigger
  events»; SQLite does not show it, warehouse/0010 failed on the server). If they must share one migration, the
  RunPython function ends with `SET CONSTRAINTS ALL IMMEDIATE` on PostgreSQL; `apps/warehouse/tests_migration_postgres.py`
  checks this for every migration from warehouse/0010 on.

### 4a. Standing work rules (owner-approved, D-055, 1405/09/26 (2026-12-17))

- During work run only the tests related to the change (e.g. `manage.py test apps.branch.tests_t037`).
- Run the full suite ONCE at the end of the task, with `--parallel`: `..\..\.venv\Scripts\python.exe manage.py test --parallel`
  (plus `check` and `makemigrations --check --dry-run`).
- Run the `finance-reviewer` agent only when money / accounting logic changes (services, models, migrations, money
  views or templates); docs-only or cleanup tasks skip it.
- Keep each task to at most 3–4 items; anything more becomes a new task (add it to `docs/BACKLOG.md`).
- UI rules (owner, 1405/10/04 (2026-12-25), T-091, D-107): every page follows [docs/UI_RULES.md](docs/UI_RULES.md)
  (no crowded pages, 16px minimum, one job per page, name + amount first, one timeline, phone first, ruby and gold).
- Tool use (owner, 1405/09/26 (2026-12-17), T-049) — fewer permission prompts: read and search files with the built-in
  Read, Grep and Glob tools, not shell `grep` / `sed` / `cat`; in shell commands never use `cd` and never build paths
  from variables — use plain relative paths inside the repo (e.g. `.venv/Scripts/python.exe src/server/manage.py test`).
- One event, one source record (owner, 1405/10/07 (2026-12-28), T-101, D-119): other places read it live. If a copy
  is unavoidable, ONE sync function updates it in the same transaction on every path (create, edit page, ✎, date
  change, void, owner delete, restore, approve, undo). A figure fixed on purpose is on the list in
  [docs/DEVELOPER_GUIDE.md §12](docs/DEVELOPER_GUIDE.md), with the reason. A new model with an amount, a quantity or a
  business date is added to `apps/core/links_registry.py` (LIVE / SYNC / FIXED) — `apps/core/tests_t101.py` fails
  otherwise. The owner must never have to correct the second place by hand.
- Warning before saving (owner, 1405/10/09 (2026-12-30), T-104, D-123): every new form that writes data uses the ONE
  mechanism `apps/core/prewarn.py` (one window, warn only in the pilot, server checked, confirmation tied to the exact
  figures, never reveals a hidden figure) and is listed in `apps/core/prewarn_registry.py` —
  `apps/core/tests_t104_prewarn.py` fails otherwise. Table of warnings and limits: docs/DEVELOPER_GUIDE.md §13.
- Shell hygiene (owner, 1405/09/28 (2026-12-19)) — to avoid permission prompts: no `cd … &&` / `;` chains; no paths
  built from variables; no `cmd /c`; create or change files only with the Edit/Write tools (never `sed`, `awk`,
  `cat >>`, `echo >`); temp files only inside the repo and gitignored, e.g. named `*.tmp` (never system temp).

## 5. Documentation rules

- Tag every status statement: **[DONE-VERIFIED]** انجام‌شده و تأییدشده, **[DONE-REVIEW]** انجام‌شده ولی نیازمند بررسی, **[DECIDED]** تصمیم‌گیری‌شده ولی اجرانشده, **[PROPOSED]** پیشنهاد یا برنامه آینده. A plan is never written as done.
- Never delete or rewrite history or business decisions. Outdated text stays and gets `(Superseded <date>: …)` with a pointer to the new text.
- Never guess a date or a fact; write «تاریخ دقیق نامشخص» or «نیازمند تأیید».
- A business decision enters `docs/BUSINESS_RULES.md` (former CLAUDE.md §14) and the decision log only after owner approval, with date and source.
- Dates: Jalali first, Gregorian in brackets: `1405/09/21 (2026-12-12)`.

## 6. Git, GitHub and secrets

- GitHub (`origin`, private repo `dorinai`) is the version store. `D:\dorinai` is the primary documentation reference.
- Before every commit: review `git diff`; run the tests (§4); scan the staged changes for secrets — passwords, keys, tokens, `.env` content, IP addresses of servers, SSH ports, server names, login commands, real business data. Any hit → do not commit; report.
- Stage files by explicit path (no `git add -A`). Commit message starts with the task id (`T-NNN: …`).
- Commit and push ONLY to the current feature branch. No merge into `main`, no rebase of pushed history, no force-push without explicit owner approval.
- Never commit `data/`, `backups/`, `.env`, databases, `website-source/`, `website-work/`, `.claude/settings.local.json`.

## 7. Former CLAUDE.md sections (moved here from CLAUDE.md in T-035, verbatim)

Since T-027 (1405/09/24 (2026-12-15)) CLAUDE.md holds only the every-session essentials. The full former text was
MOVED VERBATIM (nothing deleted, section numbers kept) — an older reference «CLAUDE.md §N» resolves as:

| Former § | Now in |
|---|---|
| §1–§10, §12, §16, §18 (identity, principles, environment, dev rules, roles, AI rules, phases, procedure, handoff) | [docs/PROJECT_RULES.md](docs/PROJECT_RULES.md) |
| §14 Approved business decisions (binding, full history) | [docs/BUSINESS_RULES.md](docs/BUSINESS_RULES.md) |
| §15 Actual architecture | [docs/architecture/as-built.md](docs/architecture/as-built.md) |
| §11, §13, §17, §19 (state, current phase, open items, status index) | [docs/STATUS.md](docs/STATUS.md) |
