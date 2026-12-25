# T-093c — Corrections, messages, display names, sales files

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/05 (2026-12-26) — written by the owner directly |
| Approved by | Owner, 1405/10/05 (2026-12-26) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8) |
| Related | D-111 (this task), D-083 (superseded), D-074 / D-085 (alert limits, unchanged), T-009 (old messages) |

## 1. Goal
(A) Every shortage shown in red, the guess removed, «پوزهای X» owner only, equal supplier tiles, password page text.
(B) Display names for every person and the five exit letters. (C) Messages with chosen recipients. (D) Sepidz sales
files in their own tables, «تحلیل فروش», backup of the original files, free space line. All three branches.

## 2. Acceptance criteria
The owner's prompt, items 1–14 and «Finish» — rules in docs/BUSINESS_RULES.md D-111.

## 3. What was found
* The guess (`finance/guess.py`) and its box on the cash, card, owner and partner pages: removed.
* Texts that softened a shortage: «سقف کسری» → «حد هشدار کسری»; «مجاز» beside card figures removed; the Shaparak
  status («fee») was neutral → red «کسری»; the learned «usual difference» existed only inside the guess → gone.
* Left, because they are not about a shortage: `home/_costs*.html` and `branch/expense_flags.py` («معمول» for costs),
  contest texts, warehouse «وزن معمول», «افراد مجاز خروج».
* Alert limits (card and cash) and every calculation: unchanged. The limits only decide when an ALERT comes.

## 4. Implementation report
### A (commit dacf312)
Red for every role that sees the shortage (cash, card, month strip, partner box); «پوزهای X», new counterparty, edit and
toggle = `owner_required` (GET and POST); tiles: two name lines, one amount line, one state line.
### B (commit 07813b6)
`User.display_name` for all, `finance.ExitName` (migration `finance/0006`), page `/accounts/users/exit-names/`,
one name layer `core/names.py`; crawler test over every page and role.
### C (commit b606a34)
`files/messaging.py` (the rules), models `Message` / `MessageRecipient` / `MessageFile` (migration `files/0003`), pages
`/messages/…`, badge in the header of every role, owner's «همه‌ی پیام‌ها» without unread mark; old messages kept.
### D (commit 457e5f7, fixes in the last commit)
App `salesfiles` (migrations `0001`, `0002`), own .xlsx reader with the standard library, `core/disk.py`, nightly backup.

### Small choices taken (safest option)
1. «پوزهای X» is closed for partners too (owner only, as written).
2. «مدیر شعبه» and «شریک» stay as role words; the person is shown by name. User pages keep the role words. Old audit
   texts are not rewritten.
3. The list of recipients is shown to the sender and the owner only: a branch manager does not learn that another
   branch received the same message. A recipient may always answer the sender (also the accountant).
4. Accountant: nothing wider existed → owner only. Up to 5 files per message. Old messages are look-only.
5. Sales file: upload → short check → confirm. An unconfirmed upload is temporary (2 days). One live file per branch and
   period in any layout; warning before replacing, when the new file has no invoices, and when the same file was already
   saved for another date. Void with reason. Only .xlsx (old .xls → clear message), 20 files at once, 10 MB each.
6. Partners see the files and «تحلیل فروش» but do not upload; central manager and accountant: no access.
7. Month: the month file is used alone; without it, the night files. A month file does not fill a missing night.
8. Week = Saturday to Friday. Zero-price rows are listed apart, never in ranks, invoices or averages. «کم‌فروش» = lowest
   among sold items. Bought together: ≥ 3 invoices. Sudden change: last 7 nights against 28 before, only with ≥ 5 and
   ≥ 14 nights, ×1.5 / ×0.5.
9. The export time that Sepidz writes in its own file names is not taken as the night of the sales.
10. Free space warning: below 5 GB or below 10 %.
11. Phone header: an envelope with the unread number instead of the word «پیام‌ها» (the word covered the logo).
12. Partner box: a figure that is not entered says «داده ثبت نشده», never «no shortage».

## 5. Open issues / next step
* The two layouts were built from the owner's description. Files that look like real Sepidz exports exist on this PC
  (Downloads / Desktop); only their names were seen, they were not opened or copied. First real upload = the real test:
  a different header gives a clear message and saves nothing.
* No manual step on the server: `dorin-update` installs the new backup script. After the first night, look once at
  `/opt/dorin/backups/sales-files`. The script was rehearsed in a local folder only, not on the server.
* T-093b (central stock, weekly count, waste) not started.

## 8. Verification
* Full suite `--parallel`, once: 974 run, 973 passed, 1 failed — the test counted a CSS class twice after the tile fix
  (not an app error); test fixed and its files rerun (20 run, OK). The full suite was not run a second time. `check`: no issues; `makemigrations --check`: no changes.
* Before / after on copies of the dev DB (old code of b1c447d against the new code): 0 figures different, both on the dev data and on a
  copy with invented reports, shortages, exits, invoices and payments in all three branches. Migrations forward,
  back, forward OK.
* Backup rehearsal (temporary folder): only new files copied, each day complete, checksums OK, restore complete.
* Browser (copy, invented users and files): phone 390 px and desktop — supplier tiles, messages, sales files, check page,
  «تحلیل فروش», exit names, home. Found and fixed: tiles overflowed with 11+ digit amounts, header on the phone, Latin names in the
  message rows, order of the date buttons. A real iPhone was not used.

### 8b. finance-reviewer
PASS, no blocker, 8 WARNs, all fixed with tests: red for an old open difference on the sources pages; partner box (missing data,
a day's shortage inside a month surplus); empty «جمع کل» refused instead of zero; the same file for two nights → warning; a file of
tonight no longer hides a missing night; average without float; exit name «مرکزی» refused; an old docstring.
