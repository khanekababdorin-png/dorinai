# T-089 — Access, balances, start button, look, cleanup (version 1.7)

| Field | Value |
|---|---|
| Status | review |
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

### Part C — Pending invoices (D-105)
`central.services.unconfirmed_invoices` / `bulk_clear` / `bulk_clear_batches` / `undo_bulk_clear`; owner page
`owner:invoice_clear` (menu «بیشتر» → «پاک کردن فاکتورهای تأییدنشده», and a «پاک کردن گروهی» button in the owner home's
«فاکتورهای مرکزی منتظر» sheet): branch + from / to dates → list with count and sum → tick all («همه») or some → one
confirm screen (count + sum) → «پاک شود». Each invoice is voided with the reason «پاک‌سازی گروهی فاکتورهای تأییدنشده
(مالک) [batch]» and its own `central_invoice.void` log, plus one `central_invoice.bulk_clear` log; «برگشت» per batch
(once) restores exactly those invoices (`central_invoice.unvoid`). Confirmed invoices are refused; no debt changes.
Tests `apps/central/tests_t089.py`.

**finance-reviewer (B + C): VERDICT PASS, no BLOCKER.** WARNs fixed: employee start always the 1st of a month
(`personnel.services.set_opening`); the old «شروع از صفر» page refuses employees (404); undo with a bad batch id = a
message, never 500 (+ non-owner undo test); the person who left sees the final-settlement figure in the top box (one
figure); preview says the card start counts from the next day; D-072 / D-080 marked superseded for the strip removal.
Docstring of `employee_balance` matched to the code.

### Part D — Branch pages
7. Cash report: title line, month strip and «سابقه‌ی ویرایش این روز» removed (log kept: `cash.edit_log`, audit log).
8. Cash and cards: «همه‌ی روزها» — from today (or the open day, if later) down to 14+ days before the open day, newest
   first, open day marked (`is-current`, `aria-current`); `finance.cards.past_days(..., today=)`, cash view `past`.
9. Cards: title and month strip removed; computed and real balance as two equal slim lines (`.sumline`), the day's
   surplus / shortage right under the real balance in green / red, correction form behind «✎ اصلاح موجودی واقعی»;
   details window kept; a «شروع از این موجودی» note on the start day.
10. Charcoal: only «هر حلب = ۳٫۵ کیلو».
12. Employee window: top box «مانده حقوق» (`personnel.services.employee_balance`; a person who left: final settlement)
    + one line «از [شروع] تا امروز — N روز»; ONE section «پرداخت‌ها و حقوق ماه‌ها» (every payment newest first + every
    month: off / leave / absence dates and the calculation sentence `services.describe`); work-period list no longer
    shown (data kept); job role, documents and full details behind one «مشخصات و مدارک».

### Part E — Owner pages
13. Counterparty page (`parties/ledger.html`, every counterparty, owner and branch): top box «جمع فاکتورها / جمع
    پرداخت‌ها / مانده فعلی» (+ «جمع مرجوعی بار» when any), balance with its sign only («−» = DORIN owes); the opening
    line and the «… بدهکار است» sentence removed from the box; date filter kept, branch filter removed from the page
    (the form still accepts it); ONE timeline newest on top, each entry a card with the date tab: invoice red, payment /
    POS green with the source («پوز شهرآرا», «پرداخت فاطمی»), «مرجوعی بار» and «حذف اختلاف» their own colour, the
    opening the oldest card at the bottom; a tap opens the details (branch, kind, description, who / when, edit /
    void). Opening history and name history stay below (folded).
14. «حساب با مرکزی» (`central/home.html`; same `central/_timeline.html` on the central manager's branch page):
    balance big on top, then actions (+ ثبت فاکتور / + ثبت پرداخت / + برگشت کالا, «منتظر تأیید» with confirm /
    correction exactly as before, direct card / POS payment forms), then ONE timeline: red = invoice from central, green
    = payment to central with its source (also «خروج مرکزی» and central staff paid by the branch), returns own colour,
    unconfirmed invoices neutral «منتظر تأیید» and not in the balance, the opening at the bottom; tap = details with
    the link to the record's own page. Replaces the separate received-invoices, payments, returns and «سوابق حساب»
    lists; balance details and goods loans stay separate. The central manager now sees this same timeline (owner
    request «same page for owner, branch and central»).
15. Owner home «خروج‌ها»: taller window, one row per person A, F, M, O, H with the amount on the same line
    (`HomeExits.people`, same figures as the boxes); a tap opens a sheet with only that person's records (date, amount,
    source, branch), newest first; «همه‌ی خروج‌ها» keeps the full statement. Other roles unchanged.

### Part F — Design and text (standing rules 16–18)
16. One design layer at the end of `static/css/app.css` (+ a small rule in `home.css`): dark ruby + gold, gold top
    edge on cards, stronger contrast (darker `--ink-2` / `--ink-3`), bolder text (body 500, labels 650, amounts 700–900),
    new shared components: `.sumline`, `.sumbox`, `.timeline` / `.tl`, `.person-rows`, `.emp-top`, supplier tiles
    (`.party-list` as equal tiles, name centred, amount box under it, also at 0 — item 11). No emoji effects, no motion.
17. ONE minimum text size `--t-min: 1rem` (16px) in `app.css`; every smaller font-size in `app.css` (95) and
    `home.css` (19) now reads `var(--t-min)`; titles 1.25–1.5rem, amounts `--t-amount` 1.2rem / `--t-big` 1.7rem.
    Timelines and windows have explicit min-heights (no `flex: 1` bodies) so no height can become 0 in Safari.
    Phone-size browser check NOT done in this run: the automatic permission check blocked migrating the dev database
    (needed for the new table) and the existing UI-check user is inactive; owner to look on a phone (§9).
18. Texts deleted (–) or shortened (→); no warning, error, amount, date or «who recorded» was removed:
    - `accountant/central_debts.html`: «همان فهرست و همان عددهای داشبورد مالک؛ فقط مشاهده.»
    - `accountant/home.html`: «فقط مشاهده. همان صفحه‌ها و همان عددهایی که مالک می‌بیند؛ هیچ ثبت، اصلاح، ابطال یا تأییدی ندارد.»
    - `accounts/user_list.html`: «فقط مالک می‌تواند کاربر بسازد، رمز تعیین کند یا دسترسی را قطع کند. رمزها به‌صورت Hash ذخیره می‌شوند و قابل مشاهده نیستند.»
    - `branch/void_confirm.html`: «ابطال، رکورد را حذف نمی‌کند؛ رکورد با دلیل ابطال در سوابق باقی می‌ماند و در جمع‌ها حساب نمی‌شود.»
    - `finance/owner_persons.html`: «پوزهای X جزو منابع اصلی نیستند. برای افزودن، ویرایش یا غیرفعال‌کردن، صفحه‌ی همان شعبه را باز کنید.»
    - `owner/audit_log.html`: «این سوابق فقط قابل مشاهده‌اند و از داخل نرم‌افزار قابل ویرایش یا حذف نیستند.»
    - `owner/record_edit.html`: «{% if user.is_owner %}مالک همه‌ی رکوردها را اینجا ویرایش می‌کند.{% else %}مدیر شعبه رکوردهای شعبه‌ی خودش را اینجا ویرایش یا حذف می‌کند (دوره‌ی آزمایشی؛ تاریخ آی»
    - `owner/cash_pick.html`: «شعبه را انتخاب کنید. همه‌ی روزها برای شما قابل ویرایش است.»
    - `loans/overview.html`: «فقط نمایش (مالک). فقط کالا و مقدار؛ بدون مبلغ و بدون اثر روی هیچ حسابی.»
    - `home/home.html`: «روی هر روز بزنید تا گزارش صندوق همان روز باز شود. همه‌ی عددها به ریال.»
    - `central/home.html`: «با «تأیید»، مبلغ به بدهی شعبه به مرکزی اضافه می‌شود. اگر درست نیست، «درخواست اصلاح» را با دلیل بزنید.»
    - `central/invoice_form.html`: «مبلغ فاکتور به بدهی شعبه به مرکزی اضافه می‌شود. فعلاً مبلغ به‌صورت دستی وارد می‌شود.»
    - `parties/writeoff.html`: «بهتر است حساب با فاکتور یا پرداخت واقعی تسویه شود. سوابق قبلی هرگز تغییر نمی‌کند.»
    Plus the removals listed in Part D (cash title / strip / edit-log section, charcoal sentence, card title / strip,
    work-period list) and Part E (counterparty opening line and «… بدهکار است» in the top box).

### Part G — Cleanup
Removed (unused after this task, created by recent tasks): `templates/central/_history.html`,
`templates/finance/_mtd_strip.html`, `central.views._with_direct` and the three unused list queries of
`central.views.home`. Kept: `branch.cash.edit_log` (the day's log rule, still tested). Temporary files of this run
(scratch query scripts, a session file, the dry-run copy in the scratchpad) are outside the repo or deleted.
**Not deleted — owner decides (BACKLOG §3):** `templates/files/_messages.html` (unused since T-063, not created here);
untracked `site-upload-1223.zip`, `site-upload-yalda-off.zip`, `site-upload-yalda.zip`,
`src/website/assets/img/yalda-mobile.jpeg`, `yalda-wide.jpeg` (not created by T-089). A dev-DB session row for the
inactive user `t024_uicheck` was created while trying the browser check; it cannot sign in (inactive) and expires by
itself.

### Choices made for the owner (owner away)
1. A1: a partner is stored as «همه‌ی خروج‌ها» (the truth) instead of keeping the choice editable — partners' access
   never depended on it.
2. A2: no hole found for branch managers; the per-person-per-card check became blocking (owner warning only); a title
   the branch does not have at all is refused even for the owner. Partners keep recording every exit (D-093).
3. B5 card / cash: the end-of-day amount is stored as the NEXT day's opening (reuses the existing opening; that day's
   difference drops out of the month strip and alerts by itself). B5 employees: the start moves to the 1st of the
   chosen month, so no month is ever half inside the amount.
4. B5 confirmation: preview + one confirm button (no typed phrase); undo needs the typed «برگشت» as before.
5. Old «شروع از صفر» pages stay reachable from each account («سوابق قبلی»); the menu item is now «شروع از این موجودی».
6. E14: the central manager also sees the full timeline (owner: «same page for owner, branch and central»).
7. F: the in-browser phone check was not possible (see §9); layout was built mobile-first with min-heights.

## 8. Test results
| Check | Command | Result |
|---|---|---|
| Related tests per part | `manage.py test apps.<app>…` | green after each part (A 149, B 613, C+D 827, E 827, F 827) |
| Full suite | `manage.py test apps --parallel` | **828 passed, 0 failed** |
| Django check | `manage.py check` | no issues |
| Migrations | `makemigrations --check --dry-run` | No changes detected |
| Migration rehearsal | /migration-dry-run on a copy of the dev DB | 0016 applies and rolls back; before = after = rollback for every figure (only new empty tables) |
| Balances, fast = direct | `check_balances --days 60` (dev) | 1922 figures, 0 different |
| Before / after D-105 | `check_balances --changes` (dev) | 0 figures change (dev data has no gap between real balances); on test data the owner's case: −4,000,000 → −3,000,000 / −1,000,000 → 0 (§B4) |
| finance-reviewer | B + C | PASS, no BLOCKER; 6 WARN fixed |
| Phone / desktop | browser | NOT done (§9) |

## 9. Open issues
- Phone (iPhone Safari) + desktop look not checked by Claude Code: the automatic permission check refused migrating
  the dev database (needed for the new table) and there was no active test login. Owner to look (BACKLOG §2).
- Two cleanup questions (BACKLOG §3).

## 10. Next step — server (owner)
After `dorin-update` to `v1.7`, read-only checks (nothing is written by any of them):
1. `manage.py showmigrations personnel` → last line `[X] 0016_t089_employee_opening`.
2. `manage.py check_balances` → ends with `… figures checked, 0 different.`
3. `manage.py check_balances --changes` → one `CHANGED:` line for every card figure that moves with D-105 (only days
   whose previous day has no real balance), last line `N figures change with D-105, 0 unexpected. Nothing was
   written.` Any `UNEXPECTED` = stop and report.
4. Owner dashboard → «بیشتر» → «شروع از این موجودی»: each account shows «از ابتدا» or «از [تاریخ]» — an account
   that already shows «از ۱ دی» had an old start-of-day opening (the second cause in §B4); fix it with «شروع از این
   موجودی» on that day (end-of-day amount). Nothing starts by itself.
