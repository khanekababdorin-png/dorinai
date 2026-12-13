# T-006 — Backfill period for branch managers and counterparty balances

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/22 (2026-12-13) |
| Written by | Claude Desktop (PM), 1405/09/22 (2026-12-13) — execution prompt given to Claude Code; this file created by Claude Code from that prompt |
| Approved by | Owner, 1405/09/22 (2026-12-13) (owner-approved business change, as stated in the execution prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-024, W-014, D-025, W-015 (T-006a), D-023 / T-005, CLAUDE.md §14 (Access separation, Counterparties) |

## 1. Goal (هدف)
Let branch managers enter missing records from the start of Azar 1405 for a short, limited period, and show supplier balances to the right people, without changing any formula.

## 2. Acceptance criteria (معیار پذیرش)
- [x] AC1 Until `DORIN_BRANCH_BACKFILL_UNTIL` (default 1405/09/27 = 2026-12-18, inclusive) a branch manager creates/edits records dated 1405/09/01 (2026-11-22) to today; inside the one edit-window check; future dates forbidden; owner unchanged.
- [x] AC2 After the end date the one-day rule applies again automatically (no code change).
- [x] AC3 Manager sees balances of its own branch's accounts only; owner sees every account on one page with a per-branch filter.
- [x] AC4 Owner corrects a balance only through the versioned opening (reason required, audited); no direct overwrite, no formula change.
- [x] Tests, `manage.py check`, `makemigrations --check` clean (results in §8)
- [x] Secrets check passed; commit/push only to the task branch
- [x] Docs updated (CLAUDE.md §14 add-only, WORKLOG D-024 + W-014, CURRENT_TASK, this file)

## 3. Constraints (محدودیت‌ها)
- No change to financial formulas or totals; records never deleted; mobile-responsive; no secrets; all three branches via the shared engine.

## 4. Scope and plan (PM)
- apps/branch/services.py (edit window), dorin/settings.py, apps/parties (owner page), tests.

## 5. Execution prompt (PM → Claude Code)
Given in chat on 1405/09/22 (2026-12-13); summary: the four items above, tests, docs, commit by explicit paths and push, no merge.

## 6. Questions for PM / owner
1. **Scope of the backfill.** The prompt asks for it inside the ONE edit-window check (no scattered date logic). So it also applies to every other record checked by the same rule, not only the four named: receivables and their payments, central invoices/payments/returns, real balances of sources. Making it narrower would need a second date rule. Is the wider scope acceptable? → owner.
2. **Real dates of the period.** The default period (1405/09/01 → 1405/09/27) is in settings and can be changed on the server via `.env` without a code change. Confirm the dates.

**Answers (owner, T-006a, D-025):** 1 → wider scope accepted, no change. 2 → dates 1405/09/01–1405/09/27 accepted, no change. (T-005 questions answered at the same time: closing-edit reason stays optional; a manager-edited exit returning to review is accepted.)

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- Inspected: the edit-window rule (`apps/branch/services.py` `edit_window_start` / `can_edit_day` / `check_edit_day`, used by apps/branch, apps/central, apps/finance, apps/parties; `apps/accounts/permissions.py` reads it). There is one rule, with no other date checks elsewhere.
- Items 1–2: settings `BRANCH_BACKFILL_FROM` (env `DORIN_BRANCH_BACKFILL_FROM`, default `1405/09/01`) and `BRANCH_BACKFILL_UNTIL` (env `DORIN_BRANCH_BACKFILL_UNTIL`, default `1405/09/27`); Jalali or ISO accepted, empty = off. New `services.backfill_period()`; `edit_window_start` takes the earlier of the normal start and the backfill start while `today <= until`. `can_edit_day` still forbids future dates. The window message explains the backfill while it is open.
- Item 3: managers already saw their own branch-account balances (list and account page; central/other accounts 404). Now covered by tests. New owner page `/owner/parties/balances/` (all / central / one branch; stacked cards on phones), linked from «طرف‌حساب‌ها» as «مانده‌ی همه‌ی حساب‌ها»; uses the existing `services.account` and adds no sums across accounts.
- Item 4: the existing versioned opening (owner only since T-005, reason required, audited). The new page links each account to «اصلاح افتتاحیه». No code change to the logic.
- Existing tests that check the one-day window were set to run with the backfill off (`override_settings(BRANCH_BACKFILL_UNTIL="")`), because today falls inside the default period.
- Files created: `src/server/apps/branch/tests_t006.py`, `src/server/templates/parties/balances.html`, this file.
- Files modified: `src/server/dorin/settings.py`, `src/server/apps/branch/services.py`, `src/server/apps/parties/views.py`, `src/server/apps/owner/urls.py`, `src/server/templates/parties/list.html`, existing window tests (backfill off via `override_settings`): `src/server/apps/branch/tests.py` (2), `src/server/apps/central/tests.py` (1), `src/server/apps/finance/tests.py` (2), `src/server/apps/parties/tests.py` (1), `claude.md`, `docs/WORKLOG.md`, `docs/CURRENT_TASK.md`.
- Files deleted: none. No migration.

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | 186 run, 186 passed, 0 failed (179 + 7 new in `apps/branch/tests_t006.py`; 6 existing window tests run with the backfill off) |
| Django check | `manage.py check` | System check identified no issues (0 silenced) |
| Migrations | `manage.py makemigrations --check --dry-run` | No changes detected (no migration in this task) |
| Secrets scan | staged diff | no passwords, keys, tokens, IPs, ports or real data (only the existing test-only password constant) |
| Manual/UI | phone ≈390px + desktop | **not run**: logging in to the dev database needs the owner's password, which agents do not hold (D-018). The new page reuses the existing `table--cards` styles. Owner to check `/owner/parties/balances/` on phone and desktop. |

## 9. Open issues
- Questions 1–2 in §6.
- On the server, `.env` may set `DORIN_BRANCH_BACKFILL_UNTIL`. Nothing is deployed yet.

## 10. Next step
PM reviews against §2 and takes the questions in §6 to the owner.

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | |
| Accepted by owner | |
| Commit(s) | |
| WORKLOG | W-014, W-015 (T-006a) |

## 12. T-006a — owner decisions and the owner-form change (1405/09/22 (2026-12-13); the task message dated them 1405/09/23 — see D-025)
- Decisions D-025: (1) closing-edit reason optional — no change; (2) backfill scope accepted — no change; (3) edited exit back to review accepted — no change; (4) owner-page «طرف‌حساب جدید» form gets the same required choice as the branch form; (5) backfill dates accepted.
- Change (item 4): `/owner/parties/new/` — the checkbox «تأمین‌کننده‌ی مرکزی است» is replaced by the required radio «طرف حساب مرکزی» / «طرف حساب خود شعبه» plus a branch list (required only for «خود شعبه»). «مرکزی» opens only the central account (`location NULL`); «خود شعبه» opens only an account with the chosen branch. Checked in the form and again in `parties.services.create_counterparty(scope, location)` (owner only; no choice / no branch / a non-branch location → error, nothing created). Existing identities and accounts are untouched; no migration.
- Files modified: `src/server/apps/parties/forms.py`, `src/server/apps/parties/services.py`, `src/server/apps/parties/views.py`, `src/server/apps/parties/tests.py` (owner test posts the new choice), `claude.md`, `docs/WORKLOG.md`, this file. Created: `src/server/apps/parties/tests_t006a.py` (7 tests).
- Tests: `manage.py test` 193 run, 193 passed, 0 failed; `check` no issues; `makemigrations --check --dry-run` no changes.
- Manual/UI: **not run** (owner password not held by agents, D-018). The page uses the shared owner form template and the same radio widget as the branch form. Owner to check `/owner/parties/new/` on phone and desktop.
