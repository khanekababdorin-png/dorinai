# T-057 — Cards «پرداخت به تأمین‌کننده» (مرکزی / شعبه first), پاداش / جریمه, job role + cashier overtime

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/27 (2026-12-18) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/27 (2026-12-18) (the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Decisions | D-067, D-068, D-069 |
| Related | T-014 / T-014a (supplier payment, D-032 / D-033), T-037 (label «پرداخت به مرکزی», D-047(5)); T-042 / T-047 / T-048 / T-051 (pay math, half days, D-051 / D-056 / D-057 / D-061); T-056 (person panel) |

## 1. Goal (owner prompt, short)
All three branches:
1. Cards window: «پرداخت به مرکزی» → «پرداخت به تأمین‌کننده». Flow: choose «مرکزی» or «شعبه» → choose the person /
   supplier → amount. Only «مرکزی» reduces the branch's debt to central; «شعبه» is paid from the chosen card and reduces
   only the branch's debt to that counterparty (e.g. آرش شهرارا), never central debt. Fix any wrong mapping and report it.
2. Personnel: «پاداش» and «جریمه» (amount + required description + date + salary month). Bonus increases, penalty
   decreases the salary remaining.
3. Personnel form: job role (کباب‌زن، صندوقدار، … editable list). «اضافه‌کاری» ONLY for role صندوقدار: a selectable
   «نیم‌روز» option (date + optional note), no typed amount or hours; the system adds half a day's pay =
   (salary ÷ days of that Jalali month) ÷ 2 (D-057). Every other half-day entry is a selectable option, never typed.
4. Bonus, penalty and overtime as rows in the person panel.

Duplicate check (WORKLOG / BACKLOG / code): none built. Item 1 changes T-014a (D-033) and the T-037 label (D-047(5));
items 2–4 are new (no bonus / penalty / overtime / role anywhere; the only «پاداش» so far is the unused-leave bonus of
T-011a, unchanged).

## 2. Acceptance criteria
- [x] Card form: summary «+ پرداخت به تأمین‌کننده»; first field «پرداخت بابت حساب» = «مرکزی» / «شعبه» (choice buttons),
      then «شخص / تأمین‌کننده» listing only the people with an active account on that side (`data-acc`, app.js); the
      side is required (no default).
- [x] «مرکزی» = existing `pay_central_supplier` (expense + barat → branch debt to central −amount); «شعبه» = payment
      entry on the branch's own account with that person (source and that account only; central debt unchanged).
- [x] Wrong mapping fixed (see §3.1): a side without an active account is REFUSED with a Persian reason, never swapped.
- [x] `SalaryAdjustment` bonus / penalty: amount > 0, description required, date, salary month; in
      `month_salary` payable + bonus − penalty; void instead of delete; audited.
- [x] `JobRole` list (owner page «نقش‌های شغلی», add / rename / order / deactivate, never deleted); seeded «کباب‌زن»,
      «صندوقدار» (`is_cashier`); `Employee.role` on the employee form.
- [x] Overtime only for `is_cashier`; one «نیم‌روز» per date; no amount stored or typed; pay = `overtime_pay`.
- [x] Typed half day removed: the owner's ✎ editor for the old monthly counts (`Attendance.off_days / leave_days`) is
      now a list in 0.5 steps; hire / leave / reactivation / off-leave-absence were already choice buttons (T-047 / T-051).
- [x] Person panel: rows «پاداش», «جریمه», «اضافه‌کاری» (cashier, or when any exists), details on tap; the remaining
      row lists them; action «پاداش / جریمه / اضافه‌کاری» opens the month page.

## 3. Implementation report (Claude Code)

### 3.1 Wrong mapping found and fixed (item 1)
`parties.services.resolve_account` (T-014a) returned `branch_acc or central_acc` unless «central» was chosen AND a
central account existed. So:
- «بابت حساب شعبه» (the default!) + a supplier with ONLY a central account (e.g. «ظروف X», «آقای قاسمی») silently
  became a CENTRAL payment: expense + barat, lowering the branch's debt to central — exactly what the owner forbids for
  «شعبه». On the card the choice was even hidden for such suppliers, defaulting to «شعبه».
- «بابت حساب مرکزی» + a supplier with ONLY a branch account (e.g. «آقای توکلی») was silently recorded on the branch
  account (a test even asserted «the choice is ignored»).
Fix: new strict `parties.services.account_for_target(cp, location, target)`; `pay_supplier` now requires `target`
(«central» / «branch») and refuses a side without an active account; the form checks the same pair. `resolve_account`
keeps its fallback ONLY for the cash report's «پوز X» rows (D-032: a central supplier's POS is always central) — not
changed in this task. Stored records were not changed (no data migration): I cannot tell from the data which earlier
payments were meant as «شعبه»; the owner can check past card payments to central-only suppliers if needed.

### 3.2 Files
- `apps/finance/forms.py` — `SupplierPaymentForm`: side first (required), `_AccountSelect` (`data-acc`), clean check.
- `apps/parties/services.py` — `account_for_target`, `supplier_sides`; `pay_supplier` strict.
- `apps/finance/views.py` — no default side; success message names the effect.
- `templates/finance/card.html`, `templates/finance/sources.html` — label / hint; `static/js/app.js` — `filterPayParty`,
  `toggleAdjKind`.
- `apps/personnel/models.py` — `JobRole`, `Employee.role`, `Employee.is_cashier`, `SalaryAdjustment`;
  migrations `personnel/0010_t057_roles_adjustments` (additive), `0011_t057_seed_roles` (data, reversible).
- `apps/personnel/services.py` — `month_adjustments`, `overtime_pay`, `adjustment_amount`, `save_adjustment`,
  `void_adjustment`, `save_role`; `month_salary` payable + bonus + overtime − penalty; `has_movement` includes them;
  `clean_employee_data` / `FIELDS` role.
- `apps/personnel/forms.py` (role field, `RoleForm`), `views.py` (`adjustments`, `adjustment_void`, `roles`),
  `urls.py`, `apps/owner/urls.py` (`/owner/personnel/roles/`), templates `personnel/adjustments.html`, `roles.html`,
  `detail.html`, `owner_list.html`.
- `apps/owner/record_edit.py` — `WIDGETS` (old counts as a 0.5-step list); `apps/core/audit.py` — labels.
- Tests: new `apps/parties/tests_t057.py`, `apps/personnel/tests_t057.py`; updated (superseded notes)
  `parties/tests_t014a.py`, `tests_t016.py`, `tests_t013_flow.py`, `finance/tests_t037.py`.

### 3.3 Interpretations (owner may correct)
- Who enters پاداش / جریمه / اضافه‌کاری: the same people and edit window as off / leave dates (owner; the branch's
  manager for own staff; central manager for central staff). Role list: owner only.
- Overtime's salary month = the month of its date (the prompt gives only date + note). One overtime per person per date.
- Seeded roles: only the two named («کباب‌زن»، «صندوقدار»); the «…» roles are added by the owner on «نقش‌های شغلی».
- A person whose role changes away from صندوقدار keeps already recorded overtime (it counts); new overtime is refused.

## 4. Test results
524 run (--parallel), 524 passed, 0 failed; check: no issues; makemigrations --check: no changes (new personnel/0010 additive, 0011 data, reversible); finance-reviewer PASS (5 WARNs: 3 fixed — t037 assertion, sources-page wording, overtime «ناقص» when salary missing; 2 noted — reverse-migration delete of unused seeded roles, results placeholder filled). Browser check (phone 390px / desktop) not done by Claude Code.

## 5. Open issues / questions for the owner
- Which other job roles to add (the «…» of the prompt)?
- Should a branch manager be allowed to enter پاداش / جریمه, or only the owner? (Built: manager allowed, like off / leave.)
- Earlier card payments «بابت حساب شعبه» to central-only suppliers were recorded as central payments (§3.1); check
  whether any of those should be corrected (owner ✎).
