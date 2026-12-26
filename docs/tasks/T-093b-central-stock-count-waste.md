# T-093b — Central stock, weekly count, waste

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner's request for the automatic hand-over after T-093c, 1405/10/05 (2026-12-26); text written by the project coordinator |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8) |
| Related | D-112 (this task), D-108 / D-110 (stages before), D-105 / D-106 (money accounts, the pattern used) |

## 1. Goal
Stock, count and waste of CENTRAL only, working exactly like the money accounts; «مرجوعی بار» may name an item; the
owner's window shows central's stock. Branch stock, branch count and dish analysis stay preview. «شروع رسمی» stays off.

## 2. What was asked
Step 0: try the sales-file reader on two real files. Items 1–7: rules in docs/BUSINESS_RULES.md D-112.

## 3. What was built
* **Step 0.** Both real files were read on a scratch copy only (never committed). The invoice layout was refused: its
  titles say «جمع تخفیف / جمع سرویس / جمع مالیات»; `salesfiles/sepidz.py` now accepts both spellings. The invoice file
  carries no date the reader can use, so the night is chosen by hand.
* **The one calculation** `apps/warehouse/stock.py`: stock is read, never stored; no movement table. Pages:
  `apps/warehouse/stock_views.py`, templates `warehouse/central_*.html`, `static/js/stock.js` (live difference, display only).
* **Tables**: `StockCount`, `StockWaste`, `StockStart` (`warehouse/0004`); `CounterpartyEntry.stock_item` / `stock_qty`
  (`parties/0015`).
* **Switches** per place (`parts.CENTRAL`); the shortcut «خرید کالا» opens «خرید مرکزی».
* **Owner's full delete + restore** now also for counts, waste and «مرجوعی بار».

## 4. Choices made (safest option, can be changed)
1. An item with every field empty is not counted. A half-filled item is saved as typed but is «ناقص»: the empty field is
   never read as zero, so it is no base and has no shortage until it is filled (nothing left = type 0). The stock goes on
   from the last complete count.
2. When the partial goods do not cover what left, a full pack is opened, sizes no longer in use first. The total never
   changes by this.
3. A purchase without a ready count, or a return in pieces without a known piece weight, makes the item «ناقص» until the
   next count: no number and no shortage is shown.
4. After a first count, a total below zero is shown red with its minus and one short sentence (a record is missing).
5. The kg of a return is taken as ready stock kg. A piece item is turned into whole pieces by its usual piece weight.
6. The central manager corrects a count / waste in the same day window as its purchases, never one recorded by the owner.
   Emptying the fields of a saved count does not remove it; only the owner deletes.
7. The unit (kg / piece) of an item no longer changes once it has a count, waste or start.
8. The kg / piece totals of all items are never added together.

## 5. Limits
* «برگشت کالا به مرکزی» of a branch has no items, so it does not raise central's stock. A count corrects it.
* Additives have no stock. A purchase row whose name still waits for the owner is not in stock until it is connected.

## 6. Checks
Full suite once at the end (`--parallel`): 1015 tests, all OK. `check` OK, `makemigrations --check`: no changes. Every balance
on two copies of the dev DB (old code / new code / new code with counts, waste and starts / migrated back): 0 different. Looked
at on invented data at 390 and 1280 px before the review fixes (iPhone Safari not checked).
**Not done:** backup + migration of the dev DB itself (`data/dev/`): the step was blocked by the permission mode; it needs
`warehouse/0004` and `parties/0015` before the local preview opens these pages.
(Superseded 1405/10/05 (2026-12-26): the owner agreed; backup `backups/pre-T093b/`, then `warehouse/0004` and `parties/0015` applied to the dev DB; balances the same as before.)

Finance review (finance-reviewer): PASS, no blocker, 7 warnings, all corrected: half-filled count (see 4.1); saving a
day no longer touches counts nobody changed; a wrong day is refused, never saved on today; the unit lock also covers purchases
and returns; a return smaller than half a piece is «ناقص», not zero; the full delete of a counterparty now writes its
returns in the log and is refused while one of them can still be restored; the live difference is not shown on the start's own day.

## 7. Next step
Owner: first count of central on «شمارش هفتگی»; look on phone and desktop. Then the final cleanup and look check.
