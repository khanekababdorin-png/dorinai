# T-023 — One-command app updates on the VPS

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 (2026-12-14) |
| Written by | Claude Code from the owner's execution prompt, 1405/09/23 (2026-12-14) |
| Approved by | Owner (execution prompt), 1405/09/23 (2026-12-14) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | T-021 (HTTPS prep), I-009, D-018, D-021, docs/architecture/deployment-and-security.md §6 |

## 1. Goal (هدف)
Update the management app on the VPS with one command (backup → fetch → copy → migrate → restart → health check) and roll back the code with one command.

## 2. Acceptance criteria (معیار پذیرش)
- [x] `scripts/server/dorin-update.sh`: steps (a)–(g) of the prompt; Persian success/failure line; keeps last 10 pre-update dumps
- [x] `scripts/server/dorin-rollback.sh`: previous commit, code only; prints how to restore the pre-update dump
- [x] `docs/deploy/update-setup.md`: ordered one-time steps (deploy key, GitHub read-only, clone, install, first run)
- [x] Exact paths from the prompt; env names checked in `settings.py`; no IPs or secrets
- [x] Tests/check/makemigrations clean; secrets scan; commit/push on the task branch only

## 3. Constraints (محدودیت‌ها)
- Local work only; no server or internet connection (git push allowed).
- Out of scope: running anything on the server, uploads backup, website (`src/website`) deployment.

## 4. Scope and plan
- New: `scripts/server/dorin-update.sh`, `scripts/server/dorin-rollback.sh`, `docs/deploy/update-setup.md`, `.gitattributes` (`*.sh` with LF).
- No app code change.

## 5. Execution prompt (owner → Claude Code)
See the owner's prompt of 1405/09/23 (T-023): server layout `/opt/dorin/server` (+ `.env`), `/opt/dorin/venv`, PostgreSQL `dorin`, `/opt/data/staticfiles`, systemd `dorin` (Waitress 127.0.0.1:8000, user `dorin`), nginx + certbot; build the two scripts and the setup doc; finish with /task-close.

## 6. Questions for PM / owner
- None blocking. Points to confirm are in §9.

---

## 7. Implementation report (گزارش اجرا)
- Inspected: `src/server/dorin/settings.py` (env `DORIN_DB_NAME` default `dorin`; `.env` read from the folder of `manage.py`; `STATIC_ROOT = PROJECT_ROOT/data/staticfiles` = `/opt/data/staticfiles` on the server because `PROJECT_ROOT` = two levels above `/opt/dorin/server`), `requirements.txt`, `requirements-postgres.txt` (includes the first), `docs/deploy/https-steps.md`.
- `dorin-update [REF]` (root only, `flock` so only one update/rollback runs): (a) `pg_dump` as system user `postgres` → `/opt/dorin/backups/pre-update-<YYYYmmdd-HHMMSS>.sql.gz` (mode 600; `gzip -t` + non-empty check; written to `.part` then renamed; any failure stops before code changes; older than the newest 10 removed); (b) `git fetch --prune --tags` in `/opt/dorin/repo`, detached checkout of REF (default `origin/feature/shahin-central-account-files`; also tag/commit); (c) state files `/opt/dorin/state/current_commit`, `previous_commit`, `last_backup`; prints the number of new migrations; (d) `rsync -a --delete` `repo/src/server/` → `/opt/dorin/server/` excluding `.env`, `data/`, `__pycache__/`, `*.pyc`, `*.sqlite3`; (e) pip with both requirement files; (f) `migrate --noinput`, `collectstatic --noinput`, `check --deploy`; (g) `chown -R dorin:dorin` server + staticfiles, `.env` 600, `systemctl restart dorin`, health check of `https://app.khanekababdorin.ir/` (15 tries × 2 s, 200/302) + `systemctl is-active`. ERR trap prints `❌ … مرحله: …` and whether the code changed; success prints `✅ …`.
- `dorin-rollback [COMMIT]`: default = `previous_commit`; checkout, same rsync, pip, collectstatic, restart, health check; NO migrate and NO database change; swaps current/previous; lists migrations added by the version it left and prints the restore commands (stop, safety dump, dropdb, createdb -O dorin, `gzip -dc <last_backup> | psql`, start).
- Setup doc: apt git rsync; `ssh-keygen -t ed25519` at `/root/.ssh/dorin_deploy`; GitHub Deploy keys without write access; `ssh-keyscan`; clone with `core.sshCommand`; `install -m 750` to `/usr/local/bin/dorin-update|dorin-rollback`; before the first run a tar of the current server code and an `rsync -ani` list of files that `--delete` would remove; first run; daily-use table; first-run rollback from the tar.
- Assumptions: commands run as root; PostgreSQL is local with peer auth for `postgres`; nginx serves `/static/` from `/opt/data/staticfiles` (T-021 conf).

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Shell syntax | `bash -n` on both scripts | OK |
| Test suite | `manage.py test` | 307 run, 307 passed, 0 failed |
| Django check | `manage.py check` | no issues |
| Migrations | `makemigrations --check --dry-run` | no changes |
| Real run | on the VPS | NOT run (no Linux/rsync/systemd locally; no server access by rule) |

## 9. Open issues
- Scripts were not executed anywhere; the first server run is the real test (step 7 of the setup doc protects the current code).
- `pre-update` dumps cover the database only; uploads (`/opt/data/live/uploads` by default) are not in them.
- `WEBSITE_SOURCE_DIR` defaults to `/opt/dorin/website` on the server; the scripts do not deploy `src/website` (owner website pages may need it later).
- `check --deploy` warnings do not stop the update (only errors do).

## 10. Next step
Owner runs docs/deploy/update-setup.md steps 1–8 on the server once and reports the last line.

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | done (local), not run on the server |
| Accepted by owner | — |
| Commit(s) | see git log (T-023 commit) |
| WORKLOG | W-037 |
