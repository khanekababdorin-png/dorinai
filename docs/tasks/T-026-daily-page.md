# T-026 — One daily page per branch, laid out like the paper forms

| Field | Value |
|---|---|
| Status | in-progress — PAUSED by owner 1405/09/24, nothing committed (Superseded 1405/09/24 (2026-12-15): **cancelled** by the owner — D-043; section A reused in T-028 `apps/branch/cash.py`, the rest parked locally in `_parked_T-026/` until T-030) |
| Requested by | Owner / PM, 1405/09/24 (2026-12-15) |
| Written by | Claude Code from the PM prompt, 1405/09/24 |
| Approved by | Owner (prompt given in chat) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | CLAUDE.md §5 (responsive), §14 cash closing, main sources, «حساب با مرکزی», T-024 (cumulative shift rows), T-007 (tabs) |

## 1. Goal (هدف)
Fewer pages, no extra rows/columns: ONE daily page per branch (all three branches, shared template) with a big date header and three sections laid out like the paper forms (`docs/forms/cash.jpg`, `card-gf.jpg`, `card-bh-ah.jpg`, `central.jpg`):
A) cash report: rows = POS fields + one row per «پوز X», deposits, cash, وجه مانده, پرداختی وجه مانده, فیش مرجوعی, کل صندوق, صندوق بعد از مرجوعی, کل فیش, کسر و اضافه; columns ناهار / شام / جمع (T-024 cumulative rule unchanged). Cold-storage table ignored.
B) one card per main source: numbered rows subject / amount / note / exit type (A F M H … = existing exit titles); total outflows, last night's real balance, the card's inflow, calculated balance (= last night + inflow − outflows), real balance, difference.
C) account with central: last night's debt, the day's payments + total, the day's invoices (subject + number / amount) + total, tonight's debt.
Manager enters on this page; owner opens any branch and any past date and edits with the pencil. Reuse models and money logic; no new financial rule; no destructive migration; replaced pages hidden from menus only.

## 2. Acceptance criteria
- [ ] One page, three sections, all three branches (shared code)
- [ ] Manager entry; owner any branch / past date + pencil
- [ ] No new money rule; every write through the existing services; no migration
- [ ] Old tabs hidden from the menu, pages and data kept
- [ ] Desktop + 390px
- [ ] finance-reviewer, tests, check, makemigrations --check

## 3. Constraints
No new formula, no migration, no deletion. Photos `docs/forms/*.jpg` were NOT in the repository: the layout follows the written prompt.

---

## 7. Progress (paused 1405/09/24 (2026-12-15); NOT committed — all changes are uncommitted in the working tree)
Done (uncommitted):
- New `src/server/apps/branch/daily.py`: read model + saves of the 3 sections (cash_grid / save_cash_grid via `services.save_closing`; cards / save_card via Expense steps of `expense_create`, `finance.save_exit`, `save_real_balance`; central_day / save_central via `central.save_invoice`). No new formula, no migration.
- `apps/branch/views.py` (daily, daily_cash, daily_card, daily_central) + `apps/branch/urls.py` (`/branch/<b>/day/`, `day/cash/`, `day/card/<pk>/`, `day/central/`).
- `templates/branch/daily.html`; `static/css/app.css` (T-026 block); `static/js/app.js` (`updateDayGrid`, phone column switch); `static/js/sw.js` cache v10.
- Menu: `apps/core/context_processors.py` (tabs = «صفحه‌ی روزانه», طرف‌حساب‌ها، ارسال عکس و فایل، پرسنل; old pages kept and belong to tab 1; owner «شعبه X» → daily page, `_same_area`); `apps/core/views.py` manager lands on the daily page.
- Tests `apps/branch/tests_t026.py`: 16 run, 16 passed.
- finance-reviewer: PASS (no blocker). WARN fixed: exit title left to `save_exit` (soft), inactive source → soft warning, receivable lines on a shift column covered by «جمع» refused.
- 390px + desktop checked with headless Chrome (390px iframe): manager Fatemi, owner Shahin past date. Real phones not checked.

## 8. Test results
- `tests_t026`: 16/16 OK; `manage.py check`: no issues.
- Full suite (run BEFORE the last 3 WARN fixes): 345 run, FAILED (failures=5, errors=1). All are older tests that expect the old menu / landing page:
  `branch.tests.FlowTests.test_01_login_redirects_by_role` (expects `/branch/shahin/`), `branch.tests.ShahinRequest1405_09_21Tests.test_receivables_inside_closing_report` (+ 1 ValueError «substring not found», same cause), `branch.tests_t007.BranchTabsTests` (2 tests: old tab labels), `central.tests.CentralAccountTests.test_menu_has_central_account_instead_of_receivables`.
- Final full run on the current code: not completed (stopped at the pause).

## 9. Remaining steps (resume here)
1. Update the 5–6 old tests above to the new menu (tab «صفحه‌ی روزانه», landing `/branch/<b>/day/`); keep their other assertions.
2. Full suite + `check` + `makemigrations --check --dry-run` until green.
3. Optional WARN from finance-reviewer (not fixed): «اشخاص» rows re-resolved by `resolve_account` on re-save (same as old edit view); derived/sum column arithmetic duplicated in daily.py instead of a shared helper; «تسویه حقوق» on the card uses the default salary month; no double-submit token on card/central forms.
4. Owner runs `/task-close T-026` (WORKLOG W-row, CLAUDE.md §14 note on the new page + menu, commit, push).
5. Photos `docs/forms/*.jpg` were not in the repo: owner checks the layout against the paper forms.

## 10. Next step
Resume with step 1 of §9.
