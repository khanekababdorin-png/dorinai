# T-035 — HTTPS deploy settings, login lockout per user + IP, cleanup, slimmer CLAUDE.md

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/25 (2026-12-16) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt given in chat) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-045, T-021 (HTTPS prep), T-027 (CLAUDE.md slimmed), T-030 |

## 1. Goal (owner prompt)
Small and safe: (1) fix the `check --deploy` HTTPS warnings via `.env` settings, local dev unchanged; (2) login lockout
after repeated failures (5 → 15 min, per user + IP), the owner can still sign in from another device, Persian message;
(3) delete the 7 «- Copy.html» duplicates in `src/website` and the empty untracked scaffold folders at the repo root (only
if really empty); (4) slim CLAUDE.md by moving details to existing docs, no rule lost.

## 2. Acceptance criteria
- [x] `check --deploy` in production mode: no warnings (was W005 + W021), values from `.env`
- [x] Lockout per username + IP, owner signs in from another IP, Persian message with minutes left, tests
- [x] Cleanup done where something existed (see §7)
- [x] CLAUDE.md smaller, every rule still present (moved text verbatim)
- [x] Full tests, check, makemigrations --check, secrets scan

## 7. Implementation report
1. **HTTPS** (`dorin/settings.py`, production block only — development is unchanged): `SECURE_HSTS_INCLUDE_SUBDOMAINS`
   from `DORIN_HSTS_INCLUDE_SUBDOMAINS` (default on; HSTS sent by `app.<domain>` covers only `*.app.<domain>`, not the
   public website on the main domain); `SECURE_HSTS_PRELOAD` from `DORIN_HSTS_PRELOAD` (default off — the preload list
   takes only a main domain, submitted by hand; while off, only `security.W021` is silenced, with the reason in the
   code). `.env.example` lists the HTTPS and lockout variables (commented, defaults). No secret is read or printed.
   Simulated production `check --deploy` before: W005, W021; after: no issues. The real server `.env` may set
   `DORIN_SSL_REDIRECT=0` / `DORIN_HSTS_SECONDS=0`; those would still warn (W008/W004) on purpose — not checked here.
2. **Lockout**: the old code counted failures per username from ANY IP (anyone could lock the owner out everywhere)
   with a sliding window. New THE ONE rule `apps/accounts/services.py: login_lock_minutes_left(username, ip)`:
   5 failures of the pair within 15 min → locked 15 min after the last failure; tries while locked are not recorded
   (so the lock really ends); a successful sign-in resets the pair; the existing IP-wide guard (20 failures, any
   usernames) is kept. Limits now also from `.env` (`DORIN_LOGIN_MAX_FAILURES`, `DORIN_LOGIN_LOCK_MINUTES`, defaults
   5 / 15). Message: «به دلیل چند رمز اشتباه، ورود با این نام کاربری از این دستگاه برای N دقیقه متوقف شده است…».
   No migration (existing `LoginAttempt` table). New tests `apps/accounts/tests_t035.py` (10).
   Note: «device» = IP address; two phones on the same Wi-Fi share one IP, so for the owner «another device» means
   another network (e.g. mobile data).
3. **Cleanup**: no «- Copy.html» file exists in `src/website` (or anywhere in the repo, tracked or not) — nothing
   deleted there. The 9 root folders (Applicatio_05, Architecture_01, Backup_07, Database_04, Developmen_08,
   Document_02, Raw_Dat_03, Report_06, test) had 0 files, 0 sub-folders and were untracked → removed with `rmdir`
   (fails on a non-empty folder). Untracked, so not visible in the commit.
4. **CLAUDE.md** 5,788 → 5,289 bytes: the «former §N → file» table moved verbatim to AGENTS.md §7 (one pointer line
   left); the §5 access bullet keeps every rule, the function names moved out (already in DEVELOPER_GUIDE §2 and
   BUSINESS_RULES D-040). AGENTS.md never-commit list gains `.claude/settings.local.json` (was only in CLAUDE.md). It
   was already slimmed in T-027, so there was little left to move without losing every-session rules.
5. Docs: WORKLOG D-045 + W-047, BUSINESS_RULES (end), DEVELOPER_GUIDE §2, CURRENT_TASK.

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test` | 378 run, 378 passed, 0 failed; check: no issues; makemigrations --check: no changes |
| `check --deploy` (simulated production env, throw-away key) | no issues (1 silenced = W021, preload off); before: W005 + W021 |
| Browser | login page message not checked in a browser (text only, same template) |

## 9. Open issues
- On the server after `dorin-update`: `manage.py check --deploy` should show no issues; if it still shows a warning,
  send its code (W00x), never the `.env`.

## 10. Next step
Owner: `dorin-update` on the server.
