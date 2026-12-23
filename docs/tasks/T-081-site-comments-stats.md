# T-081 — Website comments and statistics on the owner dashboard

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/02 (2026-12-23) (prompt in Claude Code) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/02 (2026-12-23) |
| Implementer | Claude Code (app) |
| Branch | feature/shahin-central-account-files |
| Related | D-098 (new); T-080 (website feed endpoint, built by the website session) |

## 1. Goal (هدف)
Owner-only site section on the dashboard: customer comments (new marked, seen after opening), visit growth and
clicks per branch for 1 / 3 / 6 / 12 months; a «نظر جدید» notice; fetched server to server from the T-080 feed;
host-only folder never exported.

## 2. Acceptance criteria (معیار پذیرش)
- [x] AC1 Owner only (server); comments newest first, Jalali date, «جدید», seen after opening; two charts, 4 periods, real data, no outside library; «از تاریخ … ثبت شده».
- [x] AC2 «نظر جدید» notice with count on the dashboard; one tap opens the comments.
- [x] AC3 HTTPS server to server; address + key only from `.env`; key never in code / git / logs / URLs / pages / errors; short timeout; ≤ 1 fetch per 10 minutes; loaded after the page opens; last good copy with its date; «هنوز وصل نشده».
- [x] AC4 Plain text only; answer size limited.
- [x] AC5 `host-only` in `DEV_ONLY_PATTERNS` with a test; project rule: host PHP only in `src/website/host-only/`.
- [ ] AC6 `.env.example`: the two names with empty values — **not done: Claude Code is not allowed to open `.env*` files** (permission settings). The owner adds the two lines (§6).

## 3. Constraints
Contract and `site-feed.php` unchanged (they fit; nothing to report). Fake data only; no internet. No server update.

## 6. Questions for PM / owner
- Checked first: WORKLOG / BACKLOG: only T-080 (the host endpoint) exists — the app side is new.
- `.env.example` could not be edited (access to `.env*` is blocked for Claude Code). Lines to add, empty values:
  `DORIN_SITE_FEED_URL=` and `DORIN_SITE_FEED_KEY=`.
- Built choices: «unknown» clicks (branch not identified) are not shown in the branch chart; the comments page lists
  the newest 200 (all are stored); up to 1,000 older comments are fetched on the first connection.

## 7. Implementation report
- New app `apps/sitefeed`: models `SiteFeedState` (one row: last attempt / success, error code, validated stats) and
  `SiteComment` (remote id, Jalali-shown time, kind, branch, name, phone, message, seen_at); migration
  `sitefeed/0001_t081_site_feed`. `services.py`: `configured`, `fetch` (HTTPS GET, unredirected `X-Dorin-Key`, no
  redirect, 6 s, ≤ 2 MB, error codes only), `clean_comment` / `clean_stats`, `refresh` (atomic 10-minute claim,
  `after` = newest stored id, paging with `before`), `unseen_count`, `mark_seen`, `chart`. Views (owner only): `panel`
  (fragment), `page`, `comments`. Command `site_feed_check`.
- Settings `SITE_FEED_URL` / `SITE_FEED_KEY` from `DORIN_SITE_FEED_URL` / `DORIN_SITE_FEED_KEY`.
- Owner dashboard: «نظر جدید» notice (database count), site section loaded by `app.js` after the page opened; CSS
  (SVG bars, no inline style — CSP unchanged).
- `website.services.DEV_ONLY_PATTERNS` + `host-only`; `docs/PROJECT_RULES.md` §5 rule.

## 8. Test results
First full run: 1 failure (an older dashboard test: the hidden notice printed «۰» — fixed, the count is printed only
when above zero). Second full run (`--parallel`): 727 run, 727 passed, 0 failed; `check`: no issues;
`makemigrations --check --dry-run`: no changes (new `sitefeed/0001`). New tests: `apps/sitefeed/tests.py` (12, fake
answers only, the network is never used), `apps/website/tests.py` +1 (host-only never exported; host PHP only in
host-only). finance-reviewer not run: no money logic (D-055). Browser check (phone / desktop) not done.
