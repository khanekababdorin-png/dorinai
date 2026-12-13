# T-017 — Claude Code automation: hooks, /task-close, finance-reviewer

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/22 (from the claude-code-setup recommendations) |
| Approved by | Owner, 1405/09/22 |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | DEVELOPER_GUIDE §9; CLAUDE.md §3 (D-018), §16 |

## 1. Goal (هدف)
Project-scope automation committed to the repo: guard hook for secrets/data/existing migrations, model-check hook, manual skill `/task-close`, read-only subagent `finance-reviewer` (called by `/task-close`). Not in scope: `/migration-dry-run`, MCP.

## 2. Acceptance criteria
- [x] Hook blocks Claude edits to `.env*`, `data/`, existing `apps/*/migrations/0*.py`; new migrations allowed
- [x] Hook runs `manage.py check` + `makemigrations --check` after any `models.py` edit
- [x] Skill `/task-close` (manual only) with the required steps; never merges to `main`
- [x] Subagent `finance-reviewer` (read-only), called by `/task-close` before committing
- [x] Each hook tested; DEVELOPER_GUIDE and WORKLOG updated; commit + push

## 7. Implementation report (گزارش اجرا)
- `.claude/settings.json` (new, shared): PreToolUse `Write|Edit|MultiEdit|NotebookEdit` → `.claude/hooks/guard_files.py`; PostToolUse `Write|Edit|MultiEdit` → `.claude/hooks/check_models.py`. Both run with the project venv (`$CLAUDE_PROJECT_DIR/.venv/Scripts/python.exe`); no `jq` needed (not installed).
- Interpretation: `.env.example` (the committed template, no secrets) stays editable; every other `.env*` is blocked.
- `.claude/skills/task-close/SKILL.md` (`disable-model-invocation: true`), `.claude/agents/finance-reviewer.md` (tools Read, Grep, Glob, Bash limited by instruction to read-only git commands; no Edit/Write tools).
- `.gitignore`: `.claude/settings.local.json` (personal settings, e.g. enabled plugins) is no longer committable.

Tests of the hooks:
- Pipe tests: `.env` denied, `.env.example` allowed, `data/dev/dorin-dev.sqlite3` denied, existing `parties/migrations/0011_*` denied, new `0099_new.py` allowed, `services.py` allowed; model hook on `models.py` → both checks pass; on `views.py` → silent.
- Live (in this session): Write `data/hook_probe.txt` → refused by the hook; Edit of existing migration `0011_entry_client_token.py` → refused; a comment edit of `apps/files/models.py` (reverted at once) → hook reported «check and makemigrations --check passed».
- Not tested live: the skill and the subagent (Claude Code loads new skills/agents at session start); they are plain Markdown definitions.

Limits: hooks guard Claude's file tools only, not shell commands or people.

## 8. Test results (نتیجه تست)
check: no issues; makemigrations --check: no changes; full suite not re-run (no app code changed; last run at c0157a5: 288 passed); hooks tested by pipe + live

## 11. Final status
review
