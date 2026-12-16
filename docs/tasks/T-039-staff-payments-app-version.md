# T-039 — Staff payments («پرسنل» tab + person page), app version 1.0 pilot

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/25 (2026-12-16) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt «T-039 (owner approved)»; two questions answered in chat before coding) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-049, T-011 / T-011a (salary rules), T-029 (cards), T-023 / T-029b (dorin-update) |

## 1. Goal (owner prompt)
1. Expense entry: a 4th tab «پرسنل» for staff advances (مساعده) and final salary settlement (تسویه حقوق): person,
   amount, paying source (card / cash). Same entry from the person's window on the personnel page. Two-way, one record
   counted once: in the person's account (T-011 / T-011a) AND as an expense row on the chosen source. Keep the
   personnel rules; ask before coding if something conflicts. All three branches.
2. App versioning: VERSION file (1.0, pilot), footer «نسخه ۱.۰ آزمایشی» («آزمایشی» removed only on owner approval),
   docs/CHANGELOG.md (Persian, per version), version bumped only when the owner deploys (step in update-setup.md,
   dorin-update prints the installed version), git tag v1.0-pilot.

## 3. Questions answered by the owner (before coding)
- Conflict found: after «ترک کار» the employee is inactive at once, so a «تسویه حقوق» could no longer be linked.
  Answer: **a person who left may be picked only for «تسویه حقوق» (final month)**.
- Overpayment: **saved with a warning** (matches the existing rule: a negative month carries to the final settlement).

## 2. Acceptance criteria
- [x] «+ پرسنل» on every card (all branches): person, kind, salary month (settlement), amount
- [x] form on the person's page with the paying card / cash
- [x] one expense, linked to the person: source balance and salary account each once
- [x] person who left: final settlement only, in the final month; deactivated-by-mistake not offered
- [x] overpay = warning, saved
- [x] VERSION 1.0 pilot, footer, CHANGELOG, update-setup step, dorin-update prints the version, tag v1.0-pilot
- [x] D-049 in WORKLOG + BUSINESS_RULES (+ DEVELOPER_GUIDE)

## 7. Implementation report
1. **One service** `personnel.services.record_staff_payment` (+ `departed_period`, `staff_payment_people`,
   `overpay_warning`, `STAFF_KINDS`): checks branch of person and source, kind, amount; a person who left → only
   «تسویه حقوق», salary month forced to the final month; creates the expense through `finance.cards.create_expense`
   (new optional `employee=` / `salary_month=`; default behaviour unchanged) — edit window, audit `expense.create` and
   owner review as every expense; description «مساعده / تسویه حقوق {نام}», category «پرسنل». Returns the overpay warning.
2. **Cards page**: `finance.views.card_save` action `staff`, `_staff_context`; `templates/finance/card.html` «+ پرسنل».
3. **Person's page**: `personnel.views.employee_pay` (URL `…/personnel/<pk>/pay/`), `_pay_context`; form in
   `templates/personnel/detail.html` (kind, salary month, card / cash, date, amount, note); the final-settlement hint
   now points to it. JS (`app.js`): salary month only for «تسویه حقوق», a person who left → settlement only; sw v14.
4. **Version**: `src/server/VERSION` (`version=1.0`, `pilot=true`), `apps/core/version.py`, context processor
   `app_version`, footer in `base.html` (+ `.app-footer`); `scripts/server/dorin-update.sh` prints «نسخه‌ی برنامه: …»
   after copying the code and in the final line; `docs/deploy/update-setup.md` «شمارهٔ نسخهٔ برنامه»; `docs/CHANGELOG.md`;
   tag `v1.0-pilot` on the T-039 commit.
5. Tests: `apps/personnel/tests_t039.py` (6).
6. **finance-reviewer**: first run BLOCKER — the person's page of someone who left crashed (wrong attribute in
   `_pay_context`); fixed and covered by a test (page opens, form saves in the final month). WARNs fixed: the page uses
   the same rule as the service (`departed_period`, last period only); `link_expense` keeps a left person's settlement
   in the final month also on edit — only when paid AFTER leaving (re-check WARN: an older settlement keeps its month; test added); `dorin-update` strips the carriage return (CR) from VERSION. Open WARN (owner): a future date is refused
   also for the owner on the cards page / person page (same as the existing card form; D-040 says the owner is never
   blocked) — unchanged, say if the owner wants a warning instead.

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test` | 410 run, 410 passed, 0 failed (after the last code change) |
| `manage.py check` / `makemigrations --check --dry-run` | no issues / no changes |
| finance-reviewer | first run BLOCKER (fixed) → re-check PASS; WARNs fixed, 1 open for the owner (§7.6) |
| `bash -n scripts/server/dorin-update.sh` | OK; version line tested with a sample VERSION file (also with Windows line endings) |
| Browser (390px / desktop) | not checked — owner to check |

## 9. Open issues
- Not checked in a real browser (390px / desktop).
- Future-dated payment refused also for the owner (existing card behaviour, see §7.6).
