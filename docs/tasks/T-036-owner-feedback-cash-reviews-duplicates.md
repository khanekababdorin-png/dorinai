# T-036 — Owner feedback: cash-report POS groups, exit/expense decisions, duplicate expenses, compact card rows

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/25 (2026-12-16) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt given in chat) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-046, T-005 (exit review), T-028 (cash report), T-029 (cards pages) |

## 1. Goal (owner prompt)
All 3 branches, mobile 390px + desktop, no data deletion:
1. Cash report: counterparty POS rows not all listed. Two groups «پوز طرف‌حساب شعبه» / «پوز طرف‌حساب مرکزی», each with a
   searchable picker to add a counterparty's row; only added rows (or rows with a saved amount) shown, each
   removable/editable. Accounting logic unchanged.
2. Owner approve/reject of exits and expenses always shows «تصمیم نامعتبر» and never disappears: find and fix the cause;
   after a decision the pending notice disappears. Every exit shows «در انتظار تأیید» until the owner decides; never
   blocks saving.
3. Duplicate expenses: on save, if a likely duplicate exists (same branch + date + source + amount, any user), Persian
   warning listing the existing row and who saved it, with «باز هم ثبت شود»; do not block. Recorder's name on each row.
4. Cards pages: saved expense rows compact, one line: title + amount + small edit icon; details only on edit.

## 2. Acceptance criteria
- [x] Cash report: two groups with a picker; only added / non-empty rows; remove + edit; save path unchanged
- [x] «تصمیم نامعتبر» cause found and fixed; decisions clear the pending state
- [x] Every new exit «در انتظار تأیید» (also the owner's) until decided; shown on the cards page
- [x] Duplicate warning on the cards page and the expense form, «باز هم ثبت شود», never blocks; recorder name on rows
- [x] Compact one-line card rows
- [x] finance-reviewer (items 1, 3), full tests, check, makemigrations --check, secrets scan

## 7. Implementation report
1. **Cash report groups** (`apps/branch/cash.py`, `templates/branch/cash.html`, `static/js/app.js`, `static/css/app.css`):
   each «پوز X» grid row gets a group (`_person_group`: the chosen account for a supplier with both accounts, else the
   POS's own account — central or this branch) and `shown` (saved amount, typed amount, opened row or error).
   `_grouped` puts the rows in two groups, each led by a header row (`kind="group"`) holding its options. The header
   shows a searchable picker (`<input list>` + datalist, «+ افزودن ردیف»); picking un-hides the row and opens it for
   entry. «✕ حذف» empties the row's amounts and hides it — saved only with «ذخیره» (empty = 0 = no person line; earlier
   rows superseded, never deleted). Hidden rows still post (empty), so a stored amount can never be lost: a row with a
   stored amount is always shown. `save_cash_grid` / `save_closing` unchanged (they only read `kind == "person"` rows).
2. **«تصمیم نامعتبر» cause**: the double-submit guard in `static/js/app.js` disabled every submit button inside the
   `submit` event; a disabled button is not sent, so `decision=approved/rejected` never reached the server →
   `BusinessError("تصمیم نامعتبر است.")`, status stayed «در انتظار» and the notice never went. The guard now copies the
   clicked button's name/value into a hidden field first (also fixes «ثبت نهایی» of the cash report, which used a
   named button too). Service worker cache name bumped (`dorin-static-v12`).
   **Every exit pending**: `finance.services.on_exit_saved` now creates PENDING also for an owner-recorded exit
   (before: «ثبت مالک (بدون نیاز به بررسی)»); older records keep their status. Cards page shows the exit's status
   («در انتظار تأیید» / «تأیید مالک» / «عدم تأیید مالک»; «بدون بررسی» for pre-T-005 exits, «ثبت مالک» for older owner
   exits). Test `branch/tests_t005.py` updated to the new rule (marked T-036).
3. **Duplicate expenses**: THE ONE rule `branch.services.likely_duplicate_expenses(location, day, source, amount)`
   (same branch only, not void, any user). `finance.views.card_save` (expense) and `branch.views.expense_create`
   re-render the form with `templates/branch/_duplicate_warning.html` (rows, recorder, time) and «باز هم ثبت شود»
   (`confirm_duplicate=1`); nothing is saved before that; never blocks. The expense form keeps `next`.
   Recorder name: cards rows (new), expense list (already had a column).
4. **Compact card rows** (`templates/finance/card.html`, `apps/finance/cards.py`): one line per entry — title (category
   — subject), small badges (barat / central / exit status), recorder name, amount, ✎ icon (+ owner pencil). Note and
   other details only on the edit page.
5. **finance-reviewer** (items 1, 3 + exit review): PASS, no blocker, 3 WARNs — all fixed: (a) the group of a
   single-account row now comes from the account its stored rows are on, else `parties.resolve_account` (where a new
   row would go), else the POS's account; (b) «✕ حذف» is not offered when a calculated/locked column holds an amount;
   (c) tests added: remove-then-save supersedes the row and its automatic barat follows; no duplicate warning for a void
   expense or another branch. Tests updated for the new behaviour: `branch/tests_t005.py` (owner exit pending),
   `branch/tests_review.py` (second same expense → warning, then «باز هم ثبت شود»), `branch/tests_t028.py` (group headers).
6. Docs: WORKLOG D-046 + W-048, BUSINESS_RULES (end), DEVELOPER_GUIDE §4, CURRENT_TASK. New tests
   `apps/finance/tests_t036.py` (9).

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test` | 387 run, 387 passed, 0 failed (run after the last code change) |
| `manage.py check` / `makemigrations --check --dry-run` | no issues / no changes |
| finance-reviewer | PASS, 3 WARNs — all fixed (see §7 item 5) |
| Browser (390px / desktop) | not checked — owner to check |

## 9. Open issues
- Not checked in a real browser (picker on iOS Safari datalist, 390px look) — owner please check on a phone.
- The picker needs JavaScript (like the rest of the cash report's live features).
- Pending counts still include voided exits/expenses that were never decided (unchanged behaviour).
- finance-reviewer (final review, PASS) WARNs, not fixed in T-036:
  1. `branch/cash.py` `row.removable` hides «✕ حذف» more often than needed (on a day with a calculated column, every
     row with an amount); safe for money, a usability regression — to be revisited in T-037 (cash table rework).
  2. Tests missing for `removable=False` and for the stored-lines branch of `_person_group`.
  3. Minor: extra queries per «پوز X» row (lazy counterparty / account); optional `select_related` in
     `current_person_lines`.
