# T-110 — Version 2.2 (owner's prompt: [version-2.2-prompt.md](version-2.2-prompt.md))

Status: in progress. Decision D-130, history W-168. NOT pushed (owner says when). One commit per part.

| Part | What | State |
|---|---|---|
| A (22, 23) | Goods invoices of a branch: manager, accountant, owner | done |
| B (25) | Missing invoice numbers | done |
| C (24) | Accountant's «بررسی شد», «سؤال دارم», dashboard | done |
| D (26) | Sales analysis | next |
| F (29) | Bags and containers per invoice | open |
| G (30) | Owner's warehouse comparison | open |
| H (28) | 3D display of the sales analysis | open |
| I | Version 2.2, checks, tag | open |

## Part A — done
* Rules: `warehouse/bought.py` (one place). Pages: `warehouse/bought_views.py`, address `/warehouse/<branch>/invoices/`. Records:
  `BranchInvoice`, `BranchInvoiceLine`, `BranchInvoiceSetting` (migration `warehouse/0018`, new empty tables only).
* Tests: `warehouse/tests_t110.py`.

Choices made (safest option, for the owner's report):
1. Both may record at the start, in every branch (owner switch per branch). It changes new entries only.
2. No future date for anybody. Cold storage and additives are not offered: central buys those.
3. A supplier that has only a central account is refused here (its goods come through central).
4. The supplier of an invoice whose money is recorded cannot be changed: void and record again.
5. The accountant cannot void an invoice whose money the manager confirmed; the manager first taps «برگشت پول».
6. «شرح» of the made expense is the supplier's name only, so «جمع هر هزینه» keeps one title per supplier.
7. An expense may cover several invoices up to its amount; the first linked one may differ and the difference is shown.
8. The date «کامل تا تاریخ» only drives the label «هنوز نهایی نیست»; no figure reads it.
9. A counterparty with a goods invoice (also a voided one) cannot be deleted completely, only made inactive.

## Part B — done
* Rules `salesfiles/gaps.py`; page «برای کامل شدن حساب انبار» (`sales:gaps`), owner page `sales:gaps_owner`; line in the sales box of
  «گزارش صندوق». Records `GapAnswer`, `GapDish` (migration `salesfiles/0007`, new empty tables). Tests `warehouse/tests_t110b.py`.

Choices made:
1. The cooked dish joins that night's one total «مصرف فروش»; a row of its own would show the recipe to the manager.
2. The manager answers inside the usual edit window. Partners do not see this line.
3. After a file gets another date, its answers go with it. An answer counts for one file only.
4. Up to three dishes per number; more than 20 of one dish asks once before saving.

## Part C — done
* `accountant/checks.py`, `questions.py`, views, tags; records `Check`, `Question` (migration `accountant/0001`, new empty tables). The
  old chooser is «دیدن حساب‌ها» (`accountant:browse`). Tests `accountant/tests_t110.py`.

Choices made:
1. A changed exit is one line without a figure: the difference of two totals would be one exit's amount.
2. The dashboard compares the last 92 days; an older day is compared when it is opened.
3. A day waits for checking when it has a cash report or an expense and one of its three sections has no mark. Today is not counted.
4. A question about a central invoice goes to the central manager, unless the branch recorded that invoice.
5. No active manager for the record: the question goes to the owner.
6. The weekly comparison of supplier balances is shown on Saturdays.

## Finance review of A–C (1405/10/11) — 2 blockers, 7 warnings, all fixed
1. A waiting invoice gets its money only after the number is checked again; «unpaid» also warns about a similar typed entry.
2. A typed INVOICE entry of a branch account takes the branch lock first (PostgreSQL: two people at the same moment).
3. A linked entry turned into a payment is no money of the invoice any more: the invoice waits again.
4. «پرداخت شد» says when the supplier's account already has the same payment.
5. Card marks read a day before the card's start directly, as the card page does.
6. The unit of an item bought with a branch invoice is locked. 7. Tile and list of the dashboard use one condition.
8. A corrected invoice number waits for the manager too. 9. Restore locks the branch first.
