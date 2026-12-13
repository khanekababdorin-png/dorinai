# T-014a — Separate supplier accounts and per-payment choice

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 (as given by the owner; system date 2026-12-13 = 1405/09/22) |
| Written by | Claude Desktop (PM), 1405/09/23 |
| Approved by | Owner, 1405/09/23 |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-033; T-014 (D-032); T-013; CLAUDE.md §14 (counterparties) |

Note: an earlier T-014a draft (آرش/توکلی as branch-only, central account moved to Shahin) was stopped by the PM before commit; its uncommitted changes were discarded (git restore + removal of its new migration). This file describes the revised task only.

## 1. Goal (هدف)
One supplier may have separate accounts (per branch and/or central). When both exist, each payment says which account it is for. Every supplier payment is a branch expense, counted once.

## 2. Acceptance criteria
- [x] Data migration (reversible) for آرش (4 accounts) and توکلی (3 branch accounts, central removed if no history); before/after reported
- [x] Choice «بابت حساب شعبه» (default) / «بابت حساب مرکزی» in the cash-closing POS row and the bank form; no choice with one account
- [x] Branch choice reduces only that branch's account; central choice = barat logic; both counted as expense, no double counting
- [x] One POS per supplier per branch; no POS without an account for the branch or a central account
- [x] Tests on all branches; full suite, check, makemigrations --check; docs

---

## 7. Implementation report (گزارش اجرا)

Impact: branch managers of all three branches (closing form «اشخاص» rows, source-card form, expense totals), owner dashboard expense totals (now include supplier payments), supplier balances (per account). Central manager: no change. Stored amounts: none changed.

Changes:
- `CashClosingPersonLine.account` + migration `branch/0019_person_line_account` (copies each row's POS account onto every existing row, also superseded rows).
- Data migration `parties/0010_arsh_tavakoli_accounts` (reversible).
- `apps/parties/services.py`: `supplier_accounts`, `resolve_account`, `suppliers_with_both`, `supplier_choices`, `sync_supplier_pos` (replaces T-014 `sync_central_pos`, kept as alias), `pay_supplier`; account payments, ledger, barat sources, automatic barats and the «بدون برات» list read the row's account.
- `apps/central/services.py`: barat POS sources = rows «بابت حساب مرکزی» only; day warning uses the expense count.
- `apps/branch/services.py`: `PersonLine.target`; `save_closing` stores the resolved account; `active_persons` = POS of suppliers with an own-branch or central account; `day_summary` counts `supplier_pos` + `supplier_bank`; plain central payments (no barat) stay out.
- UI: closing form row select «بابت حساب شعبه / مرکزی» (shown by `app.js` only when the supplier has both; `sw.js` v9), source-card form renamed «پرداخت به تأمین‌کننده» (`finance:supplier_payment`; the T-014 URL still works), notes under the expense totals.

Balances (development database COPY in the scratchpad; the real dev DB was not touched; test data only):

| Supplier / account | Before (T-014 state) | After T-014a | After reverse |
|---|---|---|---|
| آرش — central | active; payments 800,000; no opening («ناقص») | same (history stays here) | same |
| آرش — Shahin / Shahrara / Fatemi | — | new, opening 0 → balance 0 | removed |
| توکلی — central | active; no history | deactivated (no history) | active again |
| توکلی — Shahin / Shahrara / Fatemi | — | new, opening 0 → balance 0 | removed |
| POS defaults (both, 3 branches) | central | own branch account | central |

Interpretations to confirm:
1. آرش's existing history (800,000 rial on Shahin's POS rows) is on his CENTRAL account, so it stays there; his new Shahin account starts at 0.
2. New zero openings start on 1405/09/01; created only when an owner user exists.
3. «Every supplier payment is an expense» also applies to past days on screen (the stored records are unchanged): days with «اشخاص» rows now show a higher expense total.

## 8. Test results (نتیجه تست)
New `apps/parties/tests_t014a.py` (5 tests, all branches): accounts after migration and one POS per supplier; supplier without an account for the branch not shown; closing rows: آرش branch/central, قاسمی central only, توکلی branch only, expenses once, choice kept on edit; moving a row from central to branch voids its barat; bank form both choices + توکلی. Older tests updated for the new expense rule and per-row accounts. Full suite: 281 run, 281 passed, 0 failed; check: no issues; makemigrations --check: no changes.

## 10. Next step
Owner: confirm interpretations 1–3; restart the dev server (applies the migrations).

## 11. Final status
review
