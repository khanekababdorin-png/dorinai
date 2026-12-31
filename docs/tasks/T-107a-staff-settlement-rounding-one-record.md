# T-107a — Staff settlement shown before saving, rounding to 50,000 toman, one tap = one record

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/10 (2026-12-31) (version 2.1, prompt 1 of 4) |
| Written by | Claude Desktop (PM), 1405/10/10 (2026-12-31) |
| Approved by | Owner (sent the prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-126, D-049, D-092, D-124; T-039, T-106; next: T-107b |

## 1. Goal (هدف)
The exact «تسویه حقوق کامل» is seen and editable before saving, can be corrected or voided afterwards everywhere at once; from
Dey 1405 the month's pay is rounded up to 50,000 toman; one tap never makes two records.

## 2. Acceptance criteria (معیار پذیرش)
- [x] Part 1 (a–h) amount shown = amount saved, edit page, void, split pair, read-only count
- [x] Part 2 rounding once, upwards, from Dey 1405, own line «گرد کردن», settled months not reopened
- [x] Part 3 one-time token, unique in the database, through the warning window and for a split payment
- [x] Part 4 refused salary correction refills from the stored rows; explicit order in a T-106 test
- [x] Finance review (after parts 1–4) and its fixes

## 7. Implementation report (گزارش اجرا)
- Part 1: `personnel.services.full_settlement` (one function for the figure shown and saved), `payment_views` (quote, edit, void),
  `templates/personnel/payment_edit.html`, `_staff_amount.html`; `_full_after_edit` decides «full» after an edit.
- Part 2: `personnel.services.salary_rounding` in `month_salary`; `core.AppSetting` holds the moment of the update.
- Part 3: `apps/core/once.py`; `client_token` on Expense and SourceExit, `Expense.form_hash`.
- Part 4: `salary_fix.py` hidden `orig_<name>` fields.
- Migrations: `core/0009_t107a_app_setting`, `core/0010_t107a_rounding_since` (data: the moment of the update),
  `branch/0033_t107a_client_token`, `branch/0034_t107a_form_hash`, `finance/0009_t107a_exit_client_token`. No figure changes.
- Read-only command: `python manage.py staff_settlement_report` — (1) old full settlements edited to a lower amount,
  (2) months from Dey on settled before the update. It changes nothing.

Choices made (owner was away):
- A figure not yet seen on the form is never saved: the form comes back with the figure.
- Typing «تسویه حقوق کامل» with less than the remaining is an ordinary «تسویه حقوق», also when the pay is «ناقص».
- Split payment: the amount is edited per row; source, date and note for both rows. Wrong person or month: void and record again.
- «Settled before the update» = the payment was recorded before the stored moment of the update.
- The «ثبت هزینه» page of the branch got the same token. A used form with other text is refused aloud with a fresh form.
- Central staff paid by a branch: its manager sees only the amount, not how the pay is made up.

## 8. Test results (نتیجه تست)
See T-107b §8 (one full run for both). Real parallel requests were tested on a file database with threads (SQLite); not on PostgreSQL.

## 9. Open issues
- The two counts must be read on the server with the command (the development copy was not migrated in this run).
- Deployment order: stop the app → migrate → start the new code (a request of the OLD code during the migration could save without
  the new token).

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | done — waiting for owner acceptance |
| Commit(s) | 6d25e56, de88a5a, c2e92f2, 0faba76, 92d753d |
| WORKLOG | W-142 … W-146 |
