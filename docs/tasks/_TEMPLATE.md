# T-NNN — <short title>

| Field | Value |
|---|---|
| Status | draft / approved / in-progress / review / done / blocked / cancelled |
| Requested by | Owner, <date> |
| Written by | Claude Desktop (PM), <date> |
| Approved by | Owner, <date> |
| Implementer | Claude Code (VS Code) |
| Branch | <branch> |
| Related | D-…, T-…, CLAUDE.md §… |

## 1. Goal (هدف)
<What the owner wants and why, 1–2 sentences.>

## 2. Acceptance criteria (معیار پذیرش)
- [ ] AC1 …
- [ ] Tests, `manage.py check`, `makemigrations --check` clean (actual results recorded)
- [ ] Secrets check passed; commit/push only to the task branch
- [ ] Docs updated (CLAUDE.md if rules/architecture changed, WORKLOG, CURRENT_TASK, this file)

## 3. Constraints (محدودیت‌ها)
- Must NOT change: …
- Out of scope: …
- Needs owner approval before: …

## 4. Scope and plan (PM)
- Files/modules expected to change: …
- Risks/side effects: …

## 5. Execution prompt (PM → Claude Code)
<Short, exact prompt. Claude Code works only inside this scope.>

## 6. Questions for PM / owner
<Claude Code adds; PM/owner answers below each.>

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- Inspected: …
- Changed: …
- Files created / modified / deleted: …
- Assumptions/decisions needing approval: …

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | <N passed / M failed / not run + reason> |
| Django check | `manage.py check` | … |
| Migrations | `manage.py makemigrations --check --dry-run` | … |
| Secrets scan | staged diff | … |
| Manual/UI | phone ≈390px + desktop (if UI changed) | … |

## 9. Open issues
- …

## 10. Next step
<One exact action and who does it.>

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | done / partially done / cancelled |
| Accepted by owner | <date> |
| Commit(s) | <hash> |
| WORKLOG | W-… |
