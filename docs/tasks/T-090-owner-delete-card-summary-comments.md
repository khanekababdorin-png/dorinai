# T-090 — Owner delete, card summary, comments button (version 1.8)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/04 (2026-12-25) — written by the owner directly (no PM draft) |
| Approved by | Owner, 1405/10/04 (2026-12-25) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-106 (this task), D-047 / D-048 / D-051 (hard delete, replaced), D-105, D-093, D-098 |

## 1. Goal
(1) The owner can delete a wrong expense / exit completely (owner only, linked accounts follow, restorable). (2) One
summary at the bottom of every card in a fixed order. (3) A visible «نظرات مشتریان» entry. Version 1.8.

## 6. Questions for PM / owner
None. The request answered the access question itself («Owner only»).

## 7. Implementation report

### Reuse check (WORKLOG / BACKLOG)
- **Real duplicate found:** T-037 / D-047 «حذف کامل هزینه» (🗑, `branch.services.hard_delete_expense`) already deleted an
  expense with its central payments / barats — but it ERASED the rows, branch managers could use it (D-048 / D-051,
  PILOT A2 / A9), exits had no delete, and nothing could be restored. It is replaced, not kept twice; its list of
  linked records (`expense_delete_preview`) is reused.
- The owner's ✎ «حذف» (T-024 `record_edit.soft_delete`) and every «ابطال» only VOID: the record leaves the totals
  but stays in the day's expense list, the person's salary window, the supplier and central timelines as «باطل‌شده»;
  and voiding an expense used as the source of a central payment was refused («ابتدا پرداخت مربوط را … باطل کنید»).
  That is why a wrong record «still remained». The ✎ «حذف» of the owner now does the new delete.
- Comments page `sitefeed:comments` (T-081) reused; only entries added.

### Item 1 — «حذف مالک» (D-106)
`apps/owner/delete.py`: `can_delete` (THE rule: owner, any date, live expense / exit / card supplier payment),
`linked` (central payments made from / with an expense, their barats, the other row of a split staff payment),
`delete_record` (one transaction: void all, one `core.DeletedRecord` per record in one batch, AuditLog «owner.delete»
per record with before / after), `restore` (owner, once per batch, AuditLog «owner.restore», double-use cap re-checked).
Lists hide deleted rows with `core.deleted.hide_deleted` (expense list, sources page, card entries are void-filtered
already, central timeline, supplier timeline, salary window); totals keep filtering `is_void` only. Pages:
`owner:record_delete` (one confirm: date, amount, description + what goes with it), `owner:deleted_list` («بیشتر» →
«حساب‌ها» → «حذف‌شده‌ها», «برگشت»). 🗑 (`{% owner_delete %}`, owner only) on card rows, the expense table, the home
exits statement and each person's exits window, the salary window, the supplier and «حساب با مرکزی» timelines.
`branch:expense_delete` (old link): owner → the new confirm, everyone else 403/404. Removed: `hard_delete_expense`,
`can_hard_delete_expense`, `expense_delete_message`, filter `deletable`, `branch/expense_delete.html`.
Migration `core/0008_t090_deleted_record` (new table only).

### Item 2 — card summary
`finance/card.html` `#summary`: مجموع خرج‌کرد, موجودی واقعی دیشب (`base_label`: «موجودی واقعی دیشب», or «آخرین موجودی
واقعی (تاریخ) + گردش روزهای بعد», «موجودی شروع (پایان دیروز)», «موجودی دیشب (محاسبه‌ی سیستم)»), inflow
(`INFLOW_LABELS`: گزارش پوز / واریزی / نقدی), موجودی حقیقی, موجودی واقعی (+ ✎ form as before), کسر و اضافه (red /
green). Replaces the T-089 lines and the «جزئیات» fold (nothing shown twice). `CardDay.outflow_for(user)`: a user who
sees no exit (manager «هیچ», central manager) gets expenses + supplier payments; no exit row, name or total on the
page. Accepted by the request: موجودی حقیقی still subtracts every exit, so the hidden total can be worked out from the
figures (same as accepted on 1405/10/02, D-093).

### Item 3 — comments button
Cause: the only entry was inside the closed «سایر» fold at the very bottom of the owner home, titled «سایت، نظرات و
آمار», and its button appeared only after a background load; the «بیشتر» item «سایت» opens the website editor, not
the comments. Not missing, not hidden by code — hard to find. Added: heading «نظرات مشتریان (N جدید)» first under
«بیشتر» (the «بیشتر» badge includes N), a window «نظرات مشتریان» on the owner home with the number of new comments.
Owner only (`owner_required` unchanged).

### Look (own choice, reported)
🗑 = 44 px tap target, red; confirm page with the amount large; deleted list one row per delete.

## 8. Test results
| Check | Result |
|---|---|
| New tests `apps/owner/tests_t090.py` (14): expense, exit, central supplier payment (expense + barat + central payment), branch supplier payment, salary / advance + split, payment to central, past day before a real balance, owner only on every path, twice refused, summary order every card every branch, labels, no-exit manager, honest label, comments entries | green |
| Updated old tests (hard delete → owner delete, labels, version) | T-024, T-029, T-037, T-038, T-042, T-064, T-039 |
| Full suite `manage.py test apps --parallel` | **840 passed, 0 failed** |
| `manage.py check` / `makemigrations --check --dry-run` | no issues / No changes detected |
| Balances old code (v1.7) vs new code, same copy of the dev DB | 1190 figures, 0 different |
| Copy + invented data (24 expenses / exits, card payments to central, central + branch supplier payments, real balances): delete 5 records of every kind → 15 of 1190 figures change, only the two affected cards from the record's day on, Shahin ↔ central (−2,900,000 removed), the two supplier accounts; 0 before the record's day; 0 real balances changed. Restore → 1190 of 1190 equal to before | as expected |
| finance-reviewer | **VERDICT PASS** after fixes: 3 BLOCKER (hide_deleted reached a total in `month_salary`, `sources_home` «خروج درین», `expense_list` per-source totals — same figures today, against the rule) fixed; WARNs: ledger comments added, no-exit manager derivation accepted by the request, item 3 listed |
| Phone / desktop in a browser | NOT done: Chrome did not respond (3 tries) — owner check (BACKLOG §2) |

## 9. Open issues
- Phone (390 px) + desktop look not checked by Claude Code (browser did not respond).

## 10. Next step — server (owner)
After `dorin-update` to `v1.8`, read-only checks:
1. `manage.py showmigrations core` → last line `[X] 0008_t090_deleted_record`.
2. `manage.py check_balances` → ends with `… figures checked, 0 different.`
3. `manage.py check_balances --changes` → last line `… 0 unexpected. Nothing was written.` (same count as after v1.7).
4. Owner dashboard: window «نظرات مشتریان» with the new count; «بیشتر» → first heading «نظرات مشتریان».
5. «بیشتر» → «حذف‌شده‌ها» → «چیزی حذف نشده است.» (until you delete something).
6. Open any card: summary at the bottom in the six-line order; a branch manager's card page has no 🗑.
