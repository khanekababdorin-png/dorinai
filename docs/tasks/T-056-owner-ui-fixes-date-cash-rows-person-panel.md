# T-056 — Owner UI fixes: date chip, one cash row per inflow, dark past-day boxes, compact person panel

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/27 (2026-12-18) (prompt given directly to Claude Code; item 2 = SECOND request, «strict») |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/27 (2026-12-18) (the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | T-052 (date chip, compact cash page, past-day boxes); T-055 (chip everywhere); T-036 / T-037 / T-049 (cash rows); T-047 / T-050 (person window) |

## 1. Goal (owner prompt, short)
All 3 branches + central + owner:
1. Date chip everywhere: header = page title RIGHT, date LEFT, nothing else. No «امروز», no prev / next arrows. The
   FULL Jalali date, never cut off, also in tables; the picker opens on click and shows the full date correctly.
2. Cash report: ONE uniform row colour. Fixed order: branch own POS, deposits (واریزی), cash, counterparty POS of the
   branches, counterparty POS of central, وجه مانده, پرداختی وجه مانده, then the rest. EVERY inflow exactly ONE row
   (also وجه مانده, پرداختی وجه مانده, each counterparty POS); extra inputs open from icons inside that row.
3. Past-days box at the bottom: dark background, high-contrast text, bolder font.
4. Personnel person panel: no long explanations; one compact single-line row per item (payments, worked days, leave /
   off) + salary remaining; details (date, source, note) on tapping the row; one phone screen without scrolling; a
   clear month selector (month name + year) instead of the month arrows.

Duplicate check (WORKLOG / BACKLOG / code): all four change earlier work (T-052, T-055, T-047 / T-050); none was
already built as asked. Item 2's first request was T-052 §1.1 («each item one horizontal row»): the rows were one line
each, but the «وجه مانده» / «پرداختی» entries, their empty new-entry lines and the two counterparty group headers were
still extra visible rows, in the old field order, with tinted rows.

## 2. Acceptance criteria
- [x] Chip = only the date input (no arrows, no «امروز نیست ↺»); it never shrinks (title wraps instead); the calendar
      opens toward the page (was cut off at the left screen edge); shown dates (`|jdate`) use non-breaking spaces so
      a date in a table never breaks over two lines.
- [x] Every page with the chip: header = title + chip only; back / add / other buttons moved to a row below
      (`.head-tools`): cash, card, branch dashboard, expenses, sources (branch / owner), «حساب با مرکزی» (branch /
      owner overview), central payment, owner dashboard.
- [x] Cash grid order fixed in `branch.cash._ordered` (display only; figures and save unchanged).
- [x] One row per inflow: «وجه مانده» / «پرداختی وجه مانده» = one row; their entries (☰ n) and new lines (+) stay
      closed under the row until its icon is tapped (open by themselves only after a form error with typed lines);
      the counterparty group label is a row only while its group has no row, otherwise its «+» picker sits in the
      group's first row.
- [x] One row colour (no tinted calculated / total / editing / group rows).
- [x] Past-day boxes (cash and card pages): dark background, white bold text, light red / green for کسر / اضافه.
- [x] Person panel: compact rows (کارکرد, آف / مرخصی, غیبت, each payment, مانده حقوق; last month and final settlement as
      rows at the top); details on tap; long explanations and the formula paragraph removed; month selector
      (hire month … current month, max 36); all payments, work periods and profile folded at the bottom.

## 5. Implementation report (Claude Code)
- `templates/branch/_datechip.html` (arrows / «امروز نیست» removed); `apps/core/templatetags/fa.jdate` (NBSP);
  the 10 page templates listed above (`titlebar` + `head-tools`); CSS chip / titlebar / picker side.
- `apps/branch/cash.py`: `ROW_ORDER`, `_row_rank`, `_ordered`; group row `shown` only when its group has no row;
  `CashGrid.rc_open` / `rp_open`. `templates/branch/cash.html`: group row with «+» picker, ☰ n / + icons on the
  receivable rows, `dg-sub` lines. `static/js/app.js`: `posSync`, picker «+», ☰ toggle, first «+» only opens.
- CSS: one row colour, `dg-sub`, dark `.daybox`, compact `.pline` rows, `.month-pick`.
- `apps/personnel/views.py`: `_month_choices` (replaces prev / next month); `templates/personnel/detail.html`.
- No money logic, model or migration change. finance-reviewer run anyway (/task-close: money templates touched): PASS.

## 6. Test results
New `apps/branch/tests_t056.py` (4) and `apps/personnel/tests_t056.py` (1). Adjusted (superseded notes):
`personnel/tests_t047.py` (month heading), `parties/tests.py` (shown date with NBSP), `personnel/tests_t042.py`
(stale version label 1.2 → 1.3 — it already failed after the T-055 version commit). Related during work:
`apps.branch apps.finance apps.central` 259 (1 failure fixed: dashboard heading text kept), `apps.personnel` 91
(2 fixed as above). Full suite: see §6a.

## 6a. Full suite
`manage.py test apps --parallel`: **513 tests OK**; `check`: no issues; `makemigrations --check --dry-run`: no
changes. (A first parallel run failed: `core/tests_t041` day-link test checked the removed «&loc=» arrows — updated
with a superseded note; its CSS-hash test failed only because the CSS was edited during that run.)

## 9. finance-reviewer (PASS)
- Fixed W1: «☰» now shows / hides only the saved entries (`data-list-rc/rp`); new-entry lines open with «+»
  (`data-open-rc/rp`), so a typed line is never folded out of sight.
- Fixed W2: off / leave and absence dates split in the view (`off_leave_days`, `absence_days`), each list with its own
  «تاریخی ثبت نشده».
- W3 kept: no new save round-trip test after the reorder (the save reads inputs by name; existing cash save tests cover it).

## 8. Open issues / next step
- Owner: preview on phone + desktop (cash report rows / icons, chip on every page, past-day boxes, person panel).
- Not checked in a real browser by Claude Code (no browser run in this task); JS has no automated test.
