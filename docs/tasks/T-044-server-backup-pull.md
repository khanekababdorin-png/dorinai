# T-044 — Server backups: install script, custom-format dump, pull to Windows

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt given in chat; retention choice answered in chat, D-053) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-018, D-021, D-053, T-030, T-043 (I-011 VPS hardening), docs/deploy/backup-setup.md |

## 1. Goal (owner prompt, short)
(1) Nightly server backup: `pg_dump` custom format + uploads tar → `/opt/dorin/backups`, root-only, log
`/var/log/dorin-backup.log`, `install-backup.sh` (to `/usr/local/bin` + timer), `dorin-update` also backs up uploads.
(2) Windows `scripts/pull-server-backup.ps1`: newest server backup → `D:\dorinai\backups\server` (keep 30) over the
ssh alias `dorin`; propose the safest simple unattended way (the SSH key has a passphrase) and explain the trade-off
in Persian before registering any scheduled task. Do NOT connect to the server. (3) `docs/deploy/backup-setup.md` with
owner steps and a restore test. WORKLOG, tests, secrets scan, commit, push.

## 6. Questions for PM / owner
- Part (1) mostly existed since T-030 (nightly at 03:00, 30 daily + 12 monthly per D-021, uploads in the pre-update
  backup). The prompt asked for 14 daily + 8 weekly at 03:30. **Owner answer (chat, 1405/09/26):** keep T-030 as it is
  (D-021 retention and 03:00); only add what is missing → D-053.
- Unattended pull option (guide §2). **Owner answer (chat, 1405/09/26):** «الف» — separate pull-only key; register the
  Windows scheduled task → D-054.

---

## 7. Implementation report
- `scripts/server/dorin-backup.sh`: DB now `pg_dump --format=custom --compress=9` → `db.dump` (written by root from
  stdout; postgres never needs access to the backup folder), verified with `pg_restore --list` (a failure stops the
  backup); SHA256SUMS from an explicit file list (the old `*.gz` glob would fail with `db.dump` and no uploads); after a
  complete run writes `/opt/dorin/backups/nightly/LATEST` atomically. Retention, lock, schedule, permissions unchanged.
  Older folders keep `db.sql.gz`; both restore commands documented.
- New `scripts/server/dorin-backup-export.sh` (root only, no arguments): tar stream of the folder named in `LATEST`
  (fallback: newest date folder) to stdout; refuses a terminal; one log line per export.
- New `scripts/server/install-backup.sh` (root, run from `/opt/dorin/repo`): installs `dorin-backup` +
  `dorin-backup-export` (750 root) and the T-030 systemd units, enables the timer. `--pull-key FILE.pub`: system user
  `dorinpull` (password `*`, home owned by root), root-owned `authorized_keys` with one ed25519 key limited by
  `restrict,command="sudo -n /usr/local/bin/dorin-backup-export"`, `/etc/sudoers.d/dorin-pull` (440, checked with
  `visudo -cf`) allowing exactly that command without arguments. Never edits `sshd_config`; warns if
  AllowUsers/AllowGroups exist. `--remove-pull` removes the sudoers rule and key and locks the user (not deleted).
- `scripts/server/dorin-update.sh`: the self-install loop also installs `dorin-backup-export`. Its pre-update backup
  already includes uploads (T-030) — no other change.
- New `scripts/pull-server-backup.ps1`: `ssh -o BatchMode=yes -i <pull key> -l dorinpull dorin dorin-backup-export`
  (host/port/host key from the owner's `dorin` alias; nothing stored in the script); `-Manual` uses the owner's own
  key as root. Binary-safe capture (Start-Process redirect), unpack with Windows `tar.exe`, exactly one `YYYY-MM-DD`
  folder, every file checked against `SHA256SUMS`, only then moved into `backups\server\<date>`; newest 30 date folders
  kept; one line per run in `backups\server\pull.log`; first run restricts the folder ACL to the user, SYSTEM and
  Administrators. ssh + tar instead of scp on purpose: the forced-command key cannot (and must not) read files with scp.
- New `docs/deploy/backup-setup.md` (Persian): server steps, the three unattended options with trade-offs (recommended:
  separate pull-only key), key creation, install, test, scheduled task command **(not registered — waits for owner
  approval)**, revoke, monthly restore test into a temporary DB `dorin_restore_test`, real restore for `db.dump`.
- Superseded notes: `docs/deploy/update-setup.md` (db.dump), `docs/DEVELOPER_GUIDE.md` §10.
- Not done: no server connection (as instructed); no scheduled task registered; off-site cloud copy (D-021) still open.

## 8. Test results
| Check | Command | Result |
|---|---|---|
| Shell syntax | `bash -n` on all 5 `scripts/server/*.sh` | OK |
| Pull script, good stream (fake ssh) | local Windows run | OK: folder unpacked, 2 checksums matched, retention removed the oldest folder beyond `-Keep 3` |
| Pull script, tampered stream | local Windows run | FAILED `checksum mismatch: db.dump`, exit 1, existing good folder unchanged, temp files removed |
| Pull script, missing key | local Windows run | FAILED with a pointer to the guide, exit 1 |
| Server scripts on a real server | — | not run (no Linux/PostgreSQL/systemd here; must not connect to the server) |
| Test suite / check / migrations / secrets scan | `manage.py test`, `check`, `makemigrations --check --dry-run`, staged diff | 455 run, 455 passed, 0 failed; no issues; no changes; no secrets found |

## 9. Open issues
- (Done 1405/09/26 (2026-12-17): owner chose «الف», D-054; Windows task «DORIN AI server backup pull» registered — daily
  10:00, StartWhenAvailable, network only, as the owner's user; WORKLOG I-012. It logs FAILED until the steps below are done.)
- Owner on Windows: create the pull key and copy its .pub to the server (guide §2-1, §2-2).
- Owner on the server: `dorin-update`, test run, then (option الف) `install-backup.sh --pull-key …`; first restore test.
- `pg_restore` must be installed on the server (postgresql-client; normally present with PostgreSQL) — the installer warns.
- Off-site backup to cloud storage (D-021) still needs provider/cost approval.

## 10. Next step
(Superseded 1405/09/26 (2026-12-17): option «الف» chosen, D-054.) Owner: pull key on Windows (guide §2-1), then on the
server `dorin-update`, test run, `install-backup.sh --pull-key /root/dorin_pull.pub`; then `Start-ScheduledTask -TaskName "DORIN AI server backup pull"` and check the last line of `backups\server\pull.log`.
