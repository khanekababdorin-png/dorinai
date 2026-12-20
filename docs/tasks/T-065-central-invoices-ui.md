# T-065 — «حساب با مرکزی»: one «منتظر تأیید» button, confirmed invoices as slim rows, history at the bottom

| Field | Value |
|---|---|
| Source | Owner prompt 1405/09/29 (2026-12-20) |
| Decision | D-081 (UI only; no business, money, access or data change) |
| Scope | all 3 branches + owner (shared page `central/home.html`, no per-branch code) |
| Status | review |

## 1. Duplicate check (before work)

WORKLOG / BACKLOG: nothing earlier about these three items. No question needed.

## 7. Implementation report

1. **History** (`templates/central/_history.html`, new): the «سوابق حساب» table is inside a closed `<details
   id="history">`; its summary is ONE «سوابق حساب» button; included as the LAST item of `central/home.html`.
2. **One «منتظر تأیید» button** (`central/home.html`, `central.views.home`): the old sections «فاکتورهای ورودی از
   مرکزی», «در انتظار تأیید شما» and «درخواست اصلاح کرده» became one box «فاکتورهای مرکزی» (+ ثبت فاکتور kept). The
   button shows a badge = number of invoices waiting for THIS viewer's confirmation (`services.awaiting`, unchanged
   rule: a branch manager confirms central-made invoices, the central manager branch-made ones). Opening it lists those
   with «تأیید» / «درخواست اصلاح», then «تأییدنشده‌های دیگر» read only (pending for the other side, needs correction,
   with the reason). The owner dashboard's «بررسی» link (`#awaiting`) opens the box.
3. **Confirmed invoices** as slim dark rows like the past-day boxes (`.inv-row`): items (description + category, e.g.
   سردخانه / انبار) on the right, only the amount on the left, the date as a small gold tab on top. Last 30; voided
   invoices are not in this list (still in the history and on their own page).
4. `app.js`: after confirm / reject the user is back with the box open (T-064 return, box remembered by id; reject page
   counts as an edit page); a `#id` link opens a closed panel. `app.css`: badge, pending box, rows, history button.

Not changed: the central manager's own page `central/office_branch.html` (a different invoice form).

## 8. Test result

* New `apps/central/tests_t065.py` (4 tests): badge count 2 → 1 after a confirm, 2 confirm + 2 reject inside the box,
  old sections gone, confirmed row (date tab → items → amount only), zero badge + branch-made pending read only,
  history = one closed panel at the very bottom (owner + 3 managers), script / style hooks.
* `apps/finance/tests_t029.py`: the page-order assertion now expects history LAST (D-081 changes the T-029 order;
  marked Superseded in the test).
* Full suite (`--parallel`): 571 run, 571 passed, 0 failed. `check`: no issues. `makemigrations --check`: no changes.
* Browser check NOT done (Chrome extension not connected).

## 9. Review notes (finance-reviewer: PASS, 2 WARN, no blocker)

* WARN 1 — **owner question**: voided invoices are no longer in the invoice box (the old list showed them with
  «باطل‌شده»). They are not lost: they stay in «سوابق حساب» (with the pill) and on their own page. Options: accept, or
  add a small read-only «باطل‌شده» list in the box.
  **Owner decision 1405/09/29 (2026-12-20): accepted (option A).** Voided invoices stay only in «سوابق حساب» (and on
  their own page). No code change.
* WARN 2 — fixed: `tests_t065` now really creates a branch-made invoice (the old test data was invalid), asserts it is
  pending for the central side, listed read only with no confirm / reject for the branch, and confirmable by the owner.

## Owner check

1. «حساب با مرکزی»: a «منتظر تأیید» button with a red number; tap it → تأیید / درخواست اصلاح.
2. Under it, confirmed invoices in dark slim rows with the date as a small tab on top.
3. At the very bottom, one «سوابق حساب» button opens the history.
