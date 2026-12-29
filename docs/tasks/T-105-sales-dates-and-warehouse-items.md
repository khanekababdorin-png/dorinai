# T-105 — Sales files: date found by the app, names by sales date; warehouse items with changeable package sizes

| Field | Value |
|---|---|
| Owner prompt | 1405/10/09 (2026-12-30) |
| Decision | D-121 (part A), D-122 (part B) — docs/BUSINESS_RULES.md, WORKLOG |
| Change history | W-124 (part A), W-125 (part B) |
| Branch | feature/shahin-central-account-files |
| Status | review |

## 1. Goal (owner prompt, short)
A. Every sales file is stored under the name of its SALES date in its branch folder (also the files uploaded before);
managers never enter a date — the app finds it (main proof «کل فیش», time until 12:00, invoice numbers); doubtful files
go to the owner only; the PC gets the same tidy folders. B. All dry goods, disposables, detergents and drinks defined in
«انبار» (data migration), with a buying package whose content can change per purchase line; owner quick-fill list.

## 2. Already built? (checked before changing)
- T-105, D-121, D-122, W-124, W-125 were free (T-104 not used anywhere).
- Sales date before T-105: the page «فایل فروش» had a check page where the person chose kind + date (suggested from the
  name); the box in «گزارش صندوق» used the open cash day with notes and a choice (T-093f). Both replaced (D-121).
- «کل فیش» = the cash field with role TOTAL_SLIPS (`branch.cash.day_total(...).slips`, all shifts of the day); the file
  total that equals it = `SalesFile.total` = Σ «جمع کل» of the rows (both money layouts; the short layout has no money).
  The shortage formula = کسر و اضافه = کل صندوق − کل فیش (`branch.services.compute_totals`); «collected» = «کل صندوق»
  (`day_total.register`).
- Server backup (T-030, T-044, T-093c, T-093f): sales store copied each path ONCE — not safe with renames → mirror.

## 3. Part A — what was built (commit: see §6)
- `salesfiles/dating.py` (new): `working_day` (rule a), `name_clues` (rule b: export stamp «1405_10_06 19_08» /
  «14051003 - 2215», a date without time = that night, month), `cash_days` (read only, typed «کل فیش» only),
  `taken_days`, `decide` (exact match per group → equal totals by invoices → time + contradictions → invoice proof →
  collected money clearly nearest + time / invoices → else HELD with the nearest days). Batch rule: several nights at
  once fill the free nights after the last counted night in invoice order when the count matches.
- `salesfiles/names.py` (new): the only place that moves files: `targets` (counted file = plain name, held -2 …,
  replaced / voided → old/), `place` (two-step move + record update), `Journal.undo`, `repair` (by SHA-256).
- `salesfiles/services.py`: `upload` (one path for page and box; duplicates by bytes or content; drafts removed on
  error), `_run` (transaction + undo of moves + removal of new files), `set_date` (owner), `restore` (owner, voided only),
  `void` renames, `recheck` / `recheck_safely` (held files as a group; auto dates only flagged), `owner_waiting`,
  `near_days`, `suggested_day`; `live_files` / `night_rows` / analysis exclude held files.
- Models: `SalesFile.held / date_source / date_note / suggest / flag`, constraint «one counted file per period»;
  `CashClosingValue.origin` («person» / «file»). Migrations `branch/0032_t105_value_origin`,
  `salesfiles/0004_t105_sales_date` (schema only, no data).
- `branch.services.refresh_day` → on_commit `recheck_safely(location, day)` (never breaks a cash save).
- Pages: «فایل فروش» (no date, no check page; `check.html` removed, address redirects), box (no notes / choice), file
  page (owner: how the date was found, nearest days, «تأیید این روز», «برگرداندن فایل»), home «منتظر شما» → «تاریخ فایل
  فروش» sheet with one form per file. Managers see no doubt anywhere.
- `manage.py sales_files_tidy` rewritten: repair → names → leftovers to `sales-old-names/` → date check (rehearsal
  lists; `--apply` only marks `flag`).
- Backup: `dorin-backup.sh` `sales_mirror` (mirror + `sales-files-orphans`), `scripts/sales-sync.ps1` (new) used by
  `pull-server-backup.ps1` (rename by SHA-256, old names removed only when kept under the new name, other unlisted files
  → `_not-on-server\`). `.gitignore` already ignores `backups/` (checked).

## 4. Part B — what was built
- Already there (reused, nothing doubled): item groups (T-093g), «+ تعریف جدید» (T-095), «ثبت خرید» (T-093a) with the
  owner price / 25 % lock / pilot switch, stock with packs of different sizes kept apart (T-093b), counts asking for
  every size in stock, unit lock on records (T-093b), «مصرف ذغال» stored per branch day (T-068, stored only).
- Models (migration `warehouse/0015_t105_packages`, schema): `Item.Unit.LITER`; `Item.pack_name`, `pack_content`,
  `grams_per_unit`, `todo`; `PurchaseLine.pack_name`, `pack_content`, `packs`, `loose`.
- Data (migration `warehouse/0016_t105_load_items`): 6 groups + 65 items of the owner's list (see §5); groups / items
  matched by normalized name; only empty package fields of an existing item filled; no price, no stock, no debt. Skipped
  for the TEST database only (`settings.WAREHOUSE_LOAD_T105`); the load is tested by calling it directly.
- Purchase: `RowInput.packs / loose / content`, `plan` package path (qty, exact `package_amount`, lock per base unit,
  owner «ثابت» price × content), `count_package` (packages as bought + loose), stored on the line; edit form refills the
  line's own content; `pricing.latest_purchase` per base unit (`PurchaseLine.base_money`, old lines unchanged); form +
  `static/js/purchase.js` (package fields, content prefilled and changeable, live «جمع: … · هر … ریال»).
- Stock / counts: `current_size` = the usual package; liter words (`unit_flag` / `unit_word`); `has_records` also locks
  the unit after a sale line or a dish-analysis row.
- Dish analysis: liter item in grams via `grams_per_unit`, else «نیاز به تکمیل» (row note + list text), not deducted.
- Owner: `services.needs` / `need_list` / `save_package` / `quick_fill`; page `/warehouse/items/complete/` (one save,
  all or nothing, typed values kept); «نیاز به تکمیل N» on «کالاها و قیمت‌ها»; «بستهٔ خرید» on the item page.
- Charcoal: the item «زغال» (kg) at a branch is lowered live by «مصرف ذغال» (جمع کل, else ناهار + شام) of that day —
  `stock._charcoal_moves`, history row «مصرف ذغال (گزارش صندوق)» linking to the cash day. No existing figure changes:
  the item is new and the cash report is only read.
- Proof on a COPY of the dev database (before = code of bfca2f6, after = this code): debts (entries per account),
  every account balance (13), central invoices, payments, expenses, purchase lines and cold stock at the 4 places —
  identical (same SHA-256 of both snapshots). The dev data hold almost no money records, so the tests carry the rest.
  Load run twice on the copy: 77 items / 8 groups both times.
- Look (headless Edge, 390 px, copy with invented users): «نیاز به تکمیل», the file page date box (owner), «فایل فروش»
  of a manager, owner home. The purchase form was not rendered in this look (it is covered by tests). Real iPhone: no.

## 5. Owner / server steps
### Part A — existing sales files on the server (after the next `dorin-update`)
`dorin-update` installs the code, the 2 migrations and the new `dorin-backup`. Then, on the server as root (`ssh dorin`):
1. Rehearsal (writes nothing):
   `cd /opt/dorin/server && sudo -u dorin /opt/dorin/venv/bin/python manage.py sales_files_tidy`
   Read the lines: `#id old -> new` (names), `leftover …` (files no record uses → `sales-old-names/`), `date #id …`
   (current date, suggested date, difference from «کل فیش»). The last line counts them. An error «file missing» = stop
   and send me the line.
2. Real run: `cd /opt/dorin/server && sudo -u dorin /opt/dorin/venv/bin/python manage.py sales_files_tidy --apply`
3. Check (must say `names: 0 file(s) to move; leftovers: 0`):
   `cd /opt/dorin/server && sudo -u dorin /opt/dorin/venv/bin/python manage.py sales_files_tidy`
4. Backup once by hand (or wait for 03:00): `dorin-backup` — the log line says how many files were new / renamed.
5. On this PC (PowerShell, `D:\dorinai`): `.\scripts\pull-server-backup.ps1` — `backups\server\pull.log` shows
   «renamed here / old names removed»; files in `backups\server\sales-files\<branch>\1405-10-02.xlsx`.
6. In the app: «منتظر شما» → «تاریخ فایل فروش» lists the files whose date the app would choose differently; one tap
   confirms (the date changes only then).
(`dorin` = the app user of `dorin-update`, `APP_USER=dorin`.)

### Part B — nothing to do by hand on the server
`dorin-update` applies `warehouse/0015` (schema) and `warehouse/0016` (the items). Then in «انبار» → «کالاها و قیمت‌ها»
→ «نیاز به تکمیل»: fill prices and the missing sizes. Items marked «نیاز به تکمیل» by the load: size not certain —
قاشق، چنگال، ظرف زیتون، ظرف ماست خیار، ظرف سوپ، ظرف خورشتی، آملون ۱ کیلویی، سس مایونز; size unknown («؟») — پک VIP،
لیوان، سفره، روغن مایع، روغن سرخ (بطری ۱ یا ۳ لیتر)، چاشنی زعفران; package unknown — مایع ظرفشویی، دوغ محلی، ماست
کوزه‌ای، ماست بورانی بادمجان، ماست بورانی اسفناج. Every item also shows «قیمت ثبت نشده» until a price exists.
How the package size is changed: item page → «بستهٔ خرید» (or the quick list); on one purchase line: the box «هر کارتون
چند عدد؟» of that line.

## 6. Tests and commits
Part A: related tests during work — `apps.salesfiles` (73 incl. 31 new in `tests_t105.py`), `apps.warehouse.tests_t094`,
`apps.home`, `apps.branch.tests_t028`, `apps.core.tests_t101`: 222 run, 222 OK (1 skipped: the old export test without
bash on PATH; the new mirror test finds Git Bash and ran). Full suite: once at the end of the task (§8).

## 6b. finance-reviewer (once, part B)
VERDICT: BLOCKER, fixed: package mode was decided by the item's current package (`item.packaged`); an old package
line edited after the owner cleared the package name would have been priced qty × package price in the supplier debt.
Now decided by the row's own data; the edit form sends a package line back without qty; test
`test_editing_after_the_package_was_cleared_keeps_the_amount`. WARNs fixed: an old non-package line of a now-packaged
item no longer gets a content prefilled over its quantity (JS); a «ثابت» price on a package line = owner price × qty
rounded once; «مصرف ذغال» of a day whose cash reports were all deleted is not used (test). WARN left open: the
charcoal item is found by its name «زغال» / «ذغال» (renaming it stops the link) — see §7. D-122 docs: written.

## 7. Open issues
- «زغال» is linked to «مصرف ذغال» by its NAME (زغال / ذغال, unit کیلو). If you rename it, the link stops (nothing
  else changes). Tell me if you want a fixed mark instead.
- A small difference with «کل فیش» when the time agrees: the file is counted on that day (not held) and the owner sees
  the difference on the file page / in the rehearsal — chosen so normal nights with a returned slip do not wait.
  Tell me if such files should also wait for you.

## 8. Final test result
- Full suite (`--parallel`, once, as the owner asked): **1315 run, 1315 passed (1 skipped: the old export test without
  bash on PATH), 0 failed**. It ran on the part B code BEFORE the finance-review fixes; after the fixes the related tests
  were run again: `warehouse.tests_t105` + `warehouse.tests_t093a` 41 run, 41 passed (not a second full run, per the
  owner's instruction). Part B tests: 17 in `warehouse/tests_t105.py`.
- `manage.py check`: no issues; `makemigrations --check --dry-run`: no changes.
- New migrations: `branch/0032_t105_value_origin`, `salesfiles/0004_t105_sales_date` (part A, schema),
  `warehouse/0015_t105_packages` (schema), `warehouse/0016_t105_load_items` (data).
- Status: **review**.
