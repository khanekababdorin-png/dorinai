# T-029b — `dorin-update` installs its own new version

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/24 (2026-12-15) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt given in chat) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | T-023, T-029 §9, T-029a §9, docs/deploy/update-setup.md §6 |

## 1. Goal (owner prompt)
Small, server scripts only: after `git pull`, if the repo copy of `dorin-update.sh` or `dorin-rollback.sh` differs from
the installed one in `/usr/local/bin`, install it (`install -m 750 -o root -g root`) and re-exec the new `dorin-update`
once (loop guard with an env flag). Keep all existing steps and backups. `bash -n`, update `docs/deploy/update-setup.md`.

## 2. Acceptance criteria
- [x] Step (b2) right after checkout compares (`cmp -s`) both scripts with `/usr/local/bin/dorin-update` / `dorin-rollback`, installs the changed ones with `install -m 750 -o root -g root`
- [x] Only when `dorin-update` itself changed: `exec /usr/local/bin/dorin-update <same commit>` once, with `DORIN_UPDATE_REEXEC=1`; a second change in the re-exec'd run only warns (no loop)
- [x] Steps (a)–(g) unchanged; the re-exec'd run keeps the lock (inherited fd 9) and reuses the step (a) backup of the first run (no second dump), a fresh dump if that file is missing/broken
- [x] `bash -n` OK for both scripts; setup doc updated

## 7. Implementation report
- `scripts/server/dorin-update.sh`: `BIN=/usr/local/bin`; lock: in a re-exec with fd 9 open, the inherited locked fd is
  kept (no reopen = no gap where another run could take the lock); step (a): `DORIN_UPDATE_BACKUP_FILE` reused only when
  `DORIN_UPDATE_REEXEC=1`, the path is `/opt/dorin/backups/pre-update-*.sql.gz`, non-empty and passes `gzip -t`; new step
  (b2) as above. The re-exec passes the resolved commit (not the branch name), so the same code is deployed even if
  GitHub moves meanwhile. A missing script in an old commit (e.g. `dorin-update <old commit>`) → warning, installed copy kept.
- Note: deploying an OLDER commit with `dorin-update <commit>` also installs that commit's (older) scripts — the
  installed commands always match the deployed commit. `dorin-rollback` does not touch the installed commands.
- `docs/deploy/update-setup.md` §6: old note marked Superseded; one-time manual install (the installed old copy has no
  self-update), daily-use step list gets (b2).

## 8. Test results
| Check | Result |
|---|---|
| `bash -n` dorin-update.sh / dorin-rollback.sh | OK / OK |
| Full suite `manage.py test` | 368 run, 368 passed, 0 failed; check: no issues; makemigrations --check: no changes |
| Run on the server | not done from here (owner runs it; no Linux root test environment locally) |

## 9. Open issues
- One-time on the server: `dorin-update`, then the two `install` lines of update-setup.md §6. After that, `dorin-update` alone.
