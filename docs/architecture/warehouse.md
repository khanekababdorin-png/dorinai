# Warehouse «انبار» — architecture

Owner decisions: D-107 (T-091, preview, look only) and D-108 (T-092, stage 1). No recipe, ingredient or real price is
written in this file, in code, tests or logs: the owner enters every price himself on «کالاها و قیمت‌ها».

## 1. Parts

| Part | What | Where | State |
|---|---|---|---|
| Switches | one switch per part | `apps/warehouse/parts.py` `PARTS` | `items`, `sale` ON (T-092); others off |
| Access | who opens / who may enter | `apps/warehouse/access.py` (`can_open`, `can_enter`) | one rule, server side, else 404 |
| Items | goods, unit kg / piece, active | `warehouse.Item` | [DONE-REVIEW] T-092 |
| Price versions | price data from an effective date | `warehouse.ItemVersion` | [DONE-REVIEW] T-092 |
| Price rule | selling price, line amounts, rounding | `apps/warehouse/pricing.py` | [DONE-REVIEW] T-092 |
| «شروع رسمی» | owner switch: no typed amount any more | `warehouse.WarehouseSetting` (`services.set_official_start`) | [DONE-REVIEW] T-092, off |
| Sale to a branch | item invoice | `central.CentralInvoice` (origin `items`) + `central.CentralInvoiceLine`; `central.services.save_item_invoice` / `propose_item_change` | [DONE-REVIEW] T-092 |
| Stock, count, waste, compare, dishes, purchase | preview pages only | `apps/warehouse/views.py` | [PROPOSED] stages 2–3 |

## 2. Stages

1. **Stage 1 (T-092)** — items, prices, item invoices. No stock.
2. **Stage 2 [PROPOSED]** — central purchase («خرید کالا») and central stock. Reads the item lines of stage 1.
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
