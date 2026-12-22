# T-073 — Personnel: «علت ترک کار», «وضعیت تأهل» / «بیمه», owner approval of bonuses

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/02 (2026-12-23) (prompt in Claude Code) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/02 (2026-12-23) (prompt + answers to 4 questions) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-092 (new); D-068 (bonus / penalty, T-057); D-051 / D-060 (settled month, «ترک کار — تسویه‌نشده»); D-071 (partner) |

## 1. Goal (هدف)
Personnel in all branches and central (manager, owner and partner; phone and desktop): a reason for «ترک کار» kept with
the employment period; marital status and insurance as information; a bonus recorded by a manager or partner counts only
after the owner approves it.

## 2. Acceptance criteria (معیار پذیرش)
- [x] AC1 «علت ترک کار» saved with that employment period, shown in the person's window, kept after reactivation; old leavers without a reason show nothing wrong.
- [x] AC2 «وضعیت تأهل» (مجرد / متأهل) and «بیمه» (دارد / ندارد): optional, on the form and in the person's window; old people «ثبت نشده»; no effect on pay.
- [x] AC3 Bonus description required (already from T-057). Manager / partner bonus = «در انتظار تأیید مالک», not counted in salary, balances or settlement until the owner approves; owner sees them on the owner dashboard with one-click approve / reject; manager sees the status; owner's bonus approved at once; a manager editing an approved bonus's amount (or salary month) → pending; existing bonuses stay counted; penalty unchanged; audit kept.
- [x] AC4 Settled month: handling told to the owner before building (answer below, §6).
- [x] AC5 Tests; related tests while working; full suite once with `--parallel`; finance-reviewer for item 3; rule added to `.claude/agents/finance-reviewer.md`.

## 3. Constraints (محدودیت‌ها)
- No server update. Commit / push only to the current feature branch.
- Penalty, overtime and every other pay rule unchanged.

## 4. Scope and plan
- `apps/personnel` (models, migration 0014, services, forms, views), owner dashboard, audit labels, templates.

## 5. Execution prompt
The owner's prompt (T-073 Personnel, items 1–3) as given in Claude Code on 1405/10/02 (2026-12-23).

## 6. Questions for PM / owner
Asked before building (owner answered 1405/10/02 (2026-12-23), every answer = the suggested option):
1. Item 1 was already mostly built («دلیل (اختیاری)» on «ترک کار», stored on the period, kept after reactivation). →
   **Rename to «علت ترک کار», keep optional, show it clearly per period in the person's window.**
2. Bonus approved for an already settled month (also «تسویه حقوق کامل»)? → **It stays in its own salary month**; the
   month shows the unpaid bonus as remaining with a clear message «پاداش تأییدشده‌ی پرداخت‌نشده»; the manager pays it
   with a «تسویه حقوق» for that month; nothing is moved automatically; for a person who left, the final settlement goes
   back to «تسویه‌نشده».
3. Besides the amount, which manager edit of an approved bonus returns it to pending? → **Amount or salary month**;
   description / date only = stays approved (logged).
4. A rejected bonus? → **Kept (struck through, «رد شده»), never counted, not editable**; the manager records a new one.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- Inspected: WORKLOG / BACKLOG (T-057 bonus exists, required description exists, no approval; «ترک کار» reason exists
  as `EmploymentPeriod.end_reason`), personnel services / views / templates, owner dashboard.
- Changed:
  - Migration `personnel/0014` (additive): `Employee.marital_status`, `Employee.insurance` (blank = «ثبت نشده»);
    `SalaryAdjustment.approval` (default «approved» → every existing row stays counted), `decided_by`, `decided_at`.
  - `personnel.services`: `month_adjustments` counts only `SalaryAdjustment.counts` (live and approved) and fills
    `bonus_pending`; `bonus_approval` (THE ONE status rule on save); `decide_bonus` (owner only, audited
    `salary_adjustment.approve` / `.reject`); `pending_bonuses` (owner dashboard); `late_bonus_after_full` +
    `MonthSalary.bonus_unpaid` — `settled` and `final_settled` treat a bonus approved after the month's «تسویه حقوق
    کامل» as unpaid until a later «تسویه حقوق» of that month covers it; warning in the month. `save_adjustment` refuses
    editing a rejected bonus. Employee fields validated in `clean_employee_data`, in `FIELDS` and the snapshot.
  - Views / URLs: `personnel.views.bonus_decide` at `owner:bonus_decide` (POST, owner only, safe `next`).
  - Templates: owner dashboard section «پاداش‌های در انتظار تأیید شما» (branch / central, person, month, who recorded,
    «(شریک)», approve / reject buttons); adjustments page status pills, owner buttons, no «ویرایش» on rejected rows,
    pending note; person window bonus line with pending amount and status pills, «علت ترک کار» on the banner and in
    «دوره‌های کار», «وضعیت تأهل» / «بیمه» in «مشخصات کامل»; employee form radio choices; «ترک کار» form label.
  - `.claude/agents/finance-reviewer.md`: rule «a manager / partner bonus counts only after owner approval».
  - Tests: new `apps/personnel/tests_t073.py` (14); `tests_t057.py` (manager bonus approved by the owner first, note);
    `tests_t050.py` (date-dependent partial amount 1,000,000 → 100,000 — it failed on 1405/10/02 also without T-073:
    last day = the 1st of the month pays one day = 1,000,000).
- Assumptions (implementation, not business rules): the owner editing a pending bonus does not approve it by itself
  (approval = the button); a manager / partner may still delete (void) a pending or approved bonus as before.

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test --parallel` | 650 run, 650 passed, 0 failed (new tests_t073: 14) |
| Django check | `manage.py check` | no issues |
| Migrations | `manage.py makemigrations --check --dry-run` | no changes (new personnel/0014, additive) |
| Finance review | finance-reviewer | PASS; WARN 1 (unpaid-bonus figure could exceed the month's remaining after a re-approved edit) fixed + tested; WARN 2 (D-092 docs) done in this commit |
| Secrets scan | staged diff | clean |
| Manual/UI | phone ≈390px + desktop | not done in a browser — owner check |

## 9. Open issues
- Owner check on phone + desktop: owner dashboard section, approve / reject, person window, form radios.

## 10. Next step
Owner: phone / desktop check of T-073.
