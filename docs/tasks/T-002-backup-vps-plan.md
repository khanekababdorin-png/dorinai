# T-002 — Backup and VPS-preparation plan (docs only)

| Field | Value |
|---|---|
| Status | approved → executed by Claude Code; now review |
| Requested by | Owner, 1405/09/21 (2026-12-12) |
| Written by | Claude Desktop (PM), 1405/09/21 (2026-12-12) |
| Approved by | Owner, 1405/09/22 (2026-12-13) (plan version 2) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-018…D-021, D-017 (T-001a date), CLAUDE.md §3, §17 item 2; plan: [`T-002-approved-plan.md`](T-002-approved-plan.md) |

## 1. Goal (هدف)
Record the approved backup and VPS-preparation plan, the owner's three new principles (confidentiality, AI-vendor independence, working without internet) and the backup decision in the repository documents, and fix the T-001a date.

## 2. Acceptance criteria (معیار پذیرش)
- [ ] AC1 WORKLOG Part A has D-018…D-021; Part B has one line for T-002.
- [ ] AC2 CLAUDE.md: principles block [DECIDED], §17 item 2 update line, T-001a date correction line.
- [ ] AC3 PROJECT_MASTER notes next to §16 (backups, secrets) and the internet-outage lines; existing text unchanged.
- [ ] AC4 deployment doc: Superseded notes in §4 Backups and §5 item 3; §1 IP replaced by a placeholder with a Superseded note; new §8.
- [ ] AC5 Add-only, except the requested IP replacement and the CURRENT_TASK pointer.
- [ ] Tests, `manage.py check`, `makemigrations --check` clean (actual results recorded)
- [ ] Secrets check passed; commit/push only to the task branch
- [ ] Docs updated (CLAUDE.md, WORKLOG, CURRENT_TASK, this file)

## 3. Constraints (محدودیت‌ها)
- Must NOT change: code, settings, migrations, templates, static, `.env`, data, server, DNS, website.
- Out of scope: any server work (plan §7–8), backup script, offline architecture (separate tasks).
- Needs owner approval before: buying off-site storage; every server step.

## 4. Scope and plan (PM)
- Scope: docs only. Files: `docs/WORKLOG.md`, `claude.md`, `docs/PROJECT_MASTER.md`, `docs/architecture/deployment-and-security.md`, `docs/CURRENT_TASK.md`, this file, `docs/tasks/T-002-approved-plan.md` (PM file, committed unchanged).
- Risks/side effects: none on the application.

## 5. Execution prompt (PM → Claude Code)
The T-002 prompt given by the owner on 1405/09/22 (steps 1–10: task file, D-018…D-021, CLAUDE.md principles and §17 update, PROJECT_MASTER notes, deployment doc notes/IP placeholder/§8, T-001a date line, CURRENT_TASK and WORKLOG, tests, secrets scan, commit and push to the feature branch, report). `T-002-claude-code-prompt.md` is not in the repo.

## 6. Questions for PM / owner
- The public-site IP is removed from the current file, but it remains in earlier Git commits. Removing it from history would need a history rewrite and force-push, which AGENTS.md §6 forbids without owner approval. Not done.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- Inspected: CLAUDE.md, docs/CURRENT_TASK.md, docs/WORKLOG.md, docs/tasks/T-002-approved-plan.md, docs/architecture/deployment-and-security.md, docs/PROJECT_MASTER.md §14, §16, §20.
- Changed: see §4 files. `git diff`: 45 lines added, 2 removed (the CURRENT_TASK active-task pointer and the deployment doc §1 line whose IP was replaced by `<Radcom shared host IP, kept outside the repo>`), both as instructed.
- CLAUDE.md principles block placed in §3 (Fundamental Principles), after principle 10.
- Deleted files: none.

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | 169 tests run, 169 passed, 0 failed (OK, 302.1 s) |
| Django check | `manage.py check` | System check identified no issues (0 silenced) |
| Migrations | `manage.py makemigrations --check --dry-run` | No changes detected (exit 0) |
| Secrets scan | staged diff | No IP, port, server name, credential or key in added lines; the public-site IP no longer appears in any .md file |
| Manual/UI | — | not applicable (no UI change) |

## 9. Open issues
- IP in Git history (see §6).
- Off-site storage provider and cost: owner approval needed before purchase (D-021).
- Offline architecture (D-020): separate architecture task.

## 10. Next step
PM reviews this report; owner accepts → PM sets `done`.

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | (PM, after owner acceptance) |
| Accepted by owner | — |
| Commit(s) | see git log (T-002 commit) |
| WORKLOG | W-010 |
