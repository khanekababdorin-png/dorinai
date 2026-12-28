# T-102 — «سهم خروج‌ها» = withdrawals, the main dashboard = now, the T-101 guard both ways

| Field | Value |
|---|---|
| Owner prompt | 1405/10/07 (2026-12-28) |
| Decision | D-120 (docs/BUSINESS_RULES.md, WORKLOG) |
| Change history | W-122 |
| Branch | feature/shahin-central-account-files |
| Status | review |

## 1. Goal
(1) Wording: the share opening is money already WITHDRAWN, never «مانده». (2) Start date inside a month: tell the
owner about exits before it, offer «شروع از اول ماه». (3) Opening form: total amounts, live preview with the same
calculation. (4) The main dashboard always shows the current state. (5) The T-101 mismatch guard in the reverse
direction (done first, own commit).

## 2. Already built? / check before changing
Not built before (WORKLOG / BACKLOG checked; T-102, D-120, W-122 were free). The formula was checked first, as asked:
`finance.shares.view` ADDS the opening (`before = opening + withdrawals from the start to last month`, `total =
before + this month`); no case subtracts it or treats it as remaining. The formula was not changed. Proof: the test
`finance/tests_t102.ExistingOpeningsUnchangedTests` (three groups, openings in Aban, mid-Aban and Azar, exits in both
months) also passes when `shares.py` of the T-101 commit 651e1b6 is put back (run in T-102, then restored).

## 3. What was built
- **Part 5** (commit b1964dd): `owner.record_edit._check_stored_doc` — before `form.save`, the STORED central payment
  (for a barat: its payment) and its STORED expense; `doc_mismatch` not empty → BusinessError (`mismatch_message`), for
  every field, also note only. `central.services.edit_direct` DIRECT_CARD calls `check_expense_change` (as
  DIRECT_SUPPLIER). `resolve_doc` stays the only way; the owner may still void; a matching document edits both ways.
- **Part 1**: `templates/finance/_share_sides.html` (one partial for the page and the preview): «برداشت ماه‌های قبل»,
  «برداشت این ماه», «جمع برداشت» (the big figure, once), «هر سهم»; start inside the month (not the 1st): «برداشت پیش
  از <date>» / «برداشت از <date>» (`GroupView.mid_start`). Docstrings / comments in `finance/shares.py`, BUSINESS_RULES
  D-117 (6).
- **Part 2**: `shares.start_gap` (reads `withdrawn` / `unpriced`, nothing stored); block on «سهم‌ها و شروع» with each
  side's sum and «شروع از اول ماه» (`shares.start_from_month_first` → `set_opening`: same amounts, new version, audited,
  «برگشت» works); owner-only line with a link on «سهم خروج‌ها»; a group without an opening suggests the 1st of the
  current month.
- **Part 3**: form labels «کل برداشت X پیش از تاریخ شروع (ریال، تقسیم‌نشده بر سهم)»; preview URL `exits:share_preview`
  (GET, owner only, 404 otherwise) → `shares.preview` → the same `view` with an unsaved opening for the current month;
  empty / invalid fields named; `static/js/shares.js` only fetches the server's HTML and ignores late answers.
- **Part 4**: `home.services.build(now=)` — no `day` any more; today for «خروج‌ها», «حساب با مرکزی», central costs,
  counterparty debts; `report_day` for sales, contest / target, charts, the monthly shortage / surplus, «سایر».
  `core.dayselect.is_dashboard`: the middleware neither reads nor remembers a day on the two dashboard addresses.
  Card links with an explicit `?date=`: «حساب با مرکزی» (each branch tile), «ثبت خروج», «خروج کالا», «سهم خروج‌ها»,
  «حساب شعب با مرکزی» (owner «سایر»); already dated: the sales history (cash report of each day), «صفحه‌ی کارت» in the
  card warnings. Other dashboard links open pages without a day (contest, warehouse, messages, counterparty
  statements, waiting items, «تحلیل فروش» / «فایل فروش» buttons — not a card with a day). Central manager's first page
  (`office:branch`) reads no chosen day; the accountant's first page is itself the date + branch chooser: both left
  unchanged (checked in the code).

## 4. Existing tests changed (expected the dashboard to follow the date)
`home/tests.py` (`page()` stands the clock on the day: `on_day`), `home/tests_t085.py`, `home/tests_t088.py`,
`home/tests_t092b.py` (`build(now=)`), `owner/tests_t092.py` (`test_chosen_date_wins` → `test_chosen_date_no_longer_wins`),
`core/tests_t100_day.py` (dashboards out of the walker's dated pages; the partner chooses on the cash page),
`finance/tests_t060.py` (+ `MtdBase.dashboard_on`), `finance/tests_t061.py`, `finance/tests_t066.py`,
`core/tests_t063.py`, `branch/tests_multibranch.py`, `finance/tests_t093c.py`, `personnel/tests_t067.py`.

## 5. Open
- Look on phone (390px), tablet (820px) and desktop (1280px) — NOT done by Claude Code: starting the app on a
  separate throwaway database (to avoid the owner's real openings in the dev DB) was refused by the permission
  system. Owner: «سهم خروج‌ها» (owner, a partner, O, H), «سهم‌ها و شروع» (form, preview, the block «شروع از اول ماه» when
  a start is mid-month), the dashboard after choosing an old day on the cash page.
- No migration. Nothing to do on the server beyond the normal update.

## 6. Tests
New: `central/tests_t102.py` (part 5: amount / date mismatch × payment / barat ✎ × note / amount; central page edit as
manager and owner; matching documents still edit), `finance/tests_t102.py` (owner example, 3 groups × opening only /
exits / next month / month before / mid-month, live update, before/after, page text per role, settings labels,
preview = page after saving, per-dang example 100 / 25 / 67 A red, empty / invalid / after the month / 404, amounts as
typed, «شروع از اول ماه»), `home/tests_t102.py` (5 roles × old day same month / other month, «date» in the address,
card links, menu links, 10:00 / 16:00, the 1st at 10:00, counterparty debts today, A / F / M = «برداشت این ماه»).

## 9. finance-reviewer (one run): VERDICT PASS
- [WARN, not done] «شروع از اول ماه» has no extra line saying that it counts those exits twice if they are already
  inside the typed amounts. The block already says «فقط اگر داخل مبلغ‌های بالا باشند حساب می‌شوند»; it is display only,
  the owner's own tap, and «برگشت» undoes it. Left for the owner to decide (BACKLOG §5).

## 8. Test result (exact)
Full suite once at the end, `manage.py test --parallel auto`: 1269 run, 1269 passed, 0 failed (473 s);
`manage.py check`: no issues; `makemigrations --check --dry-run`: no changes. (Two earlier full runs stopped on older
tests that expected the dashboard to follow the date — `branch/tests_multibranch.py`, `finance/tests_t093c.py`,
`personnel/tests_t067.py` (exact link text) — changed and listed in §4.)
