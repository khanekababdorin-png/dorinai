# T-016a — No balance block for any money-out entry (D-034 extended)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/22 |
| Approved by | Owner, 1405/09/22 |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-034, D-035; T-016 |

## 1. Goal (هدف)
Partner exits, «خروج مرکزی» and supplier payments (branch or central account, POS or bank) above the source balance are never blocked: saved, with the same warning as expenses. All three branches, shared code. No other rule changes.

## 2. Acceptance criteria
- [x] No balance block for exits, «خروج مرکزی», supplier payments (bank form both accounts, supplier-tab payment)
- [x] Same warning as expenses
- [x] Tests that expected blocking updated/replaced; new tests on all three branches
- [x] Full suite, check, makemigrations --check; CLAUDE.md, WORKLOG, this file, CURRENT_TASK

## 7. Implementation report (گزارش اجرا)
- `finance.services.source_balance_warning(source, day, what)`: one warning for every money-out entry (only for a source with an opening; balance = `available_balance`, min of that day and today). `expense_balance_warning` now uses it.
- Removed the blocks: `finance.services._check_exit_amount` (exits incl. «خروج مرکزی»), the amount check in `parties.services._check_payment_source` (supplier-tab payments and the bank form «بابت حساب شعبه»), the amount check in `pay_central_supplier` (bank form «بابت حساب مرکزی»). Other validations (source of the same branch, active, central accounts take no manual payment) unchanged.
- Warnings shown after saving: `finance.views.exit_form`, `finance.views.supplier_payment`, `parties.views._entry_page` (branch and owner supplier pages).
- POS rows in the cash closing never touched a main source, so there was nothing to unblock there.
- Unchanged on purpose: a barat / central payment cannot use more than its POS row or expense (prevents using the same money twice; not a balance rule).
- Tests: 5 tests that expected blocking updated (`finance/tests.py` ExitTests, `parties/tests.py` SupplierPaymentSourceTests, `parties/tests_t014.py`, `branch/tests_multibranch.py`, `branch/tests_t005.py`); new `apps/parties/tests_t016a.py` (exit, bank form branch + central, supplier-tab payment above the balance on all three branches with warning; Fatemi «خروج مرکزی»; no warning without opening or within balance).

## 8. Test results (نتیجه تست)
288 run, 288 passed, 0 failed; check: no issues; makemigrations --check: no changes

## 11. Final status
review
