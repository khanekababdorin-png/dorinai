# T-011 — Personnel tab «پرسنل» (all three branches)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 as written in the execution prompt (system date 2026-12-13 = 1405/09/22; see D-025 note on the date) |
| Written by | Claude Desktop (PM) — execution prompt given to Claude Code; this file created by Claude Code from that prompt |
| Approved by | Owner, 1405/09/23 (as stated in the prompt: "owner-approved, source: owner") |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | W-021, D-028, CLAUDE.md §14 («پرسنل»), T-007 (tabs) |

## 1. Goal (هدف)
Each branch dashboard gets a 6th tab «پرسنل»: employees (all fields required, no hard delete), advances and salary settlements linked from expenses, monthly attendance, and a display-only monthly salary calculation.

## 2. Acceptance criteria (معیار پذیرش)
- [x] Employee model (branch-scoped), every field required and validated (national ID checksum, card 16 digits, Sheba IR+24, phones, hire date, salary); deactivation with date + reason; audited create/edit/deactivate
- [x] Tab «پرسنل»: list / add / edit / deactivate; manager own branch only (other branch 404), owner all, central manager no access
- [x] Card / Sheba / national ID masked (last 4) in the list; full on the detail page
- [x] Expense suggestions «مساعده {نام}» / «تسویه حقوق {نام}» per active employee; such an expense is linked (FK) and appears in the employee's month; same source deduction and owner review
- [x] Monthly attendance (off days, optional leave, absence) within the normal edit window
- [x] Salary calculation (display only) with the owner's formula, warning when off days ≠ 2, pro-rated first month
- [x] Tests (3 branches + owner), full suite, check, makemigrations --check; docs; no real personal data

## 5. Execution prompt (PM → Claude Code)
Given in chat (T-011, owner-approved 1405/09/23); summarised in §1–2.

---
<!-- Below: written by Claude Code. -->

## 6. Conflict check with CLAUDE.md
No conflict that blocks the task. Two points, handled without changing any existing rule:
- CLAUDE.md (autocomplete) says person names are not suggested and branch texts are SHARED by all branches. The owner's T-011 explicitly asks for «مساعده/تسویه حقوق {نام}» suggestions. To keep personal data inside the branch: these texts come only from the branch's OWN active employees, and saved employee-linked expenses are left out of the shared «شرح هزینه» texts (so a name never reaches another branch).
- Business calculations: the salary formula lives in `apps/personnel/services.py` (each app has its own single service module, like apps/finance and apps/parties). Display only; nothing is posted.

## 7. Implementation report (گزارش اجرا)
Model design:
- New app `apps/personnel`: `Employee` (location, first/last name, national_id, address, relative_phone, phone, card_number, sheba, hire_date, monthly_salary, is_active, deactivated_on/reason/by, created/updated by/at) and `Attendance` (employee, jyear, jmonth, off_days, leave_days, absence_days, note; unique per employee + Jalali month). Migration `personnel/0001_initial`.
- `branch.Expense`: new nullable `employee` FK + `employee_kind` (advance / settlement). Migration `branch/0016_*`. Existing expenses unchanged (null).

Logic (`apps/personnel/services.py`, the one place):
- Validation of every field (Persian digits accepted; Sheba without "IR" gets it added); active employees of one branch must have distinct full names (so a description always means one person).
- `link_expense`: on expense create/edit (`branch/views.py`) the description «مساعده {نام}» / «تسویه حقوق {نام}» (Persian-normalised) links the expense to that ACTIVE employee of the SAME branch; changing the description re-links or unlinks; an already linked expense keeps a since-deactivated employee while its description still names them. Nothing else in the expense path changed (source, review, central guards).
- Suggestions (`core/suggest.py`): new optional `extra` provider per key; `expense.description` adds the branch's own active employees' texts and excludes employee-linked expenses from the shared pool.
- Attendance edit window: a month is editable while its last non-future day is inside THE ONE edit-window rule (`can_edit_day`); future months never; owner any past/current month. Total days ≤ days of the month; months before the hire date refused.
- Salary (display only): daily = salary // 30 (rounded DOWN); base = salary, or for the first month when hired after the 1st: daily × days from hire date to month end (≤ salary); payable = base + max(2 − leave, 0) × daily − absence × daily − Σ advances; paid = Σ settlements; remaining = payable − paid. Advances/settlements counted by the Jalali month of the expense date, void excluded. No attendance → «ناقص», never zero. Off days ≠ 2 → warning.

UI: tab «پرسنل» (6th, in the shared `branch_tab_items`), pages list / new / detail (month navigation, salary, attendance form, linked expenses, full data, history) / edit / deactivate. Audit labels added. Phone: list = stacked cards, one-column form with pinned save bar, large day inputs (Persian digits accepted).

## 8. Test results (نتیجه تست)
- New `apps/personnel/tests.py` (16 tests: validation, access for 3 branches + owner + central manager, masking, deactivation, suggestions per branch, expense link + review + edit re-link, salary cases: full month, leave above allowance, rounding, pro-rated first month, missing attendance, edit window). `apps/branch/tests_t007.py` updated: 6 tabs.
- `manage.py test`: 236 run, 236 passed, 0 failed. `check`: no issues. `makemigrations --check --dry-run`: no changes (new migrations personnel/0001, branch/0016 included).
- Browser (Chrome, a throwaway SQLite database in the temp folder with invented users/employee — the dev DB was not touched): desktop list OK; phone width simulated by applying the site's own ≤720px CSS at 390px (the window could not be resized and framing is blocked by the security headers): list cards, detail, attendance and new-employee form OK. Real iPhone Safari / Android Chrome not tested.

## 9. Open issues / questions for PM/owner
1. Partial first month: only the base is pro-rated; the unused-leave bonus (2 days) and the off-day rule are applied as in a full month. Confirm, or pro-rate them too.
2. Settlement month: a «تسویه حقوق» counts in the month of its expense date (e.g. Azar's salary paid on 1 Dey shows under Dey). If salaries are paid after month end, a "for month" choice may be needed.
3. Last month of a deactivated employee is not pro-rated to the deactivation date (not requested).
4. Reactivating an employee is not built (not requested).
5. Card number: only 16 digits are checked (no bank checksum); Sheba: only IR + 24 digits (no IBAN check digits) — as specified.
6. The audit log keeps full before/after values (incl. national ID, card, Sheba); the audit page is owner-only.
7. The dev database needs `migrate` (automatic in `scripts/run_dev.ps1`): restart the dev server.

## 10. Next step
PM review and owner acceptance.

## 11. Final status (وضعیت نهایی)
(PM, after owner acceptance)
