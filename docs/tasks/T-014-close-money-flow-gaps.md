# T-014 — Close the money-flow gaps C, E, G (from T-013)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 (as given by the owner; system date 2026-12-13 = 1405/09/22) |
| Written by | Claude Desktop (PM), 1405/09/23 |
| Approved by | Owner, 1405/09/23 |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-032; T-013; CLAUDE.md §14 (counterparties, «حساب با مرکزی», sources) |

## 1. Goal (هدف)
One entry per real payment: a central supplier's POS row in the cash closing (C), central suppliers' POS in every branch (E), one form for a bank payment from a branch source to a central supplier (G). All branches, shared code, existing services, no new formula.

## 2. Acceptance criteria
- [x] C: saving a closing creates the linked barat; edit/remove of the row updates/voids it; no orphans, no double counting; historic lines counted, not converted
- [x] E: POS of all active central suppliers in every branch's closing form; new ones automatically
- [x] G: one form in the source card; three effects; badge «تسویه مرکزی»; cost check done (below)
- [x] Access unchanged (central purchases owner-only; managers keep their rights)
- [x] T-013 expectedFailure tests pass; full suite, check, makemigrations --check
- [x] Docs: CLAUDE.md [DECIDED], WORKLOG D-032/W-026, this file, CURRENT_TASK

---

## 7. Implementation report (گزارش اجرا)

Impact: branch managers of all three branches (closing form, source cards, expense list), owner pages (balances read the same calculations), no change for the central manager. Data: no existing record changed; new «پوز X» rows added by data migration in Shahrara and Fatemi (and Shahin if missing).

Cost check (owner condition for G): confirmed central invoices (`CentralInvoice`) are NOT read by any expense/cost total (`branch.services.day_summary`, owner dashboard, sources). So the G payment IS counted as a branch expense, as the owner asked; no double cost.

Changes:
- Models/migrations: `CashClosing.auto_barat` (branch/0018: existing closings False, new True); `Barat.origin` manual / closing / supplier_payment (parties/0008); data migration parties/0009 (central suppliers' POS in every branch with a dashboard; existing rows and taken names skipped).
- `apps/parties/services.py`: `_make_barat` (shared by every barat), `sync_closing_barats` (C), `sync_central_pos` (E; on new/reactivated central accounts), `pay_central_supplier` (G; expense + barat in one transaction, capped at `finance.available_balance`, same owner review of the expense), `_void_barat_record`; `void_barat` refuses automatic barats and voids the expense of a G payment; `delete_counterparty` deletes unused «پوز X» rows of an identity with no history (audited `person.delete`).
- `apps/branch/services.py`: `save_closing` calls `sync_closing_barats` before the existing guard; `central_settlement_total` / `with_central_used` keep G payments in the expenses (`supplier_settlement` annotation for the badge).
- UI: form «پرداخت به تأمین‌کننده مرکزی» in every active source card (`finance:central_supplier_payment`), badge «تسویه مرکزی» in expense lists and source cards.

Historic lines (development database, test data only, read-only query): 8 current «اشخاص» rows on central suppliers' POS, 2,000,000 rial, not covered by a barat. Not converted; they stay in «بدون برات» for a manual barat. There is no production database yet.

Points for the owner / PM:
1. Shahin's personal POS (قاسمی، حامدی، حیرانی، ارش، توکلی) have been linked to CENTRAL accounts since parties/0004. With this decision they appear in all three branches and every row on them reduces the branch's debt to central. If any of them is not a central supplier, move its POS to a branch account (owner page) or deactivate it in the branches.
2. An edit of an automatic barat = void + new barat (history kept), as for other payments.
3. A G payment can be voided only as a whole (from the barat page); its expense cannot be voided alone (existing guard).

## 8. Test results (نتیجه تست)
New `apps/parties/tests_t014.py` (6 tests: edit/remove/same-amount sync in all branches, branch-account POS without barat, manual void refused, historic closing not converted, new central supplier in every branch + deactivation kept + delete, G three effects/badge/void/cap in all branches, access). `tests_t013_flow.py`: flows updated to one entry; 9 former gap tests pass (no expectedFailure left). Older manual POS-barat tests (central, finance, parties BaratTests) now run as historic closings (`branch.tests.legacy_closings`); Shahin configuration test updated for gap E. Full suite: 276 run, 276 passed, 0 failed; check: no issues; makemigrations --check: no changes.

## 10. Next step
Owner: confirm point 1; dev server restart (applies migrations).

## 11. Final status
review
