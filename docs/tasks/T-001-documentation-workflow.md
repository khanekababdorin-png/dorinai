# T-001 — Documentation and task-handoff workflow

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/21 (2026-12-12) |
| Written by | Claude Desktop (PM), 1405/09/21 (2026-12-12) |
| Approved by | Owner, 1405/09/21 (2026-12-12) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-012…D-016, CLAUDE.md §1, §18, §19; plan: `docs/tasks/T-001-approved-plan.md` |

## 1. Goal (هدف)
A shared, durable documentation and task-handoff system in the repo, without losing any existing information.

## 2. Acceptance criteria (معیار پذیرش)
- [ ] AC1 Files 1–7 of plan §2 exist with the approved content.
- [ ] AC2 CLAUDE.md, deployment doc and phase1 doc changed by additions only (`git diff` of these three files shows no removed lines).
- [ ] AC3 ChatGPT line in CLAUDE.md §1 unchanged.
- [ ] AC4 The four status tags are used.
- [ ] AC5 No secret, server IP, SSH port, server name or login detail in any changed file.
- [ ] AC6 Tests, `check` and `makemigrations --check` run; actual results recorded.
- [ ] AC7 Commit and push only to the feature branch; no merge.
- [ ] AC8 WORKLOG W-008 and CURRENT_TASK updated.

## 3. Constraints (محدودیت‌ها)
- Must NOT change: code, settings, migrations, templates, static, `.env`, data, server, DNS, hosting, financial logic.
- Nothing deleted; no date changed or guessed.
- Out of scope: any deployment or infrastructure work.

## 4. Scope and plan (PM)
- Files: plan §2 (7 new files, 3 add-only edits).
- Risks/side effects: none on the application (docs only).

## 5. Execution prompt (PM → Claude Code)
The prompt given by the PM on 1405/09/21 (summary of its steps; `T-001-claude-code-prompt.md` is not in the repo):
1. Pre-check: branch = feature/shahin-central-account-files; `git status` shows only the two PM files as new; read CLAUDE.md, the plan and target files.
2. Create AGENTS.md, docs/WORKLOG.md, docs/CURRENT_TASK.md, docs/tasks/_TEMPLATE.md, docs/tasks/T-001-documentation-workflow.md (plan §3–7).
3. Edit add/annotate only: CLAUDE.md (plan §8.1–8.8, ChatGPT line byte-identical), deployment doc (plan §9), phase1 doc (plan §10). No other file.
4. Verify: no removed lines in `git diff -- CLAUDE.md docs/architecture/`; run test, check, makemigrations --check --dry-run; secrets scan.
5. Fill sections 7–10, status `review`; WORKLOG W-008; CURRENT_TASK `review`. Commit by explicit paths `T-001: documentation and task-handoff workflow`; then record the hash (`T-001: record commit hash`); push to the feature branch only.
6. Report in short, simple Persian.

## 6. Questions for PM / owner
- The plan refers to `T-001-claude-code-prompt.md`; it is not in the repo. §5 above summarises the prompt as received.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- Inspected: CLAUDE.md, docs/tasks/T-001-approved-plan.md, docs/architecture/deployment-and-security.md, docs/architecture/phase1-operational-dashboards.md, docs/PROJECT_MASTER.md (§16–17 read for the secrets check). Pre-check: branch = feature/shahin-central-account-files; only the two PM files were untracked.
- Created (content = plan §3–7, copied verbatim from the plan; placeholders filled): `AGENTS.md`, `docs/WORKLOG.md`, `docs/CURRENT_TASK.md`, `docs/tasks/_TEMPLATE.md`, `docs/tasks/T-001-documentation-workflow.md`. Committed as provided by the PM: `docs/tasks/T-001-approved-plan.md`, `docs/PROJECT_MASTER.md`.
- Modified (add-only): `CLAUDE.md` (Git path `claude.md`; plan §8.1–8.8, 65 lines added), `docs/architecture/deployment-and-security.md` (plan §9, 48 lines added), `docs/architecture/phase1-operational-dashboards.md` (plan §10, 2 lines added). `git diff` of the three files: 115 insertions, 0 deletions. ChatGPT line in CLAUDE.md §1 unchanged.
- Deleted: none. No code, settings, migrations, templates, static, `.env` or data touched.
- Line endings of the edited files were preserved (CLAUDE.md and phase1 CRLF; deployment doc LF).
- Assumptions: `T-001-claude-code-prompt.md` is not in the repo, so §5 summarises the prompt as received. W-008 is dated 1405/09/22 (2026-12-13), the day of the commit (work started 1405/09/21).

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | 169 tests run, 169 passed, 0 failed (OK, 309.5 s) |
| Django check | `manage.py check` | System check identified no issues (0 silenced) |
| Migrations | `manage.py makemigrations --check --dry-run` | No changes detected (exit 0) |
| Secrets scan | all new/changed files + staged diff | No secret found. Hits only pre-existing: 127.0.0.1 (localhost) in CLAUDE.md §15 and deployment doc §3; public-website IP and Radcom nameservers in deployment doc §1 (existed before T-001); prose ("SECRET_KEY is required", "tokens"). PROJECT_MASTER §16 server name, IP, SSH path and login command are redacted. |
| Manual/UI | phone ≈390px + desktop (if UI changed) | not applicable (no UI change) |

## 9. Open issues
- The plan's `T-001-claude-code-prompt.md` is not in the repo (see §6).
- deployment-and-security.md uses LF; Git warns it may convert to CRLF on checkout (no content change).

## 10. Next step
PM reviews this report against the acceptance criteria; owner accepts → PM sets `done` and fills §11.

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | (PM, after owner acceptance) |
| Accepted by owner | — |
| Commit(s) | 940406c (main T-001 commit); hash-record commit follows |
| WORKLOG | W-008 |

## T-001a correction (1405/09/23, owner instruction)
- Date (اصلاح: 1405/09/22 — خطای مدیر پروژه): the owner instruction for T-001a is dated 1405/09/22 (2026-12-13).
- Owner fact: Shahin is a normal branch, NOT the center, headquarters or a reference/master. It was only the first prototype; the Shahrara and Fatemi dashboards were copied from it. The Git branch name `feature/shahin-central-account-files` does not imply that Shahin is central and is not renamed.
- Applied add-only: CLAUDE.md §14 (note under the branches line; «copy Shahin's structure» annotated), WORKLOG D-017 and W-009.
- Not changed (reported only): code and test URLs `/branch/shahin/central/...` are Shahin's own «حساب با مرکزی» page (the same route exists for every branch), so they do not name Shahin as central. `docs/architecture/phase1-operational-dashboards.md` (title and «فقط شاهین فعال است») is historical and out of T-001a's scope.
