# T-009 — Text messages from branch managers to the owner

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 as written in the execution prompt (system date 2026-12-13 = 1405/09/22; see D-025 note on the date) |
| Written by | Claude Desktop (PM) — execution prompt given to Claude Code; this file created by Claude Code from that prompt |
| Approved by | Owner, 1405/09/23 (as stated in the prompt: "owner-approved, source: owner") |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | W-018, T-007 gap 4, CLAUDE.md §14 (Files) |

## 1. Goal (هدف)
Branch managers of all three branches send text messages to the owner from tab «ارسال عکس و فایل»; the owner reads them on «پیام‌های شعب», marks them read and replies. Voice messages are NOT in scope (later, after the HTTPS server).

## 2. Acceptance criteria (معیار پذیرش)
- [x] Model: branch, author, text (required, ≤ 2000), created_at, optional uploaded file, read_by_owner_at, owner_reply, owner_replied_at; never deleted
- [x] Branch box «پیام به مالک» under the upload; own branch's messages and replies only
- [x] Owner page «پیام‌های شعب»: all branches, newest first, branch filter, unread badge in the menu, mark read, reply
- [x] Access: other branch → 404; central manager → no access; create / read / reply audited
- [x] Ready for audio later without breaking changes
- [x] Tests (3 branches + owner), full suite, check, makemigrations --check; docs

## 5. Execution prompt (PM → Claude Code)
Given in chat (T-009, owner-approved 1405/09/23); summarised in §1–2.

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
**Impact:** new table `files_branchmessage` (migration `files/0002_branch_message`); branch managers (send, see own), owner (read, reply). No financial data, calculation or existing permission changed.

- **Where:** inside `apps/files` (simpler: same tab, links to `Attachment`, same access pattern; no new app).
- **Model `BranchMessage`:** `location`, `created_by`, `created_at`, `kind` (only "text" now), `text` (≤ 2000), `attachment` (optional FK to an `Attachment` of the same branch), `read_by_owner_at`, `owner_reply`, `owner_replied_at`, `replied_by`. All FKs PROTECT; no delete path anywhere.
  **Audio later:** add kind "audio" + a new NULLABLE audio `FileField` (and, if a voice message may have no text, make `text` blank-able) in a NEW migration. Existing rows/code stay valid; the download stays behind the access-checked view like other files.
- **Services (`apps/files/services.py`):** `create_message` (only the branch's own manager; text required/≤ 2000; attachment must be a non-void file of the same branch; audit `message.create`), `mark_message_read` (owner only; audit `message.read`), `reply_message` (owner only; a later reply replaces the text, before/after in the audit `message.reply`; also marks read), `unread_message_count`.
- **Branch:** tab «ارسال عکس و فایل» → card «پیام به مالک» (`#messages`) between the upload and the file list: text + optional file chosen from the branch's last 30 uploads; list of the branch's messages with status (خوانده نشده / خوانده شد / پاسخ داده شد) and the owner's reply; 20 per page. POST `/branch/<b>/files/messages/new/` (`branch_access(write=True)`; the owner viewing a branch page does not see the box and gets 404 there).
- **Owner:** `/owner/messages/` «پیام‌های شعب» — newest first, filter by branch and «فقط خوانده‌نشده», 30 per page; per message «خوانده شد» and «پاسخ / اصلاح پاسخ»; menu item «پیام‌های شعب (n)» with the unread count.
- **Access:** other branch's page / send URL → 404 (branch_access); owner pages → 403 for managers and the central manager; services refuse a non-owner read/reply and a non-own-branch send.
- Files created: `src/server/apps/files/migrations/0002_branch_message.py`, `src/server/apps/files/tests_messages.py` (6 tests), `src/server/templates/files/_messages.html`, `src/server/templates/files/owner_messages.html`, this file.
- Files modified: `src/server/apps/files/models.py`, `services.py`, `forms.py`, `views.py`, `urls.py`; `src/server/apps/owner/urls.py`; `src/server/apps/core/context_processors.py` (menu badge); `src/server/templates/files/branch_list.html`; `src/server/static/css/app.css`; `claude.md`, `docs/WORKLOG.md`, `docs/CURRENT_TASK.md`, `docs/tasks/T-007-branch-dashboard-tabs.md` (gap 4 text part done).
- Files deleted: none.

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | 212 run, 212 passed, 0 failed (206 + 6 new in `apps/files/tests_messages.py`) |
| Django check | `manage.py check` | System check identified no issues (0 silenced) |
| Migrations | `manage.py makemigrations --check --dry-run` | No changes detected — the NEW migration `files/0002_branch_message` (creates `BranchMessage`) is included in this commit |
| Dev DB | `showmigrations files` | `0002_branch_message` NOT applied to the dev DB yet; `scripts/run_dev.ps1` runs `migrate` at start |
| Secrets scan | staged diff | no passwords, keys, tokens, IPs or real data (only the existing test-only password constant) |
| Manual/UI | Chrome, throw-away SQLite DB in the scratchpad (migrations, temporary users, two sample messages; deleted afterwards; dev DB not touched) | owner page at desktop width (menu badge «پیام‌های شعب (1)», list, filter, read, reply); branch box and owner page in a 390px box with the phone CSS rules: 0 elements wider than 390px. Not a real phone. |

## 9. Open issues
- Voice messages: later, after the HTTPS server (design note in §7).
- A message can only link a file that was uploaded first (two steps on the phone). A one-step "photo with message" would be a separate change.
- The owner page pager keeps the branch filter but not «فقط خوانده‌نشده» when changing pages.

## 10. Next step
Restart the dev server with `scripts/run_dev.ps1` (applies the migration); PM/owner review on a phone.

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | |
| Accepted by owner | |
| Commit(s) | |
| WORKLOG | W-018 |
