# T-054 — Card carry-over kept, empty fields never block, cash shortage alert

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/26 (2026-12-17) («OWNER DECISIONS» in the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-063, D-064, D-065 (new); T-053 §7 / §9; D-047 (کسر و اضافه = کل صندوق − کل فیش) |

## 1. Goal (owner prompt, short)
All 3 branches. Earlier T-054 text about blocking submit is ignored (owner).
1. Card carry-over: keep the current behaviour (next day from the system-computed balance with its tag when last
   night's real balance is missing). Record only.
2. Cash report: empty fields NEVER block saving / submit (now and later); complete with whatever was entered.
3. Cash shortage (after the Sepidz receipt is entered): up to 200,000 rial (20,000 toman) acceptable, no alert. Above:
   saving NOT blocked, a clear Persian warning to the manager on save and an owner dashboard alert (branch, date,
   amount) until the owner marks it seen. Surplus: no alert. Threshold in ONE setting.

Duplicate check: nothing built before (BUSINESS_RULES only mentioned «shortage alerts (not built)» for inventory).
Item 2 was already the behaviour (empty = 0, owner rule 1405/09/21); now recorded as permanent (D-064) and tested.

## 2. Acceptance criteria
- [x] D-063, D-064, D-065 in WORKLOG + BUSINESS_RULES.
- [x] Saving with only one field typed works (test, all branches).
- [x] Shortage > threshold: warning after save, alert row, owner dashboard list, «دیدم» (owner only, audited); amount
      change re-alerts; fixed shortage disappears. ≤ threshold, surplus, no «کل فیش»: no alert.
- [x] Threshold = `settings.CASH_SHORTAGE_ALERT_RIAL` (env `DORIN_CASH_SHORTAGE_ALERT_RIAL`), read only through
      `branch.services.shortage_threshold`.

## 5. Implementation report (Claude Code)
- `dorin/settings.py`: `CASH_SHORTAGE_ALERT_RIAL`.
- `branch/models.py` `CashShortageAlert` + migration `branch/0026_t054_cash_shortage_alert.py` (new table only).
- `branch/cash.py` `DayTotal.slips` (the «کل فیش» of the same columns).
- `branch/services.py`: `shortage_threshold`, `day_shortage`, `shortage_alert_due`, `refresh_shortage_alert`,
  `open_shortage_alerts`, `mark_shortage_seen`, `shortage_warning`; hooks in `refresh_day`, `set_override`,
  `void_payment`, `void_receivable`.
- `branch/views.py`: warning after the grid save and the legacy form save. `owner/views.py` + `urls.py`:
  `shortage_seen`; dashboard context. Template `owner/dashboard.html` section «کسری صندوق»; CSS; audit label.
- Interpretations: the shortage is the day's «جمع» figure (the same as the cash page); «after the Sepidz receipt» =
  «کل فیش» of the day is non-zero; a day with one shift only is checked on that shift's figure.

## 6. Test results
New `apps/branch/tests_t054.py` (5). Related during work: `apps.branch apps.finance apps.owner apps.central
apps.parties` 358 OK; after the review fixes `tests_t054 + apps.owner` 36 OK. Full suite once, `manage.py test apps --parallel`: **503 tests OK**;
`check`: no issues; `makemigrations --check --dry-run`: no changes.

## 9. finance-reviewer (PASS)
- Fixed W1: owner / manager ✎ edit of a «وجه مانده» or its payment now refreshes the alert (`owner/record_edit._after_edit`).
- Fixed W2: an alert on a day with one shift only / an auto-created report shows «ناقص» on the owner dashboard.
- Fixed W3: a parallel first save of the same day cannot fail on the alert row (IntegrityError caught).
- Fixed W4: test for owner override, report delete and restore keeping the alert in step.

## 8. Open issues / next step
- Owner: preview (save a day with کل فیش larger than the sum by more than 200,000 rial; owner dashboard).
- T-053 §9 question (saving confirms an auto-created column) still open.
