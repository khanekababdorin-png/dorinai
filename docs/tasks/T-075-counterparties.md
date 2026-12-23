# T-075 — Counterparties (طرف‌حساب‌ها): labels, two-box list, no deactivation with an open balance, central purchase invoices

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/02 (2026-12-23) (prompt in Claude Code) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/02 (2026-12-23) (prompt + answer on the duplicate-invoice rule) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-094 (new); D-067 / T-057 (supplier payment side), D-044 (owner delete), D-024 / D-025 (owner-only accounts) |

## 1. Goal (هدف)
All branches + central, manager / owner / partner, phone + desktop, enforced on the server: (1) supplier payment side
lists only that side's counterparties; (2) real-name wording for openings / balances; (3) «طرف‌حساب‌ها» two boxes with
balances, no deactivation with an open balance (owner-only write-off), deactivated hidden; (4) central manager records
purchase invoices (central counterparties only), raising central's debt once.

## 2. Acceptance criteria (معیار پذیرش)
- [x] AC1 Cards «پرداخت به تأمین‌کننده»: «مرکزی» → only central, «شعبه» → only that branch; list changes at once; server refuses a wrong pair (already built in T-057; list now rebuilt on every change so iPhone shows no other side).
- [x] AC2 Labels «فاطمی به [نام] بدهکار است» / «فاطمی از [نام] طلبکار است» (all branches + «مرکزی»); sign / amounts unchanged.
- [x] AC3 Owner list: two boxes, name + labelled balance; details after the name. Branch list: name + balance. Open balance → no deactivation (owner included); owner-only write-off with reason + confirmation as its own entry, then deactivate; deactivated hidden from lists / forms, owner «غیرفعال» list + reactivate; delete rules unchanged.
- [x] AC4 Central dashboard «خرید مرکزی»: supplier (central only) + invoice date + amount; debt + amount once; edit / void with log; similar warning (same supplier + invoice date, within 10 %, «باز هم ثبت شود» / «انصراف», never blocks) also on the owner's form; double click = one record.
- [x] AC5 Tests; full suite once with `--parallel`; finance-reviewer; `.claude/agents/finance-reviewer.md` updated.

## 3. Constraints
No server update. Commit / push only to the current feature branch.

## 5. Execution prompt
The owner's prompt «T-075 Counterparties» (items 1–4) and the owner's answer on duplicates, 1405/10/02 (2026-12-23).

## 6. Questions for PM / owner
Checked first: item 1 was already built in T-057 (D-067). The question about it was not answered; only a small robustness fix
was made (list rebuilt; server rule unchanged). Owner answer on duplicates (1405/10/02): no invoice number field; same
central supplier + same invoice date + amount equal or within 10 % → warning only with «باز هم ثبت شود» / «انصراف»;
double click once; same warning on the owner's central purchase form.
Owner answers 1405/10/02 (2026-12-23) (D-095): (1) yes — built: debts list on «خرید مرکزی», view only, same as the
owner dashboard; (2) no cap; confirmation shows the amount large in toman + direction + name — built; (3) both
decisions below approved; no opening → «اول مبلغ افتتاحیه را ثبت کنید (صفر هم مجاز است)» — built.
Questions as asked (kept):
1. Should the central manager also see the total debt to each central supplier (read only)?
2. A cap for the owner's write-off?
3. Chosen without asking (owner may change): the central manager edits / voids only invoices the central side recorded
   (owner-recorded ones only the owner), within the central edit window; an account with records but no opening
   («مانده معلوم نیست») cannot be deactivated or written off until an opening is recorded.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- **Model** `parties.CounterpartyEntry.Kind` + `writeoff_down` / `writeoff_up` (SIGN −1 / +1), migration
  `parties/0013_t075_writeoff_kinds` (choices only, no data change). `PartyAccount.side_name` / `direction_label` /
  `direction_choices`, `CounterpartyOpening.direction_label` (display only).
- **Services** (`parties/services.py`): `account()` adds `writeoffs`; `balance_label(value, acc)`; `Account.balance_abs`
  / `balance_short`; `open_balance_problem`, `_check_can_deactivate` in `set_active` / `set_account_active`;
  `write_off`, `write_off_and_deactivate` (owner only, audited `counterparty_entry.writeoff`); `save_entry`: write-off
  kinds refused, client_token dedupe, central accounts via `_check_central_write` / `can_write_central_purchase`;
  `void_entry` same; `similar_purchases`, `similar_purchase_message`, `already_saved`, `central_purchase_accounts`,
  `central_purchases`. Ledger rows: write-offs neither payment nor invoice in the sums.
- **Views / templates**: owner list two boxes (`parties/list.html`, `_bal.html`), branch list balances, inactive only for
  the owner, owner balances page active only; write-off page (`parties/writeoff.html`) from every deactivate button
  when a balance is open; opening labels in `detail.html`, `ledger.html`, `delete.html`, `OpeningForm(acc=…)`; owner
  entry page with the similar warning + client_token (`finance/owner_form.html` renders hidden fields hidden);
  central office «خرید مرکزی» tab + pages (`office_views.purchases` / `purchase_edit` / `purchase_void`,
  `central/purchases.html`, `purchase_form.html`, URLs before `<code>/`). `app.js` `filterPayParty` rebuilds the list.
  CSS block T-075.
- Docs: D-094 (WORKLOG, BUSINESS_RULES), DEVELOPER_GUIDE, BACKLOG, finance-reviewer rules.

## 8. Test results
Full suite `manage.py test apps --parallel` after the D-095 answers: 693 run, 693 passed, 0 failed (before: 692 / 692).
New test for answer 1: the central manager's debt list is identical to the owner dashboard's, has no change buttons,
branch managers get 404. `check`: no issues.
`makemigrations --check --dry-run`: no changes (new parties/0013 included). New `parties/tests_t075.py` 16 tests.
Updated to D-094: `parties/tests.py` (balance label with names), `parties/tests_t014.py` (central manager may record
central purchases; branch manager still refused). finance-reviewer: PASS; its WARNs fixed (token lookup after the
access checks + same user, write-off line in the summaries, delete preview lists write-offs and keeps them in the
audit snapshot, inactive accounts with a balance shown with it in «غیرفعال», tests: write-off moves no money, void owner only).
Not done: browser check on phone / desktop.

## 9. Open issues / next step
Owner: phone + desktop check (BACKLOG T-075). (§6 answered, D-095.)
finance-reviewer (second run, after D-095): PASS. WARN, display only, not fixed: (1) the «حذف اختلاف (مالک)» line in
`ledger.html` / `detail.html` shows a signed figure without a direction word; (2) write-off rows sit in the
«پرداخت» / «فاکتور» columns of the ledger while the column totals leave them out (the balance is correct). Browser check not done by Claude Code.
