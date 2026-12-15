# T-028 — «گزارش صندوق» page + 6-item branch menu (UI redesign v2, page 1)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner / PM, 1405/09/24 (2026-12-15) |
| Written by | Claude Code from the PM prompt, 1405/09/24 |
| Approved by | Owner (prompt given in chat; task split T-028…T-034 approved, D-043) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-042, D-043, docs/architecture/ui-redesign-v2.md §2.1 and §9, T-026 (cancelled, reused), T-024 (cumulative rule, pilot policy) |

## 1. Goal
Per ui-redesign-v2.md: new branch menu with exactly 6 items and the «گزارش صندوق» page for all 3 branches; owner
«گزارش صندوق» → branch → the same page with full edit on every day. No recorded data deleted or changed (live pilot
data must survive dorin-update).

## 2. Acceptance criteria (from the prompt)
- [x] Branch menu: گزارش صندوق, کارت‌ها, حساب با مرکزی, تأمین‌کنندگان, پرسنل, ارسال فایل (items not rebuilt link to current pages)
- [x] Cash page: one box, big Jalali date with weekday, table like docs/forms/cash.jpg (rows = sources, «پوز X», وجه مانده, پرداختی وجه مانده, فیش مرجوعی, کل صندوق, بعد از مرجوعی, کل فیش, کسر و اضافه; cols ناهار / شام / جمع; T-024 cumulative rule); no extra rows/columns; no cold storage
- [x] Each entry its own row with an edit button, also after «ثبت نهایی»; «ثبت نهایی» display only (no lock); edit log who/when/what
- [x] Past days scroll list (total cash + small surplus/shortage); click → open and edit; editing a past day recomputes later figures (all read, nothing stored)
- [x] Cash-report UI removed from other pages (hidden; URLs and accounting links kept)
- [x] Owner: «گزارش صندوق» → pick branch → same page, edit every day
- [x] Source change: Shahin «سایر موارد» hidden (history kept), «منبع نقدی» (cash); Fatemi «انتقال تنخواه» stays a row
- [x] 390px mobile checked; old menu tests fixed; tests, check, makemigrations --check, finance-reviewer

## 3. Constraints
No new money rule, every write through `branch.services.save_closing`; additive / idempotent data migration only.

---

## 7. Implementation report
- `apps/branch/cash.py` (new): cash grid from T-026 section A (`cash_grid`, `save_cash_grid`) + row keys, `day_entries`
  (each وجه مانده / پرداختی its own row, link to the receivable page = edit / void), `day_total` / `past_days` (the
  «جمع» column: «کل شیفت» if entered, else شیفت اول + دوم, one shift only = «ناقص»), `mark_final` («ثبت نهایی» =
  audit row `cash.final`, object `CashDay`, nothing locked), `final_mark` (+ «edited after final»), `edit_log`
  (audit rows of the day's reports, receivables, payments, owner values, final; changed rows old → new).
- `apps/branch/views.py`: `cash_report`, `cash_save` (replace the T-026 daily views); `urls.py`: `cash/`, `cash/save/`.
- `templates/branch/cash.html` (new): one box; every row shows its value and «✎ ویرایش» (opens that row's inputs in
  place; without JS `?edit=<row>`); an empty day opens all rows for entry; buttons «ذخیره» and «ثبت نهایی»; owner
  pencil on calculated figures (returns to this page); edit log; past days list (45 days, «روزهای قبل‌تر»).
- Menu: `core/context_processors.branch_tab_items` = 6 items; owner heading «گزارش صندوق» (`/owner/cash/`,
  `owner.views.cash_pick`, `templates/owner/cash_pick.html`) with one tab per branch; owner «شعبه X» links → `cash/`;
  manager landing → `cash/` (`core/views.home`).
- Old cash UI hidden: closing list «+ شیفت…» → link to «گزارش صندوق»; closing detail «ویرایش» and owner ✎ on typed
  rows → the cash page of that date; back links of other branch pages → `cash/`. Old URLs (`/branch/<b>/`,
  `closings/new`, `closings/<pk>/edit`) still work (not linked).
- Migration `branch/0021_t028_shahin_cash_source` (data only, idempotent, audit rows, backward no-op): Shahin
  «سایر موارد» inactive (+ its row if any), «منبع نقدی» active kind cash with an active «مجموع دریافتی نقدی» row
  (created only if missing). Dry-run on a copy of the dev DB: applied, no change (already true there).
- CSS (T-028 block, replaces the T-026 block), JS (`updateDayGrid` kept; row edit toggle), `sw.js` cache v10.
- `core/audit.py`: labels `cash.final`, `cash_field.*`.
- T-026 leftovers (cards / central sections, combined page, its tests, full patch) parked locally in `_parked_T-026/`
  (excluded via `.git/info/exclude`, NOT committed) for T-029 / T-030.
- Tests: new `apps/branch/tests_t028.py`; old menu tests updated: `branch/tests.py` (landing), `branch/tests_t007.py`
  (labels / order / URLs), `central/tests.py` (label «حساب با مرکزی»).

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test` | 345 run, 345 passed, 0 failed; check: no issues; makemigrations --check: no changes (an earlier run found 1 failure — owner heading looked up by position `groups[1]`; fixed by name in `_owner_active_group`, then re-run) |
| `tests_t028` | 15 run, 15 passed |
| Migration 0021 dry-run | copy of the dev DB: applied, no change (already true); drift case covered by a test |
| finance-reviewer | PASS, no blocker. WARN fixed: migration links a source-less «cash_received» row only when it has no stored amount; audit before/after added. WARN kept: «جمع» column logic in `cash.py` (`cash_grid` / `day_total`) mirrors `day_summary` / `derived_shift` (same results, tested) — candidate for one shared services function later; a وجه مانده on a shift beside a live «کل شیفت» stays blocked (double-count guard). |
| Secrets scan (staged) | no secrets (hits: invented test password constant, csrf tag) |
| UI | headless Chrome, 390px frame + desktop 1280px, scratch server on a copy of the dev DB (invented data): manager Shahin (empty day = entry mode; saved day = per-row ✎, final pill, past days), owner desktop with tabs. Real phones not checked. |
| Not committed | `docs/forms/*.jpeg` (photos show real sales figures — owner decides), `src/website/* - Copy.html` (not this task), `_parked_T-026/` (local) |

## 9. Open issues
- «محدودیت» switch (owner settings) not built: T-034. Until then the pilot rule (D-040, `PILOT_SOFT_RULES` on) already
  lets managers edit any day (with a warning); owner always.
- 390px checked with headless Chrome in a 390px frame (scratch server on a DB copy); real phones not checked.
- Old dashboard `/branch/<b>/` (month sales) is hidden but still reachable by URL; its content moves to owner Reports (T-034).

## 10. Next step
Owner checks the page on a phone (3 branches); PM: T-029 «کارت‌ها».
