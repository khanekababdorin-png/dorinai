# T-091 — Warehouse preview window «انبار» (look only, version stays 1.8)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/04 (2026-12-25) — written by the owner directly (no PM draft) |
| Approved by | Owner, 1405/10/04 (2026-12-25) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | `v1.8-warehouse-preview` (on this task's final commit; `v1.8` stays on T-090) |
| Related | D-107 (this task), D-089 (charcoal stored for the future warehouse), D-105 (T-089 UI rules), D-097 (accountant) |

## 1. Goal
Every dashboard gets a separate «انبار» window now. People can go inside and see every page in its final shape, but
every button and input is switched off and every number is «—», so they get used to it before the real launch.
Nothing is recorded: no model, no migration, no money logic. Later stages only switch parts on.

## 2. Acceptance criteria (from the owner's request)
1. `docs/UI_RULES.md` with the standing UI rules, linked from AGENTS.md.
2. New app `warehouse`, a window on the home page and a menu entry for owner, partner, central manager, the three
   branch managers, accountant. One label «به‌زودی» at the top, no other explanation.
3. Every action clearly off but readable; no server path accepts warehouse data; «—» instead of every number.
4. One switch per part in one place in the code, all off.
5. The 12 items by name only (no recipe, weight or price anywhere).
6. Pages per role as in the request; owner-only pages refused for everyone else on the server; a branch manager never
   opens another branch's warehouse; tests for this.
7. Version label stays 1.8; tag `v1.8-warehouse-preview`; `v1.8` not moved.

## 6. Questions for PM / owner
None. Access was given by the request. Choices made by Claude Code (design freedom) are listed in §7.

## 7. Implementation report

### Reuse check (WORKLOG / BACKLOG)
No earlier T-091 copy and no warehouse code existed (only D-089: charcoal stored «for the future warehouse module»,
BACKLOG §5 proposed item — not touched). No `v1.9` label was ever written (`src/server/VERSION` = 1.8). Reused: the
T-089 components (`.party-list` tiles, `.sumline` rows, `.timeline`), the home window `.win--tile` with the existing
«crates» drawing, `branch/_back.html`, the accountant guard list.

### The app (`apps/warehouse`, no models, no migrations)
- `parts.py` — THE ONE place of the switches `PARTS` (items, stock, count, waste, compare, dishes, purchase, sale),
  all False; `ITEMS` = the 12 names.
- `access.py` — THE ONE access rule: `places_for`, `sees_warehouse`, `can_open` (page + place), `can_enter` (False
  while a part is off; partner and accountant always view only).
- `views.py` — `warehouse_view(page, part)`: place from the URL, `can_open` else 404, every non-GET refused (403)
  while the part is off. GET pages only, nothing read from the database but the places and the user.
- Pages: `/warehouse/` (owner: 4 tiles; partner / accountant: choose a place; central / branch manager: its own
  place), `places/`, `items/` + `items/<item>/` (empty form: نوع قیمت ثابت / روز, قیمت خرید, بازده از ۱۰۰ کیلو، وزن
  هر بسته، هزینهٔ افزودنی‌ها، سهم مرکزی، پیچ تنظیم، قیمت فروش), `compare/` (کسری / ضایعات ٪ per branch), `dishes/`
  (empty), `<place>/` (tiles; Central: «خرید کالا», «فروش به شعبه» switched off), `<place>/stock/` (+ item history),
  `<place>/count/` (Central: full packs + one partial pack kg / pieces; branch: + kg in the bain-marie + skewers;
  «موجودی سیستم» on top, «کسری / اضافه» under), `<place>/waste/` (item, amount + unit, reason; history).
- Access: owner everything; central manager Central only; branch manager own branch only; partner every place's
  manager pages, view only; accountant stock pages only (`accounts.middleware.ACCOUNTANT_PAGES` + the warehouse rule).
  Everything else 404. The existing central purchase and branch invoice pages are unchanged.

### Window and menu
- Home window «انبار — به‌زودی» (`home/_warehouse.html`) for owner, partner, branch managers; a slim entry
  (`warehouse/_entry.html`) on the central manager's and the accountant's first page.
- Menu: central manager and accountant: a menu item; partner: «انبار» in the switcher; owner: heading «انبار» under
  «بیشتر»; branch manager: «انبار» in the branch «بیشتر» page. Owner and branch-manager bars kept as they were
  (adding a 5th / 6th item made the owner bar scroll on a 390px phone; the home window is the main entry).

### Design choices (owner gave a free hand)
- Switched-off controls: dashed border, light parchment background, full-contrast text, no low opacity (iPhone Safari
  greys disabled text, so it is set back). Disabled shortcut tiles dashed. Tiles two per row on a phone.
- «به‌زودی» as one ruby + gold pill next to every page title; no other explanation text.
- Units shown only where the request names them (ریال for prices, کیلو for weights); «سهم مرکزی» and «پیچ تنظیم» have
  no unit (not decided).
- Unit of a partial pack / waste = two choice chips کیلو / عدد (a dropdown looked broken on a phone).

### Texts deleted (T-089 rule 3)
None.

## 8. Test results
- Related during work: `apps.warehouse` 14 run, 14 passed. `apps.accountant apps.home apps.core apps.central
  apps.accounts --parallel`: one failure only because app.css was edited during the run (asset hash); re-checked in
  the full run.
- Full suite (once, `--parallel`), `check`, `makemigrations --check --dry-run`: see §8a.

### 8a. Final run
Full suite `--parallel`: 854 run, 854 passed, 0 failed. `check`: no issues. `makemigrations --check --dry-run`:
No changes detected (no new migration, as expected).

## 9. Browser check
Chrome (Claude in Chrome) on a COPY of the dev database in the scratchpad (5 preview users created only in that copy;
`data/dev/` untouched): owner hub, count, waste, item form, comparison at 390px; central manager place page at
390px; branch manager home window at 390px; partner count page on desktop; owner hub on desktop. No horizontal
overflow at 390px. Not checked on a real iPhone.

## 10. Next step
Owner: look at «انبار» on phone + desktop in each role. Each later stage switches on one part in `parts.PARTS` with its
own model, migration, service and POST handler (finance-reviewer for anything with money).
