# T-043 — «موارد پایلوت» list + double-use cap on the owner's ✎ for central payments

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/25 (2026-12-16) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/25 (2026-12-16) («small, owner approved») |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-052 (new), D-040, D-051, T-042 finance-reviewer WARN |

## 1. Goal (owner prompt, short)
1) `docs/PILOT_RELAXATIONS.md` «موارد پایلوت»: every permission / limit relaxed for the pilot (owner list + anything
found in the code), to be restricted after the pilot with owner approval; linked from AGENTS.md / CLAUDE.md so every
future task adds its relaxations there. 2) Fix the T-042 finance-reviewer finding: the owner's ✎ on central payments
keeps the same double-count protection as creating them. Version stays «نسخه ۱.۱ آزمایشی».

## 2. Acceptance criteria
- [x] `docs/PILOT_RELAXATIONS.md` with the owner's items + items found in code (sections A–E), links in CLAUDE.md §7 and AGENTS.md §4
- [x] Owner ✎ edit of a central payment above its «پوز X» row or its expense is refused and rolled back (`check_payment_caps`)
- [x] Version unchanged (1.1)
- [x] Tests / check / makemigrations --check / finance-reviewer / secrets scan

## 5. Implementation report (Claude Code)
- New `docs/PILOT_RELAXATIONS.md`. Found in code beyond the owner's list: expense hard delete at all (D-047), duplicate
  expense = warning (D-046), owner reviews never wait (D-046), expense category optional (D-047), staff overpay =
  warning (D-049), inactive source / counterparty entries, negative openings, receivable overpay / void with payments,
  personnel date rules (T-024), backfill period (T-006), ✎ for managers on cash reports (T-042).
- Two owner items differ from the code and are written as they are: **sessions** are 12 hours today (they survive
  closing the browser), not long; the 30-day limit + «log out all devices» is [PROPOSED]. **The central manager does
  NOT see branch debt** in the code (T-012: no balance on its pages; branch pages are 404 for it).
- `apps/central/services.py`: `check_payment_caps(payment)`; `apps/owner/record_edit.py`: called in `save_edit` for
  central payments (atomic → the edit is rolled back); `auto_expense` and `staff_split` taken out of the ✎ fields.
- finance-reviewer run 1: BLOCKER — the «پوز X» cap counted all rows of the person (also rows on the branch's own
  account); creation counts only rows «بابت حساب مرکزی» → fixed (same filter as `sources_for_day`, only this person),
  plus WARNs fixed: payment date tied to its source day, `refresh_day` after a manual «پوز» payment edit, doc rows
  (B5 corrected, A6b added, A3/A4 day range = main switch). Pre-existing WARN not changed: `save_closing`'s own guard
  (`check_closing_person_amounts`) still sums all rows of a person — proposed follow-up.
- Tests: `apps/central/tests_t043.py` (5).

## 6. Test results
455 run, 455 passed, 0 failed; check: no issues; makemigrations --check: no changes (no new migration); finance-reviewer: BLOCKER (POS cap counted non-central rows) fixed → re-check PASS

## 8. Open issues / next step
- Owner: decide per row of `docs/PILOT_RELAXATIONS.md` when the pilot ends; D1 (sessions) and B1 (5-day block) need
  code when decided.
