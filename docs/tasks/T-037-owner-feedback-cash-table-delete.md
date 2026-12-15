# T-037 — Owner feedback: cash table rows and columns, کسر/اضافه formula, optional category, hard delete of expenses

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/25 (2026-12-16) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt given in chat; linked-delete choice answered in chat: «linked records are deleted too») |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-047, T-024 (derived shift), T-028 (cash report), T-029 (cards), T-036, D-044 (counterparty hard delete) |

## 1. Goal (owner prompt)
All 3 branches, mobile 390px + desktop:
1. Cash report: «وجه مانده» and «پرداختی وجه مانده» become normal rows of the table, fillable like the other fields,
   each with a small «+» to add more rows of that kind.
2. کسر/اضافه = کل صندوق − کل فیش. Positive = «اضافه», negative = «کسری». Returns (مرجوعی) are NOT subtracted.
3. Shift table: after one shift is saved, the other shifts' layout must not change or switch to edit mode. Columns
   ناهار / شام / جمع fixed; ناهار + شام = جمع (any two entered → third computed).
4. Expense category optional for now (suggestions kept).
5. Expense entry area: label «پرداخت به تأمین‌کننده» → «پرداخت به مرکزی» (label only).
6. Warning boxes: dates only as numbers (e.g. ۱۴۰۵/۰۹/۲۵); softer frame colour in the brand palette.
7. For now, manager and owner can fully delete (hard delete) an expense from their dashboards, with a confirm
   dialog; audit entry (who, what, amount, when); all affected balances recomputed.

## 2. Acceptance criteria
- [x] rc / rp rows in the table with «+», one amount per column
- [x] over_short = total_register − total_slips (server + live JS), sales unchanged
- [x] unsaved columns stay open for entry, the shown column is kept after a save, three columns refused
- [x] category optional; label renamed on the cards page
- [x] numeric dates in warning boxes; softer gold frame
- [x] hard delete with confirm page, linked central payments / barats too (owner choice), audit, balances on read
- [x] finance-reviewer (items 2, 3, 7), full tests, check, makemigrations --check, secrets scan

## 7. Implementation report
1. **Receivable rows** (`branch/cash.py` `_line_cells`, `_posted_lines`, `save_cash_grid`; `templates/branch/cash.html`;
   `static/js/app.js`): under «وجه مانده» each new debt is a table row — name / phone in the row header, one amount box
   per column (`rc_a1`, `rc_a2`, `rc_a3`, aligned by row); under «پرداختی وجه مانده» a row with the customer-debt select
   and one amount per column (`rp_a…`). The row header of each has a small «+» that adds one more row. A column that
   cannot take entries (calculated) posts an empty hidden box; an amount there is refused. Saved entries keep their
   own rows with ✎ (unchanged). The «__covered» rule (with «جمع» live, rc/rp only in «جمع») and «__lines» are kept.
   The old «+ وجه مانده …» drop-down box is gone. Live totals sum the new row boxes per column.
2. **کسر و اضافه** (`branch.services.compute_totals`, owner-override chain in `closing_figures`; JS `updateDayGrid`,
   `updateFormulas`): `over_short = total_register − total_slips`. «صندوق بعد از مرجوعی» and sales are unchanged. Nothing
   is stored, so every past day shows the new figure on read. Help texts (`closing_form.html`, `closing_detail.html`).
3. **Shift table** (`cash.py` `Cell.open`, `CashGrid.open_col`; `views.py` `_show_col`, `_cash_url(col=)`; app.css):
   an editable column without a saved report stays open for direct entry (no ✎ needed); a saved column shows values
   with ✎. The phone's column tab is kept after a save (`show_col` → `?col=`). ناهار + شام = جمع: typing two columns
   shows the third as a hint («خودکار: …») and the server calculates it (T-024 logic unchanged); typing all three is
   refused («فقط دو ستون را وارد کنید…»), nothing saved. T-036 WARN fixed: «✕ حذف» is hidden only when a SAVED
   non-editable column holds an amount.
4. **Category optional** (`finance/views.py` card_save, `finance/cards.py` create_expense, card.html): an empty category
   is allowed; the description falls back to the category, else «هزینه از <کارت>».
5. **Label**: «+ پرداخت به مرکزی» on the cards page (the expense entry area). Logic unchanged.
6. **Warning dates / colour**: the JS date banner shows the date and «امروز» as numbers (۱۴۰۵/۰۹/۲۵); the edit-window
   message uses numeric dates; `.msg--warning`, `.date-banner--warn`, `.day-banner--past` use the brand gold
   (`--gold-100` / `--gold-300`). (The page's own date heading «day-banner» stays written out — it is a heading, not a
   warning; one-line change if wanted.)
7. **Hard delete** (`branch.services.expense_delete_preview`, `hard_delete_expense`; `branch.views.expense_delete`;
   `templates/branch/expense_delete.html`; links: expense list «🗑 حذف», cards page 🗑, owner expense detail): owner or
   the branch's manager (edit window as for edits; another branch = 404). Confirm page lists the expense and the
   linked central payments / barats; on «بله، کامل حذف شود» they are deleted together with the owner review; files
   stay, unlinked. One audit entry `expense.hard_delete` (before = expense + payments + barats + reason). Balances are
   read, so card, branch ↔ central and supplier balances follow at once.
8. **finance-reviewer** (items 2, 3, 7): PASS, no blocker, 6 WARNs. Fixed: W1 a legacy day that already has all three
   reports (T-024) stays editable (the «two of three» rule only stops a NEW third column); W2 the audit snapshot also
   holds the deleted owner review and the unlinked file ids; W4 old formula marked Superseded in DEVELOPER_GUIDE and
   the services docstrings; W5 the label is renamed only on the cards page (the old «منابع» page keeps «پرداخت به
   تأمین‌کننده», since that form also pays the branch's own supplier account); W6 tests added (calculated-column
   refusal, «__covered» with the new rows, legacy three-report day, barat-path audit). Open: W3 (see §9).
9. Tests: new `apps/finance/tests_t037.py` (12). Updated to the new rules (marked T-037 / D-047): `branch/tests.py`
   (9 کسر/اضافه expectations: each difference = the test's مرجوعی), `branch/tests_t028.py` (2, new rc row format),
   `finance/tests_t029.py` (category optional).

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test` | 399 run, 399 passed, 0 failed (after the last code change) |
| `manage.py check` / `makemigrations --check --dry-run` | no issues / no changes |
| finance-reviewer (items 2, 3, 7) | PASS, 6 WARNs — 5 fixed, W3 for the owner (§9) |
| Browser (390px / desktop) | not checked — owner to check |

## 9. Open issues
- Not checked in a real browser (390px / desktop) — owner to check the cash table and the delete page.
- Hard delete is permanent («for now», owner); the audit log keeps the full before-snapshot.
- finance-reviewer W3 (owner decision): a manager can hard-delete ANY past expense of the branch while the pilot rule
  (D-040) keeps the edit window open, also a voided one, together with its central payments / barats — permanent.
  This follows the owner's wording «for now»; if managers should be limited (e.g. to the normal edit window or to
  plain expenses), it is a one-line change.
- finance-reviewer (final review, PASS) WARN: «two of three columns» is refused also for the owner (not a D-040
  warning); this follows D-047(b) «all three typed = refused». If the owner should only get a warning, it is a small
  change (owner decision).
