# T-013 — Money-flow audit: central ↔ suppliers ↔ all branches (audit only)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 (as given by the owner; system date 2026-12-13 = 1405/09/22) |
| Written by | Claude Desktop (PM), 1405/09/23 |
| Approved by | Owner, 1405/09/23 (audit only) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | CLAUDE.md §14 («حساب با مرکزی», counterparties/barat, «پوزهای X», main sources, exits, T-010a, T-012); D-026, D-027, D-030 |

## 1. Goal (هدف)
Check, in an isolated test database, that the owner's intended money flow between central, central suppliers and EVERY branch gives correct balances after each step, and list the gaps. No app code, rule or real data is changed.

## 2. Acceptance criteria (معیار پذیرش)
- [x] Scenario test per branch with concrete numbers (X=500,000,000; Y=300,000,000; Z=120,000,000; W=80,000,000 rial on 1405/09/21), asserting every balance after each step A–G
- [x] Gaps written as tests marked `expectedFailure` with a clear note (suite stays green)
- [x] Full suite, `manage.py check`, `makemigrations --check` (results in §8)
- [x] Only the test file and docs committed (this file, WORKLOG, CURRENT_TASK)

## 3. Constraints
- Must NOT change: app code, business rules, migrations, real/dev data. New file allowed: `apps/parties/tests_t013_flow.py`.

## 5. Execution prompt (PM → Claude Code)
Audit steps A–F (+ owner's step G) on every branch; report table step / expected / actual / OK or GAP; for each GAP: what is missing, smallest fix proposal, business question.

---

## 7. Implementation report (گزارش اجرا)

Test file: `src/server/apps/parties/tests_t013_flow.py`
- `FlowTests.test_flow_<branch>` (3 tests): the whole scenario on one branch through the real services and pages, asserting what works today; the other two branches are checked to stay untouched.
- `GapTests` (9 tests): the owner's expected «one entry» behaviour; 8 are `expectedFailure` (GAP open), 1 passes (Shahin's «پوز قاسمی» exists from data migration). Each expected failure was checked to fail for the real reason (C: debt 300,000,000 ≠ 180,000,000; E: «آقای قاسمی» not in the form; G: «این کار فقط از داشبورد مالک مجاز است» — central accounts take no manual payment).

Numbers per branch (bank source = Shahin «پوز EO», Shahrara «پوز PM شهرآرا», Fatemi «پوز GF»): source opening 10,000,000; closing card amount 150,000,000; «پوز قاسمی» row Z; expense 5,000,000; partner exit 2,000,000; central «ظروف X» invoice 100,000,000; real balance 72,500,000.

| Step | Expected (owner) | Actual (all three branches the same) | Result |
|---|---|---|---|
| A | Central invoice from «قاسمی» → central owes supplier +X | Owner records invoice on the central account → balance 500,000,000. Branch manager cannot (owner only); central manager has no supplier pages. | OK |
| B | Central invoice → branch confirms → branch owes +Y; other branches unaffected | Pending invoice not counted (0); central cannot confirm its own; after branch confirm 300,000,000; other branches 0. | OK |
| C | ONE closing row on «پوز قاسمی» reduces (1) branch→central by Z and (2) central→supplier by Z, no double counting | (2) at once: supplier 380,000,000. (1) NOT by the row: branch debt stays 300,000,000 and the row is listed as «بدون برات»; a SECOND entry (barat from that row) makes it 180,000,000. Supplier not reduced twice; resubmitted barat = same document; row cannot be used twice. | GAP-C (works, but needs 2 entries) |
| D | Card amount in closing raises the source; expense and exit lower it; computed vs real | 10,000,000 + 150,000,000 = 160,000,000; − expense − exit = 153,000,000; exit not in expenses; real vs computed difference shown. | OK |
| E | Central suppliers' POS suggested in every branch's closing form | Shahin: yes (data migration). Shahrara/Fatemi: only after the manager adds «پوز قاسمی» once on «پوزهای X» (one click, central accounts are offered); then it is offered. | GAP-E (one-time setup per branch) |
| F | Same numbers on branch tab and owner pages; central manager sees no balance | Branch «حساب با مرکزی» and owner `/owner/central/` = 100,000,000; branch and owner sources pages = 73,000,000; owner balances page = 380,000,000 and 20,000,000; central manager pages show none of them; branch/owner balance pages → 404 for the central manager. | OK |
| G | ONE bank payment W from a branch source to central supplier «ظروف X»: source −W, branch→central −W, supplier −W, not a branch cost | Works with TWO entries: expense W from the source + barat from that expense to «ظروف X» → source 73,000,000, branch debt 100,000,000, «ظروف X» 20,000,000; day's expenses stay 5,000,000 (W is a settlement). A single «پرداخت» entry on the central supplier is refused (central accounts take no manual payment). | GAP-G (works, but needs 2 entries) |

No double counting was found in any step.

## 9. Gaps, smallest fix proposals, questions for the owner

GAP-C — closing row on a central supplier's POS does not reduce branch→central by itself.
- Today: closing row (supplier −Z) + barat (branch→central −Z). Until the barat is made, branch debt is too high; the row appears in «بدون برات».
- Smallest fix [PROPOSED]: when a cash closing is saved, create the barat automatically for each «اشخاص» row whose POS pays into a CENTRAL account (same `create_barat` service, idempotent per closing+person; a closing edit adjusts it; void stays together). Alternative without code: keep two steps, show the «بدون برات» count as a warning on the branch tab.
- Owner question: Is EVERY payment on a central supplier's POS always on behalf of central (always a settlement of the branch's debt)? Or can a branch also buy directly from that supplier for itself? If always → automatic barat is safe.

GAP-E — central supplier POS must be added once per branch.
- Smallest fix [PROPOSED]: show every active central supplier's POS in every branch's closing form (create the branch's «پوز X» row on first use), or a one-time data migration that adds «پوز X» for every central supplier in Shahrara and Fatemi.
- Owner question: Should ALL central suppliers appear in all three branches, or only selected ones?

GAP-G — no single «bank payment to a central supplier» entry.
- Today: expense from the source + barat from that expense (both pages exist); a manual payment on a central account is refused by design (owner 1405/09/23).
- Smallest fix [PROPOSED]: one form «پرداخت به تأمین‌کننده‌ی مرکزی» on the branch (source, supplier, amount) that creates the expense and the barat together in one transaction (both existing services, no new formula). Alternative: allow `CounterpartyEntry` PAYMENT on central accounts with a branch source + automatic central payment (more change).
- Owner question: Should this payment appear in the branch's expense list (as now, marked as settlement) or only in «حساب با مرکزی» and the supplier account?

Other observations (no gap):
- Step A is owner-only today; the central manager cannot record supplier invoices (CLAUDE.md T-012 scope). Owner question for later: should the central manager record central purchases?
- Central→supplier balances are not visible to branch managers (correct by rule).

## 8. Test results (نتیجه تست)
Full suite: 270 run, OK (8 expected failures = the open gaps), 0 failed; `check`: no issues; `makemigrations --check`: no changes (W-025). T-013 file alone: 12 tests, 4 passed + 8 expected failures.

## 10. Next step
PM/owner: answer the three questions in §9; then a separate implementation task if a fix is approved.

## 11. Final status (وضعیت نهایی)
review — audit delivered; no app change.

## 12. Follow-up
Gaps C, E and G closed by T-014 (D-032); the expectedFailure tests now pass. See docs/tasks/T-014-close-money-flow-gaps.md.
