# T-107d — Warnings stage 2, full check, version 2.1

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/11 (2027-01-01) |
| Written by | Claude Desktop (PM) |
| Approved by | Owner (sent the prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | T-104, T-107a, T-107b, T-107c, T-109; decision D-129 |

## 1. Goal (هدف)
Every form warns before a likely mistake is saved, «کل فیش» and the sales file are held equal, two leftovers are closed, and the
whole app is checked once as version 2.1.

## 2. Acceptance criteria (معیار پذیرش)
- [x] Part 1 warnings (a money, b definitions, c entries)  - [x] Part 2 «کل فیش» and the file  - [x] Part 3 leftovers
- [x] Part 4 full check  - [x] Part 5 cleanup  - [x] Part 6 version 2.1  - [x] Tests, finance review

## 7. Implementation report (گزارش اجرا)
Warnings and limits: DEVELOPER_GUIDE §13. Rules: BUSINESS_RULES D-129.

Checked with invented data on a separate database:
- Every linked page: owner 1201, partner 796, accountant 188, central manager 64, branch managers 153 / 140 / 129: no error, no dead link.
- Widths 390, 820, 1280 px by script for all roles: no cut or overlapping text; pictures of the T-104 to T-109 pages looked at by eye.
- Live update in all three branches: expense, staff payment, cash, supplier and central invoice, goods return, sales file,
  purchase, goods exit; after voiding all balances were back. Soft settlement and changing the amount / card of a staff
  payment: only by the automatic tests.
- `check_balances`: 1548 figures, 0 different; `check_links`: 0 different.
Fixed: the packs number in «فروش به شعبه» was squeezed on a phone.
Removed: `dayselect.forget`, `finance.expense_balance_warning`, `finance.source_balance_warning`, `parties.update_barat`,
`pricing.starting_price`, `SourceExit.is_central_expense`, and styles nothing used.

Choices made for the owner:
1. The cash report warns only for the columns that changed.
2. The computed stock is shown in a count warning only to the owner; others get the sentence without the figure.
3. Similar name = only nearly equal names.
4. The same item twice in a dish or purchase stays a block, as before.
5. Start pages and the salary correction keep their own preview; no second window.
6. One shift typed: the file counts once the day is complete; before that the shift's own figure is shown as incomplete.
7. The button on two typed shifts removes both typed figures (kept in the history) so the file counts; on the whole day it writes
   the file's figure.
8. The «کل فیش» warning also stands on the home page and is also shown to the partners, who act for every branch.
9. An expense's title = its description, else its category; search finds both.

## 8. Tests (نتیجه تست)
Full suite once (`manage.py test --parallel 8`): 1601 run, OK (2 skipped); check: no issues; makemigrations --check: no changes.

## 9. Open issues (موارد باز)
- Not run on PostgreSQL (none on this PC); not seen on a real iPhone or Android phone.
- The preview of the public website has 15 px text (the site's own design, not changed).
- Finance review (once, parts 1–3): 2 BLOCKER, 1 WARN, 2 NOTE; all five fixed with tests: figures and recipes readable in the
  history, only the first accepted warning logged, charcoal saved after the window, the button with a missing stored value.
