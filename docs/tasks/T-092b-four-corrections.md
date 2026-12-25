# T-092b — Four corrections: combined charts, site visits link, exits window, central debt for branch managers

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/04 (2026-12-25) — written by the owner directly (no PM draft) |
| Approved by | Owner, 1405/10/04 (2026-12-25) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8) |
| Related | D-109 (this task), D-100 (T-085 charts), D-098 (T-081 site feed), D-093 / D-105 (exit access), D-095 (central debts), D-107 (UI rules) |

## 1. Goal
(1) Home charts: amount axis outside the bars, the three branches in one chart for owner / partners, a manager only
their own branch (server side). (2) The site visits chart easy to find (owner). (3) The owner's exits window always lists
A, F, M, O, H. (4) Central's debt to the counterparties the owner ticks, shown to a branch manager where they pay them.
(5) Local preview: back up the dev DB, apply pending migrations.

## 2. Acceptance criteria (from the owner's request)
1 axis numbers in their own column (large amounts, phone + desktop, every chart checked); three fixed colour-blind-safe
colours + legend, same colour per branch everywhere; weekday chart 3 bars per day; monthly chart «فروش / هزینه» switch,
3 bars per month; combined charts owner + partners only; a manager's page never receives other branches' data (test).
2 «آمار بازدید سایت» (sitefeed:page) next to «نظرات مشتریان» in «بیشتر», right active tab on both pages; button
«نمودار بازدید سایت» on the comments page; charts above comments on the full page, dashboard panel order unchanged;
«آمار بازدید از سایت دریافت نشد.» when connected, fetched, statistics missing / invalid; tests.
3 all five people A F M O H with 0; a 0 person opens an empty list; each role keeps its exits access (tests per role).
4 owner-only ticks per branch manager (+ «همه» / «هیچ‌کدام»), default none, saved choice on reopen; debt beside each
ticked counterparty where the manager pays, one simple list; name + debt only; unticked amount never sent; existing
balance calculation, same amount as owner / central; neutral warning when paying more, saving allowed, none for
unticked; tests (default none, ticked / not, direct address, every branch, save + reopen, same amount).
5 backup of the dev DB, pending migrations applied, where the backup is and how to open the app.
No money calculation changed, «شروع رسمی» not turned on, version stays 1.8, no tag, no server update.

## 6. Questions for PM / owner
None blocking. Points for the owner in §9.

## 7. Implementation report

### Reuse check (WORKLOG / BACKLOG)
No part was built before: the charts were per branch (T-085), the site page had no menu item (T-081 / T-090), the
owner's exits rows hid people without exits (T-089), and no branch manager could see any central debt (D-095).

### 1) Charts — `apps/home/charts.py`, `apps/home/services.py`, `templates/home/_charts.html`, `_chart_sheets.html`, `static/css/home.css`
- Cause of the axis bug: the labels were `text-anchor="end"` at x=38 inside a right-to-left page, so they ran to the
  right, into the plot. Now the amount column is on the right, outside the plot, as wide as its longest label
  (`_layout`), labels centred with `text-anchor="middle"` (independent of writing direction). Checked up to 7.5 billion
  rial per day / 5,000,000 million per month (tests + headless Chrome at 390 px and 1280 px).
- Other charts checked: podium and site-feed charts use centred labels or HTML spans — no such fault.
- Owner / partners: ONE chart set (`ChartSet(None, …, "all")`): weekday averages (3 bars per day) and the monthly chart
  as two panels «فروش» / «هزینه» behind one switch, sharing one scale (switching never changes a bar's size). Manager:
  only own branch, weekday chart only (as before); the series are built from `locs` = own branch only.
- Fixed colours `charts.BRANCH_SLOT`: شهرآرا blue `#257de0`, فاطمی orange `#f47230`, شاهین aqua `#00b894` (the
  pre-validated colour-blind-safe set of the dataviz guide; Node was not installed to rerun its validator), legend
  always, table view kept. Text 18 viewBox units ≈ 16 px on a 390 px phone; width capped at 460 px on desktop.
  Labels that would touch go to a second row.

### 2) Site visits — `apps/core/context_processors.py`, `apps/sitefeed/views.py`, `templates/sitefeed/*`
- «بیشتر» group «سایت: نظرات و بازدید»: «نظرات مشتریان» (prefix `sitefeed:comments`) and «آمار بازدید سایت»
  (`sitefeed:page` / `sitefeed:panel`), so each page marks its own tab. Comments page: button «نمودار بازدید سایت».
- `_panel.html` split into `_panel_chart.html` + `_panel_comments.html`; the full page (`full_page`) shows charts first,
  the dashboard panel keeps comments first. Connected + a successful fetch + statistics missing / invalid (or the chart
  failed) → «آمار بازدید از سایت دریافت نشد.». Fetching unchanged.

### 3) Exits window — `apps/finance/services.py`
- Owner: `people` = always `EXIT_PEOPLE` (A, F, M, O, H), 0 when none; the sheet of a 0 person shows «در این ماه خروجی
  ثبت نشده است.». Partners and managers unchanged (no per-person rows; their access as T-074 / T-089).

### 4) Central debt for branch managers
- New field `User.central_debt_accounts` (M2M to central `PartyAccount`, migration `accounts/0007_t092b_central_debt_view`,
  new table only). User form (owner only): ticks of the active central counterparties + «همه» / «هیچ‌کدام» (app.js),
  default none, emptied for any other role; a tick on an account that became inactive is kept on an unrelated save;
  AuditLog snapshot includes the ticks.
- THE ONE rule `parties.services.manager_central_debts(user, location)`: only an active branch manager on their own
  branch, only ticked active accounts; figure = `account(acc, today)` = the same as `central_supplier_debts(today)`.
  Everyone else gets `{}`.
- Shown: «پرداخت به تأمین‌کننده» (cards / sources page) — a large box under the list when «مرکزی» is chosen, from
  `data-debt-text` that the server writes only on ticked options; the cash report — under the name of each «پوز X»
  row on a central account; the simple list — the home window «بدهی به طرف‌حساب‌ها», switch «بدهی مرکزی» (name +
  debt, no statement link, no «خرید مرکزی» link).
- Warning (`central_debt_overpaid`): after a saved central payment / a saved cash report, when central's balance with a
  ticked counterparty is now below zero: «پرداخت به … از بدهی مرکزی بیشتر است؛ اکنون مرکزی … ریال از او طلب دارد.
  ثبت انجام شد…». Also live in the form while typing. Never for an unticked counterparty; never blocks.

### 5) Local preview
- Backup (SQLite backup API, integrity ok): `backups/pre-T092b/dorin-dev-before-T092b.sqlite3` (not in git).
- `manage.py migrate` on `data/dev/dorin-dev.sqlite3` applied 8 migrations: parties 0014, accounts 0007, branch 0030,
  warehouse 0001 / 0002, central 0011, core 0008, personnel 0016.

### Choices (owner gave a free hand on design)
- Per-person exit rows stay owner-only (a partner already sees their own total + the A F M total; a 0 row for others
  would repeat numbers, UI rule 7).
- Debt hints are for branch managers only (the owner's wording); the owner / partners already see central debts on
  their home page.

## 8. Test results
- New `apps/home/tests_t092b.py`: 22 tests (chart geometry incl. very large amounts, fixed colours, combined set vs
  manager's own branch with no other branch data in the HTML; site links, active tabs, refusals, the message, order;
  exits for every role; central debt: default none, form save + reopen, owner only, other roles, ticked / not ticked on
  every branch, same amount as the owner, direct address, overpay warning, inactive tick, cash-report row + warning).
- Full suite: §8a.

### 8a. Final run
908 run (`--parallel`), 908 passed, 0 failed; `check`: no issues; `makemigrations --check --dry-run`: no changes.

### 8b. finance-reviewer (item 4)
PASS with WARNs. Fixed: the paid-rows lookup now uses `counted_q()`; the warning now states the current state (it can
repeat when another row of a report with an over-paid ticked counterparty is saved). Docs: D-109, BUSINESS_RULES,
DEVELOPER_GUIDE (this commit). Noted for the owner: partners get no debt hint (by design, «per branch manager»).

## 9. Browser check / owner points
Headless Chrome, dev DB + invented chart data: owner home charts at 390 px and 1280 px, «بیشتر», comments page, user
form. Not checked on a real iPhone. For the owner: (a) the three colours; (b) partners see no debt hint on payments —
say if they should; (c) the ticks are kept per account, so a NEW central counterparty is not ticked automatically.

## 10. Next step
Owner: look at the pages here (`.\scripts\run_dev.ps1` → http://127.0.0.1:8000), tick counterparties for each branch
manager in «کاربران و آنلاین‌ها». No server update in this task.
