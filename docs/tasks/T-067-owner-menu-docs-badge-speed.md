# T-067 — Owner menu bug, 4 dashboard cards, personnel documents, small version tag, speed investigation

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/29 (2026-12-20) (chat prompt, 5 items in order) |
| Written by | Claude Code from the owner's prompt (no PM task file) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-087 (personnel documents), T-028 / T-024 (owner menu), T-030 / T-044 (backups), T-039 / T-063 (version badge) |

## 1. Goal (هدف)
Owner items, in this order: (1) PRIORITY — on the owner's menu, picking a branch and then «حساب با مرکزی» opened the
cash report; check every owner menu link; test. (2) Owner dashboard shows all 4: شاهین، شهرآرا، فاطمی، مرکزی.
(3) Personnel documents from the manager's phone camera / gallery, compressed, stored under «پرسنل/<نام کامل>», never
in Git, not public, in the server backup and the Windows pull. (4) Smaller «نسخه آزمایشی» badge beside the header
title. (5) Speed: investigate only, no change.

## 6. Duplicate check
WORKLOG / BACKLOG searched: no personnel documents existed (only `files.Attachment` for branch files and
`Employee.doc_type / doc_number` text fields). The menu bug is close to BACKLOG §1 «live T-029 bug: owner could not
open the branch-central page» (not reproduced then). Nothing duplicated, so no question to the owner.

---

## 7. Implementation report (گزارش اجرا)

1. **Owner menu (item 1)** — cause found: under «شعب و مرکزی» every branch entry (and the heading itself) pointed to
   the branch's CASH REPORT. Arriving there, the menu jumped to «گزارش صندوق»; picking another branch from the
   sub-menu while on «حساب با مرکزی» also opened that branch's cash report. Fix in
   `apps/core/context_processors.py`: `owner_groups(section)` + `_branch_section()` — under «شعب و مرکزی» picking a
   branch keeps the section the owner is on (e.g. «حساب با مرکزی» of شاهین → «حساب با مرکزی» of فاطمی); off a branch
   page (heading click) it opens the branch's «حساب با مرکزی» (`BRANCHES_DEFAULT_SECTION`). «گزارش صندوق» still opens
   the cash report. Extra safety on phones (`static/js/app.js`): a touch that starts on a menu bar never starts the
   pull-to-refresh reload (a slightly diagonal swipe to reach «حساب با مرکزی» could reload the cash page).
   All owner menu links crawled in a test: each opens its own page (200, or a redirect inside the same area).
2. **4 cards (item 2)** — the dashboard had 3 branch cards + total and NO central card. Added card «مرکزی» (count of
   invoices waiting for confirmation, proposals count, buttons «داشبورد مرکزی», «حساب شعب با مرکزی»; lists/counts
   only, no new figure) and two buttons on each branch card: «گزارش صندوق», «حساب با مرکزی».
3. **Personnel documents (item 3, D-087)** — model `personnel.EmployeeDocument` (kinds کارت ملی / کارت شناسایی /
   شناسنامه / عکس پرسنلی; never deleted, void with reason, audited `employee_document.upload/void`) and
   `Employee.doc_folder` (migration `personnel/0013_t067_employee_documents`, additive). New `apps/personnel/documents.py`:
   files at `MEDIA_ROOT/پرسنل/<نام کامل>/<نوع مدرک>.jpg` (second of a kind → «کارت ملی (2).jpg»); same full name as
   another person → folder «<نام> (<id>)»; rename → folder renamed after the commit (old folder kept if the move fails,
   database changed only after the move); unsafe characters removed. Add AND edit forms: per kind «📷 دوربین»
   (`capture`) and «🖼 گالری / فایل»; photos shrunk on the phone to max 1600 px JPEG 0.8 before sending (no server
   image library: none installed, none added). All files checked (type, first bytes, size) BEFORE anything is saved.
   Person window: fold «مدارک» (مشاهده / دانلود / ابطال). Download `personnel:document` behind `branch_access` (owner,
   that branch's manager / partner, central manager for central staff); other branch → 404; `no-store`.
   Git: `.gitignore` + `**/uploads/`, `**/پرسنل/` (already under ignored `data/`).
   Backup: the server nightly backup (T-030 / T-044) ALREADY includes the whole upload folder (`uploads.tar.gz`), so
   «پرسنل» is in it with no server change. Windows pull: `scripts/pull-server-backup.ps1` now also unpacks the
   «پرسنل» folder into `backups\server\<date>\پرسنل\<نام>\` via new `scripts/extract_personnel.py` (safe extract,
   never fatal) — searchable in Explorer.
4. **Version tag (item 4)** — `templates/base.html`: the badge moved from under the wordmark to a small outlined tag
   beside the header title (`.topbar__title`), smaller on phones (`app.css`).
5. **Speed (item 5)** — measured only; findings in §10. No change.

## 8. Test results
- New `apps/personnel/tests_t067.py`: 12 tests (documents ×8 incl. all branches + central, duplicate names, rename +
  audit, failed save leaves no files, access / void; owner menu ×2, 4 cards, version tag) — 12/12 OK.
- Related: `apps.core apps.personnel apps.central apps.owner apps.branch.tests_t007 apps.branch.tests_t028
  apps.accounts` --parallel: 266 run, 266 OK.
- `extract_personnel.py` tried on a sample archive (only «پرسنل» unpacked); pull script parses (0 errors). Not run
  against the server (no connection from here).
- Full suite: 606 run (--parallel), 606 passed, 0 failed; check: no issues; makemigrations --check: no changes.
  (First full run: 1 failure — `branch.tests.FlowTests.test_06` forbids a bare «۰» on the owner dashboard; the new
  «مرکزی» card now says «فاکتوری منتظر نیست» instead of ۰.)
- finance-reviewer: PASS, 2 WARNs, both fixed: (1) folder rename now audited `employee_document.rename`; (2) a failed
  save (transaction rolled back) removes the files already written (`documents.discard_written`).
- Browser check not done (Chrome extension not connected).

## 9. Questions / notes for the owner
- «شعب و مرکزی» heading now opens a branch's «حساب با مرکزی» (the cash report stays under «گزارش صندوق»). OK?
  **Owner 1405/09/29 (2026-12-20): yes (D-088 a).**
- Documents are visible to the owner, that branch's manager, partners (they act as managers, D-071) and, for central
  staff, the central manager. Should partners NOT see them?
  **Owner 1405/09/29 (2026-12-20): partners see them like managers (D-088 b).** Version 1.5 pilot, tag `v1.5-pilot` (D-088 c).
- No server step needed: the next `dorin-update` applies the migration; the nightly backup already covers it.

## 10. Speed investigation (item 5 — no change made)
Measured locally on a COPY of the dev DB (almost empty: 0 cash reports, 0 expenses), owner and Shahin manager, best of 3:

| Page | Time | DB queries | HTML |
|---|---|---|---|
| کارت‌ها (`/branch/<b>/cards/`) | ≈ 790–840 ms | ≈ 560–590 | 23 KB |
| داشبورد مالک | ≈ 270 ms | 217 | 17 KB |
| منابع شعب و پوزها | ≈ 180 ms | 106 | 16 KB |
| گزارش صندوق | ≈ 150–170 ms | ≈ 100–116 | ≈ 50 KB |
| حساب با مرکزی | ≈ 55–80 ms | 35–48 | 12 KB |
| others | < 60 ms | < 50 | < 35 KB |

Likely causes and suggested fixes (expected gain):
1. **Cards page past-days box** (`finance/cards.py past_days` → `services.card_day` → `source_totals`): ≈ 87 % of the
   page time. Each past day recomputes the card's balance from the start of its history (4 SUM queries + opening +
   real balance per day). Cost = days × history, so it grows every day with real data. Fix: compute the window once
   (one grouped-by-date query per table, then a running sum). Gain: ≈ 800 ms → < 100 ms, ≈ 570 → ≈ 30 queries, and it
   stops growing. Money logic touched → needs finance-reviewer.
2. **Cash report** (49 repeated `CashClosing` queries — the past-days box / chain, one query per day): same pattern;
   prefetch the window's closings once. Gain ≈ 150 → 50 ms, ≈ 100 → ≈ 20 queries.
3. **Owner dashboard** (217 queries): month-to-date strip per branch per card + per-branch summaries; same
   «window once» fix through the shared services. Gain ≈ 270 → ≈ 80 ms.
4. **Owner menu on every owner page**: `owner_groups()` runs twice per request (main menu + tabs), each with ≈ 6 count
   queries for the review badges. Compute once per request. Gain ≈ 6–10 queries / ≈ 10–20 ms on every owner page.
5. **Static files**: CSS 72 KB + JS 76 KB + font 111 KB + `logo-nastaliq.png` 107 KB (shown at ≈ 30 px high). In
   production WhiteNoise serves hashed, compressed, long-cached files and the service worker caches only static files
   (network first, so each load still asks the network, answered from the HTTP cache). Suggest: logo as a small WebP /
   resized PNG (≈ 100 KB less on first load); service worker «cache first» for hashed static files (saves one round
   trip per file on slow mobile links). Gain: small on repeat visits, noticeable on a slow phone connection.
6. **Not measured here**: the real server (PostgreSQL, network distance, HTTPS not yet) — after fix 1–3 a quick timing
   on the server would show what remains.
