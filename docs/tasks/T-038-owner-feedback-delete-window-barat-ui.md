# T-038 — Owner feedback: delete window, three shift columns, no «برات» in the UI, no «نمایش», phone layout, backup log

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/25 (2026-12-16) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt given in chat: «T-038 (owner approved)») |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-048, D-047 (T-037), D-040 (pilot), T-014 (barat), T-030 (dorin-backup) |

## 1. Goal (owner prompt)
1. Managers can hard-delete only expenses dated today or yesterday (Tehran time); the owner any date. Hide the 🗑 for
   managers on older rows and enforce it on the server.
2. Shift table: ناهار, شام and جمع all entered and ناهار + شام = جمع → accept and save; error only when they don't match.
3. Barat: remove every barat option / button / page from the UI. Keep the accounting (a cash-report payment that works
   as a barat still lowers branch → central and central → counterparty debt automatically), with no UI mention. Show
   where barat appeared before removing.
4. Remove the useless «نمایش» button next to date fields everywhere; the page updates when the date changes.
5. Phones: label above value in detail pages (personnel: کد ملی / کارت / شبا / تلفن), cash-table inputs wide enough for
   full rial amounts — whole app, all three branches.
6. dorin-backup: silence the harmless "gzip: stdout: Broken pipe" line; fix step numbering (skipped 3).
Record rules 1–3 in BUSINESS_RULES / WORKLOG; finance-reviewer, tests, check, makemigrations --check, secrets scan,
commit + push, short Persian report, /task-close.

## 2. Acceptance criteria
- [x] manager delete only today / yesterday (server + 🗑 hidden), owner any date
- [x] three columns accepted when ناهار + شام = جمع, error otherwise, nothing double counted
- [x] no barat page / button / label in the UI; barat accounting unchanged
- [x] no «نمایش» button; date pick and filter selects update the page
- [x] phone CSS: label above value (.kv), wider cash-table inputs
- [x] dorin-backup log fixed
- [x] D-048 in WORKLOG + BUSINESS_RULES (+ DEVELOPER_GUIDE)

## 7. Implementation report
1. **Delete window** — `branch.services.can_hard_delete_expense` (THE rule; `EXPENSE_DELETE_DAYS = 1`), checked in
   `hard_delete_expense` (BusinessError, blocking also during the pilot) and in the `expense_delete` view (message +
   redirect). Template filter `deletable` (`branch_tags`) hides the 🗑 on the expense list and the cards page. The owner's
   expense detail keeps its link (owner = any date).
2. **Three columns** — `branch/cash.py` `save_cash_grid` + `_three_columns_match`: all three columns in the form and
   ناهار + شام = جمع for every manual field and every «پوز X» row → the shift column with no saved report and no
   «وجه مانده» rows (dinner first) is left unstored, so the day = «جمع» + one shift and the other is derived (T-024
   logic) — counted once. Mismatch → «ناهار + شام با جمع برابر نیست (در «…»)…», nothing saved.
3. **«برات» out of the UI** — places it appeared (shown to the owner before removal): branch pages `/branch/<b>/barats/`
   (list, new, detail, edit, void), owner page `/owner/parties/barats/`; buttons on the branch suppliers page and the
   owner suppliers list; links/texts on the central page, central payment form and detail; the «برات N» badge and ✎ on
   the cards page; «(شامل برات)» / «(با برات)» in balance boxes; the «برات N» pill in the supplier ledger; the success
   message of «بابت حساب مرکزی»; the expense / counterparty delete confirm pages; error messages. Removed: the 6 URLs,
   their views, `BaratForm` / `BaratEditForm`, templates `barats.html`, `barat_detail.html`, `barat_form.html`. Where a
   label is still needed it reads «تسویه مرکزی». Unchanged accounting: `sync_closing_barats` (cash report),
   `pay_supplier` («بابت حساب مرکزی» on a card), `_make_barat`, void paths, balances. New central-payment notes read
   «تسویه مرکزی …» (old stored notes are not changed). Audit-log history texts are kept as they were.
4. **«نمایش»** removed from `_daynav.html` (every branch day page incl. cash reports), owner files / messages / exit and
   expense reviews / balances / ledger, and «فیلتر» on the audit log. Picking a date already reloads a GET form; new
   JS: changing a select in a GET form reloads the page. sw cache v13.
5. **Phones** (app.css, end of file, ≤720px only): `.kv` rows = label above value, long values wrap; cash table label
   column 38 %, smaller padding, so the shown column's box fits a full rial amount; line rows' amount boxes fill their
   cell. Desktop unchanged.
6. **dorin-backup** — `gzip -dc … 2>/dev/null | head` (the Broken pipe line came from head closing the pipe); step (3)
   is now logged. `bash -n` OK.
7. Tests: new `apps/finance/tests_t038.py`; updated `parties/tests.py` (barat tests call the service; page test → 404
   test), `finance/tests_t037.py` (manager delete runs with today = D; three-column mismatch case),
   `branch/tests_multibranch.py`, `branch/tests_t007.py` (barat URLs removed).

8. **finance-reviewer**: PASS, no blocker, 4 WARNs, all fixed — W1 an older manual barat had no correction path: the
   owner's ✎ on the central payment detail (`central/payment_detail.html`, owner editor «اصلاح / ابطال») + both error
   messages point to it; W2 a separate message when the three columns match but both shifts already hold a report /
   «وجه مانده» rows; W3 audit summaries of barats now read «تسویه مرکزی» (the model choice label «برات دستی» is kept:
   changing it needs a migration and it is shown nowhere now); W4 test with a central supplier «پوز X» in all three
   columns (one automatic barat from «جمع», both debts lowered once, every branch).

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test` | 404 run, 403 passed, 1 failed — the failure was an old assertion expecting «B-00001» in the central payment label (removed on purpose, D-048); assertion updated, `apps.parties.tests` re-run: 27 run, 27 passed (no code change after the full run, only that test line) |
| `manage.py check` / `makemigrations --check --dry-run` | no issues / no changes |
| finance-reviewer | PASS, 4 WARNs, all fixed (§7.8) |
| `bash -n scripts/server/dorin-backup.sh` | OK |
| Browser (390px / desktop) | not checked — owner to check |

## 9. Open issues
- Not checked in a real browser (390px / desktop) — owner to check personnel detail and the cash table on a phone.
- With the barat pages gone, an older MANUAL barat (historic closings, before T-014) is corrected only by the owner
  (✎ on the central payment detail); one paid from an expense also goes with that expense's hard delete. Automatic
  ones follow the cash report as before.
