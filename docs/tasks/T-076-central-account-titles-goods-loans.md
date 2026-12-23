# T-076 — «حساب با مرکزی» in 4 titles + goods loans «قرض کالا» between the 4 places

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/02 (2026-12-23) (prompt in Claude Code + correction of item 2) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/02 (2026-12-23) (prompt + correction «the giver records, the receiver approves») |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-096 (new); D-081 / T-065 (central page), D-084 / T-066 (two-side edit approval), D-071 / T-059 (partner) |

## 1. Goal (هدف)
(1) «حساب با مرکزی» (all three branches; manager, partner, owner; phone + desktop): the first view shows only 4 titles —
«مانده حساب کل» (title + large signed amount, no click), «فاکتورهای دریافتی از مرکزی» (badge), «پرداخت‌ها به مرکزی»,
«قرض کالا» (badge). Display only — no balance changes by a single rial. (2) Goods loans between any two of the 4 places
(3 branches + Central): goods + quantity + unit only, no amount, no effect on any money.

## 2. Acceptance criteria (معیار پذیرش)
- [x] AC1 4 titles; details open only after a click; every old function (approve / reject, edit approval, past days via the date chip, history, returns, payments, owner buttons) reachable inside them.
- [x] AC2 «مانده حساب کل»: sentence «شعبه به مرکزی بدهکار است» removed; branch owes = red minus, central owes = green plus, zero neutral; the central manager's view shows the same sign (from the branch's side).
- [x] AC3 Goods loans: the GIVER records, the RECEIVER approves / rejects with a reason; return (partial allowed, remaining shown) recorded by the place giving back, approved by the original lender; settled → «تسویه‌شده» history.
- [x] AC4 Nobody approves their own record (partner included); the owner only views (server 403); edit before approval free for the recorder; after approval edit / cancel requested by the recording side, approved by the other side; audit log; double click = one record.
- [x] AC5 Branch view: Central = first, main box; the other two branches smaller; «ما بدهکاریم» / «ما طلبکاریم». Central manager: «قرض کالا» tab (Central's page). Owner: menu «شعب و مرکزی» → «قرض کالا» (all places, view only).
- [x] AC6 Tests incl. «goods loans never change any balance» and «all balances identical before / after item 1»; full suite once with `--parallel`; finance-reviewer; `.claude/agents/finance-reviewer.md` rule added.

## 3. Constraints
No server update. Commit / push only to the current feature branch.

## 5. Execution prompt
The owner's prompt «T-076 حساب با مرکزی and goods loans» and the owner's correction of item 2 (1405/10/02 (2026-12-23)).

## 6. Questions for PM / owner
Checked first: WORKLOG / BACKLOG / code have no goods-loan feature — not a duplicate.
Owner correction (binding, replaces the first text of item 2): the owner does NOT record, approve, edit or cancel goods
loans, only views; the lender records, the receiver approves; the borrower cannot record a loan; a return is recorded by
the place giving back and approved by the original lender; Central works the same through the central manager; nothing
counts before approval; edit / cancel after approval requested by the recorder, approved by the other side.
Two points were asked and not answered; built with these defaults, **owner to confirm**:
1. Loan / return date: any past day or today; a future date is refused (nobody may record a future date — the owner
   does not record loans). No edit window, because the other side must approve anyway.
2. Where the parts without their own title went: «برگشت کالا به مرکزی», the balance details (افتتاحیه، جمع‌ها), the
   owner buttons (حواله، افتتاحیه) and «سوابق حساب» are inside «پرداخت‌ها به مرکزی».

## 7. Implementation report
- New app `apps/loans` (models `GoodsLoan`, `GoodsLoanReturn`, `GoodsLoanChange`; migration `loans/0001_t076_goods_loans`,
  new tables only). `services.py` = the rules (`can_act`, `can_review`, `can_edit_pending`, `can_request_change`,
  `can_review_change`, `record_loan`, `record_return`, `approve` / `reject`, `request_change` / `approve_change` /
  `reject_change`, `remaining`, `returnable`, `boxes`, `waiting_count`). Quantity = Decimal (up to 3 decimals).
- URLs `/loans/` (owner overview), `/loans/<place>/` (one page per place), forms, detail with history.
- `central/home.html` 4 titles (`acct-fold` details); `_balance.html` now the details part; `Balance.branch_signed` /
  `tone` (display only); office debt strip signed; office tab «قرض کالا»; owner menu item; audit labels; CSS.
- Old tests updated (superseded notes): `central/tests.py` (2), `central/tests_t065.py`, `central/tests_t012.py`, `central/tests_t055.py`.

## 8. Test results
Full suite (`--parallel`): 706 run, 706 passed, 0 failed; `check`: no issues; `makemigrations --check --dry-run`: no
changes (new `loans/0001`). New tests `apps/loans/tests.py` (13) incl. «goods loans never change any balance» (sum +
count of every model with an amount, every central balance, every card balance — identical before / after a full loan
flow) and «4 titles: balances identical before / after». Browser check (phone 390px / desktop) not done.

## 9. Open issues
- finance-reviewer PASS. WARNs fixed: a pending loan no longer shows «ما بدهکاریم / ما طلبکاریم» (shows «هنوز حساب
  نشده»); box badge counts items like the title badge; one open change request per loan / return enforced by the DB.
- Open (owner): the 2 defaults in §6 (no edit window for loan dates — only future refused; placement inside «پرداخت‌ها به مرکزی»).
- `reset_test_data` (dev only) does not clear goods loans (BACKLOG, proposed).
