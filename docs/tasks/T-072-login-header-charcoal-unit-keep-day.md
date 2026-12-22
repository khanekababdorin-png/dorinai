# T-072 — Login page, header, «مصرف ذغال» in حلب, keep the chosen day between pages

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/01 (2026-12-22) (chat prompt; item 4 corrected by the owner the same day) |
| Written by | Claude Code from the owner's prompt (no PM task file) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-091; D-089 (charcoal); T-063 / T-067 (header); T-041 (login) |

## 1. Goal (هدف)
All branches, central, owner and partner; phone and desktop.
1. Login page: no logo, no big version box, no text under the form (errors still shown); keep the Nastaliq
   «خانه کباب دُرین» title and the small version line at the bottom.
2. Header: no dashboard title — the user's name in its place, the version under it (login-page style, a bit bigger),
   bigger «خانه کباب دُرین», no clock, the date without the year and bolder; the branch name stays.
3. «مصرف ذغال»: shorter input boxes; a unit selector «کیلوگرم» / «حلب» (1 حلب = 3.5 kg); converted on the server,
   stored and always shown in kilograms; auto-fill and edit log keep working; saved values unchanged; no money effect.
4. (Corrected by the owner: NOT a money transfer.) Moving between the cash report and the card pages, between cards,
   and between branches keeps the chosen day; opened from the menu with no day chosen → today. Display only.

## 2. Duplicate check
WORKLOG / BACKLOG / code: none of the four items built before. (The first version of item 4 described a money
transfer; no such feature exists in the code — the owner corrected the item; nothing about transfers was built.)

## 3. Owner decisions (asked, 1405/10/01)
- «حلب» value with more than 2 kg decimals (e.g. 1.25 حلب = 4.375 kg) → **rounded to 2 decimals** (4.38).
- **One unit selector for the whole row** (ناهار، شام، جمع کل together).
Recorded as D-091.

## 7. Implementation report (گزارش اجرا)
1. `templates/accounts/login.html`: only the wordmark + the form (error messages unchanged); the footer version stays
   (`base.html`). CSS block T-072.
2. `templates/base.html` header: `topbar__name` first, `ver-badge` under it (gold pill like the login page, .72rem;
   phone .66rem), then the branch name (`request.location` or the user's own branch: «شعبه X» / «مرکزی»; no
   «داشبورد مالک / مرکزی», no «شریک»); wordmark 36 → 50 px (phone 28 → 38 px); the clock time removed; the date
   without the year, bolder (`core.context_processors.clock`, `app.js` updates the date only, once a minute).
3. `branch.services`: `CHARCOAL_UNITS`, `to_kg` (× 3.5, ROUND_HALF_UP to 0.01, max 9999.99 kg), `charcoal_unit`,
   `charcoal_from_post` (agreement checked in the typed unit; two typed values → both converted, the third calculated
   in kg; three values or both shifts → total = lunch + dinner in kg, so the stored rule stays exact);
   `save_charcoal(…, unit)` adds «وارد شده به حلب» to the edit-log line. `branch.views` passes the unit and keeps it
   after an error. `branch/cash.html`: selector + «۱ حلب = ۳٫۵ کیلو» beside the row label (always visible on the
   phone); boxes 6.5em wide. kg stays the default, so a saved row posted back unchanged changes nothing.
4. `core.context_processors`: `selected_day_query` (a valid `?date=` of the current GET page) + `with_day`: the links
   of the main menu, owner sub-menu, branch tabs and partner branch switcher to `/branch/<code>/cash/` and
   `/branch/<code>/cards/(<id>/)` carry the day; other links unchanged; no day / invalid day → nothing added
   (today as before). Owner dashboard «گزارش صندوق» button carries the shown day when it is not today. Card tabs
   already carried it. No data or calculation touched.

## 8. Test results
- New `apps/branch/tests_t072.py` (10): login page; header every role (owner, central, partner, 3 managers);
  halab → kg every branch + shown in kg + edit log; rounding / 3 values / disagreement / limit / unknown unit;
  saved kg unchanged + no new log row + money figures unchanged; error keeps the unit; keep-day manager cash ↔ cards
  ↔ card, no day → today, owner + partner branch change, owner dashboard button, invalid date.
- Updated with T-072 notes (old design asserted): `core/tests_t041.py`, `core/tests_t063.py`,
  `personnel/tests_t067.py`, `branch/tests.py` (clock).
- `manage.py check`: no issues; `makemigrations --check --dry-run`: no changes; full suite once with `--parallel`:
  **636 run, 636 passed, 0 failed**.
- Browser check (Chrome, local dev server on the invented-data copy, desktop): login page, header, cash → «کارت‌ها»
  → another branch kept 1405/09/25, charcoal row. Phone width could not be shown (the window does not shrink to
  390 px and the app correctly refuses frames) — phone CSS written for ≤ 720 px but not seen in a browser.
- finance-reviewer: **PASS**, 3 WARNs, all fixed: (1) in «حلب» the kg total is now capped at 9999.99; (2) changing the
  unit empties the three boxes (saved kg values are never taken as حلب ×3.5) + hint on the page; (3) a conversion
  error names the box. After the fixes: tests_t072 + tests_t068 17/17; full suite again `--parallel`: 636 run, 636
  passed, 0 failed.

## 9. Notes for the owner
- No question open. Phone width was not seen in a browser — please check on your phone.
