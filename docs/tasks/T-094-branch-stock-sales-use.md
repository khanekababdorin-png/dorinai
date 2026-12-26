# T-094 — Branch cold storage connected to nightly sales

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/05 (2026-12-26) — written by the owner directly |
| Approved by | Owner, 1405/10/05 (2026-12-26) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8) |
| Related | D-115 (this task), D-112 / T-093b (central stock), D-114 / T-093g (groups), D-111 / T-093c + D-113 / T-093f (sales files), D-110 / T-093a (25 % lock) |

## 1. Goal
Branch stock, count and waste on the same engine as central (owner switch per place); «آنالیز غذاها» (owner only, one
table by dish code, koobideh confidential and empty); the branch stock follows the night sales files by itself; one
owner switch «دسترسی باز پایلوت»; one central waste form (return to supplier / partial waste).

## 2. Acceptance criteria
The owner's prompt, parts A–E, «Safety» and «Finish» — rules in docs/BUSINESS_RULES.md D-115.

## 3. What was reused (no duplicate)
T-093b `stock.py` (load / state / counts / waste / start / owner delete-restore) — branches use the same code;
T-093g groups and count methods; T-093c / T-093f `salesfiles.services.night_rows` (the one source of sold nights, live
night files only); T-088 / T-093b «مرجوعی بار» with an item (`parties.services.save_entry`, `office_views._return_form` /
`_return_save`) for the central waste choice; T-093a `purchases.plan` (the one place of the 25 % lock). No duplicate found.

## 4. Choices made (safest option, owner may change)
1. Count rule: central already counts the stock at the END of the chosen day, may be entered later — the same rule now
   at the branches (no change).
2. A shown count field left empty = «ناقص» (as at central); one tap «خانه‌های خالیِ این کالا = ۰» per item.
3. Bain-marie kg for every branch cold kg item; fridge skewers only for items with a «سیخ از هر کیلو»; the factor used is
   stored with the count (a typed count never changes).
4. A count difference over a night without a file, or a sold dish whose analysis is not complete for that item =
   «ناقص» (never a shortage). Nights before 1405/10/01 (start of the sales files) are never «missing».
5. Unanalysed dish / empty koobideh: nothing deducted; neutral note on the branch stock page (manager: general words; owner:
   the count + link). No per-dish use on any branch page.
6. A return to central: item + amount in the item's unit (kg or pieces), optional.
7. The short layout «کد، کالا، تعداد» has no amounts: shown «داده ثبت نشده», never in the sales analysis money, never a
   staff-meal reminder.
8. Codes 210 (کره اضافه) and 213 (فلفل کبابی) added to «از سردخانه کم نمی‌کند» (found in the files, clearly no cold storage).
9. The central manager's pilot page «کالا و قیمت خرید»: from today only; the owner sees each change on «در انتظار شما».

## 5. Codes checked against the Sepidz files (read only)
No code contradicts its name. Not in the owner's list (stay «بدون آنالیز»): 24, 27 (قرمه سبزی نیم کیلو / ۱ کیلو),
125 (چلو جوجه بااستخوان بدون سس). Code 2 «کباب بره» kept under sirloin as given — owner to confirm. Empty until the owner
gives the amount: 200 (سوپ پرسی, «سینه مجاز» grams) and every koobideh size (110 / 150 / 180).

## 6. Migrations (new)
`central/0013_t094_branch_stock`, `salesfiles/0003_t094_short_layout`, `warehouse/0007_t094_branch_stock`,
`warehouse/0008_t094_dishes`, `warehouse/0009_t094_pilot_open`. Rehearsed on a copy of the dev DB with invented
invoices, purchases, returns, counts and a pending purchase: 47 values (debts, supplier accounts, prices, invoices,
lines, entries, returns, purchase lines, drafts, central stock) compared, 0 different. Dev DB backed up to
`backups/pre-T094/` and migrated.

## 7. Implementation report
- A `dea752b`: `warehouse.PlaceSwitch` + `parts.PLACE` / `place_on` / `set_place_on`; `stock.load` for branches
  (`_sale_moves(branch)`, `_back_moves`, `Move.counted` / `soft`, `night_gaps`, `sales_open`); count extras
  (`StockAmount.bain_kg / skewers / skewer_factor / extras`, `Typed`, `asks_extras`); `CentralReturn.stock_item/qty`;
  access (start owner-only per place, waste_edit for the place's manager); owner switch on «انبار».
- B `7af760f`: `models_dishes.py` (Dish, DishVersion, DishRow, KoobidehSize, KoobidehVersion, KoobidehRow),
  `Item.skewers_per_kg`; `dishes.py` (Book, save_dish, save_koob, save_factor, dish_list); `dish_views.py`; pages
  `warehouse:dishes`, `dish`, `dish_new`, `koobideh`.
- C `aeb5bed`: `warehouse/use.py` (sales use per item and night), `_sales_note.html`; Sepidz `Layout.SHORT`,
  `has_money`; `salesfiles.services.codes_seen`, `no_staff_meal`.
- D `924e01b`: `WarehouseSetting.pilot_open`, `PurchaseLine.lock_warned / lock_seen_at`; `purchases.pilot_open`,
  `lock_warnings`; `services.set_pilot_open`, `pilot_version`, `save_item(pilot=True)`; page `warehouse:cm_items`.
- E `c5dd1a7`: central waste page choice (`stock_views.waste` kind=return).
- `4761fbd`: codes 210 / 213 in the starting data.

## 8. Tests
New: `apps/warehouse/tests_t094.py` (switch, branch stock, three-part count, late entry, pending / confirmed invoice,
waste, return, delete / restore, access by direct address, dishes, koobideh confidentiality with invented item names,
deduction: count day vs sales day, replaced / deleted / late / month files, three layouts, missing analysis and nights,
mixed dish, branch isolation, pilot switch, central waste choice). Old tests updated to the new switches.
Full suite: 1096 run, 1096 passed (--parallel); `manage.py check`: no issues; `makemigrations --check`: no changes.

## 8b. Finance review
finance-reviewer, first pass: 1 BLOCKER — a sold dish without analysis, or koobideh not filled yet, was skipped without
making the night «ناقص», so a branch count could show a false shortage. Fixed: such a night is «ناقص» for every item of the
branch (neutral; never which dish); a night that only marks «ناقص» has no history row. 3 WARN fixed too: invoice link for a
partner on a branch (`manages_branch`); the central manager chooses the price type only when creating an item; a missing
settings row = pilot switch OFF (migration 0009 writes it on).

## 9. Not checked / owner
- The pages were NOT looked at in a browser (the browser tool did not respond); phone + desktop look by the owner.
- Fill the koobideh section and code 200; confirm code 2.
- Purchases waiting for the owner: 0 in the dev DB; the server's number shows on «در انتظار شما».
