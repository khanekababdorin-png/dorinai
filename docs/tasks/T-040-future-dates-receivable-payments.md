# T-040 — Future dates owner only; «پرداختی وجه مانده» without an earlier «وجه مانده»

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/25 (2026-12-16) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt «T-040 (small, owner approved, pilot policy = minimal restrictions)») |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-050, D-040 (pilot), T-039 (staff payments), T-024 / T-037 (cash report) |

## 1. Goal (owner prompt)
1. Future dates, whole app: only the owner can record or edit anything with a future date (no block, at most a small
   warning). Branch and central managers refused, also on the server. Replaces the rule that refused future-dated
   staff payments even for the owner.
2. Cash report «پرداختی وجه مانده»: allow saving without an earlier «وجه مانده» for that customer / amount (no block,
   optional small warning); keep the accounting effect. All three branches.

## 2. Acceptance criteria
- [x] one future-date rule (owner: warning; managers: refused) on every write path that goes through the edit-window rule
- [x] owner can open and save a future day on the cash report and the cards page; staff payments too
- [x] «پرداختی وجه مانده» saved without an earlier «وجه مانده» (warning), same accounting effect, never an open debt
- [x] D-050 in WORKLOG + BUSINESS_RULES (+ DEVELOPER_GUIDE)

## 7. Implementation report
1. **Future dates** — `branch.services.future_allowed` / `check_future_day` (THE rule; `FUTURE_MESSAGE`), used in
   `can_edit_day`, `check_edit_day` (so expenses, closings, exits, parties, files … follow), `central.services`
   `can_edit_invoice_day` / `_check_day`, `personnel.services` (`can_edit_month`, deactivate / resign / reactivate,
   hire date via `clean_employee_data(data, user)`), `personnel.views.employee_pay`, `finance.views.card_page` /
   `card_save`, `branch.views.cash_report` / `_cash_post_day`, `owner.restart` (owner page: warning).
2. **Payment without an earlier receivable** — `PaymentLine.receivable_id` may be None (+ `customer_name`);
   `cash.save_cash_grid` (and the legacy closing form in `branch.views`) no longer requires a chosen open debt; a new
   «یا نام مشتری» box in the «پرداختی وجه مانده» row of `cash.html` (shown also when there is no open debt).
   `save_closing` makes a `Receivable(origin=legacy, auto_from_payment=True, closing=None)` of exactly the amount + the
   `ReceivablePayment` in the report (audit `receivable.create` + `receivable_payment.create`), with a warning.
   `open_receivables` skips auto ones. New field via additive migration `branch/0024`. Over-payment of an existing
   debt → `pilot.warn` (never a block).
3. Tests: `apps/finance/tests_t040.py` (10).
4. **finance-reviewer**: first run BLOCKER — an automatic «طلب قبلی» could show as an open debt on the receivables page
   once its payment's report was voided / covered or the payment voided. Fixed: `Receivable.remaining` = 0 for
   `auto_from_payment` (and in `receivable_list`), pill «پرداختی بدون وجه مانده‌ی قبلی» on list and detail; test added.
   WARNs fixed: `snapshot()` holds the flag; a manager can no longer record a future-dated «طلب قبلی»; the dashboard
   opens a future day for the owner only. Re-check: PASS. Open WARNs (not money): the day's edit log lists the payment
   but not its automatic «طلب قبلی»; the old closing form has no name box (cash report has it); a posted debt need
   not be in the open list any more (only a warning, D-050).

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test` | 420 run, 417 passed, 3 failed — the 3 were old expectations that D-050 replaced (`branch.tests` over-payment refused, `tests_t028` owner future cash day refused, `owner.tests_t020` owner future restart refused); updated (marked T-040), re-run: 5 run, 5 passed. No code change after the full run, only those test lines |
| `manage.py check` / `makemigrations --check --dry-run` | no issues / no changes (new additive migration `branch/0024`) |
| finance-reviewer | first run BLOCKER (fixed) → re-check PASS; open WARNs in §7.4 |
| Browser | not checked |

## 9. Open issues
- Not checked in a real browser.
