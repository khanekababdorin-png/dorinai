# T-005 — Owner controls: closings any day, exit review, owner-only supplier accounts

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/22 (2026-12-13) |
| Written by | Claude Desktop (PM), 1405/09/22 (2026-12-13) — execution prompt given to Claude Code; this file created by Claude Code from that prompt |
| Approved by | Owner, 1405/09/22 (2026-12-13) (owner-approved business change, as stated in the execution prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-023, W-013, CLAUDE.md §14 (Access separation, «خروج شرکا», Counterparties, Owner oversight of expenses) |

## 1. Goal (هدف)
More owner control over the three branches without touching any financial formula: the owner may fix or enter any day's cash closing, reviews partners' exits, and alone opens and manages supplier/counterparty accounts.

## 2. Acceptance criteria (معیار پذیرش)
- [x] AC1 Owner edits ANY day's cash closing (all branches, any past date), audited before/after; manager window unchanged.
- [x] AC2 Owner creates a cash closing for any branch and any past date, also before the manager; the manager then sees and edits it within the normal window.
- [x] AC3 Exit review: manager exit «در انتظار تأیید مالک»; owner تأیید / عدم تأیید, audited; owner exits need no review; owner page with pending exits; pending count on the owner dashboard; no calculation reads the status.
- [x] AC4 Account create / deactivate / opening balance OWNER ONLY (views + services); manager loses buttons, gets 403 (404 for a central/other account); invoices, payments, barats unchanged.
- [x] AC5 Owner's new-account form: required choice «طرف حساب مرکزی» / «طرف حساب خود شعبه», mapped to the existing account kind (no new field).
- [x] Tests, `manage.py check`, `makemigrations --check` clean (results in §8)
- [x] Secrets check passed; commit/push only to the task branch
- [x] Docs updated (CLAUDE.md §14 add-only, WORKLOG D-023 + W-013, CURRENT_TASK, this file)

## 3. Constraints (محدودیت‌ها)
- Must NOT change: formulas, balances, totals, caps; records never deleted; no per-branch code.
- Mobile-responsive (standing rule). No secrets.

## 4. Scope and plan (PM)
- apps/branch (closings, review pattern), apps/finance (SourceExit), apps/parties (accounts), apps/owner, templates.

## 5. Execution prompt (PM → Claude Code)
Given in chat on 1405/09/22 (2026-12-13); summary: the five changes above, tests per item, docs (CLAUDE.md add-only, D-023, W-013, this file, CURRENT_TASK → review), commit by explicit paths and push, no merge.

## 6. Questions for PM / owner
1. **Reason for a closing edit.** The prompt says "with the existing audit (before/after, reason)". The existing closing audit keeps user, time and before/after values, but a closing edit has **no reason field** (unlike void, opening and source changes). Nothing was added. Should the owner (or everyone) have to write a reason when editing a cash closing? → needs owner decision.
2. **Future dates.** "Any date" was implemented as any PAST date (or today). Future dates stay blocked for everyone, as before. Confirm.
3. **Exit edited after a decision.** If a branch manager edits an exit that the owner already decided, it goes back to «در انتظار تأیید مالک» (logged as `exit_review.reset`). An owner edit keeps the status. This is an implementer choice (the expense review resets only on a description change). Confirm.
4. **Owner page «طرف‌حساب جدید» (`/owner/parties/new/`)** still creates an identity with the existing checkbox «تأمین‌کننده‌ی مرکزی است». Only its help text was updated (branch accounts are now opened by the owner from the branch's suppliers page with the required choice). Should that page also get the required two-way choice? → PM.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- Inspected: CLAUDE.md §14, AGENTS.md, CURRENT_TASK, WORKLOG; apps/accounts/permissions.py, apps/branch (views closing_form/detail, services edit window + save_closing, review.py, tests), apps/finance (SourceExit, save_exit, partner_exits, views), apps/parties (services access, views, forms, templates, tests), apps/owner, apps/core context_processors.
- Items 1–2: **already worked** before this task (owner has no edit window: `services.edit_window_start` returns None for the owner; the closing form lets the owner pick any past Jalali date; an existing test covered Shahin). No code change; new tests added for Shahrara and Shahin: owner creates before the manager, manager then edits within the window; owner creates 60 days back; owner edits a manager's 45-day-old report; manager blocked.
- Item 3: new model `finance.ExitReview` (one row per exit, migration `finance/0003_exit_review`, add-only, no data migration; older exits have no row). `finance.services.on_exit_saved` (called at the end of `save_exit`), `decide_exit` (owner only, تأیید / عدم تأیید), `pending_exit_count`. Owner page `/owner/exit-reviews/` (filters by status and branch, stacked cards on phones, same CSS as the expense review), POST `/owner/exit-reviews/<pk>/decide/`; menu item «بررسی خروج‌ها (n)»; owner dashboard message with the pending count. Audit labels `exit_review.decide`, `exit_review.reset`. No calculation reads ExitReview.
- Item 4: `parties.services.open_branch_account`, `set_account_active`, `set_opening` → owner only for every account. Views `supplier_new`, `supplier_opening`, `supplier_toggle` → 403 for a manager (account looked up first, so central/other accounts stay 404). Buttons hidden for managers (branch list «+ طرف حساب جدید», ledger «مبلغ افتتاحیه», activate/deactivate link). Invoice/payment entries and barats unchanged.
- Item 5: `BranchAccountForm.scope` (required radio «طرف حساب مرکزی» / «طرف حساب خود شعبه») + `parties.services.open_account_from_branch`: central → the identity's central account (`location NULL`, one per identity), branch → account with that branch. Existing field `PartyAccount.location` reused; no new field, no change to existing records.
- Files created: `src/server/apps/finance/migrations/0003_exit_review.py`, `src/server/templates/owner/exit_reviews.html`, `src/server/apps/branch/tests_t005.py`, this file.
- Files modified: `src/server/apps/finance/models.py`, `src/server/apps/finance/services.py`, `src/server/apps/core/audit.py`, `src/server/apps/core/context_processors.py`, `src/server/apps/owner/views.py`, `src/server/apps/owner/urls.py`, `src/server/templates/owner/dashboard.html`, `src/server/apps/parties/services.py`, `src/server/apps/parties/views.py`, `src/server/apps/parties/forms.py`, `src/server/templates/parties/ledger.html`, `src/server/templates/parties/branch_list.html`, `src/server/apps/parties/tests.py` (3 existing tests adjusted to the new rule: the owner, not the manager, opens accounts and sets openings), `CLAUDE.md`, `docs/WORKLOG.md`, `docs/CURRENT_TASK.md`.
- Files deleted: none.

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | 179 run, 179 passed, 0 failed (was 169; +10 new in `apps/branch/tests_t005.py`; 3 existing parties tests adjusted) |
| Django check | `manage.py check` | System check identified no issues (0 silenced) |
| Migrations | `manage.py makemigrations --check --dry-run` | No changes detected (after new migration finance/0003_exit_review) |
| Secrets scan | staged diff | no passwords, keys, tokens, IPs, ports or real data (test password constant only, existing) |
| Manual/UI | phone ≈390px + desktop | **not run**: logging in to the dev database needs the owner's password, which agents do not hold (D-018). New page reuses the existing `table--cards` / `review-actions` styles of the expense review. Owner to check `/owner/exit-reviews/` and a branch's «طرف حساب جدید» form on phone and desktop. |

## 9. Open issues
- Questions 1–4 in §6.
- The dev database needs `manage.py migrate` (adds the ExitReview table) before the next local run.

## 10. Next step
PM reviews against §2 and takes the questions in §6 to the owner.

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | |
| Accepted by owner | |
| Commit(s) | |
| WORKLOG | W-013 |
