# T-095 — Overnight: navigation, dish analysis, warehouse, charts

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/06 (2026-12-27) — written by the owner directly (overnight prompt, parts A–H) |
| Approved by | Owner, 1405/10/06 (2026-12-27) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8; «شروع رسمی» stays off) |
| Related | D-116 (this task), D-115 / T-094, D-114 / T-093g, D-112 / T-093b, D-110 / T-093a, D-109 / T-092b |

## 1. Goal
The owner's prompt, parts A–H: navigation keeps its place; easy «آنالیز غذاها» / «کوبیده»; every warehouse group in the
analysis, additives stocked; interchangeable items + «پشت‌چرخی»; «+ تعریف جدید» in place; loads and purchases;
statements and charts (display only); look check and cleanup.

## 2. Acceptance criteria
The owner's prompt, parts A–H, «Safety» and the report rules — business rules in docs/BUSINESS_RULES.md D-116.

## 3. What was reused (no duplicate)
* A: the «بازگشت» partial `branch/_back.html` and the scroll / return memory of `static/js/app.js` (T-024, T-064) were
  already there — reused, only «one step back» added. Branch tabs (T-028), owner groups (T-024 / T-067) — fixed at the root.
* B: `warehouse.dishes` (T-094) — the same Book / versions / koobideh; `.suggest` list style (T-0xx autocomplete) for the
  searchable choice; the T-089 chips look for radio buttons.
* C: T-093g groups and `purchases.count_simple` (now also for additives); T-093b stock engine.
* D: T-093b `StockVoidable` for «پشت‌چرخی»; the stock engine for the group report.
* E: `warehouse.services.save_item` (the one writer, pilot path of T-094) behind the small window.
* F: `central.services.save_item_invoice` / `_apply_invoice` (T-092) for «بدون هزینه»; the normal sale form for the
  prefilled late load.
* G: the existing timelines (T-089) and charts (T-085 / T-092b); the site feed already sent clicks per kind — they were
  summed away; now kept.
Duplicates found: none new. (The global `.visually-hidden` rule existed only in `home.css`; now one rule in `app.css`.)

## 4. Choices made (safest option, owner may change)
1. A: a page that belongs to several menu headings keeps the heading the owner came from (remembered in the session);
   a record page switches to the LIST page of the other branch (a record never exists in another branch).
2. A: «بازگشت» uses the browser back only when the previous page is the button's own page; otherwise its link.
3. B: grams are the default unit of every koobideh row; a kg item with a «سیخ از هر کیلو» defaults to skewer, else grams.
4. B: a dish inside a dish uses the unit «پرس» (count or fraction); an inner dish without analysis = the outer «ناقص».
5. B: «کوبیده هنوز پر نشده» collects the dishes incomplete ONLY because of koobideh; a search shows them one by one.
6. B: «سینه مجاز» for code 200 = the item `breast-plain` (renamed «سینه مجاز» in T-094).
7. C: the additives group shows on stock pages only once it has an item; central processing deducts no additive.
8. D: shares count only when every member has one and they add up to 100; otherwise nothing changes. «دور از معمول» =
   more than 10 percentage points. Staff see «شمرده شد» for a group member's count (never a group, a share or a
   per-item shortage).
9. D: «پشت‌چرخی» is voided by its writer or the owner (with a reason); only the owner restores.
10. E: the window offers the owner every switched-on group, the central manager (pilot on) goods groups only.
11. F: «near zero» = at most one pack (one kg / one piece without a pack size); «equal» counts = within 0.1.
12. G: the tables of the three-branch and monthly charts are in million toman with one decimal (header shows the unit).
13. G: the visits chart scrolls sideways on a phone (real-size text, never stretched); oldest day on the right.

## 5. Codes checked against the sales-file names
The dev DB holds no sales file; the names were checked in T-094 against the Sepidz files: 24 / 27 = «قرمه سبزی نیم کیلو /
۱ کیلو», 125 = «چلو جوجه بااستخوان بدون سس», 200 = «سوپ پرسی». All fit. Written only where untouched (no audit entry of
the owner for that dish / factor), from the start; never over a typed value (test).

## 6. Migrations (new)
`central/0014_t095_no_charge`, `warehouse/0010_t095_dishes` (schema + starting values), `warehouse/0011_t095_swap`,
`warehouse/0012_t095_swap_member_active` (after the finance review; a plain new column, applied to the copy and the dev DB).
Rehearsed on a copy of the dev DB, before = the OLD code (git worktree of 9655b0a), after = the new code: branch–central
balances, every main source, every supplier account, invoices per branch / status, prices of every item and central stock:
0 different. Different only (as intended): «سیخ از هر کیلو» 3 → 2.9 (breast-marinated, thigh-boneless) and the dishes that
use them, codes 200 / 24 / 27 / 125 filled, 6 new audit lines. Dev DB backed up to `backups/pre-T095/` and migrated.

## 7. Implementation report
- A `7064749`: `apps/core/navstate.py` (`same_page`, remembered heading), `context_processors` (owner groups, partner /
  accountant switch, `place_switch`), `app.js` one-step back, warehouse place switcher, walking test.
- B `7d2ca9b`: `Dish.shown_name / by_hand / hidden`, `DishRow.sub` (+ unit «پرس»), `dishes.Book.on` recursion,
  `check_loop`, `set_dish_info`, `save_koob_all`, `salesfiles.services.best_names`, new `dish_views.py`, templates,
  `static/js/dish.js`, migration 0010 with the starting values.
- C `465a004`: `groups.stock_groups`, `stock.stock_items` / `_check_item`, stock views, group form, `purchases.plan`.
- D `540aa2c`: `models_swap.py` (SwapGroup, SwapMember, BackWaste), `swap.py`, `swap_views.py`, page `warehouse:swaps`,
  «پشت‌چرخی» on the branch waste page, `use.py` split, `stock.diff_view` («شمرده شد»), migration 0011.
- E `169656e`: `warehouse/quick.py`, `{% quickdef %}`, `static/js/quickdef.js` on dish / koobideh / purchase / sale /
  waste lists.
- F (first half) `6557387`: `CentralInvoice.no_charge` (+ constraint), `save_item_invoice(no_charge=)`, marks on both
  sides; `warehouse/hints.py` + prefilled form with the real day.
- G `216c24b`: `core/templatetags/ledger_merge.py` (POS of one day = one card), charts in million toman, weekday line,
  site visits chart and click stats.
- H: look check (desktop only), global `.visually-hidden`, docs.

## 8. Not done (left untouched, exactly)
- F «ثبت خرید» for branches (lines, total, paid from a branch source or supplier debt, stock + branch price, never central's
  price) — a new money flow (expense or supplier entry + stock + price) that needs its own task with a finance review; the
  rule is written for it in `.claude/agents/finance-reviewer.md` and BACKLOG.
- F missing invoice numbers in a branch's sales file («برای کامل شدن حساب انبار», wrong entry / cooked and returned) —
  needs a new record type and the waste of a returned dish through the analysis; BACKLOG.
- E on money pages (counterparty choice in the cash report / expenses / supplier pages): not done — those lists create
  counterparties with their own access rules (T-075 / D-095); listed in BACKLOG.
- H look check at 390 / 820 px: the browser window could not be resized and the app forbids framing; only 1280+ seen.
  Charts were not seen with data (the dev DB has no complete reports).

## 9. Tests
New: `apps/core/tests_t095_nav.py` (walks menus, tabs, switchers and «بازگشت» for owner, partner, central manager, all
three branch managers, accountant), `apps/core/tests_t095_display.py`, `apps/warehouse/tests_t095_dishes.py`,
`tests_t095_groups.py`, `tests_t095_swap.py`, `tests_t095_quick.py`, `tests_t095_loads.py`. Updated to the owner's new
rules: `tests_t094.test_seed_data` (2.9, codes 200 / 24), `tests_t093g` additives (now stocked).
Full suite: see §9b.

## 9b. Results
Full suite once (--parallel): 1156 run, 1156 passed. `manage.py check`: no issues. `makemigrations --check`: no changes.
finance-reviewer (first pass): 3 BLOCKER — the ✎ editor could set «بدون هزینه» (also by a branch manager on a
branch-recorded invoice); the starting values had no D-entry; group members were hard-deleted — plus WARNs. Fixed:
`no_charge` in the ✎ SKIP list and refused in `check_item_record_edit` (flag change, or flag with an amount); D-116 records
the owner's starting values and the «بدون هزینه» exception to T-092; `SwapMember.active` (migration
`warehouse/0012_t095_swap_member_active`); a group member is judged on the group total only when the shares are complete;
the count hint skips group items; the merged POS card keeps the «تسویه مرکزی» pill and who / when. Tests added for each.
Also changed by the rule: `personnel/tests_t067` (the picker on a «بیشتر» page now opens the same page).

## 9c. Urgent fix after the server update (1405/10/06 (2026-12-27), commit fc66699)
`dorin-update` failed on the server (PostgreSQL) at `migrate`: `warehouse/0010_t095_dishes` writes DishRow rows in
RunPython, then Django creates the index of the new column `sub` in the same transaction → «cannot CREATE INDEX … pending
trigger events» (SQLite does not show it). Fix, owner-approved one time (the guard_files.py lock opened for this one file
and restored right after, nothing of it committed): two lines at the end of `starting_values()` —
`SET CONSTRAINTS ALL IMMEDIATE` on PostgreSQL only. New test `apps/warehouse/tests_migration_postgres.py` (from
warehouse/0010 on, RunPython + schema ops must contain it; 13 older migrations exempt); `tests_t095_dishes` passes a
stand-in schema_editor (it called `starting_values(…, None)`). AGENTS.md §4: data and schema changes in separate
migrations. Not run on a real PostgreSQL here (SQLite only).
Results: warehouse + central 259 run, 259 passed; full suite: see W-118; check: no issues; makemigrations --check: no changes.
finance-reviewer: PASS, no BLOCKER. WARN 1: the test only looks for the text in the module source (a comment would pass)
— a reminder, not proof; real proof = migrate on PostgreSQL before deploy. WARN 2: the test counts any operation other
than RunPython / RunSQL as schema (e.g. SeparateDatabaseAndState) — a possible false alarm later, not money.

## 10. Questions for the owner
1. Code 2 «کباب بره» under sirloin — still to confirm (T-094).
2. Koobideh: fill it (empty, never guessed).
3. Interchangeable groups: define them and their usual shares; link «پشت‌چرخی» to one group.
