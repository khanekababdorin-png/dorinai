# T-061 — «کارت نقدی» out of the card-shortage logic + version 1.4 pilot

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/27 (2026-12-18) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/27 (2026-12-18) (the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Decisions | D-077 |

## 1. Goal (owner prompt, short)
1. Owner decision (D-077): the cash source «کارت نقدی» is physical cash, not a bank card. Exclude it from the card
   shortage logic: no card-shortage alert and no cell in the month-to-date card strip (cash shortage stays covered only
   by the cash report). Its balance and expenses stay as they are. All 3 branches + central. Related tests +
   finance-reviewer.
2. Version: label «نسخه ۱.۴ آزمایشی», CHANGELOG entry for T-056..T-062, tag `v1.4-pilot`, version test updated; full
   suite once with `--parallel`; commit + push (tag too).
3. Owner's Claude Code user settings (outside the repo, not committed): `blockReadsOutsideWorkingDirectories` with two
   allowed folders.

## 2. Acceptance criteria
- [x] One rule function `finance.services.card_shortage_applies(source)` (kind ≠ CASH), no per-branch code.
- [x] No «کارت نقدی» cell in `month_to_date` (card page, cash page, owner dashboard); the cash report cell stays.
- [x] No card-shortage warning after a save on «کارت نقدی»; no owner alert for it.
- [x] Interpretation (Claude Code): «no card shortage logic» also means no «کارت نقدی» row in «سقف کسری روزانه» and
      `set_allowance` refuses a cash source; old allowance rows of a cash source stay stored, ignored (never deleted).
- [x] Balance / real balance / expenses of «کارت نقدی» unchanged (card page still shows its own «کسر / اضافه»).
- [x] Version 1.4 pilot, CHANGELOG, tests.

## 3. Files
`apps/finance/services.py`, `apps/branch/services.py`, `apps/owner/views.py`, `apps/finance/tests_t061.py` (new),
`apps/finance/tests_t060.py` (uses a bank card now), `apps/personnel/tests_t039.py`, `tests_t042.py`, `src/server/VERSION`,
docs (WORKLOG D-077 / W-077, BUSINESS_RULES, DEVELOPER_GUIDE, BACKLOG, CHANGELOG, CURRENT_TASK).

## 4. Verify
`manage.py test apps.finance.tests_t061 apps.finance.tests_t060`; owner dashboard / card page of «کارت نقدی»: no
month-to-date card cell, no red alert; «سقف کسری روزانه»: no «کارت نقدی» row.

## 7. Implementation report
- `finance.services.card_shortage_applies(source)` = THE ONE test (kind ≠ CASH). Used by `month_to_date` (no cell),
  `card_mtd_warning` (returns ""), `card_mtd_alerts`, the owner allowances page (no row) and `branch.services.set_allowance`
  (refuses a cash source; local import). No migration, no stored data changed.
- Version 1.4 pilot: `src/server/VERSION`, CHANGELOG section (T-056..T-062), tests_t039 / tests_t042; tag `v1.4-pilot`
  pushed. Code commit `38de9a9`.
- Item 3 (owner's user settings `~/.claude/settings.json`, outside the repo, not committed): `permissions.blockReadsOutsideWorkingDirectories: true`
  + `permissions.additionalDirectories` = Claude Code temp folder and the exact Gyan.FFmpeg winget folder (the settings
  schema says no allow rule lifts the block, so additional working directories are the only way; globs / `%VAR%` not
  documented, so full paths). `theme` kept.

## 8. Test result
1405/09/27 (2026-12-18), final code: `553 run, 553 passed, 0 failed (--parallel); check: no issues; makemigrations --check: no changes`.
Related: `apps.finance.tests_t061 apps.finance.tests_t060 apps.personnel.tests_t039` 21 OK.

## 9. Review notes
- finance-reviewer: PASS. WARN (fixed): `set_allowance` had its own copy of the kind test → now calls `card_shortage_applies`.
- Owner to confirm the interpretation in §2 (no «کارت نقدی» row in «سقف کسری روزانه»).
- Not checked in a browser (tests only).
