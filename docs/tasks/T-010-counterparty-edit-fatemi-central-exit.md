# T-010 — Owner edits counterparties; Fatemi exit «خروج مرکزی»

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 as written in the execution prompt (system date 2026-12-13 = 1405/09/22; see D-025 note on the date) |
| Written by | Claude Desktop (PM) — execution prompt given to Claude Code; this file created by Claude Code from that prompt |
| Approved by | Owner, 1405/09/23 (as stated in the prompt: "owner-approved, source: owner") |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | W-019, W-020, D-026, D-027 (T-010a), CLAUDE.md §14 (Counterparties, «خروج شرکا») |

## 1. Goal (هدف)
1. The owner edits any counterparty (central or branch): name, and opening balance through the existing versioned opening (reason required, audited). The old name/value stays in history. Branch managers: rights unchanged.
2. Fatemi only: a new exit title «خروج مرکزی» through the per-branch exit-titles configuration (data migration, no per-branch code). It behaves like the other exits and appears in the owner's «خروج شرکا» section with its title and in the totals.

## 2. Acceptance criteria (معیار پذیرش)
- [x] Owner renames any counterparty (reason required, audited before/after); earlier names visible
- [x] Owner corrects the opening of any account (central or branch) as a new version; earlier version kept
- [x] Branch managers: no new rights (403 on the owner edit page; service refuses)
- [x] «خروج مرکزی» only for Fatemi, by config migration; deducted from its source; manager's exit goes to owner review
- [x] Owner dashboard shows «خروج مرکزی» by its label and counts it in Fatemi's total
- [x] Tests, full suite, check, makemigrations --check; docs

## 5. Execution prompt (PM → Claude Code)
Given in chat (T-010, owner-approved 1405/09/23); summarised in §1–2.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
Part 1 — most of it existed already (owner page «ویرایش نام» `/owner/parties/<id>/edit/` with required reason and audit `counterparty.update`; versioned opening `set_opening` with required note, audit `counterparty_opening.update`). Added only what was missing:
- `apps/parties/services.py` → `name_history(cp)`: earlier names read from the immutable audit records (nothing copied).
- `apps/parties/views.py`, `templates/parties/detail.html`, `templates/parties/ledger.html`: «سابقه‌ی نام» list on the owner's counterparty page and on every account page (owner only, also when the owner opens a branch account page); «ویرایش نام» button on account pages for the owner; the owner also gets «مبلغ افتتاحیه» on an inactive account (owner-only service, unchanged).

Part 2 — config only:
- `apps/finance/models.py`: new choice `SourceExit.Title.C = «خروج مرکزی»` (generic list of titles; migration `finance/0004_exit_title_central`, choices only, no schema change).
- Data migrations: `core/0005_fatemi_central_exit` appends "C" to Fatemi's `Location.exit_titles`; `branch/0015_fatemi_central_exit_sources` appends "C" to every Fatemi source's allowed partners (like 0014). Other branches untouched. The owner can narrow it per source on «افراد مجاز خروج».
- `apps/finance/services.py` `PartnerExitBox.rows` / `title_names` + `templates/owner/dashboard.html`: the dashboard shows each title by its own label (before: «خروج {letter}», which would have shown «خروج C»). Calculation unchanged.

No change to permissions, edit window, formulas or existing records.

## 8. Test results (نتیجه تست)
- New `apps/branch/tests_t010.py` (6 tests); `apps/branch/tests_multibranch.py` two assertions updated (Fatemi titles now A F M H C).
- `manage.py test`: 218 run, 218 passed, 0 failed.
- `manage.py check`: no issues. `makemigrations --check --dry-run`: no changes.
- Browser check at phone/desktop width: not done (only a list section and buttons using existing styles were added).

## 9. Open issues / questions for PM/owner
- (Answered by T-010a, §12: «خروج مرکزی» is not a partner withdrawal at all.) The owner dashboard's combined box («مجموع ۳ شعبه») counts only partners shared by ALL branches (existing rule). «خروج مرکزی» exists only in Fatemi, so it is in Fatemi's box and total, but NOT in the combined box. If the owner wants it there too, that is a rule change needing approval.
- The dev database needs `migrate` (done automatically by `scripts/run_dev.ps1`): restart the dev server.

## 10. Next step
PM review and owner acceptance.

## 11. Final status (وضعیت نهایی)
(PM, after owner acceptance)

## 12. T-010a — «خروج مرکزی» is a central expense (owner decision 1405/09/23, D-027)
Prompt (owner-approved): «خروج مرکزی» (Fatemi only) is a CENTRAL expense paid from a Fatemi source, NOT a partner withdrawal. Keep the source deduction; exclude it from all partner-exit totals and show it separately as «هزینه‌های مرکزی (پرداخت از فاطمی)»; count it automatically in «حساب فاطمی با مرکزی» as a payment on behalf of central; owner review unchanged; no hardcoded branch.

Acceptance: [x] still deducted from the source · [x] not in Fatemi's partner box nor in the 3-branch box · [x] separate box on the owner dashboard · [x] lowers Fatemi's debt to central (or raises central's debt), follows exit edit/void and the as-of date · [x] review unchanged · [x] no branch name in code, no migration.

Implementation (Claude Code):
- `apps/finance/models.py`: `SourceExit.CENTRAL_EXPENSE_TITLES = {"C"}` + `is_central_expense` (flag of the title; the branch is still chosen only by `exit_titles` config).
- `apps/finance/services.py`: `partner_exits` leaves central-expense titles out of every box; new `central_expense_exits(day, locations)` (same month-to-date period) for the separate box.
- `apps/central/services.py`: `central_expense_exits(location)`; `balance()` subtracts them (`Balance.central_expenses`, same opening/as-of rules as payments); `ledger()` lists them as credit rows (kind `central_expense`, void listed but not counted). Read from apps/finance, never copied — no sync or double counting; an exit edit/void changes the central balance at once.
- Templates: owner dashboard box; `central/_balance.html` line + formula; `central/home.html` ledger row; `central/owner_overview.html` per-branch and total lines (shown only when non-zero).
- Design choice: no `CentralPayment` row is created (would need a schema change and a second record to keep in sync); the exit itself is the one record.

Tests: `apps/branch/tests_t010.py` (dashboard test replaced; +2 central-account tests; fixture shared), `tests_multibranch.py` Fatemi partner box back to A F M H. Full suite 220 run, 220 passed, 0 failed; check: no issues; makemigrations --check: no changes. Browser check not done.

Note: the owner's central overview «جمع بدهی شعب به مرکزی» now includes Fatemi's central expenses (it sums each branch's balance).
