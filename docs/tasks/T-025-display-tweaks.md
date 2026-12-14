# T-025 — Display tweaks: date banner, larger cash-report totals, debt cards

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner / PM, 1405/09/24 (2026-12-15) |
| Written by | Claude Code from the PM prompt, 1405/09/24 |
| Approved by | Owner (prompt given in chat) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | CLAUDE.md §5 (responsive), §14 owner dashboard, «حساب با مرکزی», T-012 (central manager: no balances) |

## 1. Goal (هدف)
UI only, no business-rule or money-logic change, for all 3 branches and the central dashboard:
1) every entry form with a date shows that date (Jalali, with weekday) large and bold at the top; a date that is not today is highlighted in a warning colour;
2) «کل صندوق», «کل فیش» and «کسر و اضافه» in the cash report larger and bolder;
3) branch manager dashboard: large card with the branch's current debt to central;
4) owner dashboard: large card with each branch's debt to central + total, and a large card with central's debt to each central supplier + total.

## 2. Acceptance criteria
- [x] AC1–AC4 above
- [x] Central-manager restrictions unchanged (no balances)
- [x] Tests, check, makemigrations --check clean
- [x] 390px check

## 3. Constraints
- No new formula; the cards read THE ONE balance functions (`central.services.balance`, `parties.services.account`). Nothing stored. No migration.

---

## 7. Implementation report
- (1) ONE shared component in `static/js/app.js` (`enhanceDateBanners`): every POST form that has a Jalali date input (`input.jdate`), a fixed date (`data-entry-date`, the closing edit) or a hidden `date` in a `.form` (central payment, barat) gets a banner at its top: field label + «سه‌شنبه ۲۴ آذر ۱۴۰۵» + «✓ امروز» (green) or «⚠ امروز نیست — روز گذشته/آینده (امروز: …)» (amber). Updates on every date change. «Today» = Iran time from the server clock (same as the top-bar clock). GET filter forms and the small «موجودی واقعی» row forms are excluded; a form can opt out with `data-no-date-banner`. Display only: the server still validates every date. Covers all forms of all branches, owner and central office (same template/JS).
- (2) Cash report form and detail: rows with role `total_register`, `total_slips`, `over_short` get `cf--key` / `cv--key` (bigger, bold, framed); «کسر و اضافه» in the form is coloured (red کسری / amber اضافه / green برابر).
- (3) Branch dashboard card «بدهی فعلی شعبه به مرکزی» = `central.services.balance(branch)` (today; confirmed invoices only), with status label and link to the central tab.
- (4) Owner dashboard: «بدهی شعب به مرکزی (طلب مرکزی)» per branch + signed total (`central.services.branches_debt`, wraps `balance`), and «بدهی مرکزی به تأمین‌کنندگان مرکزی» per central supplier + total (`parties.services.central_supplier_debts`, wraps `account`): no opening → «افتتاحیه ثبت نشده» and the total gets «ناقص», never zero; inactive accounts listed only if their balance is not zero. Both as of the day shown on the dashboard.
- Files: `static/js/app.js`, `static/css/app.css`, `templates/branch/{closing_form,closing_detail,dashboard}.html`, `templates/owner/dashboard.html`, `apps/branch/views.py`, `apps/owner/views.py`, `apps/central/services.py`, `apps/parties/services.py`, new `apps/owner/tests_t025.py` (5 tests).
- After finance-reviewer (PASS, 3 WARN): branch card and owner branch card show «افتتاحیه ثبت نشده (صفر فرض شده)» / «ناقص» when a central opening is missing; test added; the supplier total is the owner's request, recorded as D-041.
- Interpretations for the owner: the banner also appears on forms such as hire date / opening start date, where a past date is normal (it is then amber as a reminder, never a block). The owner cards follow the dashboard's date picker (balance «تا» that day).

## 8. Test results
330 run, 330 passed, 0 failed; check: no issues; makemigrations --check: no changes. Secrets scan of staged diff: clean. 390px: headless Chrome (see §9).

## 9. Open issues
- Browser check at 390px done with headless Chrome (pages in a 390px frame; Chrome extension not connected): closing form, branch dashboard, owner dashboard, sources page. iPhone Safari / Android Chrome on a real phone not checked.

## 10. Next step
Owner opens the dashboards and a form on a past day and confirms the look.
