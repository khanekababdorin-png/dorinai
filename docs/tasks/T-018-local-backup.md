# T-018 — Local backup of the dev data + /migration-dry-run

| Field | Value |
|---|---|
| Status | review |
| Requested by | PM under owner delegation (D-018…D-021), 1405/09/22 |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-018 (secrets), D-021 (backup retention), T-002 (server backup plan); DEVELOPER_GUIDE §9–10 |

## 1. Goal (هدف)
Automatic, verified local backup of the development database and uploads; restore into a separate test DB; a manual skill to try migrations on a copy. No change to app code or rules.

## 2. Acceptance criteria
- [x] `scripts/backup.ps1`: SQLite online backup + uploads, Jalali+ISO name, verified (integrity_check, counts), 30 daily, monthly ×12, log line
- [x] `scripts/restore.ps1`: separate test DB; live only with an explicit flag; real round trip tested
- [x] `backups/` git-ignored; no secrets
- [x] Skill `/migration-dry-run` (copy only, before / after / after rollback)
- [x] Scheduled task NOT created; one-line command given to the owner
- [x] DEVELOPER_GUIDE; finished with the /task-close steps

## 7. Implementation report (گزارش اجرا)
- `scripts/backup_tools.py` (stdlib only): `backup` (SQLite backup API, `uploads.zip`, `manifest.json` with integrity, 15 key-table counts, SHA-256; partial folder removed and FAILED logged on any error), `verify`, `restore` (checks first; refuses the live path without `--overwrite-live`; with it, a safety copy of the live DB first), `copy`.
- Names: `<YYYY-MM-DD_HHMMSS>_<JJJJ-MM-DD>_dorin-dev` (ISO first so they sort by time; Jalali from the app's own `jalali.py`, imported by path, no Django).
- Interpretation: the monthly copy = the FIRST successful backup of each Jalali month (normally the 1st), so a month is not lost if the PC was off on the 1st. The first run (1405/09/22) therefore also created the 1405/09 monthly copy.
- `scripts/backup.ps1`, `scripts/restore.ps1`: thin PowerShell wrappers with defaults for the dev paths.
- Skill `.claude/skills/migration-dry-run/` (`SKILL.md`, manual only; `snapshot.py`: counts, branch→central balance, source balances, supplier accounts; refuses a DB under `data/`).
- An older manual file `backups/dorin-dev_2026-12-13_0056.sqlite3` already existed; the scripts never touch files outside `daily/` and `monthly/` folders.

Tests (real, on this PC; test data only):
- Backup: `OK … integrity=ok tables=15 closings=7 expenses=2 uploads=0 +monthly` (uploads folder does not exist yet: empty zip, recorded).
- Restore round trip into `backups/restore-test/`: checksums ok, integrity ok, counts equal to the manifest; Django `showmigrations` opens the restored DB.
- Restore onto the live path without the flag → refused (exit 1). Retention on a scratch folder (keep 2 / 1) → 2 daily, 1 monthly. Uploads with a file → zipped and restored. A modified `uploads.zip` → «checksum mismatch».
- `/migration-dry-run` flow on a copy (dev DB is still before T-014): refusal on the live DB; before → migrate → rollback compared.

Finding (no fix in this task): rolling back `parties/0009` leaves the 10 «پوز X» rows it added (its reverse is `noop`), so before ≠ after-rollback (`branch_personaccount` 5 → 15). Harmless for data (unused rows), but the migration is not fully reversible. Option: a reverse function that deletes rows with no history. PM/owner decision.
Data observation from the dev DB (test data): it contains both «آقای ارش» and «آقای آرش» (Fatemi) and «آقای توکلی فاطمی» as separate identities — check whether these were intended.

## 8. Test results (نتیجه تست)
288 run, 288 passed, 0 failed; check: no issues; makemigrations --check: no changes

## 11. Final status
review
