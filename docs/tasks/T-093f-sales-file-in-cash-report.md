# T-093f — Sales Excel upload inside the cash report, tidy storage

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/05 (2026-12-26) — written by the owner directly |
| Approved by | Owner, 1405/10/05 (2026-12-26) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8) |
| Related | D-113 (this task), D-111 / T-093c (sales files, unchanged rules), T-068 (charcoal row) |

## 1. Goal
(1) The sales file of one night is sent from «گزارش صندوق» of that day, right under «مصرف ذغال», without typing the date
and without losing numbers typed on the page. (2) Every original file in one tidy, private place with readable names;
the same readable folders on the owner's PC through the nightly backup, without sending old files again every night.
No money calculation, stock or balance changes. «شروع رسمی» stays off.

## 2. Acceptance criteria
The owner's prompt, items 1, 2 and «Finish» — rules in docs/BUSINESS_RULES.md D-113.

## 3. What was found (reused, nothing written twice)
* T-093c already had: the reader (`sepidz.py` / `xlsx.py`), every check (`services._check_file`, `add_draft`), the one writer
  `services.confirm` (same night again = replace, old file kept), the same-file and lost-invoices warnings, access
  (`can_upload`), download (`views.download`), the private folder `MEDIA_ROOT/sales/` (no public route), and the
  nightly backup that copies each file once on the server.
* Missing: the box in the cash report; names (`sales/<code>/<Gregorian yyyy/mm>/<random>.xlsx` were not readable);
  a month filter; the export to the PC sent EVERY sales file every night (the hard links save space on the server,
  not on the line).
* No duplicate built: the box calls `add_draft` and `confirm`; no second reader, no second writer.
* Files already uploaded: none — the dev DB has 0 sales files and the server does not have the sales app yet (its
  migrations are still in the T-093e list). Nothing had to be moved. For safety there is a command that copies files
  with old names to the tidy name (rehearsal by default, never deletes an original).

## 4. Implementation report
* `salesfiles/models.py`: `sales_name` + `sales_path` → `sales/<branch>/<Jalali yyyy-mm>/<branch>_<yyyy-mm-dd>.xlsx`, month
  file `<branch>_<yyyy-mm>_month.xlsx`; a later file of the same period (replace, or after a void) gets `_v2`, `_v3` …;
  a stored path is never overwritten (the backup copies a path once). No migration (the function name stays).
* `salesfiles/services.py`: `night_file`, `day_warnings` (date or month in the name, another branch in the name, a file
  already there, lost invoices, the same file for another period — all neutral), `save_for_day` (= `confirm`).
* `salesfiles/views.py`: `day_box`, `day_upload`, `day_decide` (URLs `…/sales-files/day/`, `…/day/<pk>/`); fetch → only the
  box comes back; a plain post → back to the same day `#sales-day` (`&sd=` keeps a file waiting for a choice).
  Files page: month filter (`?m=1405-10`), branch tabs for owner / partners, missing nights open their cash day.
* `branch/views.py` `_sales_box`; `templates/branch/cash.html` (box + its own form `#sfd-form` outside the cash form);
  `templates/salesfiles/_day_box.html`; `static/js/app.js` (fetch, unsaved-change guard skips the box);
  `static/css/app.css` `.sfd`.
* `manage.py sales_files_tidy [--apply]`.
* Backup: `scripts/server/dorin-backup-export.sh` sends every top file + only the sales files of the last 14 days
  (`--all-sales` for root by hand); `scripts/pull-server-backup.ps1` takes the others from its own copy (checked by
  SHA-256), reports a missing one in `SALES-MISSING.txt` (exit code 3, the date folder is kept) and has
  `-Manual -AllSales`. `dorin-backup.sh` unchanged (it already mirrors the upload paths).

### Design choices (free hand)
1. One row like «مصرف ذغال»: label on the right, on the left the state and the buttons; same border, cream label cell;
   phone: the same 40 % label column as the cash table.
2. State: green pill «ثبت شده» + file name (a link that opens it) + time and person; buttons «باز کردن», «جایگزینی».
   No file: «فایل فروش این روز ثبت نشده است.» (neutral, never red, never blocks) and «انتخاب فایل اکسل».
3. Choosing a file sends it at once (one tap less on the phone). «در حال فرستادن…» while it goes.
4. Notes are a short gold list with buttons «ثبت برای <روز صندوق>», «ثبت برای <تاریخ نام فایل>» (only if not in the
   future), «انصراف». A month file named as such → note + pointer to «فایل فروش».
5. The Sepidz export time in a file name («… 1405_10_05 19_08») is not a date → no note (as in T-093c).
6. Partners see the state and «باز کردن», no upload; the accountant and the central manager see no box.
7. A future day shows no upload button.

### Where each role finds the sales file
| Role | Before | Now |
|---|---|---|
| Branch manager | «بیشتر» → «فایل فروش» (every upload); home line «فایل فروش (n شب بدون فایل)» | One night: «گزارش صندوق» of that day, under «مصرف ذغال». Month file / several files / list: «بیشتر» → «فایل فروش» (the page says where the night file goes; a missing night opens its cash day). Home line unchanged |
| Owner | menu «تحلیل فروش» → «فایل فروش <شعبه>» | Same, + the box in the cash report of each branch; on «فایل فروش» branch tabs and month filter |
| Partner | the same files pages, look only | Same + the box (look and open only) |
| Central manager, accountant | no access | no access (unchanged) |

## 5. Owner's PC and server
* Folder on this PC: `D:\dorinai\backups\server\sales-files\<branch>\<1405-MM>\` (e.g.
  `…\sales-files\fatemi\1405-10\fatemi_1405-10-04.xlsx`); each date folder `D:\dorinai\backups\server\<YYYY-MM-DD>\sales\`
  holds the same files as links (complete for a restore, no extra space). Normal folders, not packed.
* When: a file uploaded on day X is in the server backup of the next night (03:00) and on this PC after the next run
  of the Windows pull (the scheduled task).
* Server: nothing by hand. `dorin-update` installs the new `dorin-backup-export`. If this PC was off for more than 14 days
  (or on a new PC) the log says WARNING and `SALES-MISSING.txt` appears in the date folder: then run once
  `.\scripts\pull-server-backup.ps1 -Manual -AllSales` (asks for your key's passphrase).
* If the server ever got sales files before this version (only if T-093e is deployed without T-093f): after the update
  run `manage.py sales_files_tidy` (rehearsal), then `--apply`; originals stay where they are.

## 8. Verification
* Full suite `--parallel`, once: 1030 run, 0 failed. After the small review fixes (a text, a docstring, the reviewer rule)
  `apps.salesfiles` again: 42 run, OK. `check`: no issues; `makemigrations --check`: no changes. No new migration.
* New tests (`apps/salesfiles/tests.py` DayBoxTests, StorageTests, BackupScriptTests): box for owner / manager / partner in
  all three branches, none for the accountant; upload + replace in every branch; no silent replace; date in the name →
  choice; plain post back to the same day; bad file, future day; another branch, partner, central manager (404) and
  accountant (403) refused by direct address; cash figures unchanged; folder and file names; tidy command; files page by
  branch and month; the real export script run with bash (old file not sent, `--all-sales` sends it).
* Backup rehearsal in a temporary folder (fake server folder + the real export script + the real Windows pull script,
  no connection anywhere): night 1 with an old file not sent → day kept, WARNING, `SALES-MISSING.txt`, exit 3;
  `-Manual -AllSales` → complete, exit 0; night 2 → old file taken from the PC's own copy, every date folder complete
  (hard links), nothing sent twice. The server's nightly script itself was not run (unchanged except a comment).
* Browser: headless Microsoft Edge on a COPY of the dev DB with invented users and invented files (the Chrome extension
  was not connected): desktop 1280 px and phone 390 px — box empty, note with two dates, saved, replaced; a number typed
  in the cash report stayed after the upload, same address and scroll position; no sideways scroll on the phone; files
  page as manager and owner (branch tabs). A real iPhone and real Sepidz files were NOT used.

### 8b. finance-reviewer
PASS, no blocker, 4 WARNs: (1) the cash page imports salesfiles for the box → rule added to `finance-reviewer.md`
(display only, never an amount); (2) the tidy command's audit line now names `manage.py sales_files_tidy`; (3) a failed
save frees its name again → noted in `sales_path`; (4) a PC off > 14 days needs `-Manual -AllSales` → in the backup doc
and §5.
