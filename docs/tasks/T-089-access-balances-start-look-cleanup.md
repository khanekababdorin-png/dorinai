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
