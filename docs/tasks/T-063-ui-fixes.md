# T-063 — UI fixes: file viewer, pull-to-refresh, strip without «مجاز», header, no «پیام به مالک» box

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/28 (2026-12-19) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/28 (2026-12-19) (the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Decisions | D-078, D-079 (follow-up) |

## 1. Goal (owner prompt, short)
UI only, all 3 branches + central + owner dashboards. No business / financial logic change.
1. Files page: a file or image opened for viewing could not be closed → a working close (✕, back button, tap outside),
   phone and desktop.
2. Pull-to-refresh: pulling down at the top of any page reloads it (PWA / mobile too); never while scrolling mid-page
   or inside forms.
3. Month-to-date strip (T-060): do NOT show the allowed total («مجاز»); alert logic unchanged.
4. Header: branch name (e.g. «شعبه شهرآرا») top-right, bold and larger; user's display name right under it, bold and
   large; «خانه کباب درین» top-centre; «نسخه آزمایشی» a bit smaller; remove «سامانه مدیریت» and the logo.
5. File send page: remove the «پیام به مالک» box completely (UI only, keep the stored data).

Duplicate check (WORKLOG / BACKLOG): none of the five items was built before; item 5 removes the T-009 box (W-018).

## 2. Acceptance criteria
- [x] Image «مشاهده» (files page, record attachments) and image 📎 (owner messages) open in an in-page viewer:
      ✕ button, browser / phone back button, Esc, tap outside the image close it; «دریافت» inside the viewer.
- [x] Pull-to-refresh on every page (touch devices; installed app included); not when scrolled, not when the pull
      starts in a form / field / sideways strip / the viewer, not while a form holds unsaved data.
- [x] Strip cells (cash page, card page, owner dashboard) show no «مجاز» amount or tooltip; colours and alerts unchanged.
- [x] Header layout as asked, every role; desktop and phone (≈390px) CSS.
- [x] «پیام به مالک» box gone from the files page; messages stay stored; owner page «پیام‌های شعب» unchanged.
- [x] No change to services, models, migrations or money logic.

## 3. Interpretations (Claude Code — owner may correct)
- «خانه کباب درین» top-centre = the gold Nastaliq wordmark already approved in T-041 (image with alt text
  «خانه کباب دُرین»), now centred; only the round logo (`logo.jpg`) and «سامانه مدیریت» are removed. The browser-tab
  title and the login page are unchanged (not the header).
- Branch name: the same label as before (owner: «داشبورد مالک», central: «داشبورد مرکزی», partner:
  «شریک — شعبه …»). On phones the user's name is now shown too (it was hidden before).
- «نسخه آزمایشی» smaller = the version badge in the header (e.g. «نسخه ۱.۴ آزمایشی»), under the wordmark.
- PDF: a PDF cannot be shown inside our page without relaxing the security headers (`frame-ancestors 'none'`,
  `X-Frame-Options DENY`) — a security change, not done. A PDF opens in the device's own viewer in a new tab, which has
  its own close / back. Image 📎 links on the owner's messages page now also open the viewer (before: same tab).
- «inside forms» = a pull that STARTS inside a form (e.g. the cash report) does not refresh; pull from the header /
  menu instead. The logout button's form in the header does not count.
- Item 5 consequence: the branch manager no longer sees past messages and the owner's replies (they were in that box).
  The URL `messages/new/` and its code stay (UI only), no new message can be written from the page.

## 5. Implementation report (Claude Code)
- `templates/base.html`: header = `.topbar__who` (ctx + name) · `.brand` (wordmark + version) · `.topbar__side`
  (clock + «تغییر رمز» / «خروج»).
- `static/css/app.css`: T-063 header grid (desktop + ≤720px), viewer, pull-to-refresh indicator,
  `overscroll-behavior-y: contain` (the browser's own pull-to-refresh is replaced by ours, same on every device);
  the old «hide the name on phones» rule removed.
- `static/js/app.js`: viewer (`a[data-viewer]`, `history.pushState` so back closes it, Esc, tap outside, focus back);
  pull-to-refresh (touch, 80px, vertical only, `ptrBlocked`, `dirtyForm` guard).
- `templates/files/_file_item.html`, `owner_messages.html`, `_messages.html`: `data-viewer` on image links, 📎 links in a
  new tab when not an image.
- `templates/finance/_mtd_cell.html`: «مجاز» note and tooltip removed.
- `templates/files/branch_list.html`: «پیام به مالک» section removed.
- Tests: new `apps/core/tests_t063.py`; `core/tests_t041.py` and `files/tests_messages.py` updated (T-063 notes).

## 6. Test results
- Related during work: `apps.core.tests_t063 apps.core.tests_t041 apps.files apps.finance.tests_t060
  apps.accounts.tests_t059` — 46 run, 45 passed, 1 failed (the old «manager sees the owner's reply» assertion, now
  expected absent; updated) → `apps.files.tests_messages` 6 run, 6 passed.
- Full suite: see §8 (filled at /task-close).
- Browser check: NOT done — the Chrome extension was not connected. A throwaway database in the session scratchpad
  (invented users, never the dev DB) was prepared and removed.

## 8. Final test result (/task-close)
- `manage.py check`: no issues; `makemigrations --check --dry-run`: no changes.
- `test --parallel`: aborted by Django's runner (a failing test's traceback could not be pickled), no count.
- `test` (serial): 558 run, 546 passed, 3 failed, 9 errors. All 12 are refused by the edit window
  («مدیر شعبه فقط برای امروز و دیروز …», or the save page returns 200 instead of 302) in `branch/tests_t028`,
  `personnel/tests_t051`, `t052`, `t057`, `t058`. Cause: the default backfill period `BRANCH_BACKFILL_UNTIL` =
  1405/09/27 (2026-12-18) (`dorin/settings.py`) ended yesterday; these tests enter data dated several days back
  without opening the period in the test. `tests_t028.test_past_days_list_and_past_day_edit` also fails with the T-063
  changes stashed (checked). Not caused by T-063 (no service / rule code touched).
- /task-close STOPPED here: not committed, not pushed (rule: any failure → stop). Owner decision needed (§9).
- (Resolved 1405/09/28 (2026-12-19) — see §10.)

## 10. Follow-up — owner decision D-079 (1405/09/28 (2026-12-19))
Owner: keep the backfill period OPEN with no end date until the owner explicitly closes it (managers may record and
edit past days); record it in WORKLOG and PILOT_RELAXATIONS, fix the tests, commit and push.
- `dorin/settings.py`: default `BRANCH_BACKFILL_UNTIL = "open"` (was 1405/09/27); empty still = off, a date still closes.
- `branch/services.py`: `backfill_period` → (start, None) for "open" (case / spaces ignored); `edit_window_message`
  text for the open period. Still THE ONE edit-window rule (`edit_window_start`); future dates unchanged (owner only).
- Tests: `branch/tests_t006.py` new `test_open_without_end_date_until_owner_closes`; the 12 failing tests pass again
  with the new default (no change to them).
- Docs: WORKLOG D-079, BUSINESS_RULES D-079 (+ superseded note on D-024), PILOT_RELAXATIONS C2 (superseded row),
  DEVELOPER_GUIDE edit-window note, BACKLOG (server `.env` check).
- Related run: `branch.tests_t006 branch.tests_t028 personnel.tests_t051 t052 t057 t058` — 44 run, 44 passed.
- finance-reviewer: PASS; 2 WARNs fixed — (1) no pull-to-refresh on a page that answers a form submit (`data-no-ptr`
  on `<body>` for POST answers; a reload there would offer to send the form again), test added; (2) W-078 result updated.
- Final (/task-close): 560 run (--parallel), 560 passed, 0 failed; check: no issues; makemigrations --check: no changes.

## 9. Open issues / next step (owner)
- (Resolved by D-079, §10) ~~Blocking the commit: 12 date-dependent tests~~.
- When deploying: the server `.env` must not set `DORIN_BRANCH_BACKFILL_UNTIL` to an old date (it would close the period there).
- Check on a phone (390px) and desktop: header, image viewer (✕ / back / tap outside), pull-to-refresh at the top.
- The branch manager can no longer see the owner's replies to old messages (they were in the removed box). OK?
- PDFs open in the device's own viewer (not inside the page) — OK, or relax the security headers for PDFs (needs approval)?
