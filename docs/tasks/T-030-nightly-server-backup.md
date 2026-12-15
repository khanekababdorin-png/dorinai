# T-030 — Nightly server backup (`dorin-backup` + systemd timer)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/24 (2026-12-15) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt given in chat) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-021 (retention), T-002, T-023, T-029b, docs/deploy/update-setup.md |

Note on the ID: the queue in CURRENT_TASK listed «T-030…T-034» for the UI redesign v2 pages (D-043). The owner gave
this backup task the ID T-030; the UI redesign numbering is for the PM to renumber.

## 1. Goal (owner prompt)
Server scripts only, no app code: a nightly backup of the PostgreSQL database and the uploads folder, kept 30 days +
monthly for 12 months (D-021), verified and logged, never at the same time as `dorin-update`; installed automatically
by `dorin-update` (owner runs only `dorin-update`); the pre-update backup also includes uploads; Persian restore steps.

## 2. Acceptance criteria
- [x] `scripts/server/dorin-backup.sh`: `pg_dump | gzip -9` → `db.sql.gz` + `tar.gz` of the uploads folder → `/opt/dorin/backups/nightly/<YYYY-MM-DD>/`; DB name / upload dir read from `.env` like `dorin-update` (only `DORIN_DB_NAME`, `DORIN_UPLOAD_DIR`; nothing printed or stored besides them)
- [x] Retention: newest 30 daily folders + newest folder of each of the last 12 months; older deleted (only after a successful run, only `YYYY-MM-DD` folders)
- [x] Verification `gzip -t` / `tar -t` (+ `SHA256SUMS`), result logged to `/var/log/dorin-backup.log`
- [x] Lock: same `/run/dorin-deploy.lock` as `dorin-update` / `dorin-rollback`
- [x] `dorin-update` self-installs `dorin-backup` (T-029b mechanism) and installs + enables `dorin-backup.timer` (03:00 Asia/Tehran, `Persistent=true`) when missing
- [x] `dorin-update` pre-update backup also saves the uploads folder
- [x] Restore section (Persian) in docs/deploy/update-setup.md
- [x] `bash -n` all scripts; full test suite; secrets scan

## 7. Implementation report
- New `scripts/server/dorin-backup.sh`: root only; output tee'd to `/var/log/dorin-backup.log` (mode 640, timestamps
  in Tehran time); waits up to 2 h for the deploy lock (`flock -w 7200`), so a 03:00 run during an update waits instead
  of being skipped; `dorin-update`/`dorin-rollback` keep `flock -n` and now say «… یا پشتیبان شبانه … در حال اجراست».
  Builds the day folder in a temporary `.work-<date>-XXXXXX` folder (umask 077, dirs 700); a re-run on the same day
  replaces that day only after the new set is verified. Date folder = Gregorian date in Asia/Tehran (`TZ` set
  explicitly — the server clock may be UTC, where 03:00 Tehran is still the previous day). Missing uploads folder →
  warning + `uploads-MISSING.txt`, DB still saved (not a failure). GNU tar exit code 1 («file changed while read») is
  accepted, >1 fails. Interrupted `.work-*` leftovers older than a day are removed. Any failure → `❌ … مرحله` in the
  log and exit 1 (the systemd unit shows failed).
- New `scripts/server/systemd/dorin-backup.service` (oneshot, Nice 10, idle I/O) and `dorin-backup.timer`
  (`OnCalendar=*-*-* 03:00:00 Asia/Tehran`, `Persistent=true`).
- `scripts/server/dorin-update.sh`: step (a) also writes `pre-update-<time>-uploads.tar.gz` (same stamp as the dump,
  verified with `tar -t`, newest 10 kept; reused in a T-029b re-exec, so the first run on the server — still the old
  script, without this part — gets it from the re-exec'd new script); step (b2) loop now also installs `dorin-backup`;
  new part of (b2): when `/etc/systemd/system/dorin-backup.timer` is missing, install both units (644 root), `daemon-reload`,
  `enable --now`. An existing timer is never changed (if the owner disables it, `dorin-update` leaves it). Final line
  prints the uploads backup path.
- `scripts/server/dorin-rollback.sh`: only the lock message.
- `docs/deploy/update-setup.md`: Superseded note on «pre-update = DB only»; new section «پشتیبان شبانه (T-030)» with
  what/where/retention, daily commands and the Persian restore steps (DB + uploads, current state kept aside first).
- Not done (out of scope): off-site copy (D-021: Iranian S3 + owner's drive), log rotation of `/var/log/dorin-backup.log`
  (about 10 lines a night).

## 8. Test results
| Check | Result |
|---|---|
| `bash -n` dorin-backup.sh / dorin-update.sh / dorin-rollback.sh | OK / OK / OK |
| Retention loop (local Git Bash, 500 fake day folders ending 2026-12-15) | 40 kept = 30 newest days + month-ends of 10 earlier months (Nov/Dec already in the 30); 460 deleted; non-date folders untouched |
| Full suite `manage.py test` | 368 run, 368 passed, 0 failed; check: no issues; makemigrations --check: no changes |
| Run on the server | not done from here (owner runs it; no Linux root / PostgreSQL / systemd test environment locally) |

## 9. Open issues
- Owner on the server: `dorin-update`, then once `systemctl start dorin-backup && tail -n 20 /var/log/dorin-backup.log`.
- Disk: each nightly folder holds a full copy of the uploads; with up to 42 folders, check `df -h` after a few weeks.
- Off-site backup (D-021) still open — needs the owner's provider/cost approval.

## 10. Next step
Owner runs `dorin-update` on the server, then the one-time test command above.
