# Warehouse «انبار» — architecture

Owner decisions: D-107 (T-091, preview, look only), D-108 (T-092, stage 1), D-110 (T-093a, stage 2 first half) and D-112 (T-093b, stage 2 second half). No recipe, ingredient or real price is
written in this file, in code, tests or logs: the owner enters every price himself on «کالاها و قیمت‌ها».

## 1. Parts

| Part | What | Where | State |
|---|---|---|---|
| Switches | one switch per part | `apps/warehouse/parts.py` `PARTS` | `items`, `sale` ON (T-092); `purchase` ON, `stock` / `count` / `waste` ON for central only (T-093b); others off |
| Access | who opens / who may enter | `apps/warehouse/access.py` (`can_open`, `can_enter`) | one rule, server side, else 404 |
| Items | goods, unit kg / piece, active | `warehouse.Item` | [DONE-REVIEW] T-092 |
| Price versions | price data from an effective date | `warehouse.ItemVersion` | [DONE-REVIEW] T-092 |
| Price rule | selling price, line amounts, rounding | `apps/warehouse/pricing.py` | [DONE-REVIEW] T-092 |
| «شروع رسمی» | owner switch: no typed amount any more | `warehouse.WarehouseSetting` (`services.set_official_start`) | [DONE-REVIEW] T-092, off |
| Sale to a branch | item invoice | `central.CentralInvoice` (origin `items`) + `central.CentralInvoiceLine`; `central.services.save_item_invoice` / `propose_item_change` | [DONE-REVIEW] T-092 |
| Groups, buying unit, «second output», additives | `Item.group` (cold / additive), `buy_unit`, `second_output`; `VersionAdditive` (owner only) | `warehouse.models`, `services.save_item` / `add_version` | [DONE-REVIEW] T-093a |
| Purchase price + additives cost | the ONE calculation for page and stored line | `warehouse.pricing.inputs_for` / `latest_purchase` / `beyond_lock` | [DONE-REVIEW] T-093a |
| «ثبت خرید» (central purchase by item) | `Purchase` (one supplier invoice entry) + `PurchaseLine` + `PurchaseDraft` | `warehouse.purchases`; pages `office:purchases` / `goods_edit` / `goods_void` / `goods_calc`; owner `warehouse:pending` | [DONE-REVIEW] T-093a |
| Stock, count, waste of CENTRAL | read from the records, nothing stored | `apps/warehouse/stock.py`, `stock_views.py`; `StockCount`, `StockWaste`, `StockStart` | [DONE-REVIEW] T-093b |
| Groups (owner) | create / rename / order / off, count method and rhythm per group | `warehouse.ItemGroup`, `groups.py` | [DONE-REVIEW] T-093g |
| Branch stock / count / waste, compare, dishes | preview pages only | `apps/warehouse/views.py` | [PROPOSED] stage 3 |
| Branch stock / count / waste (owner switch per place), dishes, sales use | same engine as central | `stock.py`, `use.py`, `dishes.py`, `PlaceSwitch`, `models_dishes.py` | [DONE-REVIEW] T-094 (compare: still preview) |

## 2. Stages

1. **Stage 1 (T-092)** — items, prices, item invoices. No stock.
2. **Stage 2 (T-093a, T-093b)** — central purchase («خرید کالا») and central stock. Reads the item lines of stage 1.
3. **Stage 3 [PROPOSED]** — branch stock, weekly count, waste, the sales file. Reads the same lines.

Every later stage switches on only its own part in `PARTS`, with its own model, migration, service, POST handler and
the owner's approval of its rules (finance-reviewer for anything with money).

## 3. Rules of stage 1 (D-108)

**Items (owner only, server refuses everyone else).** The owner adds, edits and deactivates items without code. A
change of the price data is never an edit: it is a NEW `ItemVersion` with an effective date (empty = «از ابتدا»).
Empty fields never block saving; an item without enough data has no computed price and the form names the missing
field. The 12 items of the preview were created by migration `warehouse/0002` with the starting data only (pack sizes,
price type); every price, yield, additives cost, overhead and screw is empty.

**Price rule (`pricing.py`, the one place).**

    selling price per ready kg = ((100 × purchase price + additives cost) ÷ ready kg from 100 kg + overhead share)
                                 × (1 + screw ÷ 100)
    piece item: one piece = that price × usual kg of one piece

Money is integer rial. Rounding: computed exactly, rounded once half up to a whole rial for each shown price (per kg;
the piece price from the rounded per-kg price; a pack from the rounded unit price). A line:
kg item = full packs × pack amount + round(price per kg × partial kg); piece item = full packs × pack amount + partial
pieces × piece price. A missing field is never zero.

**Versions and old invoices.** Each invoice line stores the version, pack size and prices it was priced with. A new
version or pack weight changes only LATER invoices; a correction of an existing invoice keeps the version of an item it
already had (new items take the version in force on the invoice date).

**Item invoice «فروش به شعبه».** Central manager (or owner) on the existing branch invoice page (`office:branch`; the
warehouse shortcut opens it), all three branches: item, full packs, one optional partial pack (real kg or pieces),
several items per invoice. The computed amount shows at once. `CentralInvoice` stays THE ONLY record of the debt
(origin `items`); both `computed_amount` and the final `amount` are stored; the debt uses `amount` only
(`central.services.balance` unchanged). Before «شروع رسمی» the central side may type a different final amount (and must
when an item has no price); the owner sees those invoices with the difference (`warehouse:changed`). After «شروع رسمی»
nobody — also not the owner — types or changes only the amount; a mistake is corrected only by item, packs or kg. The old
typed-amount invoice stays for everything that is not a warehouse item.

**Visibility (server side, `central.services.line_rows`).** Branch manager: item, packs, amount per pack, total —
never the price per kg / piece. Central side: also the price per kg / piece and the purchase price — never the screw.
Owner: everything (the screw only on «کالاها و قیمت‌ها»).

**Lines and debt together.** Create, edit, send back + correct, two-side change (`propose_item_change` →
`approve_change`, the proposal stores its lines), void, owner delete / restore (`owner/delete.py`, item invoices) and
bulk clear handle the invoice and its lines in one transaction. Lines have no state of their own: an edit supersedes the
old lines (kept), a void / delete of the invoice removes the lines from every reading. The branch side confirms, asks
for a correction or proposes a void exactly as for any invoice; it does not edit item lines.

**For stages 2 and 3.** Live lines = `CentralInvoiceLine.live()`: current lines of a confirmed, not-void invoice.
Each line has item, version, unit, full packs, partial, pack size, total kg / pieces.

## 4. Rules of stage 2, first half (T-093a, D-110)

**Items.** Every item has a group — «سردخانه» (the 12 starting items) or «افزودنی» — and a buying unit. Only cold items
appear in «فروش به شعبه», branch pages and cold-storage lists. The owner defines additives on «کالاها و قیمت‌ها» (name,
buying unit, starting price); no additive is created by code. A cold item may have a «second output» (another cold
item, one level), set by the owner.

**Additive rows (owner only).** Per price version: additive + amount for 100 kg bought; no price typed — each row uses
the additive's latest purchase price (else its starting price). The sum replaces the typed additives cost; no rows =
the typed cost. A row without any price names the additive on the owner's page only (everyone else: «قیمت افزودنی‌ها»)
and never blocks. Nothing about the rows is sent to anyone but the owner; the log writes «تغییر کرد» only.

**Purchase price** (`pricing.inputs_for`). «ثابت»: the owner's price. «روز» (or no type) and additives: the
quantity-weighted average of the latest purchase day on or before the day, else the owner's starting price; purchases are
read independently of versions. Each branch invoice line stores the purchase price and additives cost it used; a kept
line keeps them on edit; migration `central/0012` copied the version values into existing lines.

**«ثبت خرید».** Central manager (or owner, or a partner on the central pages — same writers as T-075) on «خرید مرکزی»:
supplier (central accounts), date, rows (item / new name, quantity in the buying unit, price). One purchase = ONE
supplier invoice entry through `save_entry` in the same transaction; NO payment. «ثابت» with the owner's price: not
editable; without it: typed + a notice for the owner. A new name counts in the debt and waits for the owner (connect /
define). Packs: ready kg = raw × yield ÷ 100 → full packs + one partial pack (pieces from the usual piece weight); the
correction is kept beside the computed count; no yield = typed or empty. «Second output»: raw kg to the other item,
same raw price, money on the parent row, own yield and packs. The live numbers come from `goods_calc` = the same
`plan()` as the save (never the yield). The owner sees the average real yield from corrected counts with one tap to use
it from a date. The old amount-only form stays, folded.

**25 % lock.** A typed «روز» / additive price more than 25 % away from the latest purchase day (or the starting price) is
refused for the central side: correct it or «فرستادن برای مالک» (`PurchaseDraft`, not in any debt); the owner approves
(recorded then, marked special) or rejects. No earlier price = no check; an edited purchase is left out of its own
comparison.

**Goods and debt together.** Create / edit / void / owner full delete + restore (`owner.delete`) handle the entry and
its rows together (rows have no state of their own). `save_entry`, `void_entry`, the ✎ editor, the T-075 pages, the
owner ledger pages and the counterparty full delete refuse or lead to the purchase page. «شروع رسمی» untouched.

**For T-093b (stock).** Live rows = `PurchaseLine.live()`: item, quantity bought, raw kg to this product, ready kg,
computed and real packs / pieces, date (entry date).

## 5. Rules of stage 2, second half (T-093b, D-112)

Business rules: docs/BUSINESS_RULES.md D-112. How it is built:

* **Moves** (`stock.load`): `PurchaseLine.live()` by entry date (real packs, else computed; the second output is a move of its
  own item); current `CentralInvoiceLine` rows of every not-void invoice, whatever its state; live supplier returns with
  `stock_item`; live `StockWaste`. No table of movements exists, so void / delete / restore need no extra step.
* **Amount** (`Qty`): packs per size + one partial pool. Signs are added first and settled once at the end, so the order of
  the entries never matters; packs are never negative, only the total can be.
* **Base** (`ItemStock._base`): the latest live count after the current start, else the start. Records of the base's own day
  are inside it. A start on a day wins over a count of the same day.
* **`StockCount`**: one live row per item and day (constraint); raw fields as typed (`packs` = `[[size, number | null], …]`,
  `partial`); a second save corrects the row, before / after in the log.
* **`StockStart`**: one current row per item (constraint); a new start supersedes the old one; `batch` groups a start of the
  whole place; undo writes the previous start again (T-089 pattern).
* **Stage 3** (branches): set the switch per place; moves of a branch = confirmed invoice lines in, the sales file out.

## 6. Groups managed by the owner (T-093g, D-114)

Business rules: docs/BUSINESS_RULES.md D-114. How it is built:

* **`ItemGroup`** (code, name, order, on / off, count method, count rhythm). `Item.group` is a link BY CODE (column and
  values unchanged, PROTECT). Codes `cold` («سردخانه») and `additive` («افزودنی‌ها») are the two system groups:
  renamed yes, switched off / deleted never. Every other group is a simple goods group. Migrations `warehouse/0005`
  (table + the two rows, `method` on counts / starts) and `0006` (`ItemVersion.simple`). No other group is created by code.
* **Writers** (owner only): `warehouse/groups.py` `save_group` / `delete_group` (only an empty, non-system group);
  pages «گروه‌ها» `warehouse:groups` / `warehouse:group` (access.OWNER_PAGES → 404 for everyone else).
* **Kinds**: `Item.is_cold` (yield, additives list, second output, packs from the yield), `is_additive` (owner only,
  never sold or stocked), `is_goods` (every group but the additives: sold, stocked, counted at Central).
* **Price rule** (`pricing.price_of`): the SAME formula. A version made in a simple group (`ItemVersion.simple`) reads an
  empty yield as no loss and an empty additives cost as none; a piece item without a usual piece weight is priced per
  piece. The rule sits on the version, so a later group move never re-prices a stored line. A simple item bought per
  pack: purchase price ÷ pack size = price per unit; the owner's price per unit × pack size = price per buying unit
  (also the 25 % lock reference). The buying unit no longer changes once an item has purchases.
* **Moving an item** (`services.check_move`): records untouched; refused with a message when the additives list is in
  force, a second-output link exists, the stock unit would not fit the group's count method, a sold / stocked item
  would go to the additives, or an additive with purchases / in an additives list would become goods.
* **Stock**: `stock.stock_items(group)`; a simple purchase row adds `purchases.count_simple` (quantity in the counting
  unit, or packs × pack size; otherwise typed). Counts of a group with «فقط تعداد» / «فقط وزن» have no pack fields
  (`packs = []`, `partial` = the whole amount); `StockCount.method` keeps the method an old count was typed with.
* **Reminder** (`groups.reminder`): weekly (> 7 days) or the end of the last Jalali month; per group.
* **Group buttons** (`templates/warehouse/_groups.html`): link mode on items / stock / count / waste / start (`?g=`),
  filter mode on «ثبت خرید» and «فروش به شعبه» (`static/js/whgroups.js`; one invoice may hold several groups). The
  choice is remembered in the cookie `wh_g` (a group code only). One usable group = no choice shown.

## 7. Branch stock, dish analysis, sales use (T-094, D-115)

Business rules: docs/BUSINESS_RULES.md D-115. How it is built:

* **Switch** `warehouse.PlaceSwitch` (owner only, `parts.set_place_on`); `parts.PLACE` = on per place; no row: Central on,
  a branch off. Migration `warehouse/0007` (Central + Fatemi on).
* **Branch moves** (`stock.load`): `_sale_moves(ids, branch)` — confirmed lines in, pending `counted=False` («در راه»);
  `_back_moves` — `CentralReturn.stock_item` (branch −, central +); waste; `use.moves` — sales use per item and night
  (kind «use», `soft` when the analysis is incomplete). `ItemStock.nights` (days with a live night file),
  `night_gaps` / `sales_open` (missing nights from `salesfiles.services.START`) make the difference «ناقص».
* **Count extras**: `StockAmount.bain_kg / skewers / skewer_factor / extras`; `qty_of` adds them; `open_fields` treats an
  empty one as «ناقص».
* **Dishes** (`models_dishes.py`, `dishes.py`): Dish (code), DishVersion (effective_from, no_stock, superseded), DishRow
  (item or koobideh size, unit skewer / piece / gram, qty or empty); KoobidehSize / KoobidehVersion / KoobidehRow
  (confidential, log «تغییر کرد»). `Book.on(code, day)` → amounts per item in the item's unit. Starting data:
  migration `warehouse/0008`.
* **Sales files**: the warehouse reads only `night_rows` (quantities) and `codes_seen` (codes / names); third layout
  `Layout.SHORT` (no money, `sepidz.has_money`).
* **Pilot** (`WarehouseSetting.pilot_open`, migration `0009`): `purchases.plan` warns (`PurchaseLine.lock_warned`);
  `services.pilot_version` / `save_item(pilot=True)`; page `warehouse:cm_items`.

## 8. Navigation, dishes, groups, interchangeable items, loads (T-095, D-116)

Business rules: docs/BUSINESS_RULES.md D-116. How it is built:

* **Place switcher** on every warehouse page of one place (`core.context_processors.place_switch`, `navstate.same_page`).
* **Dishes**: `Dish.shown_name / by_hand / hidden`, `DishRow.sub` (unit «پرس»), `dishes.Book.on` reads inner dishes on the
  same day (`_path` stops a loop), `check_loop` on save; `dish_views.py` + `static/js/dish.js` (row editor, searchable
  choice from `json_script`). Migration `warehouse/0010` (schema + the owner's starting values, only where untouched).
* **Additives stocked**: `groups.stock_groups` (the additives group once it has an item), `stock.stock_items` (every group),
  `purchases.plan` counts an additive purchase row (`count_simple`). No deduction by central processing.
* **Interchangeable items**: `models_swap.py` (SwapGroup, SwapMember with `active`, BackWaste), `swap.py`, page
  `warehouse:swaps` (owner). `use.moves` splits a complete group's night use by the shares (`split_nights`);
  `ItemStock.in_swap` → `diff_view` «شمرده شد». Migrations `warehouse/0011`, `0012`.
* **In place**: `quick.py` (`items/quick/`), `{% quickdef %}` (`templatetags/whquick.py`), `static/js/quickdef.js`.
* **Loads**: `CentralInvoice.no_charge` (`central/0014`), `hints.py` (display only) on the central branch page.


## 9. The simple warehouse (T-099, D-118)

Business rules: docs/BUSINESS_RULES.md D-118. How it is built:

* **Menus**: `core.context_processors` (`OWNER_MAIN` + «انبار», the manager's item before «بیشتر», `SHORT_LABELS` for the
  phone); central manager `central.office_views.central_menu` + `office:more`.
* **Homes** (`home_views.py`): owner `owner_home` (`review_rows` = every waiting list, four jobs, «کمتر لازم», T-100 links
  `exit_links`); a place `place_jobs` (each job with its state; central: late-load note from `hints.py`).
* **«موجودی همه‌جا»** `all_stock` (items × places, `stock.load` per switched-on place) and **«کسری و اضافه»** `diffs`
  (latest count day or this Jalali month per place; `stock.diff` / `diff_view`; rial = `finance.goods.unit_price` × the
  difference, owner and partners only). Access: `access.can_open` «all» (owner, partner), «diffs» (not the accountant),
  «settings» (owner; switches, «شروع رسمی», pilot — the forms post to their old views with `back=settings`).
* **Count**: `static/js/countwiz.js` over the same form (one item per page, summary); `stock.open_fields` no longer reads an
  empty bain / skewer box as «ناقص». **Waste**: tiles / chips (`stock_views.WasteForm` reads `reason_pick`, `day_pick`),
  `waste_message` + `stock.inside_count`.
* **Purchase**: `office:purchases` (goods only, supplier chips, `purchases.form_catalog` «last»), `office:purchase_amount`,
  `office:purchase_return` (same saves). `static/js/whsimple.js`: steppers, day chips, waste helpers.
* **Dishes**: `Dish.secret` (5 / 30 / 4), `DishRow.was_skewers`; `dishes.unit_of`, `UNIT_WORD`, `odd_rows`; `dish_views._options`
  (active items + every dish, no ancestors), `parse_rows` (unit check, «c<code>»). Migrations `0013_t099_dish_units` (schema),
  `0014_t099_dish_convert` (data: `grams()`, koobideh dishes, koobideh rows in place; owner-edited dishes left).
