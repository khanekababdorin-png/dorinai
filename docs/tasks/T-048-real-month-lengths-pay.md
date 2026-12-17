# T-048 — Real Jalali month lengths for pay (replaces salary ÷ 30)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) (prompt given directly to Claude Code, answer to the T-047 day-31 question) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/26 (2026-12-17) («Owner decision (pay math)» in the prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-057 (new), D-056 / T-047, D-029 / T-011a |

## 1. Goal (owner prompt, short)
Use real Jalali month lengths (months 1–6 = 31 days, 7–11 = 30, Esfand 29 / 30 by leap year). A full month always
pays the fixed monthly salary. Daily pay = monthly salary ÷ days in THAT month, used for partial months, half days,
leave beyond the allowance, absences and the unused-leave bonus. Replaces salary ÷ 30 and solves the day-31 question.
Keep the allowance grace rule (11–25 = 1, 26+ = 2).

## 2. Acceptance criteria
- [x] `personnel.services.month_days` (real length, leap Esfand from the calendar conversion)
- [x] `worked_days` = real calendar days (half-day start / end kept), cap = month length
- [x] `month_salary`: full month = fixed salary; daily = salary ÷ month length; all day-based amounts use it
- [x] Person's page labels show the month's length; `describe` text
- [x] BUSINESS_RULES D-057 (+ superseded notes on the ÷ 30 lines), WORKLOG D-057 / W-062, DEVELOPER_GUIDE, BACKLOG
- [ ] Owner checks a 31-day month and Esfand on the person's page

## 5. Implementation report (Claude Code)
- `apps/personnel/services.py`: `month_days`; `_pay_day` and `DAYS_FOR_DAILY` removed; `worked_days` counts
  `(b − a).days + 1` per period; `MonthSalary.month_days`; daily / partial / base use it; docstring and `describe`.
- `templates/personnel/detail.html`: «حقوق روزانه (÷ N روزِ این ماه)», «روزهای کارکرد (از N)».
- Tests: new `apps/personnel/tests_t048.py` (lengths incl. leap Esfand, 31-day full month in all three branches, same
  salary → different daily per month, day-31 case, partial 31-day month + grace rule). Updated (encoded the replaced
  ÷ 30 rule): `personnel/tests.py` SalaryTests moved from Shahrivar to Mehr (same figures), `tests_t011a` (hire on the
  20th of Shahrivar = 12 days; full Esfand 1404 = 29 days, base still the exact salary).

## 6. Test results
Full run (--parallel, once): 473 run, 473 passed, 0 failed; after the finance-reviewer fixes (refactor to month_days, +1 leap-Esfand test) apps.personnel re-run: 71 run, 71 passed; check: no issues; makemigrations --check: no changes (no model change). finance-reviewer: PASS, 5 WARN — fixed: one source for the month length, leap Esfand salary test, t011a docstring note, WORKLOG row order, task file staged.

## 8. Open issues / next step
- Months already shown before this change are recomputed with the new rule (display only — nothing stored); a
  31-day month now gives a slightly smaller daily pay, so leave / absence amounts there change a little.
