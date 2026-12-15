# T-029a — POS-created day «ناقص», no double direct payment, rows keep their account

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/24 (2026-12-15) |
| Written by | Claude Code from the owner's prompt (closes the three finance-reviewer WARNs of T-029 §9) |
| Approved by | Owner (prompt given in chat) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | T-029 §9 (WARN a, b, c), D-044, docs/deploy/update-setup.md §6 |

## 1. Goal (owner prompt)
1. A day auto-created by a POS payment without a cash report shows «ناقص», not «ثبت‌شده».
2. Prevent double submit of the central payment form (duplicate payments).
3. Re-saving a cash report never moves a POS row between branch / central accounts when a supplier account was deactivated.
4. Print in Persian the exact one-time server commands to reinstall `dorin-update` (update-setup.md §6), in order.

## 2. Acceptance criteria
- [x] 1 POS-created report marked `auto_created`; day / shift shown «ناقص» everywhere the day's completeness is shown; cleared when the report itself is saved
- [x] 2 One-time `client_token` on both direct-payment forms; the same token never records a second payment
- [x] 3 Re-saved rows keep their stored account (grid, closing form, direct POS payment)
- [x] 4 Commands given to the owner in the chat report (no server change from here)

## 7. Implementation report
- `CashClosing.auto_created` (migration `branch/0023_t029a_closing_auto_created`, additive, default False).
  `branch.services.save_closing(..., auto_created=False)`: create sets it; any other save of the report clears it;
  `central.services._save_pos_row` passes `auto_created=True` (a second POS payment keeps it). In the audit snapshot.
- «ناقص»: `sales_rows` (complete), `DaySummary.auto_shifts` → `sales_complete` / `missing_shift_labels`,
  `branch.cash.day_total` (complete), dashboard shift card pill «ناقص» instead of «ثبت شده».
- `save_closing`: each new «اشخاص» row reuses the account the same person's current row is stored on (same
  branch/central side; for a row without a choice, the one account it is on); only a new side is resolved
  (`resolve_account`). One place for every caller (cash grid, closing form, direct POS payment).
- `CentralPayment.client_token` (migration `central/0008_t029a_payment_client_token`, nullable unique);
  `central.views.home` gives each form a new token; `pay_direct(client_token=…)`: after `lock_location`, a known token
  returns the payment already recorded (nothing written). The POS payment row carries the latest token.
  (The page JS already disables the button after the first submit; the server guard covers slow / repeated posts.)
- Owner dashboard note «فقط … ثبت شده است» from `DaySummary.entered_shift_labels` (auto shifts left out).
- Tests `apps/finance/tests_t029a.py` (4 tests, every branch); the account test fails without the fix (checked).

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test` | 368 run, 368 passed, 0 failed (one run in between: 1 failed — old owner-dashboard text test `branch.tests` test_06; wording kept, auto shifts left out; rerun OK) |
| `tests_t029a` + `tests_t029` | 23 run, 23 passed |
| check / makemigrations --check | no issues / no changes |
| finance-reviewer | PASS, 4 WARNs: 3 fixed (owner dashboard text from `missing_shift_labels`; cash grid saves an auto-created report even when unchanged = clears «ناقص»; a resubmitted token of a voided payment → message, not success), 1 kept (below) |

## 9. Open issues
- A day whose real figures are truly all 0: pressing «ذخیره» on the cash page once clears «ناقص». Owner override /
  pencil / restore do not clear the mark (only a save of the report does).
- finance-reviewer WARN kept for the owner: when a row with no account choice is changed, the new amount stays on the
  account the row is stored on even if that account was deactivated (no warning shown). This follows the rule «a row
  never moves account on its own»; a warning can be added if the owner wants.
- Server: the installed `/usr/local/bin/dorin-update` is still the old copy (T-029 §9); commands in the chat report.
- Browser / phone check not done (template change is one pill).
