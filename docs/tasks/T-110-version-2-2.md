# T-110 — Version 2.2 (owner's prompt: [version-2.2-prompt.md](version-2.2-prompt.md))

(Superseded 1405/10/11 (2027-01-01), T-111 / D-131: the number is 2.1; «2.2» below = this same work, now part of version 2.1, tag `v2.1`.)

Status: review. Decision D-130, history W-168. NOT pushed (owner says when). One commit per part.

| Part | What | State |
|---|---|---|
| A (22, 23) | Goods invoices of a branch: manager, accountant, owner | done |
| B (25) | Missing invoice numbers | done |
| C (24) | Accountant's «بررسی شد», «سؤال دارم», dashboard | done |
| D (26) | Sales analysis | done |
| F (29) | Bags and containers per invoice | done |
| G (30) | Owner's warehouse comparison | done |
| H (28) | 3D display of the sales analysis | done |
| I | Version 2.2, checks, tag | done |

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

## Part D — done
* `salesfiles/report.py`, `sections.py`, `sections_more.py`, `blocks.py`, `plots.py`, `sums.py`, `warehouse/skewers.py`. Migrations
  `salesfiles/0008` (sums), `0009` (fills them for old files). Tests `warehouse/tests_t110d.py`.
* Times on invented data (120 nights x 3 branches x 700 rows, this PC): first view 7 nights 200 ms; a month: every section 50–390 ms,
  slowest «نیاز به نگاه» 387 ms. First view of a whole month (four sections at once) 490–600 ms. Query count does not grow with nights.

Choices made:
1. Without stored sums nine sections missed 400 ms, so small sums per file are stored (allowed in D5).
2. «شب» is compared with the same weekday a week earlier; «ماه» with the same days of the month before.
3. Drinks = codes 300–399, side items = 200–299, everything else = main dish. To be confirmed by the owner.
4. Two big orders are «alike» when each has at most one dish the other has not (counts are not compared).
5. A dish with an inner dish without analysis is listed under «بدون آنالیز» too; its known skewers are counted.
6. Price before = the item's own last night in the 28 nights before the period.
7. The analysis.build of T-093c is removed; its figures are in the sections.

## Part F — done
* `warehouse/packs.py`, `models_packs.py`, `pack_views.py`; page `warehouse:packs`; migration `warehouse/0019` (new empty tables). Tests
  `warehouse/tests_t110f.py`.
* Times, invented data, 77 items, counts 30 nights old: with empty rules as before; with filled rules about 0.17 s more per branch.

Choices made:
1. Containers start only after the owner also saves the skewers of the dishes (the 1s are a suggestion).
2. An item in kg (نایلکس) is written in grams a receipt.
3. Part of a skewer counts as a whole one. «تقسیم بر» is worked out for its own row, each packing by the steps.
4. «از امروز به بعد» can be chosen on the first save too.
5. «پخته و برگشت خورد» of a missing invoice takes no bag or container.
6. The usual range is the lowest and highest earlier difference of that item at that branch.

## Part G — done
* `warehouse/compare.py`, page `warehouse:compare` (part «compare» is on). No migration. Tests `warehouse/tests_t110g.py`.

Choices made:
1. An incomplete item is left out of the bars and counted beside them with its reason; the other items of the branch stay.
2. While an accountant is active and «فاکتورها تا تاریخ …» is not set, a branch is «هنوز نهایی نیست» and has no percentage.
3. An interchangeable group is one line; its «پشت‌چرخی» is waste; its price is the members' prices weighted by their use.
4. «مصرف فروش» only: charcoal (cash report) has no percentage.
5. Bars of shortage and waste are drawn against the largest branch (at least 10 %), the yield against 100 %.

## Finance review of F and G (1405/10/11) — no blocker, 8 warnings
1. An old copy of the container calculation (never reached) removed. 2. The unit of an item used in these rules is locked.
3. «ظرف ریحان / زیتون / ماست / سوپ» is not the kebab's own container; the page names the dishes that are not counted.
4. «این ماه» keeps its complete periods; an incomplete one is left out and marked. 5. D-111 names the exception of the estimated items.
6. WORKLOG gets the other parts at closing. 7. Accepted: nights are read from the first count on, as the sales use already was; the
history and the usual range need them. 8. Test for «تخمینی» on the comparison page.

## Part H — done
* `home/stage.py`, `_stage.html`, `salestage.js`, `home.css`. No migration. Tests `home/tests_t110h.py`. Seen at 390, 820 and 1280 px, with reduced
  motion, without WebGL and without scripts (headless browser on this PC, not a real phone).

Choices made:
1. The list of 30 nights behind a tile is gone; the nights are in the display, each with the way to its cash report.
2. A month of one branch is shown in parts of 10 nights, so that a tower stays wide enough for a finger.
3. The gold ring is hidden when not every night could be compared; the percentage then says «فقط شب‌های کامل».
4. The first look of the week starts on Saturday, as in the sample.

## Part I — done
* Version 2.2 (`src/server/VERSION`). Separate test database with invented data: 30 addresses at 390, 820 and 1280 px as owner, partner, accountant,
  central manager and a branch manager: nothing cut, no text under 16 px. Save, edit and the home display tried in a headless browser; void and
  the other steps by the tests. check_balances 3144 figures (test data) and 3358 (PC dev DB): 0 different; check_links: 0 different.
* Migrations tried on a copy first (forward and back). Times against v2.1 on the same invented data: within a few percent, ceilings not raised.
* Not seen: a real phone, a real PostgreSQL, the server.

## Result
Full suite once (`manage.py test --parallel 8`): 1700 run, 1 skipped, 2 failed. (1) `branch.tests_t072` looked for the replaced 30-night list: test updated, green on its own. (2) `salesfiles.tests_t105 BackupMirrorTests`: Windows on this PC blocks PowerShell scripts; not from this task. check: no issues; makemigrations --check: no changes.
