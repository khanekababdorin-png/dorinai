# T-055 — Shortage threshold 1,500,000 rial + cards, date chip everywhere, central manager sees debt, central-row check

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) (prompt + a mid-task addition, both given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/26 (2026-12-17) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-066 (new, changes D-065); D-042; PILOT D2; T-052 (date chip); T-054 |

## 1. Goal (owner prompt, short)
All 3 branches + central + owner:
1. OWNER CHANGE to D-065: cash shortage acceptable up to 1,500,000 rial (150,000 toman); only the setting + tests / docs.
2. The T-052 date chip on EVERY remaining page with a date or date filter; remove their separate big date fields.
3. From BACKLOG if not built: (a) central manager SEES each branch's debt to central; (b) the cash-report form check
   sums only the central-account rows of a person, not all rows. Report which were already done.
4. (Added mid-task) The same shortage rule for cards: real vs system balance, same setting, Persian warning, owner
   alert in the same section labelled with the card name.
Note: with item 4 the task has 4 items (D-055 limit 3–4).

Duplicate check: (3a) not built — D-042 decided it, PILOT D2 said «not relaxed in code»; (3b) not built —
`check_payment_caps` already used the central rows only, `check_closing_person_amounts` summed every row.

## 2. Acceptance criteria
- [x] `CASH_SHORTAGE_ALERT_RIAL` = 1,500,000 (env override kept); tests at the new limit.
- [x] Card shortage alert / warning (all branches), owner list labelled «کارت «…»», «دیدم», surplus / limit: none.
- [x] Date chip: owner dashboard, branch dashboard (month sales), expenses, sources (branch / owner), «حساب با مرکزی»
      (branch, owner overview — «مانده تا تاریخ»), central payment page. `_daynav.html` renders the chip.
- [x] Central manager branch tab: «بدهی شعبه به مرکزی» amount + status, read only.
- [x] `check_closing_person_amounts` counts only rows «بابت حساب مرکزی».

## 5. Implementation report (Claude Code)
- Setting; `branch.CashShortageAlert.source` + migration `branch/0027_t055_card_shortage_alert.py` (field + two
  conditional unique constraints; no data change); `finance.services` card functions; hooks in card page save,
  `branch.services.refresh_day`, expense edit / void / delete views, exit save / void views; `open_shortage_alerts`
  re-reads card amounts live; owner dashboard template.
- `central/office_views.py` + `office_branch.html` (debt strip); `central/services.check_closing_person_amounts`.
- Templates with the chip; `central/views.py` unchanged in substance (prev / next day already there).
- Not converted (no single day): pages with only a branch / status / action select (files, audit log, reviews,
  supplier balances) and the supplier ledger (from–to range); personnel month navigation (a month, not a day); entry
  forms keep their own date field (the date of the record, not a filter); fixed record dates (a report's own date).

## 6. Test results
New `apps/central/tests_t055.py` (2) and `branch/tests_t054.py` +3 (card alert ×2, default threshold). Older tests
adjusted with superseded notes (central manager now sees the debt; date chip): `central/tests_t012.py`,
`parties/tests_t013_flow.py` (also used by `owner/tests_t020.py`), `branch/tests.py` (2), `branch/tests_t008.py`.
Full suite once, `manage.py test apps --parallel`: **508 tests OK**; `check`: no issues;
`makemigrations --check --dry-run`: no changes.

## 9. finance-reviewer (PASS)
- Fixed W1: card alerts also refreshed after a new expense, a supplier payment (sources page and supplier page, and
  its void), a staff payment from the person's page, a central «هزینه از کارت» payment and its void, and every owner /
  manager ✎ edit of a record on a card (`owner/record_edit._card_alerts_after_edit`).
- Fixed W2: the owner dashboard re-reads EVERY card alert row live (not only the open ones).
- Kept (W3, documented): a change on day D can also change the system balance of later days without a real balance
  in between; only day D is refreshed on save — later days are corrected when that card / day is saved again or its
  alert row is re-read on the owner dashboard.
- Owner question (W4): «کارت نقدی» (the cash source's card page) also gets a card alert next to the cash-report
  alert of the same day (two different figures) — keep, or cards only for POS / bank cards?

## 8. Open issues / next step
- Owner: preview; T-053 §9 question.
