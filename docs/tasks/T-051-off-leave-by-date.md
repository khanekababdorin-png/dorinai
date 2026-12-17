# T-051 — Off / leave per date, off rule, clear month form

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/26 (2026-12-17) («OWNER DECISION» in the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-061 (new); T-050 §7 (points 1, 2, 6); D-051 / T-042, D-056 / T-047, D-057 / T-048, D-040 |

## 1. Goal (owner prompt, short)
All 3 branches + central personnel:
1. Off and leave entered per DATE (one row per day, half day allowed), not as a monthly count. The monthly counts used
   by the salary math are derived from these dates; salary rules unchanged. Existing count-only records stay.
2. Two off days never consecutive; an off day never next to (day before / after) a leave day. A manager's entry that
   breaks this is refused with a clear Persian reason; only the owner may override with an explicit confirm, logged.
3. The form shows the month name large and lists the dates already recorded with edit / delete.

Duplicate check (WORKLOG / BACKLOG / code): not built before; T-050 §7 had only listed the problems.

## 2. Acceptance criteria
- [x] `AttendanceDay` rows (date, آف / مرخصی, نیم‌روز, note); one live row per person + date; delete = void.
- [x] `month_salary` takes off / leave from the dates (`month_off_leave`); salary formulas untouched.
- [x] Old count-only months unchanged; a month with dates counts only the dates (note shown, old row kept).
- [x] Off rule refused for managers (Persian reason, also on edit, across month ends); owner override with checkbox,
      `rule_override` + audit.
- [x] Month page: month name large, previous / next month, list with ویرایش / حذف, form.
- [x] Branches + central kitchen (same views, `branch_access(allow_kitchen=True)`); other branch 404.

## 5. Implementation report (Claude Code)
- Model `personnel.AttendanceDay` + migration `personnel/0008_t051_attendance_day.py` (new table only).
- `personnel/services.py`: `OffRuleError`, `month_days_rows`, `month_off_leave`, `off_rule_conflicts`,
  `save_attendance_day`, `void_attendance_day`; `month_salary` uses the dates (`MonthSalary.days`).
- `personnel/forms.py`: `AbsenceForm` (absence + note); the monthly form no longer changes off / leave counts.
- `personnel/views.py` + `urls.py`: `attendance_days` (GET / POST), `attendance_day_void`; `attendance_edit` keeps old
  counts. Templates: new `personnel/attendance_days.html`; `detail.html` link «ثبت آف / مرخصی (با تاریخ)», «ثبت غیبت»,
  the month's dates in the salary card. CSS: `.month-big`, link style of the action button.
- Interpretation (owner may change): in a month that already had an old count AND gets date rows, only the dates count
  (avoids counting the same days twice); the old count stays stored and is shown with a note. Absence stays a monthly
  count (the decision names only off and leave).

## 6. Test results
New `apps/personnel/tests_t051.py` (5). 3 older tests adjusted to D-061 (superseded notes): `tests.py`
`test_attendance_window_for_manager`, `tests_t042.py` half-day leave, `tests_t047.py` action wording. Related during
work: `apps.personnel apps.central apps.finance` 204 OK. Full suite once, `manage.py test apps --parallel`: **492 tests
OK**; `check`: no issues; `makemigrations --check --dry-run`: no changes.

## 9. finance-reviewer (PASS)
- Fixed: a simultaneous double save of one date → Persian message instead of an error page (IntegrityError caught);
  test added: another branch's manager gets 404 on «حذف».
- WARN kept: a date outside the employment period still counts (warning on save only, like the old count form).
- WARN kept: the owner ✎ record editor does not list `AttendanceDay` (the days page edits / deletes them).

## 8. Open issues / next step
- Owner: phone + desktop check of the new page.
- T-050 §7 points 3, 4, 5, 7, 8 remain open (BACKLOG).
