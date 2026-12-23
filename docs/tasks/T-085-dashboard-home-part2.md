# T-085 — New dashboard home, part 2 of 2

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/02 (2026-12-23) (direct prompt to Claude Code) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/02 (2026-12-23) (prompt; owner away: «take the recommended, easy-to-change option and list every choice», D-100) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-100; D-099 (T-084 part 1); D-023 (one engine); design `docs/design/dashboard-v2-sample.html` |

## 1. Goal (هدف)
Part 2 of the new home: a monthly sales-growth contest (owner + partners see it live), sales targets for the branch
managers (no percentage, rank or other branch), charts at the bottom, and the «هزینه‌های مرکزی از فاطمی» window.
Display only: no balance, card, cash or debt changes.

## 2. Acceptance criteria (from the owner's prompt)
- [x] Owner page «مسابقه»: earlier months' totals per branch (owner's number wins), editable with log; «شروع دوره‌ی جدید» with confirmation, history kept.
- [x] Growth = this month's average daily sales ÷ the period's earlier months' average daily sales − 1; during the month only complete days, missing days counted, «موقت» until day 10; final = whole month ÷ days of the month, announced only by the owner's «اعلام نتیجه» when every report is in.
- [x] Owner and partners: the three percentages live, right after branch sales.
- [x] Managers: no percentage / rank / lead / other branch on the page (server never sends it); own target tonight + 3 days by weekday pattern (even when too little data); leader «برای اول ماندن» without the lead; never > 10% above usual, then «هدف امشب»; last night met + nights in a row.
- [x] After the announcement: winner + three percentages for everyone.
- [x] Charts: daily this month beside last month; weekday averages (managers own branch, no percentage); monthly sales vs expenses (owner + partners); «not enough data» when so.
- [x] «هزینه‌های مرکزی از فاطمی» (owner + partners): month total, tap = per day; «در حال یادگیری الگو» before one full month; warning when > 20% above the usual level of the same day of the month; moved out of «سایر».
- [x] Tests: worked examples, 29 / 30 / 31-day months, missing reports, limits, reset, announcement, manager page without percentage / other branch.

## 3. Constraints
Display only. No outside library, offline, no inline styles (CSP). T-083 step 2 stays on hold. No server update.

## 6. Questions for PM / owner
Owner away (message during the task): no questions asked; every open point took the recommended, easy-to-change option
— listed in §7 «Choices to confirm». Nothing would have changed stored money data or access rules, so nothing was left
unbuilt for that reason.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- Checked first: WORKLOG / BACKLOG — T-085 only listed as «decided»; nothing of part 2 was built (no duplicate).
- **Models (new tables only, migration `home/0001_t085_contest`)**: `ContestPeriod` (first base month, first contest
  month, prize — display), `ContestMonthSales` (owner's month total; superseded, never deleted), `ContestAnnouncement`
  (the figures at the moment of «اعلام نتیجه»; voided with a reason, never deleted). Every owner action → AuditLog.
- **Rules, one function each** (`apps/home/contest.py`): `base_month` / `base_average`, `live_standing`,
  `final_standing`, `growth`, `plan_targets`, `plan_for`, `night_result`, `streak`; owner actions `set_month_sales`,
  `start_period`, `announce`, `void_announcement`.
- **Home** (`apps/home/services.py`): `_part2_range` + `_part2` (contest for owner / partner, target for a manager —
  never both; a manager's context holds only its own amounts), `central_costs`; one cash window per branch covers
  the page, contest and charts. Charts `apps/home/charts.py` (inline SVG, no script, table view in a sheet).
  `branch.services.daily_expenses_many` = day_summary's expense rule over a range (test: equal to day_summary).
- **Owner page** `/home/contest/` (menu «داشبورد» → «مسابقه»).
- **«سایر»**: «هزینه‌های مرکزی از منابع شعبه» removed (own window now). `/owner/old-dashboard/` kept (choice 16).
- **Look**: dark ruby «stage» window, static three-block podium (SVG; no motion, coin, confetti or falling effect),
  charts ruby / sand / gold with legend + words; reduced motion respected.

### Choices to confirm (owner away — recommended, easy to change)
**Approved by the owner, 1405/10/02 (2026-12-23), T-086 prompt: «All 16 choices in your T-085 report are approved».**
1. Base average = Σ month totals ÷ Σ days of those months (not the mean of monthly averages; same when all months have equal length).
2. A base month without the owner's number = the app's complete days (their average per day); no number and no data = growth not shown («فروش ماه‌های قبل وارد نشده»).
3. Period = first base month + first contest month chosen by the owner; each contest month is compared with ALL earlier months of the period (a finished contest month becomes base for the next one).
4. Today is not counted as «missing» while its report is not in yet.
5. Target bar = the best growth of the OTHER branches as of last night; a past day without a report is estimated at the branch's own month average; weekday pattern = last 8 weeks of complete days, fewer than 2 days for a weekday → spread evenly.
6. A target is never below the branch's usual sales for that weekday (so a large lead is never visible).
7. Start of the month (no other branch has a figure yet) → «هدف امشب» = usual sales of that weekday.
8. «Tonight» = today; once today's report is complete, tomorrow. «Nights in a row» counted inside the same month.
9. Last night's target is not stored; it is recomputed from the reports before that night (a later correction of an old report can change it).
10. The announced result is stored at that moment and shown to everyone during the whole following month; «لغو اعلام» needs a reason.
11. Prize 100 million toman, display only (stored per period).
12. Earlier months' totals are entered in RIAL.
13. Central costs «usual» = average of the same span (1st … same day of the month) over up to 3 full earlier months; a month is «full» when the branch has a cash report on or before its 1st day. Partners see this window (owner's prompt).
14. «Expenses» in the monthly chart = the branch's daily expenses (the same rule as the cash / expense pages).
15. Monthly chart from the period's first base month, at most 5 months back.
16. `/owner/old-dashboard/` kept for now (17 older tests read it; removal not in this prompt).

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Related tests during work | `manage.py test apps.home` | 44 passed (29 new T-085) |
| Full suite (once, end) | `manage.py test --parallel` | **771 passed, 0 failed**; `check`: no issues; `makemigrations --check`: No changes detected |
| Speed, dev DB copy (no cash reports), median of 5 | test client | owner 146–162 ms → 154–164 ms (299 → 306 queries); managers 22–29 → 24–33 ms (no period) / 31–43 ms (period open) |
| Speed, test DB with 100 days of reports in 3 branches | test client | owner 171 → ≈ 195–200 ms; manager 28 → 43 ms; partner 140 → ≈ 165 ms |
| UI | headless Edge, 390px (iframe) + 1280px, scratch copy of the dev DB with invented reports | contest, target, charts, central costs checked; 2 bugs found and fixed (chart bars not drawn; today counted as missing) |

## 9. Open issues
- finance-reviewer (/task-close, 1405/10/02): **PASS, no BLOCKER**. WARNs: (1) `daily_expenses_many` gave 0 for a day
  with only zero-amount supplier rows where `day_summary` gives «داده ثبت نشده» → fixed; (2) the range test covers one
  expense + a central «اشخاص» row only, not plain central payments / central staff / own-supplier rows → left as a
  follow-up (BACKLOG); (3) after an announcement a manager's context held the other branches' rial averages (not
  shown) → fixed, a manager now gets name + percentage + winner only; (4) floats only for display / drawing — no action.
- Owner page is above the 150 ms goal with many reports (the contest and charts read ≈ 3 months of cash reports);
  it was already ≈ 150 ms on this machine before. Next step if needed: cache the daily sales per branch per day.
- `/owner/old-dashboard/` still present (choice 16).
- Palette validator of the chart skill could not run (no Node on this machine, and Node is not allowed in the
  project); colours differ strongly in lightness and always come with a legend + table.

## 10. Next step
Owner: confirm or change the choices in §7; start the contest on «مسابقه» and enter Mehr / Aban / Azar 1405; look at
the home on phone + desktop.
