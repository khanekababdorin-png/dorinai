# T-101 — One change, every place (live figures in the whole system)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/07 (2026-12-28) — one complete prompt, parts A, B, C |
| Approved by | Owner, 1405/10/07 (2026-12-28) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8; no server update) |
| Related | D-119 (this task), D-084 / T-066 (invoice proposals), D-029 / T-029 (auto payment), D-032 / T-014 (barats), D-106 / T-090 (owner delete) |

## 1. Goal
OWNER RULE: every add, edit, date change, void, delete or restore in one place shows at the same moment in every
related place, for all branches and central and every role that may edit; the owner never corrects the second place by
hand. Business rules: docs/BUSINESS_RULES.md D-119; functions: docs/DEVELOPER_GUIDE.md §12.

## 2. Already built?
WORKLOG / BACKLOG / git log checked: T-101, D-119 and W-121 were free; nothing of this task existed.

## 3. What was built
**Part A (commit 9960912)** — a «پرداخت به تأمین‌کننده» with side «مرکزی» is one document. The causes were confirmed in
the code: `sync_auto_payment` followed only auto payments; `check_expense_change` blocked lowering, date change and void
and sent the manager to a page where the payment could not be voided; the owner's ✎ on the payment / barat did not
change the expense; `sync_closing_barats` skipped when only the amount was equal.
- `central.services.expense_links` = THE ONE rule of followers (auto payment, the supplier payment's central payment +
  barat, a plain payment of the whole expense) and fixed payments (partial). Sync both ways under `lock_location`.
- Central page edit / void of a supplier payment; voiding a barat's payment voids the document (no dead end).
- Card page: the supplier row has the normal ✎ and void. `@transaction.atomic` moved to `void_closing`.
- A moved cash report takes its automatic settlement and its hand-made payments / barats.
- Old mismatched documents: never changed silently (any save refused until the owner picks on the expense page;
  managers get «مالک باید تأیید کند»); owner's short list «سند ناهمسان» on the home page; command `check_central_links`.
- Item 7 — other writers checked: staff split, column move, clear day + undo, owner delete + restore, «شروع از این
  موجودی» (openings only, fixed on purpose), card «create_expense», central page direct payments. No other gap of this kind.

**Part B** — B1 ✎ person change = the expense page (`link_expense` in `save_edit`); B2 the link holds by the employee id,
the list shows the current name (`staff_title`); B3 ✎ delete of an employee = `deactivate_employee` with last day +
reason, «فعال» no longer a ✎ field; B4 a manager's ✎ on a confirmed invoice = proposal; B5 an owner ✎ closes an open
proposal; B6 stale purchase requests closed on edit / void / owner delete, never approved over a newer purchase; B7
«قرض کالا» optional warehouse item, approved loan / return move both stocks live (`_loan_moves`), schema migration
`loans/0002_t101_loan_stock_item`; B8 a goods exit «بدون قیمت» takes the price once valid (`fill_unpriced`, also after a
restore), a set value never changes; B9 customer debts / payments follow a moved report.
B10 paths walked (create, edit page, ✎, date change, void, owner delete, restore, approve, undo): central invoices,
returns (no status, read live), purchases, supplier entries, counts, waste, sales files, dish analysis (fixed from date),
goods exits, cash exits, personnel, attendance, bonuses, loans, openings, home / report totals (all computed on read).
No other gap of this kind; no money rule needed a question.

**Part C** — rule in AGENTS.md §4a, BUSINESS_RULES D-119, DEVELOPER_GUIDE §12, finance-reviewer; registry
`apps/core/links_registry.py` (LIVE / SYNC / FIXED + why for every model with an amount, quantity or business date and
every ✎ / owner-delete record) and guard `apps/core/tests_t101.py` (fails on a missing model; every SYNC entry must name
its table test).

## 4. Existing tests changed (expected the old behaviour)
- `apps.parties.tests.BaratTests.test_void_removes_both_effects_and_frees_the_source` — voiding the central payment alone
  was refused (the old dead end); now it voids the barat with it.

## 5. Open
- The finance-reviewer warnings not done are in BACKLOG (proposal of non-invoice fields; a loan test with the branch
  stock off).
- The registry's table-test link covers every SYNC entry; LIVE entries are read live by construction (no per-model
  event table for them).
- Server: run the read-only check after the next update and pick the right figures in the app.

## 6. Tests
New test files: `apps/central/tests_t101.py` (11, part A), `apps/owner/tests_t101.py` (7) and
`apps/warehouse/tests_t101.py` (7, part B), `apps/core/tests_t101.py` (4, part C guard).
Full suite at the end, `manage.py test --parallel`: **1245 tests, OK** (713 s); `manage.py check`: no issues;
`makemigrations --check --dry-run`: no changes. finance-reviewer: part A BLOCKER (silent change of an old mismatched
document on a note-only save) + 4 WARN — all fixed before the commit; part B PASS + 7 WARN — 6 fixed, 1 in BACKLOG.
Existing tests changed because they expected the old behaviour: `parties.tests.BaratTests.test_void_removes_both_effects_and_frees_the_source`,
`personnel.tests_t042.ManagerEditorGuardTests` (invoice → proposal), `salesfiles.tests.SeparationTests` (the registry
may name the sales-file models).

## 7. Implementation report and read-only command for the server
Implementation: §3 above; commits 9960912 (part A), 83f2f2a (part B), d7beeba (part C) on
feature/shahin-central-account-files, pushed; no merge to main, no server update.
Server, after the next update (read only): `python manage.py check_links` (includes `check_central_links`). Writes
nothing; exit code 1 when anything is found.

## 8. Test result (exact)
`manage.py test --parallel`: Ran 1245 tests, OK (713 s); `check`: no issues; `makemigrations --check --dry-run`: no
changes. /task-close reused this result (no file under `src/` changed since the run).

## 9. finance-reviewer WARN findings
- Part A (all fixed before commit): BLOCKER silent change of an old mismatched document on a note-only save; WARN
  fixed-payment date guard in the reverse sync / resolve; guard checked outside the branch lock; reverse follower test
  not matching `_split_links`; a live expense with both supplier records voided shows only in the command (documented).
- Part B (PASS): fixed — a kind change lost by the stored-link shortcut, staff rows printed an amount, central staff
  not checked, loan item not limited to the stock list, `select_related("employee")`, exit price after a restore.
  Open (BACKLOG): a manager's ✎ proposal carries only the invoice-change fields; no test of a loan with a branch whose
  stock switch is off.
