# T-109 — Faster pages and code cleanup

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/10 (2026-12-31) |
| Written by | Claude Desktop (PM), 1405/10/10 (2026-12-31) |
| Approved by | Owner (sent the prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | T-071, T-086, T-106 (speed leftovers) |

## 1. Goal (هدف)
Every page opens faster by reading each thing once per page. No figure, text, right or money rule changes. Unused code goes.

## 2. Acceptance criteria (معیار پذیرش)
- [x] Part 0 safety net  - [x] Part 1 debts and balances  - [x] Part 2 warehouse  - [x] Part 3 other headings and tap feedback
- [x] Part 4 cleanup  - [x] Tests, finance review

## 7. Implementation report (گزارش اجرا)
Before / after on the implementer's PC (SQLite, 40 invented days, mean of two alternating runs of old and new code, each a median of 5; not the server; compare the ratio, not the ms):

| Who | Page | Before ms / queries | After ms / queries | Trial copy queries |
|---|---|---|---|---|
| owner | `/owner/` | 1994 / 1209 | 460 / 128 | 213 |
| owner | `/warehouse/` | 555 / 193 | 211 / 84 | 127 |
| owner | `/central-office/<branch>` | 1114 / 478 | 275 / 79 | 406 |
| central manager | `/warehouse/` | 1367 / 468 | 265 / 92 | 161 |
| central manager | `/central-office/<branch>` | 1029 / 453 | 269 / 76 | 364 |
| central manager | `/central-office/purchases/` | 596 / 386 | 106 / 24 | 253 |
| partner | `/home/` | 1158 / 687 | 374 / 96 | 179 |
| branch manager | `/home/` | 419 / 215 | 224 / 60 | 41 |

All 1633 compared pages (7 roles, main and sub pages): 0 different; 68,296 → 37,078 queries together. With 80 days instead of 40
the query counts are the same; owner home then takes about 640 ms, central `/warehouse/` about 330 ms.
The branch manager's home stays above the trial's 41 queries (60).

- One calculation per figure: the batch holds the formula, the single function calls it (list: DEVELOPER_GUIDE §19).
- Part 3 d: `app.js` / `app.css` «T-109»: pressed state + `.go-line`; cleared on `pageshow`, offline, error, next touch, 30 s.
- Part 4 removed: the 16 listed functions (+ `_koob_same`, used only by one of them), 18 of the 19 listed CSS classes, about 70 unused
  imports / variables / f-strings, two old temp files, the empty `backups/_speed-check.zip`.

Choices made for the owner:
1. `month_salary` stays one read per month; a person's page works out each month once. A batch over months = a rewrite of salary
   code (risky): skipped. The staff lists still read about 10 queries per person who left.
2. `_fa`: only two of the four gave the same output (now `jalali.to_fa_digits`); the other two write dates and stay.
3. `hdr-name` stands only in a CSS comment about the website: left.
4. Imports marked `noqa` are re-exports: left.
5. `finance/tests_t100.py` compares a record's id instead of the record (internal field; the checked rule is the same).
6. No index, no migration.

## 8. Tests (نتیجه تست)
1551 run, OK (2 skipped); check: no issues; makemigrations --check: no changes.
New: `core/tests_t109.py` (data: `core/tests_t109_data.py`): batch = record-by-record sums at six dates, next page after each change,
query ceilings, no growth with 20 more counterparties / goods / days, `check_balances` and `check_links` clean.
Browser (Chrome, invented data): 10 owner pages at 390, 820, 1280 px without sideways overflow; tap feedback seen, nothing moves.

## 9. Open issues (موارد باز)
- Not run on PostgreSQL (none on this PC) and not measured on the server; not seen on a real iPhone (back gesture).
- Finance review: PASS. One WARN fixed (row order of the expense flags, with a test). NOTE: `CashWindow` and `figures_many` are two
  readers of one formula; a test compares them.
- `BackupMirrorTests.test_pc_pull…` fails only when started from Git Bash (known since T-107b).

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | done — waiting for owner acceptance |
| Commit(s) | b8ffcc6, f5733f7, 75cfd77, 75b31e4 and the closing commit; NOT pushed |
| WORKLOG | W-159 … W-163 |
