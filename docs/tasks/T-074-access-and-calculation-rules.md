# T-074 — Access and calculation rules: exits per user, cashier shift = full day, salary owner-only, one live real balance

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/02 (2026-12-23) (prompt in Claude Code) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/02 (2026-12-23) (prompt + answers to 4 questions) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-093 (new); D-069 / D-070 (cashier overtime), D-071 (partner), A5 in docs/PILOT_RELAXATIONS.md, T-010a («خروج مرکزی») |

## 1. Goal (هدف)
Phone and desktop, all enforced on the server: (1) exit access per user; (2) cashier: one shift = one full day; (3)
monthly salary changed only by the owner; (4) exactly one live «موجودی واقعی» per card / cash box per day.

## 2. Acceptance criteria (معیار پذیرش)
- [x] AC1 Exits: Fatemi manager only «H» (+ «خروج مرکزی» as before), A / F / M as one total «خروج درین»; Shahin: one manager «O», the other none (owner picks in the user form); Shahrara none; owner full; partners see every exit separately. Cards, sources, edit / void, ✎ editor, hints, suggestions, direct links. Balances correct for everyone.
- [x] AC2 Cashier: overtime, leave, off and absence = one full day from 1405/10/01; no «نیم‌روز» in the cashier's window; other staff unchanged; earlier records unchanged.
- [x] AC3 Monthly salary: owner only; managers / partners read only; first salary on a new person by the manager, locked after save; PILOT_RELAXATIONS A5 marked restricted.
- [x] AC4 One live real balance per source per day at database level; manager edit replaces (history keeps both); existing duplicates handled safely and listed.
- [x] AC5 Tests incl. direct-link tests per manager type; full suite once with `--parallel`; finance-reviewer; `.claude/agents/finance-reviewer.md` updated.

## 3. Constraints (محدودیت‌ها)
- No server update. Commit / push only to the current feature branch.

## 4. Scope and plan
- `apps/accounts` (User.exit_access / exit_letter, migration 0005, user form + list), `apps/finance` (exit rule in
  services, views, cards, guess, constraint + migration 0005, real balance save), `apps/core/suggest.py` + view,
  `apps/owner/record_edit.py` + view, `apps/personnel` (salary lock, cashier rule, migration 0015 label, read-only
  command), templates.

## 5. Execution prompt
The owner's prompt (T-074 Access and calculation rules, items 1–4) as given in Claude Code on 1405/10/02 (2026-12-23).

## 6. Questions for PM / owner
Checked first: WORKLOG / BACKLOG have no earlier work on these four items (no duplicate). Exit names in the code:
`finance.SourceExit.Title` A, F, M, O, H (letters, the same person in every branch) and C «خروج مرکزی» (Fatemi only,
a central expense, not a partner). Shahin = A F M O, Shahrara = A F M, Fatemi = A F M H + C.
Asked before building (owner answered 1405/10/02 (2026-12-23)):
1. Fatemi's «خروج مرکزی» (C)? → **As now**: the Fatemi manager records and sees it separately; not in «خروج درین».
2. For managers who see no exits, the card page figures «مجموع خرج‌کرد», computed balance and «کسر / اضافه» include
   the exits, so the day's exit total of a card can be worked out (also «موجودی کارت‌ها», «روزهای گذشته»). →
   **Accepted; only the rows are hidden.**
3. Which cashier items become «one shift = one full day»? → **Overtime, leave, off and absence.**
4. Existing cashier records (I cannot see the server data; the dev DB has none)? → **Only from 1405/10/01
   (2026-12-22) on**; earlier records and settled months unchanged. A read-only command lists what changes:
   `manage.py cashier_full_day_report`.
Not asked (owner may change): a person saved WITHOUT a salary (allowed since D-058) may get the first salary once from
the manager, then it is locked — otherwise the «complete later» flow of T-049 would break; existing Shahin managers
start with «هیچ» until the owner picks the «O» user.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- **Exits** — `accounts.User.exit_access` (full / own / none, default none) + `exit_letter`; migration accounts/0005
  (Fatemi managers → own «H»; everyone else none). Owner's user form: choice + letter (letter must exist in the
  branch); user list shows the setting. One rule `finance.services.exit_scope` and helpers; used on the sources page
  (rows, «خروج درین» total, add link, summary table), card page (entry rows, one «خروج درین» row, exit form titles),
  exit edit / void (404 for a hidden exit or a manager «هیچ»), `save_exit` / `void_exit` (hard block), ✎ editor
  (`can_edit_record`, `save_edit`), smart hint (never names a hidden exit), `exit.note` suggestions (only visible
  exits of the own branch). Partners now see the exit column / «خروج شرکا» like the owner. Balances unchanged.
- **Cashier** — `personnel.services.CASHIER_FULL_DAY_FROM` = 2026-12-22, `cashier_full_day`, `overtime_halves_of`;
  overtime units, date rows (`counted`), `save_attendance_day` (no half for a cashier); label «اضافه‌کاری» (migration
  personnel/0015, label only); cashier window shows days («۱ روز», «۰٫۵ روز» for older rows) and no «نیم‌روز»;
  read-only `manage.py cashier_full_day_report`.
- **Salary** — `can_change_salary` / `check_salary_change` in `update_employee` and ✎ `save_edit`; disabled field on
  the person form and in ✎ for non-owners. PILOT_RELAXATIONS A5 marked restricted.
- **Real balance** — constraint `uniq_live_real_balance` (migration finance/0005 first marks older duplicate live
  rows superseded — newest kept, nothing deleted — with AuditLog `source_real.dedupe` and a printed list);
  `save_real_balance` locks the branch row, supersedes, retries on a race. Dev DB: no duplicates found.
- Docs: WORKLOG D-093 / W-090, BUSINESS_RULES D-093 (+ D-069 superseded note), DEVELOPER_GUIDE, PILOT_RELAXATIONS,
  BACKLOG, finance-reviewer.

## 8. Test results
676 run (--parallel), 676 passed, 0 failed; `check`: no issues; `makemigrations --check`: no changes. New:
`finance/tests_t074.py` (16), `personnel/tests_t074.py` (10). Old tests updated to D-093 (managers given «همه» where
they test pre-T-074 exits; overtime expectations date-aware; salary edit by manager now ignored).
finance-reviewer: PASS with WARNs — fixed: no user = no exits; overtime full day only when the role on that date is
cashier; cashier page decides by month; old tests updated. Not added: a test of the duplicate clean-up migration
(the new constraint makes duplicates impossible to create in a test; dev DB has none) and of the smart hint.

## 9. Open issues / next step
- Owner: in the user form choose the Shahin manager who records «O» (both start with «هیچ»).
- Owner: after the next server update run `manage.py cashier_full_day_report` (read only) and look at the migration
  output for duplicate real balances (expected none).
- Owner: phone / desktop check of the four items.
