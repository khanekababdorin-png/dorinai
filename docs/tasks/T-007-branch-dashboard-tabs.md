# T-007 — Branch dashboard: 5 tabs (layout only)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 as written in the execution prompt (system date 2026-12-13 = 1405/09/22; see D-025 note on the date) |
| Written by | Claude Desktop (PM) — execution prompt given to Claude Code; this file created by Claude Code from that prompt |
| Approved by | Owner (layout-only change, as stated in the execution prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | W-016, CLAUDE.md §5 (responsive rule), §14 (Branch dashboard UI, D-023 standing rule: one shared template for all branches) |

## 1. Goal (هدف)
Reorganise every branch dashboard into 5 top tabs (right to left): «گزارش صندوق»، «خرج‌کردها و موجودی کارت‌ها»، «طرف‌حساب‌ها»، «حساب {نام شعبه} با مرکزی»، «ارسال عکس و فایل». Layout only, ONE shared template for all three branches.

## 2. Acceptance criteria (معیار پذیرش)
- [x] 5 tabs with the exact titles, same for all three branches (tab 4 carries the branch name from the `Location` row)
- [x] No change to models, services, calculations, permissions or migrations; existing URLs work; owner pages unchanged
- [x] Missing features are NOT built; listed as gaps (§9)
- [x] Template test: each branch shows the 5 titles (`apps/branch/tests_t007.py`)
- [x] Tests, `check`, `makemigrations --check` clean (§8)
- [x] Docs: this file, WORKLOG W-016, CURRENT_TASK, CLAUDE.md §14 note

## 3. Constraints (محدودیت‌ها)
- Must NOT change: models, services, calculations, permissions, migrations, owner pages, URLs.
- Out of scope: any new feature (see gaps).

## 5. Execution prompt (PM → Claude Code)
Given in chat (T-007, owner request 1405/09/23, LAYOUT ONLY); summarised in §1–3.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
**Layout before:** the manager's top menu had 7 links (امروز، هزینه‌ها، گزارش صندوق، منابع، تأمین‌کنندگان، حساب با مرکزی، فایل‌ها). The dashboard («امروز») mixed the shift boxes, the day total, a mini source status, the expense form and today's expenses. Owner on a branch page: only the owner menu.

**Mapping (tab → existing pages; ONE list in `apps/core/context_processors.branch_tab_items(loc)`):**
| Tab | Opens | Also active on |
|---|---|---|
| 1 «گزارش صندوق» | `/branch/<b>/` (shift boxes, day total, NEW month list = existing daily-sales rows from the 1st of the Jalali month to today) | closings (list/form/detail), receivables |
| 2 «خرج‌کردها و موجودی کارت‌ها» | `/branch/<b>/sources/` — one panel per main source of the branch (from its `PaymentSource` rows): opening, inflow from closings, expenses, supplier payments, computed balance, real balance + real-balance entry, that day's expenses and partner exits of the source, «+ ثبت خروج» per source; the existing expense form (posts with `next=sources`); the day's expense table; exits table; the old summary table inside «جدول خلاصه» | expenses (list/form/void), exit form, real balance |
| 3 «طرف‌حساب‌ها» | `/branch/<b>/suppliers/` (own accounts with automatic balances; invoices on the account page) + link to «پوزهای X» | parties pages (accounts, barats), «پوزهای X» |
| 4 «حساب {نام} با مرکزی» | `/branch/<b>/central/` (balance, invoices, payments, returns) | all central pages |
| 5 «ارسال عکس و فایل» | `/branch/<b>/files/` (upload + list) | files pages |

- Manager: the top menu IS the 5 tabs. Owner: on any branch page a second bar (`nav nav--tabs`) with the same 5 tabs appears under the owner menu; owner pages have no tab bar.
- Exit totals stay owner-only on tab 2 (the «خروج شرکا» line in a panel is shown only to the owner; the manager sees only the individual exits, as before).
- The only view changes are glue: `branch.views.dashboard` drops the expense/source context and adds the month rows; the daily-sales row building of `closing_list` moved unchanged into `_sales_rows` (shared by both); `finance.views.sources_home` also passes the expense form, the day's expenses and `day_summary` (existing services); `expense_create` accepts `next=sources` to return to tab 2. No calculation added.
- Files created: `src/server/apps/branch/tests_t007.py`, `src/server/templates/branch/_sales_table.html`, this file.
- Files modified: `src/server/apps/core/context_processors.py`, `src/server/apps/branch/views.py`, `src/server/apps/finance/views.py`, `src/server/templates/base.html`, `src/server/templates/branch/dashboard.html`, `src/server/templates/branch/closing_list.html`, `src/server/templates/finance/sources.html`, `src/server/templates/parties/branch_list.html` (title + «پوزهای X» link), `src/server/templates/central/home.html` (title), `src/server/templates/files/branch_list.html` (title), `src/server/static/css/app.css`, `src/server/static/js/app.js` (active item kept in view in every bar); tests moved to the new place of expenses/sources: `apps/branch/tests.py` (2), `apps/central/tests.py` (1), `apps/core/tests.py` (1), `apps/finance/tests.py` (1); `claude.md`, `docs/WORKLOG.md`, `docs/CURRENT_TASK.md`.
- Files deleted: none. No migration.

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | 198 run, 198 passed, 0 failed (193 + 5 new in `apps/branch/tests_t007.py`; 5 existing assertions moved to the new page of expenses/sources/tab 4 title) |
| Django check | `manage.py check` | System check identified no issues (0 silenced) |
| Migrations | `manage.py makemigrations --check --dry-run` | No changes detected |
| Secrets scan | staged diff | no passwords, keys, tokens, IPs or real data (only the existing test-only password constant) |
| Manual/UI desktop | Chrome, fresh throw-away SQLite DB in the scratchpad (migrations only, temporary users, deleted afterwards; dev DB not touched) | tabs 1 and 2 of Fatemi checked at desktop width: 5 tabs right to left, active tab marked, Fatemi's own panels (پوز GF، واریزی BH، انتقال تنخواه، منبع نقدی), two panels per row |
| Manual/UI phone ≈390px | — | **not run**: the browser window could not be narrowed to 390px and the app refuses frames (X-Frame-Options DENY, by design). By CSS: the tab bar scrolls sideways with the active tab kept in view (existing `.nav` rule + app.js), panels are one column below 900px. Owner to check on a phone. |

## 9. Open issues — gaps NOT built (need a decision / a separate task)
1. Tab 1: the month list shows the existing per-day sales; a **month total** and a **choice of date** (it always runs up to today) do not exist.
2. Tab 2: an expense form **per source panel** (source preselected) does not exist; there is one shared expense form where the source is chosen.
3. Tab 4: a branch **confirmation of central invoices** does not exist (invoices are entered by hand, edited/voided with audit). → **STANDBY** (owner, T-008 prompt): waits until the central-manager dashboard exists.
4. Tab 5: a **message box to the owner's dashboard** does not exist (no message model); voice messages do not exist either.
5. Tab 3: invoices are recorded on each account page (existing); there is no invoice form directly on the list.

Update (T-008, W-017): gaps 1, 2 and 5 are done in T-008; gap 3 is on standby; gap 4 is still open.
Update (T-009, W-018): gap 4 — text messages to the owner done in T-009; voice messages still later (after the HTTPS server).

## 10. Next step
PM/owner review the layout on a phone and decide which gaps (§9) become tasks.

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | |
| Accepted by owner | |
| Commit(s) | |
| WORKLOG | W-016 |
