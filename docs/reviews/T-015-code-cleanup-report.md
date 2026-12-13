# T-015 — Code cleanup report (review only, no fixes)

Date: 1405/09/23 as given by the owner (system date 2026-12-13 = 1405/09/22). Code state: commit `fd4ec94` (T-014a).
Scope: `src/server` (apps, templates, static). Effort: S = under 1 hour, M = half a day, L = one day or more.
Nothing here changes a business rule; every fix must keep the full test suite green.

## 1. Risky spots in money logic (highest priority)

| # | Where | Risk | Smallest fix | Effort |
|---|---|---|---|---|
| R1 | `apps/parties/services.py:878` `pay_supplier`, branch path (`save_entry`) | «بابت حساب شعبه» has no idempotency token: a double submit that gets past the JS guard records the payment twice (source and account both reduced twice). The central path is protected by `Barat.client_token`. | Add a nullable unique `client_token` to `CounterpartyEntry` (new migration) and return the existing entry on resubmit, like `create_barat`. | M |
| R2 | `apps/branch/views.py:88` `expense_create` / `:149` `expense_void` vs `apps/parties/services.py:817` `pay_central_supplier` and `:916` `void_barat` | Expense create/void logic lives in VIEWS and is re-implemented in parties (audit, review, void fields). A future change to expense rules (e.g. a new guard) can be applied to one path only. | Move expense create/update/void into `branch/services.py` (`create_expense`, `void_expense`) and call them from the views and from parties. | M |
| R3 | `apps/branch/services.py:244` `day_summary` + `:271` `supplier_payments_total` + `:298` `central_settlement_total` | The "what is an expense" rule now spans 3 functions and 3 tables (expenses, «اشخاص» rows, supplier entries) minus plain central payments. Easy to double count if a new payment kind is added. | Keep, but add one docstring table and a single regression test that enumerates every payment kind once (expense, closing row branch/central, bank form branch/central, manual barat, plain central payment, exit). | S |
| R4 | `apps/central/services.py:200` `sources_for_day` (filters `person__is_active=True` and central rows only) used by `parties.barat_sources` | A historic «پوز X» row of a deactivated POS can never get a manual barat, so the «بدون برات» list (`parties.services:939`) can keep items that cannot be settled. | Use `only_available=False` semantics without the active filter for barats of historic closings, or show the reason in the list. Needs PM decision. | S |
| R5 | `apps/parties/services.py:706` `sync_closing_barats` (called inside `branch.services.save_closing`) | Every closing edit voids and recreates the automatic barat when an amount changes; void reason is generic. Correct, but the audit log grows and the barat number changes on every edit. | Acceptable; optionally update amount in place with before/after audit (needs owner OK: rule «payments are not edited»). | S |
| R6 | `apps/finance/services.py:85` `available_balance` vs expenses | Exits and supplier payments are capped at the source balance; ordinary expenses are not. A source can go negative through expenses only. | Owner decision: cap expenses too, or show a warning. No code until decided. | S |
| R7 | `apps/parties/migrations/0010_*`, `0009_*`, `branch/0019_*` | Data migrations hard-code supplier names (`آقای ارش`, `آقای توکلی`) and depend on an owner user existing for zero openings. On a fresh production DB without an owner, the openings are skipped silently. | Document in the deploy checklist: create the owner, then run a one-off command to add missing zero openings; or add a management command. | S |

## 2. Duplicated formulas / logic

| # | Where | Duplication | Smallest fix | Effort |
|---|---|---|---|---|
| D1 | `apps/branch/services.py:185` and `apps/finance/services.py:260` | `jalali_month_start` defined twice. | Keep one in `core/jalali.py`; import it in both. | S |
| D2 | `apps/finance/services.py:235` `_lock` and `apps/central/services.py:254` `_lock_branch` | Same `select_for_update` on the branch row. | One `core` helper `lock_location(location)`. | S |
| D3 | `apps/finance/services.py:50`, `apps/parties/services.py:134` | `_sum(qs)` twice. | One helper in `core`. | S |
| D4 | `apps/parties/services.py:53` `_check_account_write`, `:636` `_check_barat_write`, `apps/personnel/services.py:139` `_check_write`, access checks inside `pay_supplier` | Four slightly different "may this user write for this branch" checks. | One `accounts.permissions.check_branch_write(user, location, *days)` used by services. | M |
| D5 | `current_opening` in `central`, `finance`, `parties` services | Same "current non-superseded opening" pattern on 3 models. | Acceptable (different models); a shared queryset method on a base model would remove it. | S |
| D6 | 9 test files each define `req(user)` | Test helper copied. | One `apps/core/testutils.py`. | S |

## 3. Dead or legacy code / URLs

| # | Where | Item | Smallest fix | Effort |
|---|---|---|---|---|
| X1 | `apps/parties/services.py:574` `add_entry` | Not called anywhere (backward-compatible entry point from 1405/09/22). | Remove after confirming no external script uses it. | S |
| X2 | `apps/parties/services.py:809` `sync_central_pos`; `apps/finance/forms.py:138` `CentralSupplierPaymentForm` alias | T-014 names kept as aliases; only a migration docstring mentions `sync_central_pos`. | Remove both aliases; update the docstring. | S |
| X3 | `apps/finance/urls.py:11` `central-supplier/` URL + view name `central_supplier_payment` | Two URLs for one view; the view now handles both account kinds. | Keep the URL one release for bookmarks, then remove; rename the view to `supplier_payment`. | S |
| X4 | `accounts/urls.py` `password/` and `my-password/` | Two URLs for the same view. | Confirm which one the menu uses; redirect the other. | S |
| X5 | `src/prototypes/owner-dashboard/` | Old static prototype, not used by the app (CLAUDE.md §15). | Move to an archive folder or delete with owner approval. | S |
| X6 | Templates | Checked: every template under `templates/` is referenced by code or another template. | — | — |

## 4. Oversized files

| # | File | Lines | Smallest fix | Effort |
|---|---|---|---|---|
| O1 | `apps/parties/services.py` | 956 | Split into `parties/services/accounts.py`, `barats.py`, `pos.py` with re-exports in `__init__` (no behaviour change). | M |
| O2 | `apps/branch/tests.py` | 893 | Split by topic (closing, expenses, receivables, owner dashboard); keep helpers in `testutils`. | M |
| O3 | `static/js/app.js` | 619 | Split into small files only if a build-free include order is kept; otherwise leave (no Node by rule). | M |
| O4 | `apps/branch/views.py` | 526 | Moves out naturally with R2 (expense services) and closing-post parsing into a form class. | M |

## 5. Inconsistent naming

| # | Item | Smallest fix | Effort |
|---|---|---|---|
| N1 | `PersonAccount` = a supplier's POS («پوز X»), not a person or an account; `PartyAccount` = the ledger. Confusing next to each other. | Rename to `SupplierPos` (model rename migration) — or at least a module docstring glossary. | L (rename) / S (glossary) |
| N2 | `Counterparty` (code) vs «تأمین‌کننده» / «طرف‌حساب» (UI) vs "supplier" (URLs `suppliers/`). | Glossary in DEVELOPER_GUIDE; no rename. | S |
| N3 | Test files named by task (`tests_t005.py` … `tests_t014a.py`) instead of by feature. | Keep task names but add a one-line docstring per file (most have it). | S |
| N4 | `CashClosingPersonLine` ("اشخاص" row) now carries `account`; field names `pl_person`, `pl_target` in the form. | Fine; document in the guide (done). | — |

## 6. Missing tests

| # | Gap | Smallest fix | Effort |
|---|---|---|---|
| T1 | No automated browser/JS tests (date picker, amount formatting, «بابت» toggle, add-row clone, double-submit guard). | A short manual checklist per release, or Playwright later (needs owner approval: new tool). | M |
| T2 | Data migration `parties/0010` reverse path tested only manually on a DB copy. | A test that calls `forwards`/`backwards` via `importlib` on a prepared state (pattern exists in T-012 tests). | S |
| T3 | Concurrency of source caps (two simultaneous outflows) not tested. | `TransactionTestCase` with two threads, or document as accepted risk on SQLite. | M |
| T4 | `apps/accounts` and `apps/owner` have no own test files (covered indirectly in `apps/branch/tests*.py`). | Move/extend login, lockout and owner-dashboard tests into their apps. | S |
| T5 | R1 (double submit of branch supplier payment) has no test. | Add with the fix. | S |

## 7. Recommended order

1. R1 (double payment risk) — S/M, protects money.
2. R3 (one regression test listing every payment kind) — S, guards the newest rule.
3. R2 + O4 (expense logic into services) — M, removes the biggest duplicated money path.
4. D1–D3, X1–X3 (small duplicates and dead aliases) — S each, one commit.
5. T2, T4, T5 (missing tests) — S.
6. R4, R6, R7 (need PM/owner decisions first).
7. D4, O1, O2 (refactors without behaviour change) — M.
8. N1 rename and T1 browser tests — only with owner approval.

## 8. Status (added in T-016)
- Done in T-016: R1 (idempotent branch-account payment), R3 (control test of every payment kind, `apps/parties/tests_t016.py`), D1–D3 (shared `core.jalali.month_start`, `core/db.py`), X1–X3 (`add_entry`, `sync_central_pos`, `CentralSupplierPaymentForm`, URL `central-supplier/` removed; view renamed `supplier_payment`).
- R6 decided by the owner (D-034): expenses above the balance = warning only.
- Queued: R2 (expense logic into services, owner: deferred); the rest in the order of §7.
- Note: the docstring of applied migration `parties/0009` still names `sync_central_pos`; applied migrations are not edited.
