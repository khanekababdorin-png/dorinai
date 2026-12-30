# T-104 — exit amounts per share, central goods exits, small fixes, warning before saving, cleanup, check, version 2.0

Owner prompt 1405/10/09 (2026-12-30). The owner is travelling: no questions; the safest option that changes no money
rule, access or data was taken and is listed in §4. Decision D-123 (docs/WORKLOG.md, docs/BUSINESS_RULES.md).
Numbers: T-104 was free (T-105 note), D-122 / W-124 were taken → D-123, W-126 … W-133.

## 1. Scope and state per part

| Part | State | Where |
|---|---|---|
| 1 «سهم خروج‌ها» real amounts = owner only | [DONE-REVIEW] | W-126; `finance/exitshare.py`, `shares.public_view`, `services._as_share` |
| 2 sales files by sales date | already T-105 part A — checked only (salesfiles tests in the full suite), nothing built | — |
| 3 ✎ on a confirmed invoice names the fields not changed | [DONE-REVIEW] | W-127 |
| 3b central manager goods exits (A / F / M from central) | [DONE-REVIEW] | W-128 |
| 3c dish name ✎ + shown name in «تحلیل فروش» | [DONE-REVIEW] | W-129 |
| 3d «زغال» by the fixed key | [DONE-REVIEW] | W-130, migration `warehouse/0017_t104_charcoal_key` (data only) |
| 3e warning before saving | stage 1 [DONE-REVIEW]; stage 2 = BACKLOG «هشدار پیش از ثبت — مرحله ۲» | W-131; docs/DEVELOPER_GUIDE.md §13 |
| 4 cleanup | done (see §3) | W-132 |
| 5 full check | automatic tests + `check` + `makemigrations --check`; browser look NOT done (§5) | W-132 |
| 6 version 2.0 | see W-133 | `src/server/VERSION` |

## 2. Finance review (once, parts 1–3e)

VERDICT: PASS, 6 WARN — fixed: the real per-title sums removed from a non-owner's window object; exit warnings kept in
the log without figures; save + its warning mark in one transaction (goods exit, supplier payment); the migration's log
line type `Item`; charcoal lookup only by a kilogram item with the key. Noted, not changed: the confirmation covers live
figures, so another user's save in between shows the window again (nothing blocked, nothing doubled); «برای برابر شدن»
is a real rial figure by the owner's own wording.

## 3. Cleanup (part 4)

Removed (a search proved nothing uses them): `templates/warehouse/koobideh.html` (the page only redirects since T-099);
temporary files of our own tasks `src/server/t102_*.tmp`, `t104_*.tmp`. Not touched: data, uploads, backups, brand
originals, committed migrations, yalda.js and its pictures, the site zips. No unused CSS / JS file found by the scan.

## 4. Choices made for the owner (safest option)

1. Per-share unit of a single person inside a branch group (A / F / M in Shahin or Fatemi) = their own share in «درین»
   (A 1, F 2, M 3); «خروج درین» of Shahin / Fatemi ÷ 75 / 85; a whole branch (manager «همه») ÷ the sum of its sides
   (Shahin, Fatemi 100; Shahrara A + F + M = 6). No unit → «—», never the real amount.
2. Owner's records on tap in «سهم خروج‌ها»: the records of the month shown (from the start date if it falls inside).
3. The central manager sees no value at all on «خروج کالا» (not even per share).
4. The «charcoal» key replaces the item's old key (its page address); an old bookmark of that one page stops working.
5. 3e stage 1 only: the mechanism + the card page (expense, supplier payment, exit) + «خروج کالا»; every other writing
   page is listed in `apps/core/prewarn_registry.py` (USES / OWN / NONE / PENDING) and the guard test fails on a new one.
   Older own warnings (OWN) stay as they are — never shown twice. Starting limits: amount ≥ 8 × or ≤ ÷ 8 of the usual,
   at least 5 records of the last 120 days, a day older than 30 days, warehouse quantity ≥ 8 × the usual.
6. The record of a confirmed warning is an AuditLog line (`warning.accepted`), no new table.

## 5. Not seen

The pages were not looked at in a browser at 390 / 820 / 1280 px and not clicked per role in a running app; the checks
are the automatic tests (every role, the three groups, direct addresses, hidden figures). `check_balances` was not run
on a separate test database. Owner: look at the pages in BACKLOG §2 (T-104 line).

## 5a. Test result

Full suite once, `manage.py test --parallel`: 1354 run, OK (1 skipped). `manage.py check`: no issues.
`makemigrations --check --dry-run`: no changes. The warning window is off in the test database (`PREWARN_ENABLED`,
older tests post old days); the warning tests switch it on.

## 6. Migrations

`warehouse/0017_t104_charcoal_key` — data only (reversible, safe twice). No schema change.
