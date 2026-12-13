# T-020 — Dev clean start + owner «شروع از صفر»

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/22 |
| Approved by | Owner, 1405/09/22 |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-037; T-017 (hook), T-018 (backup) |

## 1. Goal (هدف)
A) One-time clean start of the dev DB (test transactions out, setup kept, balances 0). B) Owner-only «شروع از صفر» per account with archived, viewable, undoable history. Plus: hook allows untracked migrations; pending migrations applied to the dev DB by the agent.

## 2. Acceptance criteria
- [x] backup.ps1 first, backup kept (`backups/keep/2026-12-13_213347_1405-09-22_dorin-dev`, verified)
- [x] Hook: untracked migrations editable, tracked ones blocked (pipe-tested)
- [x] Pending migrations applied to the dev DB (`manage.py migrate`)
- [x] A: `reset_test_data` (dry-run summary, `--confirm`, never automatic); run once on the dev DB
- [x] B: «شروع از صفر» per account (sources, supplier accounts central/branch, branch↔central; all three branches + central), start date, 0 or owner opening, «سوابق قبلی», typed confirmation, audit, undo
- [x] Tests for both; /task-close

## 7. Implementation report (گزارش اجرا)
A. `apps/core/management/commands/reset_test_data.py`: removes (children first) barats, central payments, branch messages, attachments (+ files on disk), «اشخاص» rows, closing values, receivable payments, receivables, closings, expense reviews, expenses (incl. personnel advances/settlements), standing approvals, exit reviews, exits, real balances, source / supplier / central openings, supplier entries, central returns and invoices, attendance. Keeps users, branches, sources, closing fields, «پوز X», counterparties and accounts, exit titles, employees and periods, website, audit log (+1 entry `system.reset_test_data`). Then zero openings from `BRANCH_BACKFILL_FROM` (1405/09/01) so backfilled records count. Refused in production and for a DB outside `data/dev/`.
Run on the dev DB 1405/09/22: dry run, then `--confirm` → 114 rows removed (7 closings, 69 values, 8 «اشخاص» rows, 3 receivables + 3 payments, 2 expenses, 16 + 6 old openings), 0 files; afterwards every central, source and supplier balance = 0; kept 5 users, 15 «پوز X», all counterparties/accounts.

B. `apps/owner/restart.py` (logic), `apps/owner/restart_views.py`, `templates/owner/restart_list.html`, `restart_detail.html` (stacked cards on phones), URLs `/owner/restart/`, `/owner/restart/<source|party|central>/<pk>/`, owner menu item «شروع از صفر حساب‌ها». Restart = new opening version via the existing `set_opening` of that kind (owner-only there too). Undo = previous opening as a new version, or superseding the restart opening when none existed before. Audit `account.restart` / `account.restart_undo` with the object, before/after opening ids and balances.

Hook: `.claude/hooks/guard_files.py` asks `git ls-files --error-unmatch`; untracked migrations are allowed, tracked ones (or when Git cannot answer) blocked.

Interpretations: «on the owner dashboard» = a menu item visible on every owner page (incl. the dashboard) leading to the list. Start date may be any past date (not future). The restart applies to ONE account; branch managers see the effect on their pages (balances), not the restart pages.

## 8. Test results (نتیجه تست)
306 run, 306 passed, 0 failed (full suite on the reviewed code) + the uploads-refusal test added afterwards: apps.owner.tests_t020 9 of 9 passed; check: no issues; makemigrations --check: no changes

## 9. Review
finance-reviewer, first pass: VERDICT BLOCKER (Part B correct; blockers in the file cleanup of `reset_test_data`):
1. `--confirm` emptied ALL of `MEDIA_ROOT`, incl. website images whose rows are kept → now deletes only the files of the removed `Attachment` rows, after the database commit.
2. No safety check on the uploads folder, and the command's test ran `--confirm` with the real `MEDIA_ROOT` → now refused unless BOTH the database and `MEDIA_ROOT` are inside `data/dev/` (`os.path.commonpath`); tests use a temporary uploads folder (removed afterwards).
3. The `data/dev` check applied only to SQLite → any non-SQLite engine is refused.
Checked after the finding: nothing was lost — `data/dev/uploads` did not exist, the dev DB had 0 attachments and 0 website images, and the real reset removed 0 files.
WARNs also fixed: undo audit now carries the opening snapshots; dead key removed; unconfirmed central invoices in «سوابق قبلی» show their status. Hook WARN (untracked migrations editable) is the owner's instruction.
Second pass: VERDICT PASS. Its two test WARNs added (separate uploads-folder refusal test; temp folder cleanup).

## 11. Final status
review
