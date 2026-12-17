# T-049 — Central staff (paid by Fatemi), personnel with missing data, cash-report counterparty POS picker

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/26 (2026-12-17) («T-049 (owner approved)» in the prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-058 (new); D-031 / T-011b, D-049 / T-039, D-051 / T-042, D-032 / D-033 / T-014 / T-014a, D-046 / T-036 |

## 1. Goal (owner prompt, short)
1. Central staff: the central manager registers and manages central personnel in the central dashboard (same
   personnel window / rules as branches). Only in FATEMI the cards' «پرسنل» part (مساعده / تسویه حقوق / تسویه حقوق
   کامل) also offers central staff, shown «(مرکزی)». A Fatemi payment to a central employee is ONE record: lowers the
   chosen Fatemi card / cash once, shows on that source and in the person's window in the central dashboard, and lowers
   Fatemi's debt to central by the same amount.
2. Personnel registration: save with empty fields; only full name and national ID required (اتباع: only name).
   Missing data keeps «اطلاعات ناقص»; pay math skips / warns without salary or hire date. Row in PILOT_RELAXATIONS.
3. Cash report: «پوز طرف‌حساب شعبه» / «پوز طرف‌حساب مرکزی» do not work — only defined counterparties selectable,
   amounts into all calculations per T-014 / T-014a.
Plus: the rule in finance-reviewer.md and BUSINESS_RULES; finance-reviewer run; tests; commit + push.
Mid-task owner request: tool-use rule (Read / Grep / Glob, no `cd`, relative paths) added to AGENTS.md §4a.

Duplicate check (WORKLOG / BACKLOG / code): no part was built before. Only the owner's personnel list already had a
«مرکزی» tab (T-029, list only, no pages, no registration); the T-036 picker existed and is replaced here.

## 2. Acceptance criteria
- [x] Central manager: «پرسنل مرکزی» tab; list / new / edit / window / ترک کار / فعال‌سازی for central-kitchen staff;
      branch managers 404 there; central manager still 404 on every branch's personnel
- [x] Fatemi only (data `Location.pays_central_staff`, migration core/0006) offers central staff «(مرکزی)» on its cards
- [x] Payment = one Expense: card −once, person's window, Fatemi debt −once (`Balance.central_staff`, ledger row);
      not in Fatemi's expense totals; never a «پرداخت به مرکزی» source; void restores everything
- [x] Name (+ national ID for ایرانی) required only; formats still checked when entered; «اطلاعات ناقص» badge
- [x] No hire date / salary: month pay «ناقص» with warning (never 0); payments recorded; «کامل» refused; hire date
      entered later creates the first employment period
- [x] Cash report picker = list of defined counterparties (no free text), both groups always shown; flows tested
- [x] BUSINESS_RULES D-058, WORKLOG D-058 / W-063, PILOT A10, finance-reviewer.md, DEVELOPER_GUIDE, BACKLOG
- [ ] Owner: phone + desktop check (see §8)

## 5. Implementation report (Claude Code)
- Models: `core.Location.pays_central_staff` (+ data migration core/0006: فاطمی = True); `personnel.Employee`
  `hire_date` / `monthly_salary` nullable, constraint «salary > 0 or empty» (personnel/0007); properties
  `missing_info` (both nationalities, incl. hire date / salary), `pay_missing`, `is_central`, `payee_label`.
- Access: `User.can_view_location` / `can_write_location` — central manager = the central kitchen only;
  `branch_access(allow_kitchen=True)` used ONLY by the personnel views; central dashboard nav tab «پرسنل مرکزی»;
  owner branch tabs not shown on kitchen pages; owner's personnel list links to central staff pages.
- `personnel.services`: `clean_employee_data` (new required set), `create_employee` / `update_employee` (period only
  with a hire date; created when the date is entered later; clearing it is refused once a period exists),
  `payee_employees` / `can_pay` (THE ONE payee rule), `match_expense` / `expense_suggestions` / `staff_payment_people`
  / `record_staff_payment` use it (description «مساعده {نام} (مرکزی)»), `month_salary` returns «ناقص» with a warning
  when data is missing, `plan_staff_payment` refuses «کامل» then, `resign_employee` asks for the hire date first.
- `central.services`: `central_staff_payments` → `Balance.central_staff`, `ledger` row «پرداخت به پرسنل مرکزی»;
  `sources_for_day` excludes these expenses. `branch.services`: `central_settlement_total` and `with_central_used`
  leave them out of the expense totals. Cards: badge «پرسنل مرکزی — از بدهی به مرکزی کم شد».
- Cash report: `branch/cash.py` `_grouped` always lists both groups, options only `selectable` rows (active «پوز X»
  of an active counterparty with an active account = `active_persons`); `cash.html` `<select>` instead of the free
  text + datalist; `app.js` selecting opens the row at once. Server-side flows (T-014 / T-014a) were already correct
  in tests; the likely failure was the free-text picker (a typed name that is not exactly a defined label did
  nothing). Not reproduced in a real browser — see §8.
- Templates: person's window (missing-data block, central note, source branch), list (central heading, badge), form
  hint, card staff select, central balance / ledger / owner overview rows.

## 6. Test results
New `apps/personnel/tests_t049.py` (7): central manager access, Fatemi-only offer, one-record payment and debt (+ void),
name-only save in all three branches, اتباع / ایرانی minimum, picker + flows in all three branches, deactivated
counterparty not offered. Adjusted to the new rule: `personnel/tests.py` (2), `tests_t011b.py` (3).
Full run (--parallel, once after the review fixes): 482 run, 482 passed, 0 failed; check: no issues;
makemigrations --check: no changes. (First full run found 2 old-rule assertions — salary 0 must still be refused,
an employee count — fixed.)
finance-reviewer: BLOCKER found and fixed — an expense already used for a central payment / barat could be re-linked
by editing its description to a central employee (debt lowered twice). Fix: `personnel.services.check_central_staff_link`
(blocking double-use guard) in `link_expense` and the ✎ editor; the expense edit page shows the error instead of a
500; test `CentralStaffDoubleUseTests`. WARNs fixed: pay form refused for central staff on the kitchen page; balance
formula text names the new term; the cash-report save refuses a NEW amount on a non-selectable (inactive) row. WARN
left: data migration core/0006 writes no audit row (config flag only, like core/0005).

## 8. Open issues / next step
- Owner: phone + desktop check — central dashboard «پرسنل مرکزی»; Fatemi card «+ پرسنل» with a «(مرکزی)» name;
  Fatemi «حساب با مرکزی» row; cash report «+ افزودن ردیف» lists in both groups.
- The cash-report failure the owner saw was not reproduced; if the list still fails, send a screenshot.
- Existing central staff (if any were entered before) need nothing; the owner list already showed them.
