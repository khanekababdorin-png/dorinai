# T-016 — Cleanup items 1, 2, 4, 5 (T-015 report) + expense warning

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner via PM, 1405/09/22 |
| Approved by | Owner, 1405/09/22 |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-034; T-015 report (`docs/reviews/T-015-code-cleanup-report.md`) |

## 1. Goal (هدف)
Apply the approved cleanup items of the T-015 report (1, 2, 4, 5; item 3 deferred) and the owner decision that an expense above the source balance is a warning only. No business-rule change otherwise.

## 2. Acceptance criteria
- [x] Item 1 (report R1): double submit of «پرداخت به تأمین‌کننده» (branch-account option) records ONE payment
- [x] Item 2 (report R3): control test of every payment/expense kind, counted exactly once, all three branches
- [x] Item 4 (report D1–D3): one shared Jalali month start, branch lock, amount sum; identical behaviour
- [x] Item 5 (report X1–X3): unused code removed after checking references
- [x] D-034: expense above the source balance = warning only, never blocks
- [x] Item 3 recorded as queued (CURRENT_TASK)
- [x] Full suite, check, makemigrations --check; CLAUDE.md, WORKLOG, this file, CURRENT_TASK

---

## 7. Implementation report (گزارش اجرا)
- Item 1: `CounterpartyEntry.client_token` (nullable, unique; migration `parties/0011_entry_client_token`); `parties.services.pay_supplier` branch path locks the branch, returns the existing entry for a token already used; `save_entry(client_token=)`. Same protection as `Barat.client_token` on the central path.
- Item 2: `apps/parties/tests_t016.py::EveryPaymentCountedOnceTests` — on each branch, one day with: ordinary expense (counted), expense used as a plain central payment (not counted), closing row «بابت حساب شعبه» (counted), closing row «بابت حساب مرکزی» + automatic barat (counted once), bank form branch (counted), bank form central (counted once), manual barat from an expense (counted once), partner exit (not), own-branch payment entry (counted), Fatemi «خروج مرکزی» (not). Asserts `central_settlement`, `supplier_pos`, `supplier_bank`, the total, and the figure on the owner dashboard.
- Item 4: new `apps/core/db.py` (`lock_location`, `sum_amount`) and `core.jalali.month_start`; removed `branch/finance` `jalali_month_start`, `finance._lock`, `central._lock_branch`, `finance._sum`, `parties._sum`; callers and 4 test files updated.
- Item 5: removed `parties.services.add_entry` (no caller), `sync_central_pos` (alias, no caller), `finance.forms.CentralSupplierPaymentForm` (alias), URL `sources/<pk>/central-supplier/` (one test moved to `supplier-payment/`); view renamed `supplier_payment`. The docstring of applied migration `parties/0009` still mentions `sync_central_pos` (applied migrations are not edited).
- D-034: `finance.services.expense_balance_warning` (only for a source with an opening); `branch.views` shows it after expense create/edit; the expense is always saved.

Point for PM/owner: the owner's text said «same as exits», but exits (and supplier payments) are BLOCKED above the balance today. Only expenses were changed; exits stay blocked. Confirm whether exits should also become warning-only.

## 8. Test results (نتیجه تست)
285 run, 285 passed, 0 failed; check: no issues; makemigrations --check: no changes

## 11. Final status
review
