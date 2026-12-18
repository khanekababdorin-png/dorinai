# T-060 — Month-to-date strip, card alert on the month-to-date shortage, owner «سقف کسری روزانه»

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/27 (2026-12-18) (prompt given directly to Claude Code; «IGNORE any earlier T-060 text») |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/27 (2026-12-18) («T-060 OWNER DECISIONS» in the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Decisions | D-072, D-073, D-074 (new); replaces the card part of D-066 |

## 1. Goal (owner prompt, short)
All 3 branches + central; manager, partner, owner.
1. Month-to-date strip: ONE-ROW table, 1st of the selected Jalali month → selected date, cumulative surplus (+) /
   shortage (−) for each card / POS and the cash report; days with no real balance skipped (not 0), the cell shows how
   many days are missing. Top of the cards page and the cash page; owner dashboard one row per branch. Read only.
2. Card alert on the cumulative shortage (replaces the DAILY card alert of D-066; cash keeps its daily rule): allowed =
   daily allowance × day of the month. ≤ allowed → green, no alert; above → red + manager warning + owner dashboard
   alert (card, cumulative, allowed). Surplus never. Per-day card alert removed.
3. «سقف کسری روزانه» owner page: every card / POS and each branch's cash, toman on screen, rial stored, default
   `CASH_SHORTAGE_ALERT_RIAL`; cash daily alert uses the branch's cash allowance; immediate; audited; owner only.

Duplicate check (WORKLOG / BACKLOG): nothing built. Related: T-008 month sales (sales only), T-054 / T-055 daily alerts
(the card part is replaced here, the cash part kept with a per-branch threshold).

## 2. Acceptance criteria
- [x] D-072, D-073, D-074 in WORKLOG + BUSINESS_RULES + DEVELOPER_GUIDE; finance-reviewer.md rules added.
- [x] Strip on the cash page, card page (manager / partner / owner) and owner dashboard (one row per branch); missing
      days counted, «داده ثبت نشده» when nothing counted; read only (no write, no alert row).
- [x] Card cumulative counted once across a day without a real balance (test: page shows −2,000,000 on day 3, strip
      −2,000,000, not −3,000,000).
- [x] Card over allowance: red cell, manager warning, owner dashboard alert; within: green; surplus: never; no daily
      card alert row any more. Allowance change applies at once.
- [x] Owner page: toman in, rial stored, default 150,000 toman, only changed rows saved, audit old / new; manager and
      partner 403, central manager 404, service refuses non-owners. Cash daily alert per branch allowance.

## 3. Interpretations (Claude Code — owner may correct)
- Cash day = counted only when a live report exists AND «کل فیش» is entered (before the Sepidz receipt the «کسر و
  اضافه» is not a real figure — D-065). A one-shift day counts with that shift's figure (as the daily alert does).
- Card day figure: real balance − (previous real balance + system movements since then). Equal to the card page's
  «کسر / اضافه» when last night's real balance exists. After a gap the card page compares with the pure system balance
  (D-063), which repeats earlier shortages; summing it would double count, so the chain uses the last real balance.
  Before the first counted day of the month the reference is the last real balance at any earlier date (else the
  opening) — so a shortage that arose in last month's unrecorded days is shown on the first recorded day of this month.
- Days before a card's opening do not exist for that card and are not «missing». Inactive cards appear only when they
  have a real balance in the month.
- Owner dashboard card alert is computed live for the dashboard's date (no «دیدم»: it disappears when within the
  allowance). The cash alert keeps «دیدم» (unchanged) and shows the branch's allowance.
- «کارت نقدی» (the cash source's card page) is a card: own cell, own allowance, own cumulative alert (BACKLOG question
  T-055 §9 still open).
- The strip's cash cell has no green / red (cash keeps the daily rule).

## 5. Implementation report (Claude Code)
- `branch/models.py` `ShortageAllowance` + migration `branch/0028_t060_shortage_allowance.py` (new table only).
- `branch/services.py`: `default_allowance`, `daily_allowance`, `shortage_threshold(location)`, `set_allowance`,
  `shortage_alert_due(amount, location)`, `open_shortage_alerts` (cash only, per-branch limit), `MtdCell`, `mtd_days`,
  `cash_month_to_date`.
- `finance/services.py`: `card_month_to_date`, `month_to_date`, `card_mtd_alerts`, `card_mtd_warning`; removed
  `card_shortage`, `refresh_card_shortage_alert`, `refresh_card_alerts`, `card_shortage_warning` and their call sites
  (branch/central/finance/parties/personnel views, owner record_edit, branch refresh_day).
- Views: cash page and card page pass `mtd`; owner dashboard `mtd_rows` + `card_alerts`; new `owner.views.allowances`
  (`/owner/allowances/`, menu «تنظیمات» → «سقف کسری روزانه»). Audit label `allowance.set`.
- Templates: `finance/_mtd_strip.html`, `finance/_mtd_cell.html`, `owner/allowances.html`; cash / card / owner
  dashboard includes; CSS `.mtd*` (scrolls sideways on a phone). Filter `signed_rial`.

## 6. Test results
New `apps/finance/tests_t060.py` (12); `branch/tests_t054.py` CardShortageTests removed (superseded note). Related
during work: `tests_t060 + branch.tests_t054` 17 OK. Full suite: see §7.

## 7. Final checks
- Full suite once, `manage.py test apps --parallel`: **549 tests OK** (the first run stopped on
  `branch/tests.py` test_06, which counted «داده ثبت نشده» on the whole owner dashboard — now counted outside the strip,
  with a T-060 note; branch / finance / files / website 254 OK and the other apps 295 OK before the final run).
- `check`: no issues; `makemigrations --check --dry-run`: no changes.
- finance-reviewer: **PASS**. WARN fixed: the allowance page saves all rows in one transaction, a refusal shows a
  message (no error page), and the rial value (toman × 10) is checked against the amount limit; `AllowancePageTests`
  3 OK after the fix. Noted: the owner dashboard's cash-alert row still has an unreachable card branch (harmless).

## 8. Open issues / next step
- Owner: preview the strip (cash page, card page, owner dashboard) and «سقف کسری روزانه»; confirm the §3
  interpretations.
- BACKLOG T-055 §9 («کارت نقدی» alert) and T-053 §9 still open.

## 9. finance-reviewer (PASS)
- Fixed WARN: `owner.views.allowances` saved each row in its own transaction and did not catch `BusinessError` → now
  one `transaction.atomic()` for all rows, a refusal becomes a Persian message («چیزی ذخیره نشد»), and the rial value
  (toman × 10) is checked against `MAX_AMOUNT`.
- Noted (no change): the owner dashboard's cash-alert row keeps an unreachable `a.source` branch (old card rows are no
  longer listed); harmless.
- /task-close re-run after the fix: 549 run (--parallel), 549 passed, 0 failed; check: no issues; makemigrations
  --check: no changes.
