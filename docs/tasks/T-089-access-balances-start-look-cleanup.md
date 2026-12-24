# T-089 — Access, balances, start button, look, cleanup (version 1.7)

| Field | Value |
|---|---|
| Status | in-progress |
| Requested by | Owner, 1405/10/03 (2026-12-24) — written by the owner directly (no PM draft); owner away 2–3 hours: work unattended, safest choice, list choices in the report |
| Approved by | Owner, 1405/10/03 (2026-12-24) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-105 (this task), D-063 (replaced, part B), D-090, D-072, D-093, T-020 (restart), T-074 |

## 1. Goal
Parts A–G of the owner's T-089 message: A access (user form, exit refusals), B balances (real balance = new base,
corrections across days and months, «شروع از این موجودی»), C bulk clear of pending central invoices, D/E look of
branch and owner pages, F design / text standing rules, G cleanup; then version 1.7.

## 6. Questions for PM / owner
None asked (owner away). Choices made for the owner are listed in §7 «Choices».

---

## 7. Implementation report

### Part A — Access
**A1 real cause.** `accounts.forms._ExitAccessMixin._clean_exit_fields` stored «هیچ» (`ExitAccess.NONE`) for every
partner, whatever the owner picked; reopening the form showed «هیچ». The partner's real access was never affected
(`finance.services.exit_scope` returns «every exit» for a partner before it reads the field), so only the form lied.
Fix: a partner is stored as «همه‌ی خروج‌ها» (`FULL`); the edit form shows the EFFECTIVE value
(`accounts.views.effective_exit_access`: partner = همه, central manager / accountant = هیچ, branch manager = stored).
Every field of every role is tested with save + reopen (`apps/accounts/tests_t089.py`).

**A2.** Every write path for a branch manager was already refused on the server (card form, «ثبت خروج» page, edit /
void links, ✎ editor, `save_exit` / `void_exit`) — re-tested in `tests_t089.ExitWriteRefusedTests`. The hole found:
an exit by a PERSON not allowed for that card / source was only a pilot warning (PILOT B6, `soft()`), so a manager or a
partner could still save it. Now blocking for everyone except the owner (owner = warning, D-040). Partners keep
recording every exit (D-093 unchanged; the access setting does not apply to partners). Exits already recorded stay.
Server check command (read only) in §10.

### Part B — Balances (D-105)
**B3 rule** in `finance.services`: `expected_balance` / `last_real_balance` (direct) and `SourceLedger.last_real` /
`expected` (page reading); `card_day` base = last night's real, else **last real balance + entries since then**
(`base_kind` «carried», label «آخرین موجودی واقعی (تاریخ) + گردش روزهای بعد»), else the computed balance;
`card_balance` (past-days list) = real, else the chain balance; `source_status` new difference uses the same chain for
every kind (was POS only). The month strip already used this chain (T-060), so its totals do not change.

**B4 cause (owner's case).** With NO real balance on 30 Azar, the old rule (D-063) started 1 Dey from the PURE system
balance (opening + every entry), so every older shortage since the opening was shown again on 1 Dey. Recording the
30 Azar exits corrected only their own part; the older part «stayed». Numbers (test
`finance.tests_t089.OwnerCaseTests`, opening 10,000,000 on 20 Azar, real 28 Azar 9,000,000, real 1 Dey 6,000,000,
exits 3,000,000 dated 30 Azar recorded on 3 Dey):

| | 1 Dey before the exits | 1 Dey after | Dey month | Azar month |
|---|---|---|---|---|
| old rule D-063, no real on 30 Azar | −4,000,000 | **−1,000,000 (stays)** | 0 | −1,000,000 |
| new rule, no real on 30 Azar | −3,000,000 | **0** | 0 | −1,000,000 |
| real 6,000,000 typed on 30 Azar (both rules) | 0 (30 Azar: −3,000,000) | 0 (30 Azar: 0) | 0 | −1,000,000 |

With a typed real balance on 30 Azar the correction lands on 30 Azar (the day the exits belong to) and 1 Dey starts
from that typed figure, which is never changed. A second possible cause on the server: a «شروع از صفر» / opening dated
1 Dey — that opening is the balance at the START of 1 Dey, so 1 Dey's own entries were counted on top of an
end-of-day figure, and records dated 30 Azar were before the start and could not change anything (why T-020 did
not solve it). The read-only server check in §10 shows which of the two applies.

**B5 «شروع از این موجودی»** reuses T-020 (`apps/owner/restart.py` `restart` / `undo_restart`, the versioned
openings `SourceOpening`, `CentralOpening`, `CounterpartyOpening`) + new `personnel.EmployeeOpening` (migration
`personnel/0016_t089_employee_opening`, new table only). Why the old feature did not solve the case: its opening is
the balance at the START of the day (an end-of-day real balance typed there counts that day twice), «ریست با ماندهٔ
واقعی» works only from today, cards' «ریست کامل» only with 0, and employees had no opening at all. Pages
`owner:start_list` (menu «بیشتر» → «شروع از این موجودی», replaces the «شروع از صفر» menu item; each account's
«سوابق قبلی» page stays) and `owner:start_balance` (preview → confirm → undo). Tests `apps/owner/tests_t089.py`.
`check_balances` also compares the chain balance (`expected`) of the fast and direct reading; dev DB: 1922 figures,
0 different.
