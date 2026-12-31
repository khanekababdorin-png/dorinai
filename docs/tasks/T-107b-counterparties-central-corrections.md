# T-107b — Soft settlement, prices in the history, returns by weight × price, central manager's pages, define in place

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/10 (2026-12-31) (version 2.1, prompt 2 of 4) |
| Written by | Claude Desktop (PM), 1405/10/10 (2026-12-31) |
| Approved by | Owner (sent the prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-127 (refines D-094, D-095, D-104), T-107a |

## 1. Goal (هدف)
Close a small remainder of our own debt without a payment; see items and prices inside the history; a return calculates its own
total; fewer wrong ways for the central manager; define a counterparty / employee without leaving the form.

## 2. Acceptance criteria (معیار پذیرش)
- [x] Part 5 soft settlement  - [x] Part 6 rows in the history  - [x] Part 7 returns by weight × unit price
- [x] Part 8 central manager's pages, prices side by side  - [x] Part 9 «+ تعریف جدید»
- [x] Finance review (after parts 5, 7, 8) and its fixes

## 7. Implementation report (گزارش اجرا)
- Part 5: `apps/parties/soft.py` on `parties.services.writeoff_entry`; `CounterpartyEntry.soft`; pages soft / soft_list / soft_limit.
- Parts 6–8: `apps/warehouse/returns.py` (`sees_unit_price`, `total`, `supplier_price`, `branch_price`, `history_rows`, `compare`),
  `static/js/goodsreturn.js` (display help; the server calculates), `templates/central/prices.html`.
- Part 9: `apps/parties/quick.py`, `personnel.views.employee_quick`, `static/js/quickdef.js` (one window per kind).
- Migrations (columns only): `parties/0016_t107b_soft_settle`, `parties/0017_t107b_return_unit_price`,
  `central/0015_t107b_return_unit_price`.

Where «+ تعریف جدید» was added:
- Counterparty (owner only, as before): «ثبت خرید», «برگشت به تأمین‌کننده», «فاکتور بدون کالا», «پرداخت به تأمین‌کننده» on a card
  and on the sources page.
- Employee (whoever may record one in that branch: its manager, a partner, the owner): «+ پرسنل» on a card.
- Expense title: free text with suggestions, no list to define. Exit letters and «پوز X»: not added (fixed letters; a «پوز X»
  needs an account of its own).

Choices made (owner was away):
- Soft settlement: a reason is required; an inactive account is refused; after a payment the offer appears only within the
  managers' limit, for the owner too; a soft row is never edited, only voided.
- «فاکتور بدون کالا»: a partner working in the central dashboard is refused like the central manager. While the sales part of the
  warehouse is switched off the plain branch invoice stays, because it is then the only form.
- A chicken item bought in pieces but weighed (or the other way) gives no automatic price; the box stays empty.
- An invoice given without charge is not used as a price for a branch return.
- An old return without a unit price keeps its typed total when it is opened and saved.
- A second-output row in the history shows its weight without a price (its price is inside the row above).

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test --parallel` | 1492 run, OK (2 skipped), 0 failed |
| Django check | `manage.py check` | no issues |
| Migrations | `manage.py makemigrations --check --dry-run` | no changes |
| Secrets scan | staged diffs | clean |
| Manual/UI | phone / tablet / desktop | seen in headless Chrome on a temporary test database: 13 pages at 390 px, 1 at 820, 1 at 1280; NOT seen on a real iPhone / Android |

## 9. Open issues
- Question for the owner (review W1): a branch manager or a partner can still record a plain invoice from the BRANCH's own page
  «حساب با مرکزی» (it counts only after central confirms). The task named only the central manager's pages, so it was not changed.
- Review W2, accepted: a branch user who types quantity 1 in a return sees a total equal to the unit price of their own branch's
  last confirmed invoice (they already see that invoice's quantity and total). No purchase price is exposed.
- Not run on PostgreSQL. After a push, `dorin-update` steps as in BACKLOG §1.
- Test note: `BackupMirrorTests.test_pc_pull…` fails when the suite is started from Git Bash (Windows blocks scripts there); from
  PowerShell it passes. A website test helper now recreates its temporary folder (it depended on the order of modules).

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | done — waiting for owner acceptance |
| Commit(s) | 104cfe6, 79b989d, b645265, 2ea6910, cc4cd86 and the closing commit |
| WORKLOG | W-147 … W-152 |
