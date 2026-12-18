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
