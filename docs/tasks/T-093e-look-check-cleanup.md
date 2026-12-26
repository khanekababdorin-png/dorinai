# T-093e — Look check of every page and cleanup

| Field | Value |
|---|---|
| Status | review |
| Requested by | Project coordinator, 1405/10/05 (2026-12-26), after the owner's request for a cleanup and a re-check, with the owner's screenshot of the home page |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version stays 1.8) |
| Related | docs/UI_RULES.md, T-091b, T-093b |

## 1. Goal
The last step before the one server update: everything on every page in its right place, then a small cleanup.
No calculation, access rule or stored data changed. «شروع رسمی» stays off.

## 2. Home page (the six faults of the screenshot)
1. Amount, note and unit on the red tile are ivory / light.
2. No comparison and no warning when the usual amount is 0: full months without any «خروج مرکزی» are no history
   (`home.services.central_costs`, display only; test in `apps/home/tests_t085.py`). The pill says «در حال یادگیری الگو».
3. Date tab: the curve ends exactly at the edge of its box, no step (looked at 100, 125 and 150 %).
4. Neighbours have the same height; the exits window moved beside the counterparty window, small tiles beside small tiles.
5. Pictures stay inside the window, never over an amount.
6. Card shortage: amount on the line of the card name.

Also: «همه‌ی خروج‌ها» had a stray box around it; gold buttons have dark text; the count reminder is a quiet pill;
«خرج‌های نیاز به بررسی» has its amounts in one column on the left.

## 3. Other pages
* «گزارش صندوق» → «همه‌ی روزها»: the open day was white on cream; now dark on cream.
* Void records (all timelines) and old starts of the warehouse: grey / dashed instead of faded.
* Counterparty page: amounts of 11 digits and more stay inside the summary box.
* Suppliers: amounts of 13 digits and more are never under 16 px (the tiles of that list become wider, still equal).
* Personnel: «تسویه‌نشده» was cut off on a phone; the title wraps now. Hint text darker.
* «حساب با مرکزی»: «منتظر تأیید» touched the button above it. For the central manager the timeline had links to branch
  pages that answer 404 for that role; now plain text (access unchanged).
* Timelines on a phone: name on the right, amount on the left of the same row (before: amount first, name under it).
* Counterparty «حذف کامل»: the button had red text on dark red; now white on red.
* Users, balances and sources lists: neighbours have the same height.

## 4. Cleanup
* CSS: about 60 classes used by no page removed from `app.css` / `home.css`.
* Python: unused imports; `DaySummary.entered_shift_labels`, `DebtSummary.total_abs`, `PartnerExitBox.title_names`,
  `DaysField`, `HalfDaysField` (used nowhere). `tests_t065` no longer looks for the removed class `.inv-row__date`.
* No unused template or static file found.
* Not deleted, for the owner to decide: `test-t075.tmp` (ignored by git), the three `site-upload-*.zip` files and two
  `yalda-*.jpeg` pictures (not tracked), `_parked_T-026/` (D-055: keep); `create_barat` / `update_barat` (D-055: keep) and
  other helpers that only tests use.

## 5. How it was checked
A scratch copy with invented data (amounts up to 15 digits). A script opened every page a role can reach by links, once per
kind of page, at 390, 820, 853 (= 1280 at 150 %), 1024 (= 1280 at 125 %) and 1280 px, closed and with every fold open, and
measured: page width, cut or overlapping text, text size, contrast, equal neighbours, picture over text.
Kinds of page opened: owner 305, partner 190, accountant 94, branch managers 57–58 each (Fatemi and Shahin at 390 and
1280 only), central manager 43. At the end nothing open was found, except repeated titles that belong to different sections
(for example «شعبه فاطمی» under the sales and under «حساب با مرکزی»), which stay. The home page, the warehouse pages of
T-093b, messages, sales files, analysis, purchases, suppliers and «حساب با مرکزی» were also looked at by eye.

## 6. Tests
Full suite once with `--parallel`: 1016 run, 1016 passed, 0 failed; `check`: no issues; `makemigrations --check --dry-run`:
no changes. After it only CSS and two templates changed (phone timeline rows, two button rows, the delete button); related
tests again: 325 run, 325 passed. Balances of all accounts, code before and after, on two copies: 0 different.
finance-reviewer not run: no money logic changed (AGENTS §4a).

## 7. Migrations the server gets in the coming update
Since tag `v1.8-final` (12; no table or column is removed, `central/0011` changes one field, `central/0012` and
`warehouse/0002` also fill data):
`accounts/0007_t092b_central_debt_view`, `central/0011_t092_item_invoice_lines`, `central/0012_t093a_line_purchase_price`,
`files/0003_t093c_messages`, `finance/0006_t093c_exit_names`, `parties/0015_t093b_return_item`,
`salesfiles/0001_t093c_sales_files`, `salesfiles/0002_t093c_same_file`, `warehouse/0001_t092_items`,
`warehouse/0002_t092_starting_items`, `warehouse/0003_t093a_groups_additives_purchases`,
`warehouse/0004_t093b_central_stock`.
If the server is still on `v1.7`, also `core/0008_t090_deleted_record`. The version now on the server is not recorded here.

## 8. Not checked
Real iPhone Safari; real zoom of a browser window (the same widths were used instead, and CSS zoom on the home page);
pages reached only after sending a form.

## 9. Next step
Owner: phone + desktop look, then the server update. The dev database is still not migrated for T-093b (waits for the
owner's answer).

(Superseded 1405/10/05 (2026-12-26): the owner agreed; backup `backups/pre-T093b/`, then `warehouse/0004` and `parties/0015` applied to the dev DB; balances the same as before.)
