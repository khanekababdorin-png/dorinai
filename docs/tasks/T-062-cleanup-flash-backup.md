# T-062 — Cleanup + flash backup script

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/27 (2026-12-18) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/27 (2026-12-18) (the prompt) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Decisions | D-075 |

## 1. Goal (owner prompt, short)
No business logic change.
1. Cleanup: remove temp / scratch files, old screenshots and caches Claude Code created (never originals, `data/`,
   `backups/`, docs decisions). List untracked files Claude Code did NOT create and ask the owner; do not touch them.
2. Flash backup: `scripts/flash-backup.ps1` + double-click `flash-backup.cmd` in the repo root. Find the removable drive
   labelled «DorinAI» (clear Persian stop if missing); copy to `<drive>:\DorinAI-backup\<yyyy-MM-dd>\`: whole
   `D:\dorinai` (incl. `.git`, `.env`; excl. `.venv`, `node_modules`, `__pycache__`, `docs/brand/originals/picker`) +
   the newest folder of `backups\server` and `backups\keep`. Keep the last 4 dated copies. Persian summary (size, files,
   OK / ERROR), wait for a key. Claude Code never reads `.env`; the script only copies it.
3. Test with a dry-run flag only (no real copy).

Note: T-061 does not exist in the docs (number given by the owner).

## 2. Acceptance criteria
- [x] Own temp files removed; files not made by this session listed (§8), untouched.
- [x] `flash-backup.cmd` + `scripts/flash-backup.ps1` (UTF-8 with BOM so Windows PowerShell 5.1 shows Persian).
- [x] Drive by label; Persian stop when missing; dated folder; exclusions; newest `backups\server` / `backups\keep`.
- [x] Keep the last 4 dated copies (only `yyyy-MM-dd` folders; other folders untouched).
- [x] Persian summary, OK / ERROR, exit code 0 / 1, key press (skippable with `-NoPause`).
- [x] Tested with `-DryRun` only; nothing written to the flash.

## 3. Interpretations / additions (Claude Code — owner may correct)
- «plus the newest folder from backups\server and backups\keep» ⇒ those two folders are excluded from the whole-repo
  copy and only their newest sub-folder is copied (to the same relative path, so a restore keeps the layout). The rest
  of `backups\` (daily, monthly, zips…) is copied with the repo.
- Added for safety: a count pass first; if the flash's free space (plus what removing old copies frees) is smaller
  than what has to be written, the script stops with a Persian ERROR and copies nothing. Old copies are removed BEFORE
  copying so their space is free.
- Same day twice = that day's copy is refreshed (`robocopy /MIR` into the same folder).
- A label match on a fixed disk is accepted too (some USB SSDs report as fixed); the source drive is never chosen.
- `.env` is copied by robocopy only; file lists are not printed (`/NFL /NDL`), contents are never read.

## 5. Implementation report (Claude Code)
- `scripts/flash-backup.ps1`: params `-DryRun` (robocopy `/L`, no removal), `-TargetRoot` (test folder instead of
  the flash), `-Label` (default «DorinAI»), `-NoPause`, `-Keep` (default 4). Steps: find drive → jobs → count pass →
  keep-last-N → free-space check → copy → summary.
- `flash-backup.cmd`: `chcp 65001`, runs the script with `-ExecutionPolicy Bypass`, passes arguments through.
- `docs/deploy/backup-setup.md` بخش ۵ (Persian how-to).
- Cleanup: 16 temp helper files of T-060 in the system temp folder (scripts + test logs; not in the repo) and this
  task's own test folder / helpers in the session scratchpad. Nothing in the repo deleted.

## 6. Test results (dry-run only)
- `flash-backup.cmd -DryRun -NoPause` with the real flash E: «DorinAI» plugged in: found; 15.26 GB, 4,717 files needed,
  3.74 GB free → `ERROR — جای خالی فلش کافی نیست …`, exit 1; `E:\DorinAI-backup` not created.
- `-Label NoSuchFlash`: `ERROR — فلش با نام «NoSuchFlash» پیدا نشد …`, exit 1.
- `-TargetRoot <scratchpad test folder>` with dated folders 12-01, 12-05, 12-10, 12-15, 12-17 + `notes`: «would remove»
  only 2026-12-05 and 2026-12-01 (today + 3 newest kept), `notes` ignored, nothing removed; OK, exit 0.
- App code unchanged; the full suite runs in /task-close.

## 8. Open issues / next step (owner)
- **Flash too small**: 3.8 GB, the backup needs ~15.3 GB — almost all is `docs/brand/originals/videos` (~16 GB of MP4
  files). Options: a bigger flash (4 copies ≈ 61 GB → 64 GB+ flash), or exclude the videos (backup ≈ 0.2 GB).
- **Untracked files not made in T-060 / T-062** (untouched): `docs/forms/` (4 form photos), `site-upload-1218.zip`,
  `src/server/static/img/logo.png.jpeg`, `src/website/assets/img/DSC_5041.JPG`, deleted
  `src/website/upload-ready/assets/img/icon-512.png`; ignored by Git: `src/website/.shots/` (115 website screenshots
  from the website sessions), older helper scripts in the Windows temp folder from earlier sessions. Keep / commit /
  delete?

## 9. Follow-up (owner decisions D-076, 1405/09/27 (2026-12-18))
1. Flash backup: `docs/brand/originals/videos` excluded (`/XD`) and every `*.mp4` / `*.mov` under
   `docs/brand/originals` excluded by full path (`/XF`; videos elsewhere unaffected). New order: count → if short of
   space, delete the oldest dated copy one at a time until it fits (never today's, never the last good copy = newest
   copy with `_backup-ok.txt`, or the newest dated copy when none is marked) → copy → only after success write
   `_backup-ok.txt` and keep the newest 4 dated copies. A failed copy deletes nothing afterwards.
2. Untracked files: `docs/forms/` and `src/server/static/img/logo.png.jpeg` added to `.gitignore` (kept, not
   committed); `src/website/assets/img/DSC_5041.JPG` (not referenced by any page) and `src/website/.shots/` deleted;
   older helper scripts in the Windows temp folder left alone. Observed, not done by Claude Code: `site-upload-1218.zip`
   is no longer in the repo folder and `src/website/upload-ready/assets/img/icon-512.png` is back (both changed outside
   this session — owner / website session).
3. Dry-run on the real flash E: «DorinAI»: **0.11 GB (122,505,608 bytes), 4,093 files**, 3.74 GB free → OK, nothing
   written (`E:\DorinAI-backup` does not exist). Test folder (scratchpad, removed after): 5 dated folders (12-15 marked
   good) + `notes` → only 2026-12-05 and 2026-12-01 «would be removed». **Not exercised**: the space-short path (needs
   a nearly full drive); checked by reading the code only.

## 10. /task-close
- `manage.py test apps --parallel`: **549 run, 549 passed, 0 failed**; `check`: no issues;
  `makemigrations --check --dry-run`: no changes. No money code changed → finance-reviewer not needed.
