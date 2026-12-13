# T-008 — Month sales with date picker, per-source expense form, inline invoice

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 as written in the execution prompt (system date 2026-12-13 = 1405/09/22; see D-025 note on the date) |
| Written by | Claude Desktop (PM) — execution prompt given to Claude Code; this file created by Claude Code from that prompt |
| Approved by | Owner, 1405/09/23 (as stated in the prompt: "owner-approved, source: owner") |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | W-017, T-007 (gaps §9 items 1, 2, 5), CLAUDE.md §14 (Branch dashboard UI, D-023 standing rule) |

## 1. Goal (هدف)
On all three branch dashboards: (1) tab «گزارش صندوق» gets a Jalali date picker and the month's daily sales up to that day with the month-to-date total; (2) each source card on tab «خرج‌کردها و موجودی کارت‌ها» gets its own expense form with the source pre-set; (3) each account on tab «طرف‌حساب‌ها» gets an inline «ثبت فاکتور».

## 2. Acceptance criteria (معیار پذیرش)
- [x] Items 1–3 on all three branches through the shared template/engine; no per-branch code
- [x] Same save services, validation and owner review; no change to calculation rules, permissions or the edit/backfill window
- [x] Usable at 390px (no horizontal page scroll)
- [x] Tests for each item on all three branches incl. own-branch-only and "pre-set source/account cannot be another branch's"
- [x] Full suite, `check`, `makemigrations --check` (§8)
- [x] Docs: this file, WORKLOG W-017, CURRENT_TASK, T-007 gap 3 recorded as standby, CLAUDE.md §14 note

## 3. Constraints (محدودیت‌ها)
- Must NOT change: calculation rules, permissions, edit/backfill window, models, migrations.

## 5. Execution prompt (PM → Claude Code)
Given in chat (T-008, owner-approved 1405/09/23); summarised in §1–3.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
**Impact:** branch managers of all three branches and the owner on branch pages; three tabs' templates. No data, model, URL or permission change. One new READ-ONLY service function.

1. **Month sales (tab 1).** Jalali date picker (the existing `_daynav`: previous day / calendar / show; default today; a future date shows a message and today). The shift boxes and «کل فروش روز» stay for TODAY (closings are created from them). Below: `branch.services.month_sales(location, day)` = the daily-sales rows from the 1st of the picked day's Jalali month up to that day + month-to-date total = Σ of the existing day sales (`closing_sales`; no new rule). No closing in the period → «داده ثبت نشده»; any day without a closing or with only one shift → «ناقص» with the count of missing / partial days (never treated as zero). The row-building `sales_rows` moved unchanged from the view into `branch/services.py` (also used by «گزارش‌های صندوق»); `jalali_month_start` added there (same as `finance.services.jalali_month_start`; finance cannot be imported by branch).
2. **Per-source expense form (tab 2).** Each ACTIVE source card has «+ ثبت هزینه از {منبع}» (collapsed `<details>`), with the source as a hidden field (unique ids per card). It posts to the existing `branch:expense_create` (same `ExpenseForm` — its source list is only this branch's active sources, so another branch's source is refused; same audit and owner review `review.on_expense_saved`), then returns to tab 2. A source that requires a note shows its note field in the card.
   **Shared form: REMOVED** from tab 2 — nothing depended on it (tests checked: the per-card forms carry the same fields, `next=sources` and `data-suggest`). The standalone «ثبت هزینه» page `/branch/<b>/expenses/new/` (used from «فهرست هزینه‌ها» and for redisplaying errors) and the expense edit page are unchanged.
3. **Inline invoice (tab 3).** Under each ACTIVE account in the list: «ثبت فاکتور» (collapsed) with date, amount, description, invoice number; kind = invoice (hidden). It posts to the existing `parties:supplier_entry_new` of THAT account (account in the URL; another branch's account → 404) and is saved by `parties.services.save_entry` (same edit window, audit, balance), then returns to the list (`next=suppliers`). The button «گردش حساب» stays.
- **Mobile:** forms are collapsed by default; one column under 720px; the action cell may wrap (`.table .actions .inline-form`).
- Files created: `src/server/apps/branch/tests_t008.py` (8 tests), `src/server/templates/branch/_expense_source_fields.html`, this file.
- Files modified: `src/server/apps/branch/services.py` (sales_rows, jalali_month_start, MonthSales, month_sales), `src/server/apps/branch/views.py` (dashboard date + month, closing_list uses services.sales_rows), `src/server/apps/finance/views.py` (per-source forms), `src/server/apps/parties/views.py` (inline forms, `next=suppliers`), `src/server/templates/branch/dashboard.html`, `src/server/templates/finance/sources.html`, `src/server/templates/parties/branch_list.html`, `src/server/static/css/app.css`, `src/server/apps/branch/tests_t007.py` (heading now ends with the picked date), `claude.md`, `docs/WORKLOG.md`, `docs/CURRENT_TASK.md`, `docs/tasks/T-007-branch-dashboard-tabs.md`.
- Files deleted: none. No migration.

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | 206 run, 206 passed, 0 failed (198 + 8 new in `apps/branch/tests_t008.py`). After that run only the real-balance placeholder text was shortened (template text); the affected tests were re-run: `apps.branch.tests_t008`, `apps.branch.tests_t007`, `apps.finance` — 33 run, 33 passed |
| Django check | `manage.py check` | System check identified no issues (0 silenced) |
| Migrations | `manage.py makemigrations --check --dry-run` | No changes detected |
| Secrets scan | staged diff | no passwords, keys, tokens, IPs or real data (only the existing test-only password constant) |
| Manual/UI desktop | Chrome, throw-away SQLite DB in the scratchpad (migrations + temporary users + one test account; deleted afterwards; dev DB not touched) | tab 1 of Fatemi with the date picker and the month card |
| Manual/UI 390px | same browser; the window cannot be narrowed below 1440px here, so the pages were loaded into a 390px box with the app's phone CSS rules (≤720px) applied | all 5 tabs of Fatemi: 0 elements wider than 390px, no table scrolls sideways, the tab bar scrolls inside itself; screenshots of tab 2 (card with expense form) and tab 3 (account card with «ثبت فاکتور») looked right. Not a real phone: owner to check once on iPhone Safari / Android Chrome |

## 9. Open issues
- **T-007 gap 3 (branch confirms central invoices): STANDBY** until the central-manager dashboard exists (owner decision in the T-008 prompt). Not built.
- Still open from T-007 §9: message box to the owner / voice messages (gap 4).
- The month card follows the picked day; the shift boxes stay for today (by design: closings are created there). If the owner wants the whole tab to follow the picked day, that is a separate decision.

## 10. Next step
PM/owner review on a phone; accept or open corrective tasks.

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | |
| Accepted by owner | |
| Commit(s) | |
| WORKLOG | W-017 |
