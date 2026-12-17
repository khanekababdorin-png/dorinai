# T-047 — Grace leave/off allowance, half-day hire / «ترک کار» dates, name-only lists + action-first windows, dashboard review fold

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file existed; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/26 (2026-12-17) («owner approved; all three branches» in the prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-056 (new), D-051 (T-042), D-029 (T-011a), D-055 (work rules) |

## 1. Goal (owner prompt, short)
1) Leave AND off allowance = grace rule (replaces ⌊days ÷ 15⌋): per month 11–25 worked days = 1 day each, 26+ = 2 each,
under 11 = 0; half days count 0.5. Update BUSINESS_RULES. 2) Hire date and «ترک کار» date may be a half day: «صبح»
(first half) or «بعدازظهر» (second half); the half day counts 0.5 in all pay math; shown with that wording
(e.g. start «بعدازظهر ۵ دی», leave «صبح ۱۲ دی»). 3) UI pattern, first personnel, then the same pattern elsewhere: list =
one row per item, only the full name, large; tap → detail window; inside: main actions on top (ثبت مرخصی، مساعده …),
details below; 2–3 options = tap-to-select buttons instead of dropdowns; mobile 390px first. 4) Owner dashboard: the
review section took the whole page → one collapsible item at the bottom.

Duplicate check (WORKLOG / BACKLOG): T-042 already has half days for آف / مرخصی (attendance); the grace rule, half-day
start/end dates, the list pattern and the dashboard fold were not built anywhere. No duplicate → no question to the owner.

## 2. Acceptance criteria
- [x] Grace rule in ONE function (`personnel.services.leave_allowance`), used by `month_salary` (all branches)
- [x] Half-day start / end (`Employee.hire_half`, `EmploymentPeriod.start_half / end_half`, migration personnel/0006, additive)
      counted in `worked_days` → پایه, allowance, final settlement; wording «صبح / بعدازظهر + date» on the person's page
- [x] Forms: radio choice «شروع از» (new / edit / reactivation), «تا» («ترک کار»); not sent = whole day
- [x] Name-only lists: personnel (branch + owner), counterparties (owner + branch suppliers); inactive in one collapsed group
- [x] Person's window: actions first (ثبت مرخصی / آف / غیبت، مساعده / تسویه حقوق، ویرایش، ترک کار …), details below;
      counterparty window: edit opens in place at the top
- [x] Choice buttons: every select with 2–3 options in every page (app.js `enhanceChoices`, not inside tables)
- [x] Owner dashboard: expenses / partner exits / central invoices waiting → one collapsed item at the bottom
- [x] BUSINESS_RULES D-056, WORKLOG D-056 / W-061, DEVELOPER_GUIDE, BACKLOG
- [ ] Owner checks on a phone and desktop

## 5. Implementation report (Claude Code)
- `apps/personnel/models.py`: `Half` (am «صبح» / pm «بعدازظهر»), `half_date_label`, `Employee.hire_half` + `hire_label`,
  `EmploymentPeriod.start_half / end_half` + `start_label / end_label`, snapshots carry the halves.
- `apps/personnel/services.py`: `GRACE_ONE / GRACE_TWO`, `leave_allowance`, `worked_days` (Decimal; −0.5 for a start
  «بعدازظهر» / end «صبح» inside the month), partial پایه = `half_day_pay(worked, daily)`; `clean_employee_data`
  (hire_half), `create_employee` / `update_employee` (first period synced), `resign_employee(last_half)`,
  `reactivate_employee(start_half)` (afternoon return on the same date a person left in the morning is allowed);
  `describe` text.
- `apps/personnel/forms.py` / `views.py`: radio fields, list view gives `inactive`.
- Templates: `personnel/list.html`, `personnel/owner_list.html` (kitchen staff without a branch page: the name opens the
  full information in place), `personnel/detail.html` (actions panel first), `parties/list.html`,
  `parties/branch_list.html` (T-008 inline «ثبت فاکتور» replaced by «+ فاکتور» on the account page),
  `parties/detail.html`, `owner/dashboard.html` (fold).
- `static/js/app.js` `enhanceChoices` / `choiceSync`; `static/css/app.css` `.name-list`, `.actions-panel`, `.act`,
  `.fold`, `.choice-row` (service-worker cache follows the asset hash, T-041).
- Tests: new `apps/personnel/tests_t047.py` (grace boundaries, three branches, owner example 7 days, rounding, final
  settlement, same-day return, edit sync, forms, list / window pattern, 404 for another branch).
  Updated (encoded replaced rules / list contents): `tests_t011a` (2 allowance figures), `personnel/tests.py`,
  `tests_t011b`, `owner/tests_t024` (numbers / badges no longer in lists — now in the person's window),
  `branch/tests_t008`, `branch/tests_t006`, `parties/tests.py` (balances / inline form no longer in lists).
- Browser: headless Chrome, iframe exactly 390 px, scratch copy of the dev DB (the real dev DB was not migrated):
  personnel list, person's window (closed and open pay panel: «نوع» as three buttons), edit form, owner dashboard.

## 6. Test results
Full run (--parallel, once at the end): 468 run, 468 passed, 0 failed; check: no issues; makemigrations --check: no changes (new migration personnel/0006, additive); finance-reviewer: PASS (6 WARN, 4 fixed — §7)

## 7. finance-reviewer
PASS, no BLOCKER. 6 WARN → fixed: (1) D-051(d) line in BUSINESS_RULES marked superseded; (2) generic ✎ editor:
`owner.record_edit._after_edit` now moves the first employment period with `hire_date` / `hire_half` (audited);
(3) `final_settlement` finds a same-day afternoon return as the next period (`start_date__gte`, itself excluded);
(4) name-only lists show «ثبت نشده» when every item is inactive. Left as is: (5) pilot soft warnings for impossible
same-day combinations (pre-existing pilot policy); (6) **day 31 with a half day — question for the owner below.**

## 8. Open issues / next step
- Same pattern not yet applied to: users list, «پوزهای X», files, receivables, cash-report history lists (records with
  amounts, not people) — choice buttons already apply everywhere; the rest listed in BACKLOG as [DECIDED].
- The T-008 inline «ثبت فاکتور» in the branch supplier list is gone (owner: list = name only); it is one tap deeper now.
- **Owner question (day 31):** every month counts 30 pay days, so day 31 is treated as day 30. With half days this gives:
  leaving «صبح ۳۱» = 29.5 days, but leaving «بعدازظهر ۳۰» = 30 days. Option «الف»: day 31 «صبح» counts as a full 30
  (no half deducted on day 31); option «ب»: keep as is. Coded now = «ب». (Answered 1405/09/26 (2026-12-17) by D-057 / T-048: real month lengths — «صبح ۳۱» = 30.5 days.)
- `EmploymentPeriod` halves (after «ترک کار» / reactivation) cannot be corrected in the ✎ editor yet (BACKLOG).
