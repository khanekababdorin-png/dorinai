# T-024 — Pilot fixes (Part A rules and access, Part B usability)

| Field | Value |
|---|---|
| Status | in-progress (Part A → review; Part B partly open) |
| Requested by | Owner, 1405/09/24 (2026-12-15) — prompt «T-024 pilot fixes (owner-approved rules; apply to all 3 branches)» |
| Written by | Owner prompt (no separate PM task file); this file by Claude Code |
| Approved by | Owner, 1405/09/24 (rules stated as owner-approved in the prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-039 (this task), D-030 (central manager), D-032/D-033 (supplier payments), CLAUDE.md §14 |

## 1. Goal (هدف)
Fixes from the pilot: rules and access (Part A) and usability (Part B), the same for all three branches. Migrations additive only.

## 2. Acceptance criteria (معیار پذیرش)
Part A
- [x] A1 Owner creates a «مدیر مرکزی» user in «کاربران»; `/central-office/` works for it; owner menu shows «داشبورد مرکزی» right after the 3 branches.
- [x] A2 «کل شیفت» always available; with «کل شیفت» + one shift the other = کل شیفت − entered shift (automatic, symmetric).
- [x] A3 Central supplier «پوز X» row in a cash closing: reduces only the branch's debt to central; not a branch expense. Expense-based payment (form «پرداخت به تأمین‌کننده مرکزی») stays expense + debt reduction. No double count.
- [x] A4 Counterparty notes: owner only.
- [x] A5 Personnel: owner sees all information unmasked.
- [x] A6 Owner pencil «✎»: edit / soft-delete records, audited with old value.
- [x] A7 `.claude/agents/finance-reviewer.md` updated with rules 2, 3, 6.
Part B — see §9 (status per item).

## 3. Constraints
- Migrations additive only; no data loss on server update. No hard deletes.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)

**A1 central manager user.** `accounts/forms.py`: role choice adds «مدیر مرکزی»; branch required only for «مدیر شعبه» (central manager stored without branch, as the model already enforces). Edit form hides «شعبه» for a central manager. `core/context_processors.py`: «داشبورد مرکزی» moved next to the branches in the owner menu. The dashboard itself (T-012) is unchanged.

**A2 shift rule** (`branch/services.py`):
- `shift_conflict`: «کل شیفت» refused only when it already exists or BOTH shifts exist; a shift is refused when it already exists or when «کل شیفت» + the other shift exist (it is then calculated).
- `derived_shift(location, day)`: the other shift per field and per total = full − entered (display only, nothing stored).
- Money is counted ONCE: on a day with «کل شیفت» + a shift, day sales = the full report (`day_summary`, `sales_rows`); source inflows exclude the shift (`covered_split_q` used in `finance.services.source_totals`).
- Interpretation (needs owner confirmation): line records — new receivables, receivable payments, «اشخاص» rows — on such a day may only be on the «کل شیفت» report (`_check_lines_with_full`, clear Persian message). Otherwise a debt or a supplier payment entered in both reports would be counted twice.
- UI: the dashboard box of the calculated shift shows «محاسبه‌ی خودکار» and its sales; the month table shows the calculated shift with «(محاسبه‌ای)».

**A3 central POS rows** (`branch/services.supplier_payments_total`): only «اشخاص» rows on the branch's OWN supplier accounts count as branch expenses; rows on a central account (automatic barat) reduce only the branch→central debt (and, as before, central's debt to the supplier — that is central's account, not the branch's). Expense-based barats are unchanged (expense + debt reduction, counted once). Plain central payments from an expense stay a settlement (unchanged). Notes in `expense_list.html` and `finance/sources.html` updated.

**A4** `parties/ledger.html`: the opening note («توضیح / دلیل») is shown only to the owner. `Counterparty.note` was already shown only on owner pages.

**A5** `personnel/views._row(full=…)`: the owner sees national ID / document number, card and Sheba unmasked (owner page «پرسنل شعب» + branch tab); the owner page also shows phone, relative's phone, address and hire date. Managers unchanged (masked).

**A6 owner pencil** — new `apps/owner/record_edit.py` + view `owner:record_edit` (`/owner/record/<key>/<pk>/`, `owner_required`) + template `owner/record_edit.html` + tag `{% owner_pencil obj %}` (renders only for the owner). 18 record types (expenses, closings and their values and rows, receivables and payments, «پوز X», central invoices/payments/returns, exits, real balances, counterparties, supplier entries, barats, employees, attendance, files). Edit = every plain stored field; links/keys/who-when/void fields are not offered; the expense guard (used as a central-payment source) still runs. Delete = SOFT: the existing void service where one exists (so linked records follow, e.g. barat → its central payment), otherwise void / deactivate / supersede; never a database delete. Audit `owner.record_edit` / `owner.record_delete` with before/after. Pencils placed on: expense rows, cash-closing detail (every value; calculated values → the report's edit page, i.e. their inputs), «اشخاص» / receivable rows, central invoice/payment/return, barat, receivable and its payments, exits, employee page and salary-month expenses, counterparty ledger header.
- Not done literally (needs owner decision): «computed fields» (کل صندوق، کسر و اضافه، فروش، مانده‌ها) are NOT stored; the pencil opens their inputs. Overriding a calculated value by hand would break the rule «the software calculates, nobody types these in» and make balances disagree with their inputs. Cash closings have no soft-delete flag; the owner edits them (no delete) — adding a void flag needs a model change across all closing queries.

**A6 after finance-reviewer (BLOCKER → fixed → PASS):** «اشخاص» rows, closing values, employees and real balances are NOT pencil-editable (they go through `save_closing` / personnel / versioned real balance); `ONLY_FIELDS`: closing → note; central payment → note; barat → description; receivable → name/phone/note; receivable payment → none (void and re-enter); expense → date/time/amount/source note, and its amount cannot change once it is used for a central payment / barat. `next` checked with `url_has_allowed_host_and_scheme`.

**A7** `.claude/agents/finance-reviewer.md`: new check 6 with the T-024 shift rule, central-POS rule and owner pencil.

Files: `src/server/apps/accounts/forms.py`, `apps/accounts/views.py`, `apps/branch/services.py`, `apps/branch/views.py`, `apps/finance/services.py`, `apps/personnel/views.py`, `apps/owner/record_edit.py` (new), `apps/owner/views.py`, `apps/owner/urls.py`, `apps/core/templatetags/fa.py`, `apps/core/audit.py`, `apps/core/context_processors.py`, templates (`branch/dashboard.html`, `branch/_sales_table.html`, `branch/_expense_table.html`, `branch/closing_detail.html`, `branch/expense_list.html`, `branch/receivable_detail.html`, `finance/sources.html`, `central/*_detail.html`, `parties/ledger.html`, `parties/barat_detail.html`, `personnel/detail.html`, `personnel/list.html`, `personnel/owner_list.html`, `owner/record_edit.html` new), `static/css/app.css`; tests `apps/branch/tests.py`, `apps/branch/tests_t005.py`, `apps/owner/tests_t024.py` (new); `.claude/agents/finance-reviewer.md`. No migration.

**Part B**
- B8 [DONE-REVIEW] `User.last_seen` (migration `accounts/0003_user_last_seen`, ADDITIVE nullable column), `apps/accounts/middleware.LastSeenMiddleware` (one UPDATE per user per minute at most), «کاربران» shows «● آنلاین» (active in the last 5 minutes), last activity and the online count.
- B10 [PARTLY] suggestions limited to 5 (`suggest.MAX_SUGGESTIONS`); they already start after the first letter. NOT done: adding `data-suggest` to the remaining text fields (reasons, personnel texts, central invoice number/notes, messages) — each needs one REGISTRY entry; person-name fields stay excluded by the existing rule.
- B11 [DONE-REVIEW] `static/js/app.js`: scroll position saved per page (sessionStorage of the tab); restored on browser/phone Back and on every «بازگشت» button.
- B9 [NOT DONE] counterparties in one window (opening + all info/options) — next step.
- B12 [PROPOSED] owner menu (17 items today) regrouped into 6 headings, each one page with its items as tabs:
  1. «داشبورد» — sales/expenses + partner exits (unchanged).
  2. «شعب و مرکزی» — شاهین · شهرآرا · فاطمی · داشبورد مرکزی.
  3. «بررسی و پیام‌ها» — بررسی خرج‌ها · بررسی خروج‌ها · پیام‌های شعب (one count badge).
  4. «حساب‌ها» — منابع شعب و پوزهای X · طرف‌حساب‌ها (مانده‌ها، برات‌ها) · حساب با مرکزی · شروع از صفر.
  5. «پرسنل و فایل‌ها» — پرسنل شعب · فایل‌ها.
  6. «تنظیمات» — کاربران (آنلاین‌ها) · سایت · سوابق عملیات.
  Not implemented until the owner approves.


## 11. T-024 continue (owner, 1405/09/24 (2026-12-15), D-040)

Owner pilot policy: owner never blocked; managers get warnings instead of blocks wherever possible; audit log and soft delete kept. Decisions (1) cumulative shift rows, (2) owner override of every field incl. calculated, (3) owner soft delete of a whole cash report, (4) grouped owner menu; Part B items 9 and 10.

**Implemented**
- (1) `CashClosing.covered` + `refresh_day` + `counted_q()`; `derived_shift` per row (fields, «اشخاص» persons, totals). Removed: «کل شیفت ممکن نیست», «شیفت … خودکار محاسبه می‌شود», «ردیف‌ها فقط در کل شیفت». Only the SAME shift twice → «آن را ویرایش کنید» (one live report per shift; database rule). Money counted once: day sales, source inflows, supplier payments, supplier-account payments, automatic barats (none on a covered / deleted report), central-payment sources, receivables and their payments.
- (2) `ClosingOverride` (calculated value kept, superseded never deleted, audited `closing.override`); pencil next to every calculated figure; the pencil also edits ALL stored fields of every registered record (incl. «اشخاص» rows, closing values, shift/date, barats, central payments, employees, real balances) with `_after_edit` keeping linked records in step.
- (3) `CashClosing.is_void` + `void_closing` / `restore_closing` (owner, audited); deleted reports listed for the owner on «گزارش‌ها». Unique rule now «one LIVE report per branch/day/shift».
- (4) Owner menu: داشبورد · شعب و مرکزی · بررسی و پیام‌ها · حساب‌ها · پرسنل و فایل‌ها · تنظیمات; the items of the active heading are tabs on the same page (`core.context_processors.owner_groups`).
- B9: owner page of a counterparty (`/owner/parties/<pk>/accounts/`) = one window: name and note, enable/disable, every account with opening (inline form), balance, enable/disable, ledger, + invoice / + payment, open central / branch account, POS list, name history.
- B10: every remaining free-text field gets suggestions by purpose (reason / note / message; `static/js/app.js` `autoSuggestKeys`, `apps/core/suggest.py` new keys). Never suggested: names, phones, IDs, card/Sheba, addresses, document/invoice numbers, amounts, dates.
- Migration `branch/0020_closing_void_covered_override`: add fields + new model + constraint swap (old unique → same unique only among live reports) + data fill of `covered`. No data removed.

**Restrictions REMOVED or SOFTENED (to add back gradually; switch `DORIN_PILOT_SOFT_RULES=0` restores every softened block at once, except the owner who is never blocked)**
| # | Restriction | Now |
|---|---|---|
| 1 | Branch-manager / central-manager edit window (today + 1 day, backfill period) for every record type | saved + warning |
| 2 | Future dates (managers) | saved + warning; owner: allowed |
| 3 | «کل شیفت» vs shift 1/2 conflicts, «calculated shift cannot be entered», lines only on «کل شیفت» | removed (decision 1) |
| 4 | Receivable payment larger than the remaining debt | saved + warning |
| 5 | Voiding a receivable that has payments | saved + warning |
| 10 | Partner exit: person not allowed for that source; inactive source | saved + warning |
| 11 | Negative real balance; negative source opening; negative supplier opening | saved + warning |
| 12 | Entry on an inactive supplier account / inactive counterparty / inactive supplier for barat | saved + warning |
| 13 | Personnel: deactivation / resignation / restart dates (future, before hire or period start), salary month after payment month, attendance month outside the work period, attendance days above month length | saved + warning |
| 14 | Owner pencil: limited fields (previous T-024 step) | ALL fields; delete reason optional |
| 15 | Owner counterparty actions without a reason | reason filled automatically |

**Kept (not softened) and why**
- DOUBLE-USE guards (finance-reviewer BLOCKER, would count one payment twice): a central payment or barat larger than its source's usable amount (POS row / expense); lowering a «پوز X» row below what was already paid from it; moving / voiding / lowering an expense already used for a central payment or barat (also for the owner's pencil).
- A report whose «پوز X» rows already paid central BY HAND cannot be soft-deleted or put inside a «کل شیفت» (also restore) until those payments are voided — otherwise central would be paid twice.
- An automatic barat changes only through its report's «اشخاص» row (also for the owner's pencil).
- Access separation (branch isolation, owner-only pages, central manager scope), audit log, soft delete only (no hard delete).
- One live report per branch + day + shift (database rule; the form opens the existing report for editing).
- Structure/format: invalid choices or forms, amount must be a number and > 0 for new money records, required text of a message, file type / size / content check (server safety), personnel ID/card/Sheba formats.
- Two-sided central-invoice confirmation (who records vs who confirms) and «only the recording side edits» for managers (workflow, not validation).
- A barat created automatically from a cash report can only change through that report (otherwise it is counted twice).
- Deleting a source / counterparty with history (only deactivation; soft delete rule).

## 8. Test results (نتیجه تست)

T-024 continue: 324 run: 323 passed + 1 menu test updated and rerun (6/6 OK); check: no issues; makemigrations --check: no changes. The suite runs with PILOT_SOFT_RULES OFF by default (older tests prove each rule still blocks when switched back); T-024 tests switch it on. finance-reviewer: BLOCKER ×2 rounds → fixed → PASS. 390px browser check NOT done (Chrome extension not connected); 18 main pages render 200 on the dev DB (migrated to branch/0020).

Part A:
317 run: full run 308 passed / 9 failed (old tests that encoded D-033 «central POS row = expense»); those 9 updated to D-039 and rerun with T-024 tests: 67 run, 67 passed; check: no issues; makemigrations --check: no changes. Manual/UI: Chrome extension not connected → 390px browser check NOT done; 20 main pages render 200 on the dev DB (owner, users, personnel, central, each branch: dashboard, closings, sources, personnel, suppliers). finance-reviewer: BLOCKER (pencil on linked money) → fixed → PASS; its 3 WARNs fixed too.

## 9. Open issues
- A2 line-records interpretation; A6 computed-value override and closing delete — owner to confirm (above).
- Part B: see the report / WORKLOG for which items are done.

## 10. Next step
Owner checks A2 on a test day (shift 1, then «کل شیفت») and answers the questions in §9.
