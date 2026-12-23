# T-077 — Accountant dashboard «حسابدار» (view only) + T-075 write-off display fixes

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/02 (2026-12-23) (prompt in Claude Code) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/02 (2026-12-23) (prompt; also approves both T-076 defaults) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-097 (new); D-093 / T-074 (exit access), D-094 / D-095 / T-075 (write-offs, central supplier debts), D-096 / T-076 |

## 1. Goal (هدف)
(0) T-076 defaults approved; T-075 display: «حذف اختلاف (مالک)» with its direction in words, write-off rows shown apart
from the payment / invoice columns and totals (no balance change). (1) New role «حسابدار» (owner's user form; owner
only). (2) View only everywhere, refused on the server. (3) Sees, with a branch + date selector, the existing pages
and numbers: cash reports, cards and balances, expenses, exits as ONE total «مجموع خروج‌ها», each branch's counterparty
debts, Central's debt to central counterparties, central invoices to branches with status. (4) Everything else closed.

## 2. Acceptance criteria (معیار پذیرش)
- [x] AC0 Write-off line shows «کم‌شدن بدهی ما» / «کم‌شدن طلب ما»; write-off rows in their own cell, not in the payment / invoice column or its total; balances unchanged.
- [x] AC1 Role «حسابدار» in the owner's user form; nobody else can create / change users.
- [x] AC2 No change button on any allowed page; every POST refused (403) on the server; nothing changes.
- [x] AC3 Allowed pages open for all 3 branches + Central with the same numbers as the owner; exits only «مجموع خروج‌ها».
- [x] AC4 Every other page closed (404 / 403): personnel, salaries, goods loans, messages, files, website, users, resets, owner pages, exit pages, suggestions, ✎ editor.
- [x] AC5 Tests; full suite once with `--parallel`; finance-reviewer; `.claude/agents/finance-reviewer.md` rule added.

## 3. Constraints
No server update. Commit / push only to the current feature branch.

## 5. Execution prompt
The owner's prompt «T-077 Accountant dashboard (view only)», 1405/10/02 (2026-12-23).

## 6. Questions for PM / owner
Checked first: WORKLOG / BACKLOG / code have no accountant role — not a duplicate. No question was needed. Built this
way (owner to check):
1. The accountant may still sign out and change ITS OWN password (account security, not business data).
2. «مجموع خروج‌ها» = all exits of that card on that day, «خروج مرکزی» included (one line, no split).
3. The accountant gets the same branch switcher at the top (each branch + «مرکزی»).

## 7. Implementation report
- `accounts`: `Role.ACCOUNTANT`, `User.is_accountant`, `can_view_location` (branches + Central), migration
  `accounts/0006_t077_accountant_role` (choices only); user form role choice; `accounts.middleware.AccountantGuard`
  (`ACCOUNTANT_PAGES`, POST → 403, other pages → 404).
- `finance.services`: `shows_exits_total` / `hidden_exits_total` / `exits_total_label` for the accountant («مجموع خروج‌ها»).
- New app `apps/accountant` (no models): `home` (branch + section + date picker), `central_debts`
  (`parties.services.central_supplier_debts`), `invoices` (CentralInvoice with status); menu + switcher in
  `core.context_processors`; `core.views.home` redirect.
- Templates: cash report without save form / receivable ✎ / «⋯» for the accountant; «پوزهای X» link hidden.
- `parties.services`: `writeoff_direction`, `Account.writeoffs_abs` / `writeoffs_label`, `Ledger.writeoffs`; ledger /
  detail templates.

## 8. Test results
Full suite (`--parallel`): 714 run, 714 passed, 0 failed; `check`: no issues; `makemigrations --check --dry-run`: no
changes (new `accounts/0006`). After the reviewer's 3 small fixes: accountant + parties + accounts tests 123 / 123
passed. New tests `apps/accountant/tests.py` (8): allowed pages without any change form / link, every other page
404 / 403, every POST 403 with nothing changed, exits only «مجموع خروج‌ها» (no note / letter / amount / link), numbers
equal the owner's, owner-only role creation, write-off display. Browser check (phone / desktop) not done.

## 9. Open issues
- finance-reviewer PASS; WARNs fixed (direction rule in one place `Row.writeoff_label`, docstring path, kitchen note in
  `ACCOUNTANT_PAGES`).
- Owner to check the 3 choices in §6.
