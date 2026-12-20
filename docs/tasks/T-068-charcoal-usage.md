# T-068 — «مصرف ذغال» row in the cash report

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/29 (2026-12-20) (chat prompt) |
| Written by | Claude Code from the owner's prompt (no PM task file) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-089 |

## 1. Goal (هدف)
Cash report, all branches, manager + owner: a «مصرف ذغال» row right below the cash box with ناهار / شام / جمع کل like
the cash table; two of three filled → the third is calculated; kilograms (whole or decimal); stored only (future
warehouse module), never part of any money calculation; editable like other cash entries, with an edit log.

## 6. Duplicate check
WORKLOG / BACKLOG / code searched for ذغال / زغال / charcoal: nothing built (only the test text «خرید ذغال» as an
expense description). No question needed.

---

## 7. Implementation report (گزارش اجرا)
- Model `branch.CharcoalUsage` (one row per branch per day: `lunch_kg`, `dinner_kg`, `total_kg` Decimal(7,2), nullable;
  created / updated by + at) — migration `branch/0029_t068_charcoal_usage` (additive). Separate from the cash
  reports, so no money total, balance or «covered» rule can ever read it.
- `branch.services`: `parse_kg` (Persian / Latin digits, «٫ . / ,» as decimal point, 0…9999.99, max 2 decimals),
  `charcoal_complete` (THE ONE rule: جمع کل = ناهار + شام; two given → the third; three must agree; one given → as
  entered, nothing guessed), `charcoal_from_post`, `charcoal_of`, `save_charcoal` (edit-window rule `check_edit_day`,
  no row for an all-empty first save, unchanged → no log, audit `charcoal.save` before / after).
- `branch.views.cash_save`: charcoal checked first (bad input → nothing saved, message); then the box and the charcoal
  are saved in ONE transaction. `_render_cash` + `_charcoal_cells`. The day's edit log (`cash.edit_log`) lists the
  charcoal changes.
- `templates/branch/cash.html`: a small table «مصرف ذغال (کیلو)» right below the box (same column switch on phones);
  read only when the day cannot be edited. `app.js`: live calculation of the third value (shown in italics) and the
  column switch applies to both tables. `app.css`.

## 8. Test results
- New `apps/branch/tests_t068.py`: 6 tests (rule + parsing; every branch saves with the box and the third is
  calculated; money figures unchanged; owner edit + audit + edit log + disagreeing input refused + no log when
  unchanged; owner on an old day + unchanged save skips the edit-window check; another branch refused) — 6/6 OK
  (with `branch.tests_t066`: 15/15).
- finance-reviewer: PASS, 2 WARNs fixed: the edit-window check now runs only when the charcoal really changes (an
  unchanged save gives no warning / refusal); a test for that and the owner's old day added.
- Related (owner: related tests only): `apps.branch apps.finance.tests_t037 apps.core` --parallel — 202 run, 202 OK;
  check: no issues; makemigrations --check: no changes. Full suite not run (owner: keep it lean).
- Browser check not done.

## 9. Questions / notes for the owner
- If all three are typed and do not add up, the save is refused with a clear message (nothing guessed).
- Not added to past-days boxes, reports or the owner dashboard (store only, as asked).
