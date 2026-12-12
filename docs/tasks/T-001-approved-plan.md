# T-001 — Documentation and task-handoff workflow: FINAL PLAN (rev 4)

Status: **APPROVED by the owner on 1405/09/21 (2026-12-12)** ("تایید", project thread). To be executed by Claude Code.
Prepared 1405/09/21 (2026-12-12) by the project manager (Claude), from a full read of `CLAUDE.md`, `docs/architecture/*.md`, `docs/dashboard/owner-dashboard-spec.md`, `src/prototypes/owner-dashboard/README.md`, `.gitignore`, `.git/HEAD`, `.git/config`, `.git/logs/HEAD`, and the owner's MASTER PROJECT CONTEXT v1.0 and decisions of 1405/09/21.

Executed by Claude Code in VS Code with the prompt in `T-001-claude-code-prompt.md`. This file becomes `docs/tasks/T-001-approved-plan.md` in the repo.

---

## 0. Findings (state on 1405/09/21)

| # | Finding |
|---|---|
| F1 | Only `CLAUDE.md` exists as a rules document. No AGENTS.md, work log, task files or decision log. |
| F2 | CLAUDE.md §1 names ChatGPT as architect, PM and reviewer; the current role split is not recorded. |
| F3 | CLAUDE.md §11 says 24 tests and "no first Git commit"; §15 says 129 tests. Git has 7 commits; the last commit message reports 169 tests (not re-run before T-001). |
| F4 | Git: branch `feature/shahin-central-account-files`, 6 commits after the initial commit on `main`; remote `origin` = private GitHub repo `dorinai`. |
| F5 | CLAUDE.md has decisions dated 1405/09/22 and 09/23; the commits implementing them are dated 2026-12-11/12 (= 1405/09/20/21). Dates are kept as written (owner decision). |
| F6 | `phase1-operational-dashboards.md` §3 shows the superseded 1405/09/20 formulas. |
| F7 | CLAUDE.md and the deployment doc say the VPS does not exist; per the owner, a VPS was acquired (not deployed). |

---

## 1. Status categories (used in every document)

| Tag | Persian | Meaning |
|---|---|---|
| **[DONE-VERIFIED]** | انجام‌شده و تأییدشده | Done, and confirmed by repository/Git evidence or by the owner. |
| **[DONE-REVIEW]** | انجام‌شده ولی نیازمند بررسی | Done, but not yet verified or accepted (reported only, tests not re-run, owner acceptance not recorded, or security review needed). |
| **[DECIDED]** | تصمیم‌گیری‌شده ولی اجرانشده | Owner decision exists; not implemented yet. |
| **[PROPOSED]** | پیشنهاد یا برنامه آینده | Proposal, plan or idea; not approved, or approved only as a direction. |

Rule: a plan (e.g. moving the website to the VPS) is NEVER written as done.

---

## 2. Files

| # | Action | File | Content |
|---|---|---|---|
| 1 | Create | `AGENTS.md` | Read order, roles, task lifecycle, who writes what, status tags, Git/commit rules. No business rules. (§3) |
| 2 | Create | `docs/WORKLOG.md` | Part A decision log, Part B change history, Part C infrastructure events. Append-only. (§4) |
| 3 | Create | `docs/CURRENT_TASK.md` | Pointer to the active task + queue. (§5) |
| 4 | Create | `docs/tasks/_TEMPLATE.md` | Task template incl. execution prompt section. (§6) |
| 5 | Create | `docs/tasks/T-001-documentation-workflow.md` | This task, in the template. (§7) |
| 6 | Create | `docs/tasks/T-001-approved-plan.md` | This plan, as approved (record). |
| 7 | Create | `docs/PROJECT_MASTER.md` | Owner's master context verbatim, §16 access details removed (file prepared: `PROJECT_MASTER.md`). |
| 8 | Edit (add/annotate only) | `CLAUDE.md` | §1 role lines added under the unchanged ChatGPT line; §11, §14 (website/domains), §15, §17 stale lines tagged "Superseded"; §13 pointer; new §18 workflow; new §19 status index. (§8) |
| 9 | Edit (add/annotate only) | `docs/architecture/deployment-and-security.md` | New §6 infrastructure history, §7 VPS initial state; short notes on stale lines. (§9) |
| 10 | Edit (add one note) | `docs/architecture/phase1-operational-dashboards.md` | Note: current formulas are in CLAUDE.md; this doc's are historical only. (§10) |

Not touched: any code, migration, settings, `.env`, static/templates, server, DNS, hosting, financial logic. Nothing deleted.

### Where the VPS and website history goes

| File | What it holds |
|---|---|
| `docs/architecture/deployment-and-security.md` §6–7 | **Full history and current state** (events, status tags, «تاریخ دقیق نامشخص» where unknown), VPS specs (provider, plan, OS, resources), initial security state, what is NOT done, rules for the current site/DNS. No IP, port, server name or login detail. |
| `docs/WORKLOG.md` Part C | **Short event list** (I-001…I-007) pointing to the deployment doc. |
| `CLAUDE.md` §11, §14 "Website and domains", §17 item 2, §19 | **References only** + status lines. |
| `docs/PROJECT_MASTER.md` §16–17 | Owner's original text (redacted) as business reference. |

---

## 3. `AGENTS.md`

~~~~markdown
# AGENTS.md — How agents work in DORIN AI

For any AI agent working in this repository (mainly Claude Code in VS Code).
It contains NO business rules. Binding rules: `CLAUDE.md`. Business reference: `docs/PROJECT_MASTER.md`.

## 1. Read order (every session, before any change)

1. `CLAUDE.md` — principles, business decisions (§14), architecture (§15), open items (§17), workflow (§18), status index (§19).
2. `docs/CURRENT_TASK.md` → the active task file in `docs/tasks/`.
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

- Smallest complete change inside the task scope; preserve behaviour; follow CLAUDE.md §15–16.
- At start: `git status` must show no unexpected changes; otherwise stop and report.
- No unapproved change to business rules, financial/accounting logic, permissions, security, server, DNS, hosting or the production database. No destructive operation.
- Tests (from `src\server`): `..\..\.venv\Scripts\python.exe manage.py test`, `manage.py check`, `manage.py makemigrations --check --dry-run`. Report exact numbers (passed / failed / not run + reason). Never report a result that was not produced.
- Reports to the owner: short, simple Persian.

## 5. Documentation rules

- Tag every status statement: **[DONE-VERIFIED]** انجام‌شده و تأییدشده, **[DONE-REVIEW]** انجام‌شده ولی نیازمند بررسی, **[DECIDED]** تصمیم‌گیری‌شده ولی اجرانشده, **[PROPOSED]** پیشنهاد یا برنامه آینده. A plan is never written as done.
- Never delete or rewrite history or business decisions. Outdated text stays and gets `(Superseded <date>: …)` with a pointer to the new text.
- Never guess a date or a fact; write «تاریخ دقیق نامشخص» or «نیازمند تأیید».
- A business decision enters CLAUDE.md §14 and the decision log only after owner approval, with date and source.
- Dates: Jalali first, Gregorian in brackets: `1405/09/21 (2026-12-12)`.

## 6. Git, GitHub and secrets

- GitHub (`origin`, private repo `dorinai`) is the version store. `D:\dorinai` is the primary documentation reference.
- Before every commit: review `git diff`; run the tests (§4); scan the staged changes for secrets — passwords, keys, tokens, `.env` content, IP addresses of servers, SSH ports, server names, login commands, real business data. Any hit → do not commit; report.
- Stage files by explicit path (no `git add -A`). Commit message starts with the task id (`T-NNN: …`).
- Commit and push ONLY to the current feature branch. No merge into `main`, no rebase of pushed history, no force-push without explicit owner approval.
- Never commit `data/`, `backups/`, `.env`, databases, `website-source/`, `website-work/`.
~~~~

---

## 4. `docs/WORKLOG.md`

~~~~markdown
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
| W-008 | <date of execution> | T-001 | Documentation system created; CLAUDE.md, deployment doc and phase1 doc annotated (add-only) | <hash> | <actual results> |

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
~~~~

---

## 5. `docs/CURRENT_TASK.md`

~~~~markdown
# Current task

Pointer only. Details live in the task file.

| Field | Value |
|---|---|
| Active task | [T-001 — Documentation and task-handoff workflow](tasks/T-001-documentation-workflow.md) |
| Status | <in-progress / review / blocked> |
| Next step owner | <who> |
| Branch | feature/shahin-central-account-files |
| Updated | <date> by <agent> |

## Queue (not approved unless marked)

| ID | Title | Status |
|---|---|---|
| — | Next Phase 1 step: depends on owner decisions in CLAUDE.md §17 (deployment, website release path, legacy receivables, …) | waiting for owner |

Rules: one active task at a time. PM changes the active task; Claude Code updates only Status, Next step owner and Updated.
~~~~

---

## 6. `docs/tasks/_TEMPLATE.md`

~~~~markdown
# T-NNN — <short title>

| Field | Value |
|---|---|
| Status | draft / approved / in-progress / review / done / blocked / cancelled |
| Requested by | Owner, <date> |
| Written by | Claude Desktop (PM), <date> |
| Approved by | Owner, <date> |
| Implementer | Claude Code (VS Code) |
| Branch | <branch> |
| Related | D-…, T-…, CLAUDE.md §… |

## 1. Goal (هدف)
<What the owner wants and why, 1–2 sentences.>

## 2. Acceptance criteria (معیار پذیرش)
- [ ] AC1 …
- [ ] Tests, `manage.py check`, `makemigrations --check` clean (actual results recorded)
- [ ] Secrets check passed; commit/push only to the task branch
- [ ] Docs updated (CLAUDE.md if rules/architecture changed, WORKLOG, CURRENT_TASK, this file)

## 3. Constraints (محدودیت‌ها)
- Must NOT change: …
- Out of scope: …
- Needs owner approval before: …

## 4. Scope and plan (PM)
- Files/modules expected to change: …
- Risks/side effects: …

## 5. Execution prompt (PM → Claude Code)
<Short, exact prompt. Claude Code works only inside this scope.>

## 6. Questions for PM / owner
<Claude Code adds; PM/owner answers below each.>

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- Inspected: …
- Changed: …
- Files created / modified / deleted: …
- Assumptions/decisions needing approval: …

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | <N passed / M failed / not run + reason> |
| Django check | `manage.py check` | … |
| Migrations | `manage.py makemigrations --check --dry-run` | … |
| Secrets scan | staged diff | … |
| Manual/UI | phone ≈390px + desktop (if UI changed) | … |

## 9. Open issues
- …

## 10. Next step
<One exact action and who does it.>

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | done / partially done / cancelled |
| Accepted by owner | <date> |
| Commit(s) | <hash> |
| WORKLOG | W-… |
~~~~

---

## 7. `docs/tasks/T-001-documentation-workflow.md`

Filled from the template with:
- Status `in-progress` at start → `review` at end. Requested by owner 1405/09/21; written by PM 1405/09/21; approved by owner <date of approval>; branch `feature/shahin-central-account-files`; related D-012…D-016; plan: `T-001-approved-plan.md`.
- **Goal:** a shared, durable documentation and task-handoff system in the repo, without losing any existing information.
- **Acceptance criteria:** AC1 files 1–7 of plan §2 exist with the approved content. AC2 CLAUDE.md, deployment doc and phase1 doc changed by additions only (`git diff` of these three files shows no removed lines). AC3 ChatGPT line in CLAUDE.md §1 unchanged. AC4 the four status tags are used. AC5 no secret, server IP, SSH port, server name or login detail in any changed file. AC6 tests, `check` and `makemigrations --check` run; actual results recorded. AC7 commit and push only to the feature branch; no merge. AC8 WORKLOG W-008 and CURRENT_TASK updated.
- **Constraints:** no code/settings/migration/server/DNS/financial-logic change; nothing deleted; no date changed or guessed.
- **Execution prompt:** the text of `T-001-claude-code-prompt.md`.
- Sections 7–11 filled by Claude Code (11 left for the PM after owner acceptance).

---

## 8. `CLAUDE.md` edits (add/annotate only; no line removed)

### 8.1 §1 — ChatGPT line UNCHANGED; lines added below it

```diff
 ChatGPT acts as the system architect, project manager, and reviewer. The business owner makes final decisions.
+
+Role split (owner decision 1405/09/21 (2026-12-12); docs/WORKLOG.md D-012; docs/PROJECT_MASTER.md §18):
+
+* Owner: final decision-maker.
+* Claude Desktop (Claude Manager): project manager, architect and proposing decision-maker; writes task files and execution prompts for Claude Code, reviews results.
+* Claude Code in VS Code: implementer of code changes, tests and documentation.
+* ChatGPT: independent reviewer of architecture and product, and of decisions and results.
+* All agents use the same repository documents; only one agent changes code at a time. Procedure: section 18.
```

### 8.2 §11

```diff
 * (1405/09/19) Operational owner dashboard ... 24 automated tests pass. Checked in Chrome on mobile and desktop sizes.
+  (Superseded 1405/09/21: 24 was the count on that date; see the update below.)
 * NOT yet done: online deployment, PostgreSQL installation, backups, the Shahrara/Fatemi/central-manager dashboards, and the first Git commit.
+  (Superseded in part 1405/09/21: Git commits exist since 1405/09/20; Shahrara/Fatemi dashboards operational (§14). Still NOT done: online deployment, PostgreSQL installation, backups, central-manager dashboard.)
+* (Update 1405/09/21 (2026-12-12)) 7 commits; `main` = initial commit only; work on `feature/shahin-central-account-files`; remote `origin` = private GitHub repo `dorinai`. Last commit reports 169 tests. History: docs/WORKLOG.md. A VPS was acquired but nothing is deployed: docs/architecture/deployment-and-security.md §6.
```

### 8.3 §13 — pointer

```diff
 Phase 1 is in progress. ... Wait for approval before starting any new major step.
+
+Active task: `docs/CURRENT_TASK.md`; task files: `docs/tasks/`.
```

### 8.4 §14 "Website and domains"

```diff
 * The management app will be at https://app.khanekababdorin.ir on a separate VPS (not created yet). The public site will get a «ورود کارکنان» link to it.
+  (Superseded in part 1405/09/21: a VPS has been acquired; the app is NOT deployed and app.khanekababdorin.ir is not set up. Details and status: docs/architecture/deployment-and-security.md §6–7.)
```

### 8.5 §15 — tree additions and test-count note

```diff
   claude.md                 this file (central instructions)
+  AGENTS.md                 how agents work: read order, roles, task lifecycle, status tags, Git/secrets rules
   .gitignore                excludes .venv, databases, .env, backups
+  docs/PROJECT_MASTER.md    owner's master business context v1.0 (business reference, not implementation status)
+  docs/WORKLOG.md           decision log, change history, infrastructure events (append-only)
+  docs/CURRENT_TASK.md      pointer to the active task
+  docs/tasks/               one file per task (T-NNN-*.md) + _TEMPLATE.md
   docs/architecture/phase1-operational-dashboards.md   technical details of the dashboards
```
```diff
                             services.py = ALL business calculations + edit window; tests.py (129 tests in the whole suite, ...)
+                            (Superseded 1405/09/21: 129 was the count then; the last commit reports 169 — see §11.)
```

### 8.6 §17 item 2

```diff
 2. Online deployment: VPS provider and cost, the DNS record `app` at Radcom, SSH credentials holder, and off-site backup location and retention.
+   (Update 1405/09/21: VPS provider and plan chosen — see docs/architecture/deployment-and-security.md §6. Still open: DNS record `app`, deployment, SSH/firewall hardening, off-site backup location and retention (14 vs 30 days proposed).)
```

### 8.7 New §18 (after §17)

```markdown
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
```

### 8.8 New §19 (after §18) — status index (pointers only)

```markdown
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
* Central-manager dashboard: inventory-shortage alerts only (§14).
* Current website and DNS unchanged until a new version is moved, tested and approved (deployment doc §6).

[PROPOSED] پیشنهاد یا برنامه آینده
* Deployment stack and paths, backups (14 vs 30 days), off-site backup, SSH/firewall hardening (deployment doc §3–4, §6–7).
* Moving the public website to the VPS; api.khanekababdorin.ir (PROJECT_MASTER §17) — NOT done.
* §17 open items; central-office money source; warehouse/stock module; branch growth competition (§14, §17).
* Owner dashboard with profit, liquidity, inventory, manager performance (PROJECT_MASTER §6); spec v0.1 never approved.
* Sepidz Excel import; production batches and jet-printer labels; ordering, DORIN POS with caller ID, bank gateway, Snapp/Tapsi box; HR; CRM and marketing automation; offline mode and local AI model (PROJECT_MASTER §8–14).
* Python 3.15.3 compatibility check with dependencies (PROJECT_MASTER §15).
```

---

## 9. `docs/architecture/deployment-and-security.md` edits (add/annotate only)

Notes on stale lines:

```diff
 Status: **planning only**. Nothing has been deployed. No DNS, hosting or live-website change has been made.
 Inspected: 1405/09/20 (2026-12-11), using read-only DNS and HTTP checks.
+(Update 1405/09/21: a VPS has been acquired; still nothing deployed and no DNS change. See §6–7.)
```
```diff
 1. **VPS**: Ubuntu 24.04 LTS, ≥2 GB RAM, ≥2 vCPU, ≥40 GB SSD, with a fixed public IPv4. ...
+   (Update 1405/09/21: acquired — Radcom VPS16, see §6.)
```
```diff
 | Backups | **None yet.** | Daily `pg_dump` ... kept 30 days ...
+| Backups (update 1405/09/21) | Still none. | Alternative proposal in PROJECT_MASTER §16: daily DB + files, at least 14 days, plus off-VPS copy. Owner to choose (CLAUDE.md §17 item 2). |
```
```diff
 1. VPS provider and plan (monthly cost), and who holds the root/SSH credentials.
+   (Superseded in part 1405/09/21: provider and plan chosen (§6). Still open: who holds the credentials.)
```

New sections appended:

```markdown
## 6. Infrastructure history and current state (added 1405/09/21 (2026-12-12), from owner information)

No IP address, SSH port, server name or login detail is recorded in this repository; they are kept outside it by the owner.

### 6.1 Public website

| Event / fact | Date | Status |
|---|---|---|
| Website version prepared by Claude; Netlify plan cancelled; hosted on Radcom | تاریخ دقیق نامشخص | [DONE-VERIFIED] |
| Nameservers/DNS of khanekababdorin.ir changed at IRNIC to Radcom; site reachable after DNS propagation | تاریخ دقیق نامشخص (owner on 2026-12-12: less than a week on Radcom) | [DONE-VERIFIED] (also seen in the 1405/09/20 check, §1) |
| Website is not connected to the management app or any other service | 1405/09/21 | [DONE-VERIFIED] |
| Redesigned source and owner content management exist in the repo; not uploaded to the host | 1405/09/21 | [DONE-REVIEW] (CLAUDE.md §14) |

Rule (owner, 1405/09/21): the current site must not go offline because of VPS work. Its hosting and DNS stay unchanged until a new version is fully moved, tested and approved. The main domain must never be moved to a new IP by accident; any DNS change is planned and controlled.

### 6.2 Management app subdomain

| Fact | Status |
|---|---|
| app.khanekababdorin.ir is designated for DORIN AI | [DECIDED] |
| DNS record created / app reachable | NOT done (NXDOMAIN on 1405/09/20) |
| api.khanekababdorin.ir for a future API | [PROPOSED] |

### 6.3 VPS

| Fact | Date | Status |
|---|---|---|
| Provider Radcom, plan VPS16 | تاریخ دقیق نامشخص (before 2026-12-12) | [DONE-VERIFIED] |
| OS Ubuntu 24.04.4 LTS | — | [DONE-VERIFIED] |
| Reported resources: 4 vCPU, ~15 GiB RAM, ~4 GiB swap, ~120 GiB disk | — | [DONE-VERIFIED] (owner report) |
| SSH connection and root login succeeded | تاریخ دقیق نامشخص | [DONE-VERIFIED] |
| DORIN AI deployed on the VPS | — | NOT done |
| Website moved to the VPS | — | NOT done ([PROPOSED], needs technical review and owner approval) |
| Current stage | 1405/09/21 | Infrastructure preparation and documentation only; no DNS change, current host kept |

### 6.4 Proposed deployment (NOT implemented)

[PROPOSED] Django + PostgreSQL + Nginx + app server (Waitress per PROJECT_MASTER §16; §2 above also mentions gunicorn) + systemd; app and database on localhost only; public access only to required ports. Proposed paths: `/srv/dorin/app`, `/srv/dorin/venv`, `/srv/dorin/uploads`, `/srv/dorin/backups`, `/srv/dorin/website-export` (not necessarily created). Backups: §4 (30 days) and PROJECT_MASTER §16 (≥14 days) are both proposals.

## 7. VPS initial security state (needs security review)

[DONE-REVIEW] As reported at first inspection (date unknown): UFW firewall off; SSH active; root login on; password authentication on.
This is the INITIAL state, not an approved configuration. Target per §3–4: firewall with only 80/443/SSH open, key-only SSH. No SSH or firewall setting may be changed without a verified alternative access path, a rollback plan and owner approval.
```

---

## 10. `docs/architecture/phase1-operational-dashboards.md`

One note under the header table; nothing else changed:

```diff
+> یادداشت ۱۴۰۵/۰۹/۲۱: فرمول‌های معتبر و جاری در CLAUDE.md بخش ۱۴ هستند. فرمول‌های این سند صرفاً سابقه‌ای و غیرمرجع‌اند.
```

---

## 11. Execution

1. Owner approves this plan and the prompt.
2. The PM thread places two input files in the repo (no other change): `docs/tasks/T-001-approved-plan.md` (this file) and `docs/PROJECT_MASTER.md` (redacted master context).
3. Owner runs the prompt (`T-001-claude-code-prompt.md`) in Claude Code in VS Code.
4. PM reviews Claude Code's report; owner accepts → T-001 `done`.

## 12. Owner decisions applied (1405/09/21)

Roles and ChatGPT line (8.1, AGENTS §2, D-012) · dates unchanged, explained (WORKLOG note) · phase1 note (§10) · add-only edits (§8–10) · commit only to feature branch after tests and secrets check, no merge (AGENTS §6, D-015) · PROJECT_MASTER saved, repo private (file 7) · VPS facts in deployment doc, CLAUDE.md references only (§9, 8.4, 8.6) · VPS/site history with unknown dates marked (§9, WORKLOG Part C) · four status tags (§1) · PM prepares execution prompts (D-014, AGENTS §2–3).
