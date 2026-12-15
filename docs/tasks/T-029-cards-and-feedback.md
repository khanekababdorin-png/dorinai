# T-029 — «کارت‌ها» pages + owner feedback on T-028 (10 items)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/24 (2026-12-15) |
| Written by | Claude Code from the owner's prompt (no PM task file existed), 1405/09/24 |
| Approved by | Owner (prompt given in chat; T-029 approved in D-043) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-042, D-043, D-044, ui-redesign-v2.md §2.2–§2.4, docs/forms/card-*.jpg, `_parked_T-026/` |

## 1. Goal (owner prompt, summarised)
1 cards pages (forms top, entries listed with edit, summary below, past days, mandatory category) · 2 one source, two
labels · 3 central page order + owner-cannot-open bug · 4 direct payment to central, two-way, counted once · 5 review
boxes close · 6 owner always deletes a counterparty (preview, hard delete, audit) · 7 personnel tabs · 8 brand colours ·
9 390px · 10 live website 500.

## 2. Acceptance criteria
- [x] 1 Cards: `/branch/<b>/cards/<pk>/`, tab per card, forms on top, entries with ✎ (returns to the card), summary below, past days (balance only), category required + suggestions
- [x] 2 Labels «پوز GF»/«کارت GF» etc. (cash grid rows renamed; one source)
- [x] 3 Central page: balance → history → invoices → payments → returns last. Bug: see §9 (not reproduced)
- [x] 4 Direct payment card / POS, no blocking error, both sides follow on edit / void, guards kept
- [x] 5 Review box closes after approve / reject / «فعلاً تأیید»
- [x] 6 Owner delete with full preview, hard delete, balances recomputed, audit; finance-reviewer
- [x] 7 Owner personnel tabs شهرآرا / فاطمی / شاهین / مرکزی
- [x] 8 Brand ruby + logo gold boxes on the new pages
- [x] 9 390px review; label overlap in card tables fixed
- [x] 10 Website 500 cause found and fixed (server step needed, see §9)

## 7. Implementation report
- Cards: `apps/finance/cards.py`, `finance.services.card_day`/`card_balance`, views `cards_home`/`card_page`/`card_save`
  (expense / supplier / exit / real through the existing services), `templates/finance/card.html`, menu «کارت‌ها» → cards.
- `Expense.category` (migration `branch/0022_t029_expense_category`, additive, old rows ""), suggest key `expense.category`.
  Required on the cards page; the old expense form keeps it optional (old page hidden).
- `PaymentSource.cash_label`/`card_label`; `branch/cash.py` names source rows by `cash_label`.
- Central: `templates/central/home.html` reordered; `central.services` `pay_direct`, `edit_direct`, `void_direct`,
  `direct_kind`, `sync_auto_payment`; `CentralPayment.auto_expense` (migration `central/0007_t029_payment_auto_expense`,
  additive, default False); `check_expense_change` ignores auto payments (they follow the expense); views `pay_direct`,
  `payment_edit`, payment void → `void_direct`; hooks in expense edit / void and owner pencil (`record_edit`).
- Reviews: `_review_actions.html`, `exit_reviews.html` — decided items keep only a closed «تغییر تصمیم».
- Counterparty delete: `parties.services.deletion_preview`, `hard_delete_counterparty`; `party_delete` view +
  `templates/parties/delete.html` (reason + name typed again). Old `delete_counterparty` kept (unused by the page).
- Personnel: `personnel.views.owner_list` + template tabs.
- CSS (T-029 block: brand variables, `.box`, `.subtabs`, `.entry-form`, `.sum-table`, mobile label wrap), `sw.js` v11.
- Website: `website.views.owner_required` wrapper + `services.source_ready` → 503 page `website/missing_source.html`;
  `scripts/server/dorin-update.sh` and `dorin-rollback.sh` rsync `src/website/` → `/opt/dorin/website/` and chown it.
- `core/nexturl.py` `follow_next` on expense edit/void, exit edit/void, supplier entry edit/void.

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test` | 364 run, 364 passed, 0 failed (an earlier run before the new tests: 345 run, 4 failed — old tests encoding replaced rules: T-028 row labels, owner personnel list without tabs, counterparty delete «only without history»; updated to D-044 and rerun: 67 run, OK) |
| `tests_t029` | 19 run, 19 passed |
| check / makemigrations --check | no issues / no changes |
| Migrations | `branch/0022`, `central/0007`: additive fields with defaults; applied on a copy of the dev DB without errors |
| finance-reviewer | 1st: BLOCKER (POS payment in «جمع» could create a covering «کل شیفت») + WARNs → fixed; 2nd: PASS (3 WARNs listed in §9) |
| UI 390px | headless Chrome, 390px frame, DB copy: cards, central, suppliers, owner parties — label overlap in card tables found and fixed |

## 9. Open issues
- Item 3 bug «owner could not open the branch-central page»: NOT reproduced. On a copy of the dev DB and in a new test
  with every central record kind (pending / correction invoices, returns, card and POS payments, opening) every owner
  page opens (200): `/branch/<b>/central/` (± date), `/central-office/<b>/`, `/owner/central/`. The live server runs
  PostgreSQL and real pilot data, which cannot be checked from here. Needed from the owner: the exact link or a
  screenshot, or the server log line (`journalctl -u dorin`) at the time of the error. The page was rebuilt anyway.
- Item 10: server step needed once — the installed `/usr/local/bin/dorin-update` is the OLD copy; after pulling run the
  two `install` lines of docs/deploy/update-setup.md §6 again, then `dorin-update` (copies `src/website`).
- finance-reviewer: first verdict BLOCKER (a POS payment in «جمع» could create a «کل شیفت» that covers the day's real
  shift reports) — fixed (never creates «کل شیفت»; test), plus owner-pencil sync both ways, POS void audit, delete
  guard; re-review PASS. WARNs kept for the owner / PM: (a) a POS payment on a day without a report creates one with
  all amounts 0 (the day then looks entered, not «ناقص») — owner to confirm; (b) other «اشخاص» rows of that report are
  re-saved and their account re-resolved (a deactivated supplier account could switch a row branch ↔ central);
  (c) no client_token on the direct-payment form (a double submit records two payments, each counted once).
- Category merge by the owner (ui-redesign-v2 §1): not in this task (T-034 Settings).
- 390px checked with headless Chrome (390px frame, DB copy); real phones not checked.
- (1405/09/24 (2026-12-15): WARNs (a), (b), (c) above closed in T-029a, see docs/tasks/T-029a-pos-day-double-submit-accounts.md.)
