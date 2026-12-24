# DORIN AI — UI redesign v2 (owner-approved architecture)

| Field | Value |
|---|---|
| Status | **[DECIDED]** — owner-approved; page 1 + branch menu built in T-028 [DONE-REVIEW], the rest not built |
| Decided | Owner, 1405/09/24 (2026-12-15), via the T-027 prompt; WORKLOG D-042 |
| Recorded by | Claude Code, T-027 (docs only) |
| Replaces | the paused T-026 «صفحه‌ی روزانه» direction (T-026 code is reused where it fits; see §8) |
| Reference images | `docs/forms/cash.jpg`, `card-gf.jpg`, `card-bh-ah.jpg`, `central.jpg` — **NOT in the repository** (checked 1405/09/24); the owner must add them before building pages 1–3 (Superseded 1405/09/24: added by the owner, see §9) |

Sections §1–§5 are the owner's text, kept as given. §6–§8 are implementation notes by Claude Code (not decisions).

## 1. Global rules
* Keep all models, money rules and existing data; ONLY the UI is redesigned.
* Every linked entry is ONE record shown in all related places and counted once (two-way):
  card expense ↔ supplier payment; card expense ↔ personnel advance.
* Every expense needs a mandatory **category**: free text, saved on first use, suggested while typing
  (extend `apps/core/suggest.py`); the owner can merge duplicate categories.
* Every page: big Jalali date with weekday at the top.
* Every field on every day is editable (manager and owner), with an edit log (who / when / what), no alerts.
* Editing a past day recomputes all later days.
* Old pages are hidden, no data deleted.
* Applies to all 3 branches.

## 2. Branch menu (6 items)
1. **Cash report** (گزارش صندوق): one box, table exactly like `docs/forms/cash.jpg` (rows = subjects, columns =
   lunch / dinner / total), no extra rows; each entry in its own row with edit, even after final submit;
   «ثبت نهایی» stays display-only (no lock). Below the box a scroll list of past days showing total cash + small
   surplus/shortage; click a day to open it. All cash-report UI lives only here (remove from other pages, keep
   accounting links). Cold storage excluded.
2. **Cards** (کارت‌ها): menu Cards → pick card (GF, BH, AH), one page each like `card-gf.jpg` / `card-bh-ah.jpg`:
   exit rows with exit type; inflow is NOT entered, automatic from the cash report (GF = POS report, BH = deposits,
   AH = cash); computed balance by the system; real balance entered by the manager; surplus/shortage computed.
   The next day starts from the last real balance, or the computed one if missing (future: require a real balance
   before new expenses). Past days below showing balance only.
3. **Account with central** (حساب با مرکزی): one box like `central.jpg`: last night's debt, payments, today's
   invoices, tonight's debt; payments and confirmed invoices automatic. Central invoice entry and branch
   confirm/reject live on this page. Same page for branch manager, central manager and owner.
   **OWNER CHANGE: the central manager now MAY see the branch's debt to central (reverses the T-012 / D-030
   restriction).** Past days below showing debt only.
4. **Suppliers** (طرف‌حساب‌ها): the branch sees only its own counterparties, one row each with total debt; click →
   person page: record invoice, pay debt. Card payment: the manager picks the card; it appears as a row on that
   card's page on its date. Counterparty POS at the till (e.g. «آرش شاهین»): its nightly total in the cash report
   reduces that debt (existing logic, not a card expense). Central-supplier payments also reduce the debt to
   central (existing T-014 logic).
5. **Personnel** (پرسنل): one row per person with remaining salary; «افزودن» at the top; click → person window
   with all fields editable, advances taken, remaining salary, «ترک کار» inside. Advance two-way with cards.
   Salary rules T-011 / T-011a unchanged.
6. **Send files** (ارسال فایل): one page to send photo, file and text to the owner.

## 3. Central manager
Only page 3 for now (central has no income/cards; Fatemi pays central costs and staff via the existing
«خروج مرکزی»). Later: own cards, staff, suppliers.

## 4. Owner menu
* **Summary**: big cards — today's sales per branch, cash surplus/shortage, each branch's debt to central, central
  debt per supplier + totals.
* **Cash report** → branch. **Cards** → branch → card. **Account with central** → branch.
  **Suppliers** → branch or central. **Personnel** → branch. **Messages and files**.
* **Reports**: paid per category or per person, per month, per branch or all.
* **Settings**: users, opening balances, merge categories, restriction switch.
* The owner edits every field on every day, incl. card surplus/shortage, branch→central and central→supplier debts.
* The owner adds suppliers for central or a branch; delete only when the person's balance is exactly 0 (then
  soft-delete). (Superseded 1405/09/24 (2026-12-15), D-044 / T-029: the owner can always delete; linked records are
  listed first, then hard-deleted with an audit entry — docs/BUSINESS_RULES.md end of §14.)

## 5. Unchanged
All money formulas of docs/BUSINESS_RULES.md (cash closing, sources, central account, barat, suppliers, salary),
audit log, void-not-delete, one-time counting, server-side access separation, pilot policy D-040.

---

## 6. Points to confirm before building (Claude Code notes, not decisions)
1. **Images missing**: `docs/forms/*.jpg` are not in the repo; pages 1–3 cannot match them exactly until added.
2. **Card names**: «GF», «BH» are Fatemi sources (پوز GF، واریزی BH). «AH» does not match any configured source
   name; the inflow rule (AH = cash) suggests the «منبع نقدی» card. Which card list do Shahin and Shahrara use —
   their own sources (shared rule: POS → POS report, deposit → deposits, cash → cash)? Proposal: cards = the
   branch's active main sources, inflow by source kind (already how `finance.services` works).
3. **"Every field on every day editable" for managers** conflicts with the edit window
   (`BRANCH_EDIT_WINDOW_DAYS`, backfill D-024). Proposal: the owner's «restriction switch» in Settings controls the
   window (off = any day); default kept as today until the owner decides.
4. **"No alerts"**: does it remove the pilot warnings (D-040, `expense_balance_warning`) as well, or only the
   pop-up/confirmation alerts? Double-use guards (one POS row / expense used twice) must stay blocking to keep
   «counted once».
5. **Mandatory expense category** = a new field on `Expense` (additive migration; old expenses get an empty /
   «بدون دسته» category, never guessed). Merging categories = rename + audit, no data loss.
6. **Supplier delete at balance 0**: today an identity with history cannot be deleted; the new rule = soft-delete
   (deactivate) only when the balance is exactly 0 — no database delete.
7. **Central manager sees branch debt**: reverses D-030; needs `central.services.balance` shown on the central
   office page (read-only). Recorded as D-042.

## 9. Owner answers to §6 (1405/09/24 (2026-12-15), T-028 prompt, D-043) — §6 kept as history
1. Images: added as `docs/forms/cash.jpg.jpeg`, `card-gf.jpg.jpeg`, `card-bh-ah.jpg.jpeg`, `central.jpg.jpeg`.
2. Cards: AH = «منبع نقدی» (cash), BH = «واریزی BH» (deposit), GF = «پوز GF».
3. Managers may edit any past day; «محدودیت» switch in owner Settings, ON (allowed) during the pilot (built in T-034).
4. «No alerts» = no notification to the owner only; existing warnings and double-count locks stay.
5. Task split T-028…T-034 approved; T-026 dropped as a task (code reused; leftovers kept until T-030).
Build state: page 1 «گزارش صندوق» + 6-item branch menu + owner «گزارش صندوق» → branch: **[DONE-REVIEW] T-028**.
Page 2 «کارت‌ها», central page order + direct payment, supplier delete, personnel tabs: **[DONE-REVIEW] T-029** (D-044).

## 7. Recomputation note
Balances are already calculated on read from stored entries (`finance.services`, `central.services`,
`parties.services`), so "editing a past day recomputes all later days" holds without stored running totals.
Any new "carry-over" figure (card's last real balance, last night's debt) must also be read, never stored.

## 8. Relation to T-026 (paused)
See docs/tasks/T-027-ui-redesign-docs.md §7 for what of T-026 is reused and the proposed task split.

## T-089 — Standing UI rules for every page (owner, 1405/10/03 (2026-12-24), D-105) [DECIDED]

1. **Design freedom, one style**: classic, dignified, uncluttered, in the brand colours (dark ruby + gold),
   consistent on every page of every dashboard and fast. No childish effects, no emoji decoration. Numbers, rules and
   access never change because of a design change. Shared components live in the T-089 layer of `static/css/app.css`.
2. **No small text**: ONE minimum size `--t-min` = 1rem = 16px (one place, `app.css`); nothing smaller anywhere,
   including notes, labels, pills and table cells. Text is bold with strong contrast; amounts, names and titles are
   clearly bigger (`--t-amount`, `--t-big`). Every page is checked at phone size (≈390px) for cut-off or overlap.
3. **Short texts only**: a hint stays only if it helps; keep it short and simple. Warnings, error messages, amounts,
   dates and «who recorded» are never removed. Every task lists the texts it deletes in its task file.
4. **Safari / iPhone**: no window, sheet or timeline whose height can become 0 (no `flex: 1` bodies; give min-heights).
