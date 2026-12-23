# T-083 — Version 1.6 (step 2)

| Field | Value |
|---|---|
| Status | review |
| Branch | feature/shahin-central-account-files |
| Owner prompt | 1405/10/03 (2026-12-24) — «T-083 step 2: version 1.6, final» (owner looked at the pages and approved them) |
| Decision | D-103 |

Step 1 (earlier, docs only): the new server `.env` names of T-081 written in docs/deploy/update-setup.md (names only).

## Scope (step 2)
1. T-087 answers: rejected «خروج مرکزی» stays counted (no change); manager's label stays (no change); «late only»
   items rank last in «خرج‌های نیاز به بررسی» (`branch.expense_flags.score_expenses`, `Flag.late_only`).
2. `src/server/VERSION` → `version=1.6`, `pilot=false`: label «نسخه ۱.۶» (header badge, footer, login page — all from
   `apps.core.version`); `dorin-update` prints `1.6` without «(آزمایشی)». Pilot rules unchanged. Texts that describe a
   pilot RULE (e.g. warnings «دوره‌ی آزمایشی، ثبت انجام شد») are not the version label and stay.
3. Migration rehearsal on a copy of the dev DB, rolled back to the v1.5 state (§Report).
4. Commit the owner's CLAUDE.md line + docs/deploy/update-setup.md (checked: no secret, IP or server address).
5. Tests, commit, tag `v1.6`, push branch + tag. No merge to main, no server update.

## Report
Duplicate check: WORKLOG / BACKLOG had no part of this built (BACKLOG «next (owner) — version 1.6» open).

Migration rehearsal (1405/10/03): copy of `data/dev/dorin-dev.sqlite3` (scratchpad), rolled back to the v1.5-pilot
targets (accounts 0004, branch 0028, finance 0004, parties 0012, personnel 0013, home / loans / sitefeed zero), then
`migrate`: 11 migrations applied, all OK — accounts 0005, 0006; branch 0029, 0030; finance 0005; home 0001; loans 0001;
parties 0013; personnel 0014, 0015; sitefeed 0001. Printed: nothing besides «OK» (finance 0005 prints a list only when
a source has two live real balances on one day; none in the copy). Every table's row count and the sum of every integer
column identical before / after; only 10 new empty tables. Note: the dev DB holds little data (no expenses), so the
check is also backed by reading the two data migrations: accounts 0005 sets Fatemi managers' exit access, finance 0005
only marks older duplicate real balances superseded (nothing deleted, the shown value kept, AuditLog row); neither
writes an amount. Reverse of both = noop.

Server checks after `dorin-update` (all read-only; run one by one, as root):
1. `cat /opt/dorin/server/VERSION` → `version=1.6`, `pilot=false`
2. `cd /opt/dorin/server`
3. `/opt/dorin/venv/bin/python manage.py check` → «no issues»
4. `/opt/dorin/venv/bin/python manage.py showmigrations branch` → last line `[X] 0030_t087_no_expense_approval`
5. `/opt/dorin/venv/bin/python manage.py migrate --check` → prints nothing (= every migration applied)
6. `/opt/dorin/venv/bin/python manage.py check_balances --days 90` → no difference
7. `/opt/dorin/venv/bin/python manage.py cashier_full_day_report` → the list for the owner (prints only)
8. `/opt/dorin/venv/bin/python manage.py site_feed_check` → «NOT CONFIGURED» until the 2 `.env` names are set (normal)
9. `systemctl status dorin --no-pager` → «active (running)»

New `.env` names since v1.5: only `DORIN_SITE_FEED_URL` and `DORIN_SITE_FEED_KEY` (T-081). Optional: without them the app
works normally; only the site section on the owner dashboard says «هنوز وصل نشده».

Tests at any hour (owner, 1405/10/03): the full run failed after midnight — tests opened the home without a date and
the home shows yesterday before 15:00 (T-084). Fix in tests only: `apps/core/test_runner.py` (settings `TEST_RUNNER`)
sets the switch hour to 0 during tests (main process + every `--parallel` worker); `apps.home.tests` 15:00 rule tests
(before / after 15:00, just after midnight) run with the real hour (`real_report_hour()`, asserts the app's value 15).
No app bug found.

## Test result
1405/10/03 (2026-12-24) ~01:15 Tehran: 783 run, 783 passed, 0 failed (`--parallel`); check: no issues;
makemigrations --check: no changes. finance-reviewer not run (no services / models / migrations / views / money
templates changed).

