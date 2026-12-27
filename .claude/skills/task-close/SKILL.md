---
name: task-close
description: Close the current DORIN AI task — full tests, Django checks, finance review, WORKLOG/task file/CURRENT_TASK, secrets scan, commit and push on the current feature branch only, short Persian report. Manual only.
disable-model-invocation: true
---

# /task-close — finish the active task (T-017)

Run these steps IN ORDER. Stop at the first failure and report it honestly in Persian; never skip a step silently.
Optional argument: the task id (e.g. `T-018`); otherwise take it from `docs/CURRENT_TASK.md`.

## 1. Preconditions
- `git branch --show-current` must NOT be `main` (or `master`). If it is: STOP, report, do nothing else.
- `git status --short`: list what will be committed. Never stage `.env*` (except `.env.example`), `data/`, `*.sqlite3`, `.claude/settings.local.json`.

## 2. Tests and checks (from `src/server`)
- T-099 (owner): NO second full run. If the full suite already passed during this task ON THE SAME CODE (no file under
  `src/` changed since that run — check `git status` / `git diff --stat` against the moment of the run), reuse that exact
  result line and run only `check` and `makemigrations --check`. Otherwise run the full suite ONCE:
- `..\..\.venv\Scripts\python.exe manage.py test --parallel` (full suite; run in the background if slow and wait for it)
- `manage.py check`
- `manage.py makemigrations --check --dry-run`
- Record the exact result line, e.g. `288 run, 288 passed, 0 failed; check: no issues; makemigrations --check: no changes`.
  Any failure → STOP and report.

## 3. Finance review
- If the diff touches money code (`apps/*/services.py`, `models.py`, `migrations/`, `views.py`, money templates), run the
  subagent **finance-reviewer** on the uncommitted diff (`git diff HEAD`) and wait for its report.
- Any finding marked BLOCKER → STOP, report it in Persian, do not commit. WARN findings go into the task file §9.

## 4. Documentation (add-only, never rewrite history)
- `docs/WORKLOG.md`: add the next `W-NNN` row in Part B (date `1405/MM/DD (YYYY-MM-DD)`, task, what changed, `see git log`, test result). Add a `D-NNN` row only for a NEW owner decision given in the task prompt.
- Task file `docs/tasks/T-NNN-*.md`: §7 implementation report, §8 the exact test result, final status `review`.
- `docs/CURRENT_TASK.md`: only Status, Next step owner, Updated (and the queue line of the task).
- `docs/BUSINESS_RULES.md` (rules) / `docs/architecture/as-built.md` (architecture) / `docs/STATUS.md` only if they changed; CLAUDE.md only for an every-session essential, kept under ~8 KB (mark `[DECIDED]` / `[DONE-REVIEW]`, older text `(Superseded …)`).

## 5. Secrets scan of the staged diff
- `git add` only the task's files, then scan `git diff --cached` for: IPv4 addresses, `BEGIN .* KEY`, `password\s*=`,
  `SECRET_KEY`, tokens, SSH ports, real phone numbers / national IDs / card numbers. Test data must be invented.
- Any hit → unstage, STOP, report (CLAUDE.md §3 D-018: secrets only with the owner).

## 6. Commit and push
- Commit on the CURRENT feature branch with a message `T-NNN: <short summary>` + bullet list + the attribution trailer
  from the system reminder.
- `git push origin <current branch>`. NEVER merge into `main`, never force-push, never `--no-verify`.
- Confirm with `git status -sb` (in sync with origin) and `git log --oneline -1`.

## 7. Report (short, simple Persian)
- نتیجه (تست‌ها، کامیت، push) · چه چیزی تغییر کرد · نکته‌هایی که تأیید مالک لازم دارند · چه چیزی بررسی نشد (مثلاً مرورگر) · مسیر فایل‌های اصلی.
