# T-088 — Fixes after v1.6 went live (version 1.6.1)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/03 (2026-12-24) (direct prompt to Claude Code) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/03 (2026-12-24) (the prompt itself; look / layout / small usability free, ask only about money, access, deleting data) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-104; T-084 / T-085 (home windows), T-081 (site feed, D-098), T-075 (central purchase invoice, D-094), T-071 / T-041 (service worker), T-022 / T-049 (website preview) |

## 1. Goal
Six fixes after v1.6: (1) dead / dark tap on the home windows, (2) a way back from the website preview, (3) the
missing «نظرات مشتریان» button, (4) the counterparty debt list scrolls in its window, (5) remove the daily «Dey beside
Azar» chart, (6) «مرجوعی بار» for goods central returns to its SUPPLIER. Then version «نسخه ۱.۶.۱», tag `v1.6.1`.

## 2. Duplicate check
WORKLOG / BACKLOG: none of the six was built or open before (searched «مرجوع», supplier return, service worker,
preview, «بازگشت به برنامه»). The existing «برگشت کالا به مرکزی» (`central.CentralReturn`, branch → central) is a
different record and was not touched or reused for item 6 (different direction and account); item 6 reuses the central
purchase-invoice record and rules (`CounterpartyEntry` on the central account, `save_entry`, the «خرید مرکزی» page).

## 7. Implementation report

### Item 1 — tap on a window = only a darker screen (owner, partner, managers)
Checked: (a) an empty / stuck dialog, (b) a JavaScript error, (c) an old app.js / app.css kept by the service worker.
Real browser: headless Chrome (the Chrome extension was not connected) on a copy of the dev DB with invented data,
phone 390×844 with touch and desktop 1280×900, owner / partner / 3 managers / central manager / accountant: no
JavaScript error on any page; before the fix every window already opened in Chrome. Cache: v1.5's worker was installed
first (worktree of `v1.5-pilot`, its cache held the old app.js / app.css), then the v1.6 code served: the page loaded
the new files at once (every file URL carries its content hash; v1.5's worker fetched static files network-first) →
**old cached files were NOT the cause.**

Cause found in the code:
1. **The window inside the dialog could collapse to zero height** (home.css): the dialog is a column flex box with
   only a max-height, and its parts used `flex: 1` (= a 0 % base). Safari (iPhone / iPad, also the app installed on the
   home screen) and older engines resolve that 0 % against the undefined height → the sheet is 0 px high, the dialog
   shows only its dark backdrop = «the screen gets a bit darker and nothing opens». Chrome resolves it to the content
   height, which is why it could not be reproduced in Chrome. This is the cause that matches the owner's description;
   it could not be confirmed on a real iPhone here (no Safari available) — owner check needed.
2. **The contest window before its period starts** pointed to details that are not on the page (the sheet exists only
   while the contest is live) → a tap did nothing at all.

Fix: `static/css/home.css` — parts use the content height (`flex: 0 1 auto`), only the body scrolls, `vh` before `dvh`,
backdrop colour written out (old engines do not pass page variables into `::backdrop`); `static/js/home.js` — after
opening it checks the window really has a height and is on screen; if not (or `showModal` fails) the details are put
back into the page and shown there (never a dark empty screen); a window link whose details are missing never stays a
dead tap; `templates/home/_contest.html` — before the period starts the owner's tap opens the contest page.
Cache for every future update (not the cause, made stronger anyway): `apps/core/assets.py` — the worker's cache name now
also contains the app version, so every release installs a new worker that deletes all older device caches even when
no CSS / JS changed; `app.js` asks for a new worker on every page open (`updateViaCache: "none"`, `reg.update()`).
`app.js` pull-to-refresh: never starts inside an open window or a scrolling list.
**Managers were affected too** (their home uses the same windows: sales history, target); the central manager's and
the accountant's dashboards are other pages and were not affected.
After the fix (headless Chrome, all 7 roles × phone + desktop): every window opens with a visible height or opens its
page; every «سایر» link of the owner answers 200; a forced zero-height window falls back to the page.
Tests `apps/home/tests_t088.py`: every tap target of every role's home has its details on the page (no contest /
contest not started / live), the CSS rule, the worker renewed by a new version.

### Item 2 — website preview «بازگشت به برنامه»
`apps/website/views.py` `PREVIEW_BACK` / `preview_script`: the preview script (served only by the owner's preview
route, injected only into preview responses) adds a fixed, always visible «→ بازگشت به برنامه» (top right, above the
site, safe-area aware) to every preview page → the app's «سایت» page (closes the tab when it was opened from the app).
Preview links no longer open a new tab (they stay in the app window, also in the installed app). Also served for a
page in a sub-folder. Never in the public website or the exported / zipped files (test
`test_preview_has_back_to_app_button_never_exported`).

### Item 3 — «نظرات مشتریان» button missing
Not bug 1 and not the cache: the button is in the site section that the dashboard loads after opening; it is shown
only when the **running service** has both settings. `site_feed_check` reads `/opt/dorin/server/.env` itself each
time it runs, but the service reads it **only when it starts** — so after the two names were written into `.env`
(after `dorin-update` restarted the service) the check said OK while the service still saw nothing and showed «هنوز
وصل نشده» (no button). Most likely cause; owner step: `systemctl restart dorin` once. Now the section always shows the
button or ONE clear Persian sentence: not configured → which two settings are missing + the restart step (key never
shown); stored comments stay reachable by the button; a broken statistics copy never hides the button; a failed load
→ one sentence + the button; `site_feed_check` prints the restart note after OK.

### Item 4 — counterparty debts window
`templates/home/_parties.html`: every counterparty (not only five), largest debt first (unchanged order function
`largest_debt_first`), in a list that scrolls inside the window (`.rows--scroll`, 330 px phone / 400 px desktop, touch /
wheel / keyboard, soft edge shadows, a line «N طرف‌حساب — … بکشید»). Checked in Chrome: touch drag and wheel scroll the
list, the page does not move.

### Item 5 — daily chart removed
`apps/home/charts.daily_chart` deleted, `apps/home/services._part2` no longer adds it (owner / partner / managers). The
contest, the weekday chart and the monthly sales / expenses chart stay; no contest calculation changed.

### Item 6 — «مرجوعی بار» (D-104)
`parties.CounterpartyEntry.Kind.SUPPLIER_RETURN` (SIGN −1) + optional `weight_kg`, `return_of` (migration
`parties/0014_t088_supplier_return`: 2 new empty nullable fields + a choice; nothing existing changes); `account()` →
`Account.returns`, balance − returns (once); ledger: own line «مرجوعی», `Row.is_return`, never `is_payment`,
`Ledger.returns`; `save_entry` (central accounts only, delivery = live invoice of the same account and not after the
return, weight > 0, kind never switched); same writers / edit window / audit / void as the purchase invoice
(`CENTRAL_WRITE_KINDS`); «خرید مرکزی» page: box «مرجوعی بار» next to the invoice form, list shows returns apart,
edit / void pages; owner ledger links to the same form; delete preview lists returns. No payment source, no card, no
cash. Tests `apps/parties/tests_t088.py` (owner's 200 kg / 5 kg example).

## 8. Test results
1405/10/03 (2026-12-24): full suite `--parallel` 801 run, 801 passed, 0 failed; `check`: no issues;
`makemigrations --check --dry-run`: no changes (new migration `parties/0014_t088_supplier_return`).
finance-reviewer (item 6 only): PASS, no BLOCKER. WARNs: (1) the owner's generic ✎ could change a payment into a
return → fixed (`owner.record_edit.save_edit` refuses any «مرجوعی بار» there); (2) a delivery voided later blocked
editing the return → fixed (unchanged link allowed, shown «باطل‌شده»); (3) tests for one save per form and unchanged
card / cash balances → already in `test_example_200kg_then_5kg_back_lowers_debt_once` (+ new test for 1–2);
(4) BUSINESS_RULES D-104 → written.
Browser: headless Chrome only (Chrome extension not connected), see §7 item 1.

## 9. Open issues / owner
- finance-reviewer (item 6, PASS, no BLOCKER) WARNs and what was done: (1) owner's generic ✎ on a counterparty entry
  could switch a payment into a return → fixed, refused in `owner.record_edit.save_edit`; (2) a delivery voided later
  blocked editing its return → fixed (unchanged link allowed, shown «باطل‌شده»); (3) tests for one save per form and
  unchanged card / source balances → already covered in `parties/tests_t088.py` (resubmit + `computed_balance` of every
  source), plus `test_voided_delivery_keeps_edit_possible_and_owner_pencil_refused`; (4) D-104 in BUSINESS_RULES →
  written. /task-close 1405/10/03: no code change after the full run (801 passed).
- Real iPhone / Android check of the windows after `dorin-update` (headless Chrome only here).
- Server: `systemctl restart dorin` once if the site section still says «به سایت وصل نیست» (see item 3).
