# T-092 — Three small fixes, then warehouse stage 1 (items, prices, item invoices; no stock)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/04 (2026-12-25) — written by the owner directly (no PM draft) |
| Approved by | Owner, 1405/10/04 (2026-12-25) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8) |
| Related | D-108 (this task), D-107 (T-091 preview), D-105 (start button, bulk clear), D-106 (owner delete), D-084 (two-side change) |

## 1. Goal
Part A: three fixes (start-balance preview, home debt tile day, check_balances snapshot). Part B: warehouse stage 1 —
owner-only items and prices, «فروش به شعبه» item invoices on the existing branch invoice page, «شروع رسمی». No stock.

## 2. Acceptance criteria (from the owner's request)
A1 preview card only, page at the top, success message visible; preview writes nothing; confirm saves; new balance right
on every screen. A2 tile uses today (10:00 and 16:00), a chosen date wins, `balance()` unchanged. A3 one read-only
snapshot per branch, both values per DIFFERENT line, still reports a real difference, never writes.
B4 owner-only items form (fields, live price, versions with effective date, empty fields allowed, 12 starting items,
no prices in code). B5 central sale (packs + partial, several items, computed amount, typed amount before «شروع رسمی»,
both amounts stored, owner list of changed invoices, «شروع رسمی» owner switch, branch confirms / sends back, price
visibility on the server, old typed invoice kept). B6 lines and debt together on every path; no amount-only change after
«شروع رسمی»; lines ready for stages 2–3. Finish: finance-reviewer, balances before/after on a copy (0 different),
migration rehearsal, docs/architecture/warehouse.md, tests, browser look, version stays 1.8, push to the feature branch.

## 6. Questions for PM / owner
None blocking. Choices made by Claude Code are in §7 «Choices».

## 7. Implementation report

### Reuse check (WORKLOG / BACKLOG)
Reused: T-091 `apps.warehouse` (switches, access, pages), the T-012 / T-066 invoice rules (`_apply_invoice` now shared
by `save_invoice` and `save_item_invoice`; `propose` / `approve_change`; `_close_open_change`), T-089 start button and
bulk clear, T-090 owner delete (`owner/delete.py`, `DeletedRecord`, `hide_deleted`), T-089 timeline / `.sumline`
components. `record_transfer_invoice` (future transfer entry point) left unchanged.

### Part A
1. `templates/owner/start_balance.html`: with a preview ONLY the preview card is rendered (old / new balance, pill
   «هنوز ثبت نشده», «تأیید شروع از این موجودی», «اصلاح»); «اصلاح» posts action `edit`, which re-renders the SAME
   filled form (nothing checked or saved). `data-stay-top` on the page head; `app.js` `restoreReturn` and
   `restoreScroll` never move such a page (top), so the success message after confirm is on screen.
2. `home.services.build`: `debt_day` = the chosen date, else today (Tehran) — the sales keep the 15:00 rule; the tab says
   «تا <today>». `central.services.balance` untouched.
3. `check_balances`: `read_only_snapshot()` per branch (PostgreSQL `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ
   READ ONLY` as the first statement of a real transaction; always rolled back; SQLite: one transaction); every
   DIFFERENT line prints `fast=… slow=…`.

### Part B (see docs/architecture/warehouse.md)
- Models: `warehouse.Item`, `ItemVersion`, `WarehouseSetting`; `central.CentralInvoice.computed_amount` + origin
  `items`; `central.CentralInvoiceLine`; `CentralInvoiceChange.lines_json` / `computed_amount`. Migrations
  `warehouse/0001`, `warehouse/0002` (12 items, starting data only), `central/0011` (new fields / table only).
- Price rule: `warehouse/pricing.py`. Writing: `warehouse/services.py`, `central/services.py` T-092 section.
- Pages: owner «کالاها و قیمت‌ها» (`/warehouse/items/`, item form `/warehouse/items/<id>/`, `/items/new/`, changed
  invoices `/items/changed/`, «شروع رسمی» card); central «فروش به شعبه» on `office:branch` (old typed form folded below
  as «فاکتور بدون کالا (سایر اقلام)»), item edit / proposal on `office:invoice_edit`; lines on `central:invoice_detail`
  and in proposals. `parts.PARTS`: `items`, `sale` ON.

### Choices (small, safest option; owner gave a free hand on design)
1. Rounding: exact Decimal, half up to a whole rial once per shown price (per kg → per piece from the rounded per-kg
   price → pack from the rounded unit price); a line = full packs × pack amount + round(price × partial).
2. Total kg is filled automatically from packs + partial and shown (not typed); corrections are by packs / partial.
3. An edit of an item invoice keeps the price version of an item it already had; a new item takes the version in force
   on the invoice date. The first (starting) version is «از ابتدا» (no date guessed).
4. Each item once per invoice (two rows of the same item are refused — packs are written together).
5. All five price inputs (purchase, yield, additives, overhead, screw) are needed for a price; an empty one is never 0.
   Screw may be negative (> −100 %).
6. The branch does not edit item lines: it confirms, asks for a correction, or proposes a void (as for any invoice). A
   branch «پیشنهاد اصلاح» on an item invoice is refused with a message (added to BACKLOG as a later question).
7. Owner delete (T-090) now also covers ITEM invoices (void + hide + restore, open proposal closed); plain invoices keep
   their own «ابطال». The ✎ editor: item invoices owner only; after «شروع رسمی» the amount never changes there;
   `computed_amount` is never editable.
8. The central side sees the selling price per kg / piece and the purchase price; yield, additives, overhead and screw
   are shown ONLY to the owner on the item page (not in the sale catalog).
9. «شروع رسمی» on needs a confirm tick; the owner can switch it off again (audited).
10. «سهم مرکزی» = rial per ready kg; «هزینهٔ افزودنی‌ها» = rial for 100 kg bought (as the request words them).
11. The sale form uses today's prices for the live total; the server prices by the invoice date (same unless a price
    changed between those days); the saved message shows the server's amount.

### Texts deleted (UI rule)
None.

## 8. Test results
- Related during work: `apps.owner.tests_t092` 10/10; `apps.warehouse` (T-091 tests updated: items + sale now on)
  + `apps.warehouse.tests_t092` 22 → 36 with T-091; `apps.warehouse apps.central apps.owner apps.accountant apps.core`
  194/194.
- `apps.branch.tests.FlowTests.test_02d…` forbade the word «فروش» on the central page (meaning branch sales); it now
  ignores exactly the owner's label «فروش به شعبه».

### 8a. Final run
Full suite `--parallel`: 886 run, 886 passed, 0 failed. `check`: no issues. `makemigrations --check --dry-run`: No
changes detected.

### 8b. finance-reviewer (items 2, 4, 5, 6)
First run: VERDICT BLOCKER — (1) the central manager's own-invoice list and (2) the accountant's invoice list still
showed an owner-deleted item invoice (T-090 rule). Fixed: both lists use `core.deleted.hide_deleted`; the test checks
both. WARNs: JS live price may differ by 1 rial from the server in rare float cases — display only, the saved message
and every stored figure come from the server (kept); partner cannot use the «فروش به شعبه» shortcut tile (on purpose:
partner is view only in the warehouse, T-091; the office page itself is unchanged); approving a proposal whose item was
deactivated later failed — fixed (a stored proposal keeps its items). Everything else OK (formula, versions, one debt
record, amount locked after «شروع رسمی» on every path, lines + debt together, visibility, access, audit).

### 8c. Balances before / after and migration rehearsal (copy of the dev DB in the scratchpad; data/dev untouched)
The copy was first brought to the pre-T-092 state with the pre-T-092 code (commit d58a538: 4 older migrations it
lacked), 75 balances dumped (central balance per branch at 4 dates + ledger running balances, card balances, counterparty
accounts, employees); then `migrate` with the new code (`warehouse/0001`, `central/0011`, `warehouse/0002`), dumped
again: **75 = 75, 0 different**. `check_balances --days 60` on the migrated copy: 1974 figures, 0 different. Reverse
(`central 0010`, `warehouse zero`) and forward again: OK. Note: the dev database itself is 4 migrations behind (T-087 …
T-089) — not touched.

## 9. Browser check
Chrome on a COPY of the dev database in the scratchpad (3 preview users and invented prices only in that copy;
`data/dev/` untouched): central «فروش به شعبه» desktop (live line «۲۱٫۵ کیلو · ۲ بسته × ۲۴٬۲۰۰ · ۵۲٬۰۳۰ ریال», total =
server amount), owner «کالاها و قیمت‌ها» list and item form (live price, «خالی است: …»), branch manager invoice detail
(item, packs, amount per pack, total; no price per kg or purchase price; confirm / send back). The browser window could
NOT be narrowed to 390px and framing is blocked, so the phone width was NOT checked by Claude.

## 10. Next step
Owner: phone + desktop look; enter real prices on «کالاها و قیمت‌ها»; try «فروش به شعبه» with the central manager;
turn on «شروع رسمی» when ready.
