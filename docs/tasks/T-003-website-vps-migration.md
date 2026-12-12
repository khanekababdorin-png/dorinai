# T-003 — Public website to VPS: decision and migration plan (docs only)

| Field | Value |
|---|---|
| Status | approved → executed by Claude Code; now review |
| Requested by | Owner, 1405/09/22 (2026-12-13) |
| Written by | Claude Desktop (PM), 1405/09/22 (2026-12-13) |
| Approved by | PM on the owner's delegation, 1405/09/22 (2026-12-13) (owner condition: only essential caution, keep project speed) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-022, D-016, D-018, D-020, D-021, I-008, T-002; CLAUDE.md §14 (Website and domains), §17 item 3, §19; plan: [`T-003-approved-plan.md`](T-003-approved-plan.md) |

## 1. Goal (هدف)
Record the decision to move the public website to the VPS (D-022) and the approved migration plan in the repository documents. Docs only.

## 2. Acceptance criteria (معیار پذیرش)
- [ ] AC1 WORKLOG: D-022 (Part A), W-011 (Part B), I-008 (Part C).
- [ ] AC2 CLAUDE.md: §14 Superseded-in-direction note, §17 item 3 update, §19 [DECIDED] line and note on the [PROPOSED] line.
- [ ] AC3 deployment doc: §2 Superseded note, §6.3 note, new §9.
- [ ] AC4 PROJECT_MASTER §17 note.
- [ ] AC5 Add-only (except the CURRENT_TASK pointer); no website file moved, copied or deleted.
- [ ] Tests, `manage.py check`, `makemigrations --check` clean (actual results recorded)
- [ ] Secrets check passed; commit/push only to the task branch
- [ ] Docs updated (CLAUDE.md, WORKLOG, CURRENT_TASK, this file)

## 3. Constraints (محدودیت‌ها)
- Must NOT change: code, settings, server, DNS, hosting, website files.
- Out of scope: every migration step of the plan (§5), each a separate task with its own approval.
- Needs owner approval before: any DNS change (TTL, records), VPS hardening, cancelling the old host.

## 4. Scope and plan (PM)
- Scope: docs only. Files: `docs/WORKLOG.md`, `claude.md`, `docs/architecture/deployment-and-security.md`, `docs/PROJECT_MASTER.md`, `docs/CURRENT_TASK.md`, this file, `docs/tasks/T-003-approved-plan.md` (PM file, committed unchanged).
- Risks/side effects: none on the application or the live site.

## 5. Execution prompt (PM → Claude Code)
The T-003 prompt given by the owner on 1405/09/22 (steps 1–9: task file, D-022 and I-008, CLAUDE.md §14/§17/§19 notes, deployment doc §2/§6.3 notes and §9, PROJECT_MASTER §17 note, CURRENT_TASK and W-011, tests, secrets scan, commit and push to the feature branch, report). `T-003-claude-code-prompt.md` is not in the repo.

## 6. Questions for PM / owner
- None blocking. Open items from the plan (§1): whether the host copy equals `website-source/dorin-site-release.zip`, current SSL state, and the shared-hosting renewal date need owner confirmation before migration.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- Inspected: CLAUDE.md §14/§17/§19, docs/CURRENT_TASK.md, docs/WORKLOG.md, docs/tasks/T-003-approved-plan.md, deployment doc §2/§6/§8, PROJECT_MASTER §17.
- Changed: see §4. `git diff` of edited files: 38 lines added, 1 removed (the CURRENT_TASK active-task pointer, as instructed). The §6.3 note was added as a new table row under the existing row, so the table stays valid.
- No website file was moved, copied or deleted.

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | 169 tests run, 169 passed, 0 failed (OK, 399.1 s) |
| Django check | `manage.py check` | System check identified no issues (0 silenced) |
| Migrations | `manage.py makemigrations --check --dry-run` | No changes detected (exit 0) |
| Secrets scan | staged diff | No IP, port, server name, email, credential or key in added lines |
| Manual/UI | — | not applicable (no UI change) |

## 9. Open issues
- Plan §1 items needing owner confirmation (see §6).

## 10. Next step
PM reviews this report; owner accepts → PM sets `done`. Next executable step: VPS hardening (T-002 §7) as a separate task.

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | (PM, after owner acceptance) |
| Accepted by owner | — |
| Commit(s) | see git log (T-003 commit) |
| WORKLOG | W-011 |
