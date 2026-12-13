# T-012 — Central manager dashboard v1 + central invoice confirmation

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 as written in the execution prompt (system date 2026-12-13 = 1405/09/22; see D-025 note on the date) |
| Written by | Claude Desktop (PM) — execution prompt given to Claude Code; this file created by Claude Code from that prompt |
| Approved by | Owner, 1405/09/23 (as stated in the prompt: "owner-approved, source: owner"), including the owner CORRECTION: the central manager sees no balance |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | W-023, D-030, T-007 gap 3, CLAUDE.md §7, §14 («Access separation», «حساب با مرکزی»), §19 |

## 1. Goal (هدف)
A dashboard for the central manager to record invoices to each branch, and a two-sided confirmation: an invoice counts in the branch–central balance only after the other side confirms it. Central manager sees no balance.

## 2. Acceptance criteria (معیار پذیرش)
- [x] Central dashboard: one tab per branch from the DB; «ثبت فاکتور» (date, amount, optional number/note); its invoices with status and the branch's correction reason; no balance anywhere
- [x] Central-recorded invoice pending until the branch confirms; «درخواست اصلاح» with required reason; central edits -> pending -> branch confirms again; never deleted, cancel with reason
- [x] Reverse: branch-recorded invoices need central-manager confirmation; existing invoices migrated as confirmed
- [x] One balance function (confirmed invoices only) for branch tab and owner page
- [x] Edit window for both managers (one rule incl. backfill), owner unlimited
- [x] Access: central manager only its dashboard (404 elsewhere); branch manager own branch only; all actions audited
- [x] Dev central-manager user if none exists (see §7 on the password)
- [x] Tests for every branch, full suite, check, makemigrations --check; docs

## 5. Execution prompt (PM → Claude Code)
Given in chat (T-012, owner-approved 1405/09/23, with the owner correction); summarised in §1–2.

---
<!-- Below: written by Claude Code. -->

## 6. Impact (where the branch–central balance is read or written)
- Read: `central.services.balance()` (branch tab «حساب {شعبه} با مرکزی» `central/views.home`, payment page `payment_form`, owner overview `/owner/central/`) and `central.services.ledger()` (branch tab history). Both now count only confirmed invoices — one place, so all pages agree.
- Written: `central.services.save_invoice` / `void_invoice` (branch pages + new central dashboard), `record_transfer_invoice` (owner only, future warehouse; confirmed), payments/barats/returns/opening (unchanged), central expenses from exits (T-010a, unchanged).
- Not touched: payments, barats, returns, openings, the T-010a central-expense rule, branch sources.

## 7. Implementation report (گزارش اجرا)
- Model `CentralInvoice`: `status` (pending / confirmed / needs_correction), `created_side` (branch / central / owner), `review_note`, `reviewed_by/at` (migration `central/0005`); data migration `central/0006`: every existing invoice = confirmed, side from its creator's role.
- `central/services.py`: `user_side`, `can_edit_invoice_day` (central manager uses the same `edit_window_start` as branch managers), `can_modify` (recording side or owner, window, not void), `can_review` (other side or owner, pending), `save_invoice` (central/branch -> pending; owner -> confirmed; edit -> pending, reason cleared), `save_central_invoice` (no categories: description «فاکتور مرکزی [شماره …]», category «سایر اقلام»), `confirm_invoice`, `reject_invoice` (reason required), `void_invoice` (recording side or owner), `awaiting`; `balance()` and `ledger()` count only confirmed.
- Central dashboard: `central/office_views.py` + `office_urls.py` at `/central-office/<branch>/`; decorator `central_office_required` (central manager or owner; others 404); `owner_required` returns 404 (not 403) for the central manager; login sends the central manager to its dashboard; its menu = one tab per branch; owner menu item «داشبورد مرکزی».
- Branch tab «حساب {شعبه} با مرکزی»: box «فاکتورهای مرکزی در انتظار تأیید شما» with «تأیید» / «درخواست اصلاح»; box for branch invoices central asked to correct; status pills in lists and ledger («در مانده حساب نشده»); invoice page shows status, reason, confirm/reject.
- Dev DB: no central manager existed; user `central` created with NO usable password (`set_unusable_password`). The prompt asked to print a password in the terminal; that would put the secret in the AI's view, against D-018, so instead the owner sets it (see §9). Creation is in the audit log.

## 8. Test results (نتیجه تست)
- New `apps/central/tests_t012.py` (9 tests): create → pending (not counted) → branch confirms → balance up, same figure on the owner page, for every branch; reject (reason required) → central edits (before/after in audit) → confirm; payment reduces; cancel keeps the record; branch-recorded invoices need central confirmation in every branch (incl. reject → edit → confirm); owner invoice confirmed at once; data migration keeps old invoices confirmed; central manager pages contain no balance/debt words or amounts and other pages are 404; branch manager own branch only; edit window for both sides (outside / yesterday / future), owner unlimited, confirmation not date-limited.
- Updated older tests for the new rules: branch-recorded invoices are confirmed by a central manager in `central/tests.py` and `parties/tests.py`; central manager gets 404 (was 403) on owner pages in `central`, `parties`, `files`, `website` tests; `branch/tests.py` test_02d now checks the central manager's dashboard has no sales/cash/balance.
- `manage.py test`: 254 run, 254 passed, 0 failed. `check`: no issues. `makemigrations --check --dry-run`: no changes.
- Browser check: NOT done — the Chrome extension was not connected. Pages reuse existing styles (one-column form with pinned save bar, card tables).

## 9. Open issues / questions for PM/owner
1. Dev user `central` has no password yet. The owner sets it in the terminal: `! D:\dorinai\.venv\Scripts\python.exe D:\dorinai\src\server\manage.py changepassword central` (or via user management «تغییر رمز»).
2. Owner-recorded invoices are confirmed at once (owner authority). Confirm, or should they also need the other side?
3. Editing a CONFIRMED invoice (by its recording side, inside the window) sends it back to pending, so it leaves the balance until confirmed again. Confirm.
4. Confirm / «درخواست اصلاح» are not limited by the invoice date (a branch can confirm a 3-day-old central invoice). Confirm.
5. The owner can also confirm / ask for correction on either side.
6. The central dashboard shows the last 50 central invoices per branch (no paging yet).

## 10. Next step
PM review and owner acceptance; owner sets the `central` password.

## 11. Final status (وضعیت نهایی)
(PM, after owner acceptance)
