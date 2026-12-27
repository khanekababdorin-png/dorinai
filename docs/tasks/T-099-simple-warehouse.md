# T-099 — The simple warehouse (step 2: the real pages after the approved sample)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/07 (2026-12-28) — written by the owner directly (overnight prompt, parts A–C); step 1 (survey + clickable sample `docs/design/warehouse-v2-sample.html`) was approved by the owner |
| Approved by | Owner, 1405/10/07 (2026-12-28) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8; no server update) |
| Related | D-118 (this task), D-117 / T-100, D-116 / T-095, D-115 / T-094, D-114 / T-093g, D-112 / T-093b |

## 1. Goal
Build the real warehouse pages after the approved sample: simple flows (A), the dish analysis made simple with gram /
count units and koobideh as three dishes (B), with the checks of C. Owner: «B is the most important for me».

## 2. Acceptance criteria
The owner's prompt, parts A–C and the report rules — business rules in docs/BUSINESS_RULES.md D-118. Acceptance tests of
B: `apps/warehouse/tests_t099_dishes.py` (mix dish, koobideh change flows into the mix, a dish never contains itself).

## 3. Already built? (WORKLOG / BACKLOG checked first)
Reused, not rebuilt: T-094 / T-095 dish engine (`dishes.Book`, versions, dish inside dish, `check_loop`, «+ تعریف جدید»
`quick.py` / `quickdef.js`, searchable choice `dish.js`), T-093b stock engine, T-093g groups, T-095 «پشت‌چرخی»,
interchangeable items and late-load hints (`hints.py`), T-075 / T-088 purchase and return saves, T-100 goods exits and
share pages (only linked from the warehouse). Nothing of T-094 / T-095 / T-100 was built twice.

## 4. Choices made (safest option, owner may change)
1. Menus: «انبار» once in the main bar for the owner, branch managers, central manager and accountant; the partner keeps it
   in the top switcher (once). Phone: shorter words in the bar («خانه»، «صندوق»، «شعب»، «مرکزی») so every menu is one row.
   Central manager: «شعبه‌ها، خرید، انبار، بیشتر»; «پرسنل مرکزی» and «قرض کالا» moved to the new «بیشتر» page.
2. Count: one item per page in the browser over the SAME form (without JavaScript the long form still works). A touched
   item's empty boxes become ۰ when moving on; an untouched item stays «شمرده نشد» (not saved). The difference with the
   system is shown only in the summary.
3. Empty bain-marie / skewer box = «نداریم» now also on the server (`stock.open_fields`); the pack / partial boxes keep the
   old rule (the page fills them for a touched item).
4. Waste of a counted day: the rule was already right (inside the count); only the message changed (`waste_message`).
5. Waste: item tiles, reason chips (typed text wins), «امروز / دیروز / روز دیگر». «پشت‌چرخی» = a tile on the same page.
6. Purchase: three pages — «خرید کالا» (goods), «فاکتور بدون کالا», «برگشت به تأمین‌کننده» — the SAME saves as before.
   The central waste page's «برگشت» opens the one return page (its old POST path still works).
   Supplier as one-tap chips (most used in 60 days first); the last purchase price is prefilled (the central side's own
   prices; never yield or additives); a typed price is never replaced.
7. Item invoice: the branch with one tap (branch tabs for the central manager / partner), + / − beside «بستهٔ کامل»,
   «امروز / دیروز / پریروز» for a late load. The late-load hint is also on the central warehouse home.
8. Owner home: «برای بررسی شما» (every waiting list, only those with something waiting), four jobs, «کمتر لازم».
   «مقایسهٔ شعبه‌ها» (never built) → «کسری و اضافه». Place switches, «شروع رسمی» and «دسترسی باز پایلوت» → «تنظیمات انبار».
9. «موجودی همه‌جا»: owner and partners (the accountant keeps its own stock pages; AccountantGuard list unchanged).
   «کسری و اضافه»: everyone of the warehouse for their own places, NOT the accountant; rial value (= the central-to-branch
   price of that day, `finance.goods.unit_price`) for the owner and partners only; an item without a price = «بدون قیمت».
10. Dish list: every active item of every group + every dish (also without analysis; not itself, not a dish that contains
   it). Implausible: under 5 g or over 5000 g, more than 30 of a counted thing → «بله، درست است».
11. Conversion: only LIVE rows (superseded versions are history and stay as typed). The typed skewer count is kept in
   `DishRow.was_skewers` and shown beside an empty row. «Edited» = any version created by a user or an audit entry of the
   owner for that dish.
12. Koobideh dishes: a dish the owner saved himself keeps its old «سیخ کوبیده» row (it still reads the old koobideh rows);
   when the owner opens and saves it, the row becomes the koobideh dish with the same count.
13. Not done: merging «کالا و قیمت خرید» (central manager, pilot) into «کالاها و قیمت‌ها» — it changes who sees which price
   field (access), left for an owner decision (BACKLOG).

## 5. Converted and skipped dishes (dev DB, 1405/10/07)
* Skewer → grams (37 rows, 37 dishes, none without a factor): codes 1 2 3 7 8 9 10 11 12 13 14 15 16 17 35 36 100 101
  102 103 107 108 109 110 112 113 114 115 116 117 401 403 407 501 502 513 515.
* «سیخ کوبیده» → koobideh dish, same count (12 dishes): 100, 105 (×2), 106, 107, 108, 401, 402 (×2), 405, 407, 500 → dish 5;
  104, 400 → dish 4. Dishes 5 / 30 / 4 marked confidential; their old starting row replaced (koobideh was still empty, so
  they are «بدون آنالیز» now and nothing is deducted — before: «ناقص», nothing deducted).
* Skipped (owner-edited): none in the dev DB. On the server the same migration lists nothing by itself; any dish the owner
  saved there keeps its row (choice 12).

## 6. Migrations (new)
`warehouse/0013_t099_dish_units` (schema: `Dish.secret`, `DishRow.was_skewers`, unit labels) and
`warehouse/0014_t099_dish_convert` (DATA only, RunPython). Separate (PostgreSQL rule); no committed migration edited.
Dev DB backed up to `backups/pre-T099/` and migrated (also the three T-100 migrations it was missing).

## 7. Implementation report
- B: `models_dishes.py` (secret, was_skewers, units), `dishes.py` (`unit_of`, `UNIT_WORD`, `odd_rows`, secret log, sales-file
  dishes made on save, empty koobideh dish = «کوبیده هنوز پر نشده»), `dish_views.py` (`_options`, `_ancestors`,
  `parse_rows` unit check, `_row_values` notes, «کوبیده» filter, koobideh page → list), templates `_dish_rows.html`,
  `dish.html`, `dishes.html`, `static/js/dish.js`.
- A: `core/context_processors.py` (OWNER_MAIN + «انبار», manager item, `SHORT_LABELS`), `central/office_views.py`
  (`central_menu`, `more`, `purchase_amount`, `purchase_return`, supplier order, day chips), `warehouse/home_views.py`
  (owner home, place jobs, all stock, diffs, settings, T-100 links), `warehouse/access.py` (all / diffs / settings),
  `stock.py` (`open_fields`, `inside_count`), `stock_views.py` (`waste_message`, waste chips), `purchases.form_catalog`
  (last price), templates (hub, place, places, all_stock, diffs, settings, _jobs, central_waste, central_count,
  _count_fields, purchases, purchase_amount, purchase_return, more, _goods_form, _sale_form, office_branch), JS
  `countwiz.js`, `whsimple.js`, `purchase.js`; CSS in the T-099 block of `app.css`.
- `/task-close` (`.claude/skills/task-close/SKILL.md`): no second full test run when the full suite already passed on the
  same code.

## 8. Taps and fields (real pages, counted from the pages)
| Role · job | Before (step 1) | Now |
|---|---|---|
| Branch · count | 4 taps to the page, 38 boxes on one long page, 11 «خالی = ۰» buttons | 2 taps (انبار → شمارش); one item per page: + / − and usually 1 box; «نداریم» one tap; summary before saving |
| Branch · waste | 3 taps + 4 boxes (reason typed) | 2 taps + item tile + 1 box + reason tap; «پشت‌چرخی» a tile on the same page |
| Branch · receive a load | 2 taps, inside the money page | 2 taps from «انبار» («بار رسیده از مرکزی» with the number waiting) to the same confirm page |
| Branch · stock | 3 taps | 2 taps (انبار → موجودی) |
| Central · purchase | one page, 4 forms, 44 boxes; 6 boxes for 2 items | «خرید کالا»: supplier 1 tap, 2 boxes for 2 items (price prefilled); the two other forms are their own pages |
| Central · item invoice | 21-box page, 4–6 boxes | branch 1 tap, packs + / −, day 1 tap |
| Central · count | 2 taps, 24 boxes | as the branch (one item per page) |
| Central · return to supplier | in two places, 7 boxes | ONE page; amount and stock item as before |
| Central · late load | calendar | «دیروز / پریروز» 1 tap; hint with «ثبت بار» on the warehouse home |
| Owner · stock of all places | 4 taps per place | 2 taps, one table |
| Owner · shortage / surplus | no page | 2 taps, red / green, rial value |
| Owner · waiting items | two pages | one box on top of «انبار» |
| Owner · dish row | item + unit + amount | one choice + amount, unit shown |
| Phone menu (390 px) | «انبار» under «بیشتر»; central 7 items | «انبار» in the bar for every role; central 4 items; one row |

## 9. Checks
- Rehearsal on a copy of the dev DB, before = OLD code (git worktree of 14ffcb1), after = NEW code + 0013 / 0014
  (`backups/t099-rehearsal/`, `compare.py`, tolerance 0.001 for dish amounts): 319 lines — table counts, every
  branch ↔ central balance, every source, every supplier account, stock of every item at every switched-on place on three
  days, every dish's use. Different only: dishes 5 / 30 / 4 «ناقص» → «بدون آنالیز» (koobideh empty; nothing deducted in
  both). The dev data hold no money figures and almost no stock records; the conversion is also proven by tests
  (`test_skewers_become_grams_with_the_same_stock`, `test_every_converted_row_keeps_its_stock_within_a_gram`).
- Look check (headless Edge): 40 pages (owner, central manager, Fatemi manager, partner, accountant; warehouse pages,
  purchase pages, T-100 «خروج کالا» / «سهم خروج‌ها») rendered from a COPY with invented users / counts, measured at 390 and
  820 px (inside frames — the Edge window cannot be narrower than about 500 px) and 1280 px: no page wider than the
  screen, no text under 16 px, every main menu one row. Fixed after looking: day buttons 13 px → 16 px, the count's pack
  box squeezed on a phone, «کالای قبلی» on the first item, a stray «به‌زودی» label, the double «پشت‌چرخی». The partner
  switcher was 14 px too wide only with a desktop scrollbar (tightened). Real iPhone / Safari: not checked.
- Tests, check, makemigrations and the finance review: §9b.

## 9b. Results
Full suite (--parallel): **1216 run, 1216 passed, 0 failed**; `check`: no issues; `makemigrations --check --dry-run`: no
changes. Three earlier full runs stopped at the first failure (the parallel runner on Python 3.15 cannot report a failure)
— old tests that encoded the 5-item manager menu, the T-091 hub tiles and the old central «برگشت» form; they were updated
to D-118 and every app was then run serially once (492 + 724 tests, all OK after the fixes) before the final run.
New tests: `tests_t099_dishes.py` (11), `tests_t099_pages.py` (11), `tests_t099_flow.py` (9).
finance-reviewer: PASS, no BLOCKER. WARNs fixed: the migration decided «koobideh» from a stale object (could have written
a koobideh dish's converted row to the log; none in the dev DB) → decided from the codes / database; the purchase page
processed the amount-only / return POST twice → delegated at once; a dish made from a sales-file code now has its own log
line; a test that a branch manager never gets another place or rial on «کسری و اضافه». Left as WARN: the rial total of
«کسری و اضافه» is summed in `home_views.diffs` (display only, priced items only) — to move into a service later; the last
purchase price is prefilled in the editable price box (owner's choice «prefilled»; a «ثابت» price stays read-only, the
25 % lock unchanged).

## 10. Questions for the owner
1. Merge «کالا و قیمت خرید» (central manager, pilot) into «کالاها و قیمت‌ها»? (not done: it changes who sees which field)
2. Should the accountant also see «موجودی همه‌جا» / «کسری و اضافه»? (now: no)
3. Rial value of a shortage at Central: now the central-to-branch price of that day (same as goods exits). Purchase price
   instead?
