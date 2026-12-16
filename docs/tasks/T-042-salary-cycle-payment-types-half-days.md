# T-042 — Monthly salary cycle, three payment types, half days, pilot edit/delete, branch on pending invoices, version 1.1

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/25 (2026-12-16) (prompt given directly to Claude Code; answers to 3 design questions in chat) |
| Written by | Claude Code (no PM file existed; the owner's prompt is §1–§2) |
| Approved by | Owner, 1405/09/25 (2026-12-16) («owner approved» in the prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-051 (new), D-011a/D-029, D-047, D-048, D-049, D-050 |

## 1. Goal (owner prompt, short)
1) Monthly salary cycle: month computed per person (T-011/T-011a − advances), remaining shown in the person's window;
settled in the next month by the 10th; payments in the new month settle last month first. 2) Three payment types
«مساعده»، «تسویه حقوق»، «تسویه حقوق کامل» in the personnel windows and the «پرسنل» tab; one record, source reduced
once. 3) Half-day «آف» / «مرخصی» (0.5). 4) Pilot: everything shown editable and deletable right there (owner and
managers), edit log kept, future-date rule kept; report risky places. 5) Owner dashboard: every invoice awaiting
confirmation shows its branch (central dashboard too). 6) Version label «نسخه ۱.۱ آزمایشی».

Owner answers (chat, 1405/09/25): overpayment above last month's remaining → **split into two records**; advance
leaving < 5 days' pay → warning in the pilot, **hard block after the pilot**; no attendance entry = **full month, no
leave/absence**; **off never affects pay** (warning above allowance); **leave without a monthly cap**, above the
allowance deducted day for day, unused-leave bonus kept; item 4 = option «الف» (void everywhere, any past day,
expenses keep hard delete, D-048 limit lifted).

## 2. Acceptance criteria
- [x] Salary cycle + split + three types + 5-day warning (`personnel.services.plan_staff_payment` / `record_staff_payment`)
- [x] Half days, leave deduction, missing attendance = full month (`month_salary`, `HalfDaysField`, migration personnel/0005)
- [x] Manager ✎ edit/delete on own-branch records, expense hard delete any past day (pilot)
- [x] Branch name on pending invoices (owner dashboard, central pages)
- [x] Version 1.1 (VERSION, CHANGELOG, tag `v1.1-pilot`)
- [x] BUSINESS_RULES (D-051), WORKLOG D-051 / W-054, DEVELOPER_GUIDE
- [ ] Owner checks on a phone and desktop

## 5. Implementation report (Claude Code)
- `apps/personnel/services.py`: `plan_staff_payment` (THE ONE rule), `record_staff_payment` returns (expenses,
  messages), `open_previous_month`, `low_advance_warning`, `half_day_pay`, `days_label`, `link_expense(divert=True)`
  for the plain expense form, `MonthSalary.settled / full_paid / leave_deduction / notes`, closed-month choices.
- `apps/branch/models.py` + migration `branch/0025` (additive): `Expense.salary_full`, `Expense.staff_split`,
  `staff_kind_label`. `apps/personnel/models.py` + migration `personnel/0005`: off/leave days Decimal (0.5 steps).
- Views/templates: person page (last month card with remaining / settled / due, three types, amount auto for «کامل»,
  split rows linked), cards «پرسنل» tab (three types), `app.js` staffForm.
- Pilot edit/delete: `owner.record_edit.can_edit_record` + `MANAGER_KEYS`, route `/record/<key>/<pk>/`, pencil tag
  for managers, `void_closing` / `restore_closing` for the branch's manager, `can_hard_delete_expense` (pilot: any
  past day).
- Dashboards: `central.services.pending_invoices` (owner dashboard table with branch), branch names on central home and
  the central manager's page.
- Tests: `apps/personnel/tests_t042.py` (15); `tests_t039.py` version expectation → 1.1; older tests updated where
  they encoded replaced rules (see §6).

## 6. Test results
Full run 1: 448 run, 438 passed, 10 failed — 9 old tests encoded replaced rules (advance in the new month, «ناقص» without attendance, no leave deduction, manager has no ✎) + 1 caller of the new return value; updated to D-051. After finance-reviewer fixes, final full run: 450 run, 450 passed, 0 failed; check: no issues; makemigrations --check: no changes (new migrations branch/0025 additive, personnel/0005 AlterField); finance-reviewer: BLOCKER fixed → re-check PASS

## 7. Risky places (item 4) — reported to the owner
- A manager can now void a whole cash report of any past day of their branch (restore also possible); totals of that
  day change at once. Guards kept: central payments made from the report block the delete.
- A manager can hard-delete an expense of any past day (was today/yesterday); its linked central payment is deleted
  with it. Only the audit snapshot remains.
- The generic ✎ editor edits stored fields directly (amounts, dates, names, salary); it does not re-run every form
  validation (e.g. the national-ID check). Audit keeps before/after.
- Editing / deleting an old staff payment changes that month's remaining and may make an already-settled month open
  again (a warning is shown on the month); a split payment's two rows are edited/deleted separately.
- Still owner only (not opened): counterparties and their entries, central-side invoices/returns, owner overrides of
  calculated cash figures, users, passwords, audit log; the central manager keeps only its own invoice pages.
- When the pilot ends (`PILOT_SOFT_RULES` off) the D-048 limit and the normal edit window come back by themselves; the
  5-day advance rule must then be switched to a block (not yet coded as a block — [DECIDED]).

## 8. Open issues / next step
- finance-reviewer: first run BLOCKER (2 items: manager ✎ on a confirmed branch invoice kept it confirmed; manager ✎ on
  a central payment had no double-use guard) → fixed (re-pending on manager edit; central_payment / pos_x removed from
  MANAGER_KEYS) + tests → re-check PASS. Pre-existing WARN (owner only, not changed here): the owner's ✎ on a central
  payment still has no double-use check (`check_closing_person_amounts` / expense amount) — proposed follow-up task.
- Employee salary is editable by the branch manager through ✎ (D-051 «everything shown»); owner to confirm.
- Every person without an attendance entry gets the +2 days unused-leave bonus in a full month (consequence of «no
  entry = no leave taken» + bonus kept). Owner to confirm this is intended.
- Partial months: leave allowance stays pro-rated (⌊days ÷ 15⌋), so «above the allowance» there means above 1 or 0.
