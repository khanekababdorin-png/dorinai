# T-041 — Phone layout (real cause), cache-busting, logo + gold wordmark header, daily sentence, version badge, owner sources tabs

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/25 (2026-12-16) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt «T-041 (owner approved, UI only)») |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | T-038 (phone CSS that did not fix it), T-029 (card-table label fix), T-039 / D-049 (version), D-023 (one engine) |

## 1. Goal (owner prompt, summary)
1. Phones: the expense-entry input boxes are tiny and the personnel labels / values overlap, even after v1.0 (fresh
   files). Find the REAL cause and fix it; verify at 360 px and 390 px in a real browser on all pages and all three
   branches. Add cache-busting for static files and bump the service-worker cache.
2. Login page and in-app header: the logo (static/img) instead of the «د» circle; under the name only «سامانه مدیریت»
   (no «DORIN AI»); «خانه کباب دورین» in the public website's gold Nastaliq style; a daily motivational sentence
   (~30, picked by date, one easy-to-edit file) instead of the login tagline.
3. «نسخه ۱.۰ آزمایشی» in the header, a bit larger.
4. Owner, accounts: sources and POS split by sub-tabs شاهین، شهرآرا، فاطمی، مرکزی (مرکزی empty for now).

## 2. Acceptance criteria
- [x] real cause of both phone problems found and fixed; checked in headless Chrome at exactly 360 and 390 px on every
      page reachable by each dev user (owner, 3 branch managers, central): 187 pages × 2 widths, 0 pages wider than
      the screen, no label/value overlap, amount boxes ≥ 110 px
- [x] cache-busting (?v=content hash on CSS/JS) + service-worker cache v15 carrying the same hash
- [x] logo, gold Nastaliq wordmark, «سامانه مدیریت», no «DORIN AI», daily sentence from one file
- [x] version badge in the header (and on the login page)
- [x] owner sources page: one sub-tab per branch + «مرکزی» (empty message), each tab = its sources and its POS X
- [x] tests, check, makemigrations --check, secrets scan; commit + push

## 3. Constraints
UI only: no change to money logic, permissions, models or migrations. Desktop look unchanged except the header brand.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report
**Real causes (found by rendering, not guessed).** T-038 changed `.kv` (label above value), which already worked;
the owner's two screens were other components:
1. *Tiny boxes — cash table (`templates/branch/cash.html`).* The group rows («پوز طرف‌حساب …») use `colspan="4"`,
   so the table keeps all four column tracks even though two shift columns are hidden on a phone. In a fixed-layout
   table the widths come from the header row, which had no widths → every column 25 %, the visible box ≈ 60–77 px
   with empty space beside it. Fix: an explicit `<colgroup>`; on phones the label column 40 %, the chosen shift
   column 60 %, the hidden ones 0 (an explicit 60 % is needed — Chrome otherwise splits the rest three ways before
   dropping hidden columns). Result: boxes ≈ 180–200 px at 360–390 px.
2. *Overlap — stacked card tables (owner «پرسنل شعب», every `.table--cards`).* Cells with `dir="ltr"` (کد ملی،
   کارت، شبا، تلفن) flipped the logical «inline-start» side, so the floated label landed ON the value. Fix: physical
   right-side padding / margin (the app is always RTL), label `direction: rtl`.
3. *Cards page totals (`.sum-table`).* Values `nowrap` + auto label width → labels wrapped word by word. Now each row
   is a grid «label | value»; the «موجودی واقعی» form row uses the full width, input and button on one line.

All three fixes live in one block at the end of `static/css/app.css` (≤ 720 px only); desktop unchanged.

**How it was verified.** A crawler (scratch script, not committed) logged in as each dev user, saved every reachable
page (GET only), and loaded each in headless Chrome inside an iframe of exactly 360 and 390 px (Chrome's window has
a ~500 px minimum, so a plain window size is not a real phone width). A probe reported page width, elements sticking
out, inputs narrower than 110 px and overlapping label / value boxes; screenshots were checked by eye (cash, cards,
personnel detail, owner personnel, owner sources, login, header). Before: cash boxes 77 px, owner personnel overlap.
After: 374 renders, 0 wider than the screen, 0 overlaps; the only remaining «narrow» items are the optional
customer name / phone boxes in «وجه مانده» rows at 360 px (108 px — acceptable).

**Cache-busting.** `apps/core/assets.py`: `asset_url()` = static URL + `?v=<sha256[:10] of the file>`, template tag
`{% asset %}` (`templatetags/assets.py`) used for app.css / app.js in base.html; `assets_version()` is put into the
service-worker cache name by `core.views.service_worker` (`dorin-static-v15-<hash>`), so every deploy that changes
CSS/JS gives the browser a new sw.js → new worker → old cache deleted. (Production already hashes file names via
whitenoise's manifest storage, so stale CSS was not the cause; this is an extra guarantee.)

**Brand.** Logo `static/img/logo.jpg` (copy of the owner's `logo.png.jpeg`, which is a JPEG; the original is left
untouched and uncommitted), round, black; the gold Nastaliq «خانه کباب دُرین» = the website's own image
`src/website/assets/img/logo-nastaliq.png` copied to `static/img/` with the same drop-shadow glow as the website
header (the website uses this image, not a font). Under it «سامانه مدیریت» only. The context label (داشبورد مالک /
شعبه …) moved next to the new version badge. Login: dark ruby brand panel (gold on cream would be unreadable) with
logo, wordmark, «سامانه مدیریت», the daily sentence and the version. «DORIN AI» removed from the page title and the
installed-app name (manifest) too.

**Daily sentence.** `apps/core/data/daily_sentences.txt` (30 sentences, one per line, `#` = comment) — the only
file to edit; `apps/core/daily.py` picks one per Tehran date in order, then starts again.

**Owner sources tabs.** `finance.views.owner_sources` + `templates/finance/owner_sources.html`: sub-tabs = active
branches in the shared Location order, then «مرکزی» (kitchen, empty message «کارت‌های مرکزی بعداً اضافه می‌شوند»).
Each branch tab: its sources table, source management, and its POS X (`PersonAccount`). The all-branch comparison
table stays below. `_daynav.html` keeps the tab on day changes (optional `daynav_loc`). Figures unchanged.

**Files.** Modified: `src/server/static/css/app.css`, `static/js/sw.js`, `templates/base.html`,
`templates/accounts/login.html`, `templates/branch/cash.html`, `templates/branch/_daynav.html`,
`templates/finance/owner_sources.html`, `apps/core/views.py`, `apps/accounts/views.py`, `apps/finance/views.py`.
Created: `apps/core/assets.py`, `apps/core/templatetags/assets.py`, `apps/core/daily.py`,
`apps/core/data/daily_sentences.txt`, `apps/core/tests_t041.py`, `static/img/logo.jpg`, `static/img/logo-nastaliq.png`.

## 8. Test results
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | 433 run, 433 passed, 0 failed (final code; new `core/tests_t041.py`: 13) |
| Django check | `manage.py check` | no issues |
| Migrations | `manage.py makemigrations --check --dry-run` | no changes |
| Finance review | finance-reviewer subagent | PASS; 2 WARNs fixed (`select_related("counterparty")`; asset hash recomputed when DEBUG) |
| Secrets scan | staged diff | see commit step (clean) |
| Browser | headless Chrome, iframe exactly 360 / 390 px, all dev users | 187 pages, 374 renders: 0 wider than the screen, 0 label/value overlaps; only «وجه مانده» name/phone boxes 108 px at 360 px |

## 6. Questions for PM / owner
1. Tab order: the prompt lists «شاهین، شهرآرا، فاطمی». The tabs follow the shared branch order stored in the
   database (currently شهرآرا، فاطمی، شاهین — the same order as every other page), so no branch-specific code
   (D-023). Putting شاهین first everywhere = one small data change (Location.sort_order) — on the owner's approval.
2. The owner's file is named `logo.png.jpeg` (a JPEG); the app uses a copy `logo.jpg`. The original can be deleted.

## 9. Open issues
- Real phone check by the owner after `dorin-update` (headless Chrome at 360 / 390 px was used here).
- Dev DB: three invented employees («تست‌نام‌بلند …») were added to `data/dev/` for the personnel screenshots.

## 10. Next step
Owner: `dorin-update` on the server, then open the cash report, a card and «پرسنل شعب» on the phone.
