# T-071 — Speed fix without changing any number

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/01 (2026-12-22) (chat prompt) |
| Written by | Claude Code from the owner's prompt (no PM task file) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-090; T-067 §10 (speed investigation); BACKLOG «T-067 speed fixes» |

## 1. Goal (هدف)
Make the app faster WITHOUT changing any number — all branches (شاهین، شهرآرا، فاطمی) and central where relevant,
manager + owner + partner views: (1) card balance chain read once (main cause, T-067: ≈ 800 ms, ≈ 570 queries);
same for the cash report and owner dashboard; (2) owner menu once per page, smaller logo, static files cached with new
versions after each update; (3) proof that every figure is identical, tests, before / after times.

## 2. Duplicate check
WORKLOG / BACKLOG: T-067 only measured and PROPOSED these fixes (BACKLOG «proposed — T-067 speed fixes»); nothing
built. No duplicate, no question needed.

## 3. Owner decisions (asked before coding, 1405/10/01)
- **Q1 — store the daily closing balances in a table, or compute them once per page?** Owner: **«Compute once»**
  (recommended). Day N = closing balance of day N-1 + day N's own entries is built per page from one read and a running
  sum; nothing stored → no migration, no rebuild step, nothing for dorin-update, and a stale balance can never be shown.
  Recorded as D-090.
- **Q2 — proof data**: the dev DB is almost empty (0 cash reports, 0 expenses). Owner: **invented data on a copy** in
  the scratchpad (3 branches, 1405/07/01 – 1405/10/01, voids, covered shifts, deleted reports, gaps, superseded
  real balances / openings, a source without an opening). The real dev DB was not touched (the copy was migrated, not
  the original).

## 4. Rules kept (unchanged)
- Accounts are continuous: 1 Dey continues from 30 Azar's closing balance (no reset at a month start); a day without
  entries carries the last balance forward; days before the card's opening read 0.
- The monthly surplus / shortage strip and the card shortage alert (allowance × day of the month) stay MONTHLY and
  restart on the 1st. Empty / incomplete day rules, owner overrides, «ناقص» / «داده ثبت نشده» unchanged.
- Business calculations stay in services; the ledger uses exactly the filters of `source_totals`, the cash window the
  same formula as `closing_figures` (split out as `figures_from`).

## 7. Implementation report (گزارش اجرا)
- `finance.services.SourceLedger` + `_ledger_data` + `ledgers_for`: one grouped-by-date query per table (cash values,
  expenses, exits, supplier payments) for ALL cards of a branch, the current opening and the live real balances; then
  a running sum. Optional `ledger` on `card_day`, `card_balance`, `card_month_to_date`; `month_to_date(…, ledgers,
  window)`; `finance.cards.past_days(…, ledger)`; `guess.card_guess` / `_card_daily_diffs` / `branch_hints`.
  Safety details: a day before the opening is read directly (as before); the month strip's reference real balance
  keeps its original query and its per-day pick, so even a day with two live real balances gives the same figure.
- `branch.services.figures_from` (formula of `closing_figures`, split out — `closing_figures` calls it) and
  `closing_fields_for(…, active, values)`; `branch.cash.CashWindow` (7 queries for a whole range of days) +
  `page_window`; `day_total(…, window)`, `past_days(…, window)`, `cash_month_to_date(…, window)`, `guess.cash_guess`.
- Views: card page (all cards of the branch read once for the box, past days, month strip and guess), cash page (one
  window for past days, month strip, guess), partner box on the branch dashboard, owner dashboard (one ledger set + one
  window per branch for the strip and the hints).
- Owner menu: `core.context_processors.owner_groups(section, cache)` — branches and the 3 review counts read once per
  page (was twice: 14 → 4 queries).
- Logo: `static/img/logo-nastaliq.webp` (546 × 215, 32 KB, full transparency) instead of the 107 KB PNG on every
  page; the PNG stays as the fallback (`<picture class="logo-pic">` in `base.html`, `accounts/login.html`; CSS
  `display: contents`, so the layout is unchanged). A 96-colour PNG was tried and rejected (green edges = visible loss).
  Made with the local ffmpeg; no package installed.
- Service worker `sw.js` v16: versioned static files (`?v=<hash>` or a hashed production name) are served from the
  device cache without a network round trip; a deploy changes the hash → new URL and a new worker that deletes the old
  cache, so new versions load after each update. Unversioned files stay network-first. Production (WhiteNoise) already
  gives hashed files a long cache.
- New read-only command `python manage.py check_balances [--days N]`: compares the fast reading with the day-by-day
  reading for every branch / card / day and every cash day; prints «N figures checked, 0 different»; writes nothing.
- dorin-update: **nothing needed** (no table, no migration, no data step). `scripts/server/dorin-update.sh` not
  changed. Optional after the update on the server: `check_balances` (read only).

## 8. Proof and test results
**Same numbers** (old code vs new code, invented data on the copy, all 3 branches, 1405/06/27 – 1405/10/03):
- 9,679 figures saved before the change (every card / day: balance, available, card day, past-days value, status,
  month strip, warning; every branch / day: cash day total, cash strip, full strip, sources box, hints, cash past
  days, card past days) and after: **0 different**.
- 106 rendered pages (card pages of every card on 4 days, cash reports, sources pages, owner dashboard ×4, owner
  cash, owner sources; owner + Shahin manager): **0 different** (only the logo tag, the live clock value and random
  form tokens ignored).
- 7,644 checks ledger path == direct per-day path: 0 different; `check_balances` on the copy: 3,627 figures, 0
  different.
- Found and handled during the proof: (a) a day before a card's opening — the old card day still counted that day's
  own entries; the ledger path now reads such a day directly (page never shows it; kept identical). (b) The invented
  data happened to give one card two LIVE real balances on one day; old code picks different ones in different places
  (card page: newest; status / month-strip reference: an arbitrary one). Kept exactly as before (no number moves); see §9.

**Speed** (invented data, ≈ 90 days, local SQLite, best of 3; before = old code, same data):

| Page | Before | After |
|---|---|---|
| کارت‌ها (owner) | 754 ms, 415 queries | 47 ms, 50 queries |
| کارت‌ها (manager شاهین) | 666 ms, 402 queries | 43 ms, 47 queries |
| گزارش صندوق (owner) | 500 ms, 729 queries | 77 ms, 62 queries |
| گزارش صندوق (manager) | 1,030 ms, 716 queries | 86 ms, 59 queries |
| داشبورد مالک | 2,758 ms, 1,887 queries | 223 ms, 248 queries |
| منابع شعبه (owner / manager) | 192 / 217 ms, 84 / 74 q | 88 / 84 ms, 74 / 74 q |
| منابع شعب (owner) | 197 ms, 120 q | 84 ms, 110 q |

Before, the cost grew with every day of history (each past day recomputed from the opening); now it stays flat.

**Tests**: new `apps/finance/tests_t071.py` (13): month change (1 Dey continues from 30 Azar; strip restarts on the
1st), editing an old day (expense edit page → every later day), voiding (expense page + exit), clear day + undo,
card reset, days with no entries (carry forward, void entry moves nothing, stops at the opening), source without
opening, cash window == day by day (one shift only, owner override), query count does not grow with days, owner menu
counts once, WebP + PNG fallback + cache-first worker, `check_balances` read only. `core/tests_t041.py`: cache name
v16. Results: see §8a.

### 8a. Final run
- `manage.py check`: no issues; `makemigrations --check --dry-run`: no changes (no models / migrations).
- Full suite once with `--parallel`: **626 run, 626 passed, 0 failed**.
- Before it was green, the suite showed 3 OLD test problems, unrelated to T-071 (they fail the same on the unchanged
  code; proven for tests_t029a by running HEAD in a temporary worktree): today is 1405/10/01, the 1st of a month.
  Test-only fixes, no app code: `finance/tests_t029a.py` opens the dashboard on day D (`?date=`) instead of today;
  `personnel/tests_t057.py` uses a second distinct day of the month (`self.d2`; on the 1st = tomorrow, by the owner);
  `personnel/tests_t042.py` expected «نسخه ۱.۴» while VERSION is 1.5 since W-083 — now reads `app_version_label()`.
- finance-reviewer: **PASS**, 3 WARNs: (1) `check_balances` compared the strip new-vs-new → fixed: it now compares
  with an independent day-by-day calculation (`_strip_direct`; proof copy: 3,627 figures, 0 different); (2) owner
  overrides «last wins» — same as `current_overrides`, unchanged behaviour; (3) service worker cache-first — safe
  because versioned URLs change with the content; static files only, never business pages.

## 9. Questions / notes for the owner
- No question open. Note: nothing in the database stops two LIVE real balances on the same day (normally a save
  replaces the old one); if it ever happened, different boxes could pick different ones. This existed before T-071
  and is unchanged (no number moved). A later fix would be a rule + a uniqueness check — only with your approval.
- Owner dashboard: ≈ 250 queries remain, mostly from the debt cards and the per-card allowance lookups (BACKLOG
  proposed item); already ≈ 12× faster.
- Not measured: the real server (PostgreSQL, network). Browser check not done.
