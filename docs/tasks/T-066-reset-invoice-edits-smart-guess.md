# T-066 — Card reset, two-sided edit of confirmed central invoices, smart guess for big differences

| Field | Value |
|---|---|
| Source | Owner prompts 1405/09/29 (2026-12-20): plan (options), choices 1A / 2A / 3A, card-reset addition, smart-guess rules |
| Decisions | D-082 (card reset), D-083 (smart guess), D-084 (invoice edit proposals) |
| Scope | all 3 branches + central + owner (shared code; no per-branch code) |
| Status | review |

## 1. Duplicate check

Item 1 partly existed: «شروع از صفر» (D-037) for cards, supplier accounts and branch↔central. The owner then
specified two buttons per card (owner dashboard), built ON it. Items 2 and 3: nothing earlier.

## 7. Implementation report

1. **Card reset (D-082)** — `apps/owner/restart.py`: `reset_preview(t, mode, start)` (new balance today, records that
   become view-only), `card_reset(...)` (= `restart()` with the mode's typed phrase «ریست کامل» / «ریست با مانده
   واقعی»; ZWNJ / «ٔ» / «ه‌ی» accepted), `reset_log`. Page `/owner/cards/<pk>/reset/` (`owner/card_reset.html`): two
   boxes with preview + confirmation, undo, history, «سوابق قبلی». Link «ریست» under each card in the owner strip.
   «ریست با ماندهٔ واقعی» needs last night's real balance; if missing the page says so (never 0).
2. **Edit proposals (D-084)** — model `CentralInvoiceChange` (migration `central/0009_t066_invoice_change`,
   additive; one open proposal per invoice by a partial unique constraint). Services `can_propose`, `propose_change`,
   `can_review_change`, `approve_change`, `reject_change`, `awaiting_changes`, `open_changes`, `pending_changes`.
   `save_invoice` now refuses a non-owner direct edit of a CONFIRMED invoice (it used to send it back to «pending»,
   removing it from the balance). Owner edit and void close an open proposal (kept as «کنار گذاشته‌شده»). Branch:
   «پیشنهاد اصلاح» on the invoice page; proposals in the «منتظر تأیید» box (badge counts them), «قبل ← بعد».
   Central manager: proposals section, «پیشنهاد اصلاح» on confirmed invoices of both sides. Owner dashboard: list.
3. **Smart guess (D-083)** — `apps/finance/guess.py` (read only): trigger only above the owner's threshold (card:
   month-to-date figure vs allowance; cash: day «کسر و اضافه» vs «سقف کسری روزانه»); candidates = every entered
   amount (card: inflows, expenses, exits, supplier payments, last real balance of the period; cash: typed rows, «پوز X»
   rows, وجه مانده / پرداختی); variants = one zero inserted / removed, neighbouring digits swapped; lunch / dinner swap
   for the cash report; normal = median of the past 30 daily differences; tolerance = max(|normal|, 1 % of the
   difference, 50,000 rial); exactly one amount pair → hint, else nothing. Shown: card page / cash page (everyone who
   opens it), owner dashboard box, partner-only box «گزارش کسری و حدس هوشمند» on the branch dashboard.

Not changed (owner questions, §9): the existing manager warnings (D-065 cash, D-073 card) and the void of a confirmed
invoice. (Superseded 1405/09/29 (2026-12-20): answered — items 4–7 below.)

4. **Manager alerts removed (D-085)** — `accounts.User.sees_shortage_alerts` (owner + partners): manager gets no
   «هشدار کسری صندوق» / «هشدار کسری کارت» after a save and no red / green month-strip cells. Owner alerts unchanged.
5. **Void request (D-084a)** — `CentralInvoiceChange.kind` («اصلاح» / «ابطال») + `void_reason` (migration
   `central/0010_t066_invoice_void_request`, additive). `propose_void`; `void_invoice` refuses a non-owner void of a
   confirmed invoice; `approve_change` voids it. Branch and central «ابطال» on a confirmed invoice = «پیشنهاد ابطال».
6. **Cash day tools (D-086)** — `branch.services.move_cash_column(request, loc, day, src, dst)`: the saved report
   changes column (swap if the target is saved); refused if a «وجه مانده» / manual central payment would end up inside
   «جمع»; audit `cash.move_column`. `clear_cash_day` (void_closing for each, audit `cash.clear_day`) and
   `undo_clear_cash_day` (restore_closing). View `branch:cash_day_tools`; a bar under the cash box: per saved column
   «← شام» / «← جمع کل» (⇄ = swap) with confirm, «پاک کردن این روز», «برگشت پاک کردن این روز».
7. **Bold heads** — «ناهار», «شام», «جمع کل» (the total column head now reads «جمع کل»), burgundy, heavier font.

## 8. Test result

* New `apps/finance/tests_t066.py` (11 tests): reset full (preview, wrong phrase refused, done, old opening kept, undo)
  in 3 branches; reset with real (missing → refused; ZWNJ phrase accepted; balance = real); owner only + strip link;
  guess variants / search (owner example 18,110,000 toman); card guess on page, partner box yes, manager dashboard no,
  owner box; no hint below threshold, figures unchanged; proposals: branch proposes → balance unchanged → central
  approves → new amount (3 branches); central proposes → branch rejects; one open proposal, same side replaces, owner
  edit and void end it, history kept; pending invoice still edited directly.
* `apps/central/tests.py`: the edit test now expects a proposal + approval (D-084 note).
* Full suite (`--parallel`): 582 run, 582 passed, 0 failed. `check`: no issues. `makemigrations --check`: no changes.
* Owner answers: new `apps/branch/tests_t066.py` (7: move lunch→dinner→total in 3 branches + undo, swap keeps the day
  total, dinner→calculated total, refused when «وجه مانده» would hide, clear + undo in 3 branches, other branch 404 /
  owner allowed, bold heads); `finance/tests_t066.py` +3 (void request approved in 3 branches, central request
  rejected + direct void refused + owner direct, pending voided directly). Updated (T-066 notes): `branch/tests_t054`,
  `core/tests_t063`, `finance/tests_t060`, `finance/tests_t061` (manager no warning / colour; partner / owner yes),
  `central/tests`, `central/tests_t012` (void = request + approval).
* After the finance-reviewer fixes: `branch/tests_t066.py` 9 tests (+ barat follows the moved report in 3 branches,
  undo refused all-or-none when the column has a new report, undo only once).
* Full suite after the answers and fixes (`--parallel`): 594 run, 594 passed, 0 failed. `check`: no issues.
  `makemigrations --check`: no changes.
* Browser check NOT done (Chrome extension not connected).

## 9. Review notes / owner questions

* (Answered 1405/09/29: question 1 → D-085 remove for managers; question 2 → D-084a void = request.)
* Owner question 1: the shortage report «owner + partners only» — the managers still get the existing warnings after a
  save: «هشدار کسری صندوق» (D-065) and «هشدار کسری کارت» (D-073), and the red cells of the month strip. Not changed;
  remove them for managers?
* Owner question 2: void of a CONFIRMED central invoice — keep direct (as now) or make it a proposal too?
* finance-reviewer (owner answers part): PASS with 7 WARNs. Fixed: «تأیید ابطال» text on void requests; no file
  attached to a confirmed invoice by a proposal; swapped report stamped updated_by; `cleared_closings` ignores a clear
  already undone and reports deleted for another reason; confirm text explains that ناهار / شام beside «جمع» sit inside
  it (and count separately again when «جمع» is moved away) — the existing T-024 rule, unchanged; tests added (barats,
  undo conflict). Not changed: moving a column INTO «جمع» can make the other shift's money count only inside «جمع»
  (same as saving «کل شیفت» today) — owner may ask for a block instead of the confirm text.

## Owner check

1. Owner dashboard → a card's «ریست» → preview, type the phrase, then «برگشت» brings it back.
2. Branch: «پیشنهاد اصلاح» on a confirmed invoice; the debt stays; central approves → new amount.
3. A card with a big difference caused by one wrong amount shows «حدس هوشمند» on its page.
