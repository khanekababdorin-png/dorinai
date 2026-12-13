---
name: migration-dry-run
description: Try the pending Django migrations of DORIN AI on a COPY of the development database and show key balances before, after and after rollback. Never touches the live/dev DB. Manual only.
disable-model-invocation: true
---

# /migration-dry-run (T-018)

Goal: prove that new migrations (especially data migrations) change no money figure except what the task intends, and
that they roll back cleanly. Work ONLY on a copy; the real file `data/dev/dorin-dev.sqlite3` is never migrated here.
Optional argument: the migrations to examine (e.g. `parties 0010`); otherwise every unapplied migration.

Paths: `S` = this session's scratchpad (or `backups/dry-run/`, git-ignored); `PY` = `.venv/Scripts/python.exe`;
`SNAP` = `.claude/skills/migration-dry-run/snapshot.py`. Run Django commands from `src/server` with
`DORIN_ENV=development` and `DORIN_SQLITE_PATH=<copy>` set for EVERY command (never rely on the default path).

1. **Copy** (SQLite online backup, safe while the app runs):
   `PY scripts/backup_tools.py copy --db data/dev/dorin-dev.sqlite3 --target S/dryrun.sqlite3`
2. **Find the plan**: `manage.py showmigrations` on the copy → list unapplied `[ ]` migrations per app, and the
   "before" target = the last applied migration of each affected app. If dependencies need other apps first, migrate
   those older ones on the copy too and say so.
3. **Snapshot BEFORE**: `manage.py shell -c "exec(open(r'SNAP', encoding='utf-8').read())" > S/before.txt`
   (sections may say `n/a` when the current code needs a newer column; then repeat step 4 → 5 → 4 so the
   comparison is between the migrated state and a re-migrated state).
4. **Migrate** the copy: `manage.py migrate` → snapshot → `S/after.txt`.
5. **Roll back** the copy: `manage.py migrate <app> <before-target>` for each affected app → snapshot →
   `S/rollback.txt`. If a migration has no reverse (`RunPython.noop` / irreversible), report that clearly.
6. **Compare** (`diff` or a short Python compare): `before` vs `after` = every changed line must be explained by the
   task (e.g. new accounts with zero opening); `before` vs `rollback` must be identical (except figures marked n/a).
7. **Report** in short Persian: a table «حساب / قبل / بعد / بعد از برگشت», unexplained differences as problems,
   irreversible steps, and the paths of the three snapshot files. Delete nothing in `data/`. Do not commit the copy
   or the snapshots.

Safety: `snapshot.py` refuses to run on a database under `data/`; the guard hook (`.claude/hooks/guard_files.py`)
refuses Claude's edits under `data/`. If anything would touch the live DB, STOP.
