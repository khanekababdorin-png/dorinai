# T-100 — Partner shares, goods exits, messages, central expenses, dates

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/06 (2026-12-27) — written by the owner directly (overnight prompt, items 1–6) |
| Approved by | Owner, 1405/10/06 (2026-12-27) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8; no server update) |
| Related | D-117 (this task), D-116 / T-095 (navigation), D-111 / T-093c (messages), D-093 / T-074 (exit access), D-087 / T-085 (central-expenses window) |

## 1. Goal
The owner's prompt, items 1–6: the selected date never changes between pages; the central-expenses window counts every
central expense a branch paid; partners see every message; an optional «توضیحات» on each night's cash report; goods
exits (A, F, M from central; O, H from their own branch); the share balance of exits (display only).

## 2. Acceptance criteria
The owner's prompt, items 1–6, «Database», the proof / tests / review rules and the report rules — business rules in
docs/BUSINESS_RULES.md D-117.

## 3. Already built? (checked WORKLOG / BACKLOG first)
None of the six items was built before. Item 1 had an earlier partial fix (T-072: the chosen day stayed only for the
menu links of the cash report and the card pages; T-095: the switchers keep the page and its address keys) — the cause of
the newer pages losing the day was found there (see §7). The central-expenses window existed (T-085) with only
«خروج مرکزی». No part was skipped as a duplicate.

## 4. Choices made (safest option, owner may change)
1. Item 1: the chosen day is remembered per user session until the calendar day changes (next morning every page opens
   on its own default again: today; the home page keeps its 15:00 rule). Choosing a day on any page replaces it (today
   included). Pages that take a day now open on the chosen day also when the address has none (e.g. «حساب با مرکزی»
   shows the balance up to the chosen day, as its date chip already allowed). A form being saved is never touched.
   A NEW-record form that takes its first date from the address (e.g. a new cash closing) now opens on the chosen day
   instead of today; the date is shown and can be changed (finance review WARN, accepted as «the day never changes»).
2. Item 2: «central expense paid by a branch» = exactly the records that already lower the branch's debt to central:
   «خروج مرکزی», payments to central staff, and a «پرداخت به مرکزی» made from an ordinary expense (rent, bills,
   «متفرقه» …). NOT counted: the direct «پرداخت بدهی به مرکزی» (money sent to central — auto expense, or an expense
   titled «پرداخت به مرکزی»), «پوز X» payments and barats to a central supplier (central's purchase debt). A branch shows
   the window when it has the «خروج مرکزی» title or any such cost in the last four months.
3. Item 3: the OLD branch messages (T-009, `BranchMessage`, read only since T-093c) stay owner only; partners see every
   message of the current system (all of «همه‌ی پیام‌ها» + every conversation with its replies).
4. Item 4: the accountant does not see the «توضیحات» (not named by the owner). It is written by whoever may write that
   day's cash report (same day rule); a change keeps the old version.
5. Item 5: partners may record goods for any of A, F, M (their existing exit right is «همه»); the central manager may not.
   Any user who already records O / H exits (owner, partner, that branch's manager with «همه» or «فقط خودش» = O / H) may
   record their goods. The writer or the owner voids («ابطال», with a reason); the owner's «حذف» is restorable. Goods
   appear in the person's exits on the home window (value counted only when priced; «کالا» pill; «بدون قیمت» shown).
6. Item 5: the price = the same central-to-branch calculation as an item invoice on that date (`warehouse.pricing`
   `inputs_for` + `price_of`), per unit of the item (kg or piece); value rounded half up to whole rial.
7. Item 6: a goods exit without a price is not counted and marks that side «ناقص — N کالا بدون قیمت» (never zero).
   Group 2 / 3 count the branch person's goods taken from that branch (O / H); central goods count in group 1 only.
   Ties at the top are all red. «برای برابر شدن» = highest per-share × own share − own withdrawn (half up).
8. Item 6: the month shown is the month of the selected day; «مانده از ماه‌های قبل» = opening amount + withdrawals from
   the start date to the end of the previous month. A month that ends before the start date shows only its withdrawals.
10. Item 6: the page is named «سهم خروج‌ها» (not «تراز …»): the home page must never show «تراز / سود / زیان» (an
   older owner rule, checked by `branch/tests.py` test_06).
9. Item 6: the O / H person = a branch manager whose exit letter is that side of a branch group, at that branch.

## 5. Migrations (new)
`branch/0031_t100_cash_note` (schema), `finance/0007_t100_goods_exits_shares` (schema), `finance/0008_t100_share_groups`
(DATA only: the three groups and their shares; the branch found from its exit titles). Data and schema are separate
(PostgreSQL rule, AGENTS.md §4). No committed migration was edited.

## 6. Proof: existing figures unchanged
* Copy of the dev DB, before = OLD code (git worktree of c227c97), after = NEW code + the 3 migrations: table counts,
  branch ↔ central balances (with parts), every main source, every supplier account, central + branch stock of every
  cold item, partner-exit boxes — identical (diff: only the shell's header line). The dev data holds no money figures
  (all zero), so a test also proves it with real flows: `GoodsExitTests.test_existing_figures_identical` (an item
  invoice, partner exits, «خروج مرکزی», supplier openings; then every T-100 action: debts, card / source balances and
  branch ↔ central balances identical, stock lower by exactly the goods taken).
* The dev DB itself was not migrated (blocked, see §8); the copy in `backups/t100-rehearsal/` was.

## 7. Implementation report
- Item 1 — cause: the chosen day lived only in the address and only the cash-report / card menu links carried it
  (`context_processors.with_day`); every newer page, the switchers of other pages, «بازگشت», redirects after saving and
  the browser's back opened today again. Fix in ONE place: `apps/core/dayselect.py` (`SelectedDayMiddleware`, in
  `settings.MIDDLEWARE`). Test `apps/core/tests_t100_day.py` walks every menu / tab / switcher / «بازگشت» link per role
  without «date» in the address and checks the date chip (or the home / analysis day) on every page; plus branch
  switch, back, return after saving, a new choice, the next day; it fails on the old code (checked).
- Item 2: `central.services.paid_central_costs` (THE one list) read by `home.services.central_costs`; sheet text.
- Item 3: `files.messaging.sees_all` (owner + partners) in `visible_to` / `others`; «همه‌ی پیام‌ها» for partners
  (third tab); unread marks only the reader's own row (unchanged).
- Item 4: `branch.CashDayNote` (versions), `branch.services.cash_note` / `save_cash_note` / `sees_cash_note`, view
  `cash_note_save` (`branch:cash_note`), box at the bottom of `branch/cash.html`, CSS.
- Item 5: `finance.GoodsExit`, `finance/goods.py` (rules), `warehouse.stock._goods_moves` (central + branch stock),
  `owner/delete.py` (delete / restore), `finance.services.home_exits` (goods in the person's exits), page «خروج کالا»
  (`exits:goods`, `finance/goods.html`).
- Item 6: `finance.ShareGroup` / `ShareSide` / `ShareOpening`, `finance/shares.py`, pages «سهم خروج‌ها»
  (`exits:shares`) and «سهم‌ها و شروع» (owner, `exits:share_settings`); links on the home «خروج‌ها» window.
- `.claude/agents/finance-reviewer.md`: T-100 rules.

- finance-reviewer: 1 BLOCKER — the warehouse stock timeline named the partner (and the writer) of a goods exit for the
  accountant, the central manager and managers without that letter → fixed in `warehouse.stock.history` (person and writer
  only through `finance.goods.visible`, otherwise a neutral «برداشت کالا» with the amount), test
  `test_stock_history_hides_the_person_from_others`. WARNs: double-submit token now also matches the writer (fixed); the
  new-form date (choice 1, documented); the data migration's reverse step deletes only its own seed rows (rollback only).
- `apps/files/tests_messages.py`: two older tests encoded «only the owner sees all» — updated to D-117 (partners see all,
  a partner who only reads cannot reply, unread marks unchanged).

## 8. Not done / not checked
- The old branch messages (T-009) stay owner only (choice 3).
- PostgreSQL itself was not run here; the data migration is separate from the schema migrations.
- The dev DB (`data/dev`) was NOT backed up / migrated: the step was blocked by the permission check. Owner: back it up
  and run `manage.py migrate` (3 new migrations) before `run_dev.ps1`. Rehearsed on a copy (§6): OK.
- Look check: desktop width only (owner pages «سهم خروج‌ها», «خروج کالا», cash «توضیحات» on a copy with invented
  records). 390 px and 820 px NOT checked: the browser window could not be narrowed below 513 px and frames are blocked by
  the app's own security headers. The «سهم» line was fixed (mixed letters / digits) after the screenshot and not re-seen.

## 9. Tests
New: `apps/core/tests_t100_day.py` (7), `apps/finance/tests_t100.py` (20).

## 9b. Results
Full suite once at the end (--parallel): **1185 run, 1185 passed, 0 failed**; `check`: no issues; `makemigrations --check
--dry-run`: no changes. Two earlier full runs stopped at the first failure (the parallel runner on Python 3.15 cannot
report a failure) — an old banned-word test (fixed by the rename, choice 10) and an old message test (fixed) — they were
not complete runs. Related files during work: `tests_t100` 20 OK, `tests_t100_day` 7 OK, `apps.files` + `apps.branch.tests`
67 OK.

## 10. Questions for the owner
1. Should the accountant also see the cash report «توضیحات»? (now: no)
2. Should the old branch messages (before T-093c) also be shown to partners? (now: owner only)
3. Should a partner record goods only for their own letter, or for A, F, M as now?
