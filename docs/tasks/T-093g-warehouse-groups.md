# T-093g — Warehouse groups, managed by the owner

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/05 (2026-12-26) — written by the owner directly |
| Approved by | Owner, 1405/10/05 (2026-12-26) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8) |
| Related | D-114 (this task), D-110 / T-093a (groups, additives), D-112 / T-093b (central stock), D-108 / T-092 |

## 1. Goal
The owner manages the warehouse groups himself (create, rename, order, switch off, count method and rhythm), chooses
or creates the group first in the item form, and every warehouse page with items shows the groups first. New groups
are stocked and counted at Central like cold storage. No money rule invented; «شروع رسمی» untouched.

## 2. Acceptance criteria
The owner's prompt, items 1–4 and «Finish» — rules in docs/BUSINESS_RULES.md D-114.

## 3. Why the owner could not choose or create a group (found first)
The groups were a fixed list written in the code (`Item.Group`: سردخانه / افزودنی), and the item form had NO group field:
an item took the group of the list it was opened from («+ کالای تازه» = سردخانه, «+ افزودنی تازه» = افزودنی).

## 4. What was reused
T-093a: groups / additives / buying unit, `pricing` (one formula), `purchases.plan` (one calculation for page and save),
one purchase = one `save_entry`. T-093b: `stock.load` and everything after it, counts / waste / start / delete-restore —
new groups use the same code (only the item filter and the count method were added).

## 5. Implementation report
* Model `ItemGroup`; `Item.group` = link by code (column and values unchanged). `StockCount/StockStart.method`.
  `ItemVersion.simple` (the price rule stays on the version — finance review).
* `groups.py` (owner writers, reminder per rhythm, remembered choice: cookie `wh_g`, a group code only).
* Pages «گروه‌ها» / one group (owner only); tile on the owner's «انبار» and a button on «کالاها و قیمت‌ها».
* Item form: group first (big), «+ گروه تازه» created in the same transaction (an error keeps everything typed and
  creates no group); fields per group kind; the server ignores the fields a group does not use.
* `check_move`: stops a move with a message when it would be meaningless (additives list in force, second output link,
  unit vs count method with records, sold / stocked → additives, additive with purchases / in a list → goods).
* Price: same formula; simple-rule versions read an empty yield / additives as no effect; per piece without piece
  weight; a pack bought → price per unit = pack price ÷ pack size; owner's «ثابت» per unit × pack size for purchases and
  for the 25 % lock. Buying unit fixed once purchases exist.
* Stock: simple purchase rows (`count_simple`); count per group (form posts `?g=`), single field for number / weight.
* Group buttons: link mode (items, stock, count, waste, start) and filter mode (purchase, sale — options rebuilt, an item
  already chosen stays; one invoice with several groups).

### Choices taken by Claude Code (safest option)
1. Group codes `g3`, `g4` … for new groups; names unique.
2. «فقط تعداد» fixes the unit to pieces, «فقط وزن» to kg; a method change is refused while the group has an item of the
   other unit.
3. Month-end reminder: late when the end of the last Jalali month has passed without a count on or after it.
4. The first visit of a page with several groups shows only the buttons; purchase / sale forms show every item until a
   group is tapped («همه» button).
5. Simple item bought per pack: unit price = pack price ÷ pack size (rounded once, half up), so a carton is not priced as
   one piece. Buying unit «لیتر» etc. different from the counting unit: no stock amount is computed; the central side
   types the real count (as for a cold item without a yield).
6. Tile labels «موجودی» / «شمارش» (was «موجودی سردخانه» / «شمارش هفتگی») because groups have their own rhythm.
7. Two old tests updated for the intended changes (groups first on «کالاها و قیمت‌ها»; `group_id` instead of `group`).

## 6. Test results
* New `apps.warehouse.tests_t093g`: 20 tests (roles and direct addresses, create / rename / off / delete, system groups,
  move kept and stopped, old invoice and purchase edited after a move in both directions, three count methods, both
  rhythms, one purchase and one invoice with several groups, separate counts per group, additives never sent).
* Related during work: warehouse 100 + 66, central / parties / owner / home 287 — all OK.
* Full suite `--parallel`: **1050 run, 1050 passed, 0 failed**; `check`: no issues; `makemigrations --check`: no changes.
* finance-reviewer: 1 BLOCK (group move could re-price an old invoice line on edit) — fixed with `ItemVersion.simple`
  + test; 2 WARN (old purchase recount after a move; buying unit change with purchases) — both fixed + tests.

## 7. Migrations and data
* New: `warehouse/0005_t093g_item_groups`, `warehouse/0006_t093g_version_rule`.
* Rehearsal (old code before vs new code after, on copies; real dev data and a copy with invented purchases, invoices,
  counts, waste, return, start, additives): 0 of 15 sections different (balances, entries, invoices, lines, purchase rows,
  counts, starts, waste, versions, additive rows, prices, catalog, stock); rollback identical.
* Dev DB backed up to `backups/pre-T093g/dorin-dev.sqlite3`, then migrated. No server connection.

## 8. Open issues
* Phone + desktop look not done by Claude Code: the browser extension was not connected. Pages rendered without error
  for owner / central manager / partner on a scratch copy (status 200 / 404 as expected). Owner check in BACKLOG §2.
* Server update later: the two migrations above (plus the T-093e list).
* finance-reviewer re-check: PASS. Remaining WARN (older behaviour, not new): a price version backdated before an
  existing purchase makes a later edit of that purchase count it with the new version's rule (stored invoice lines are
  safe). Proposed in BACKLOG §5; needs owner approval.
