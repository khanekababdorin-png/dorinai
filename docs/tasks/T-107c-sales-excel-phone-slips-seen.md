# T-107c — Sales Excel from a phone, «کل فیش» from the file, seen messages, no invoice without goods

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/10 (2026-12-31) (version 2.1, prompt 3 of 4) |
| Written by | Claude Desktop (PM), 1405/10/10 (2026-12-31) |
| Approved by | Owner (sent the prompt) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-128 (refines D-113, D-121, D-127), T-107a, T-107b |

## 1. Goal (هدف)
A healthy sales Excel arrives from any phone, and a failure says what to do; «کل فیش» need not be typed twice; the sender knows
whether a message was seen; new invoices to a branch have goods.

## 2. Acceptance criteria (معیار پذیرش)
- [x] Part 1 upload from a phone  - [x] Part 2 «کل فیش» from the file  - [x] Part 3 «دیده شد»
- [x] Part 4 visits chart  - [x] Part 5 invoice without goods: owner only  - [x] Finance review and its fixes

## 7. Implementation report (گزارش اجرا)
- Part 1: `salesfiles/intake.py`, model `SalesUploadRefusal` (migration salesfiles/0005), upload block in `app.js`. Causes
  reproduced: file names, half / empty file with the wrong sentence, every failure called «اتصال», the login page in the box,
  date held but «ثبت شد» said. Still a guess: a phone showing the file grey because of «accept» (removed), and a file still in
  the messenger or the cloud (simulated in a browser only).
- Part 2: read live in `branch.cash.day_total`; data migration salesfiles/0006 stores the day of the update.
- Part 3: `files.messaging.seen`. Part 4: `sitefeed.services.chart` geometry. Part 5: `central.services.can_record_plain`.

Choices made for the owner:
1. The file's total appears only in «جمع»; lunch and dinner show «—»; it counts when the whole day is entered. Nothing stored.
2. «کل فیش» typed on any one shift counts as typed for the day; the file is then not used.
3. A workbook with macros or a password is refused. A zip may hold other small files beside exactly one workbook.
4. Several files on «فایل فروش» go in one request, at most 19 MB together (nginx takes 20 MB).
5. The accountant sees the figure and its mark on the cash page, never the file or the difference line.
6. A branch's OWN supplier invoices are not «حساب با مرکزی» and are unchanged.

## 8. Tests (نتیجه تست)
1534 run, OK (2 skipped); check: no issues; makemigrations --check: no changes.
Migrations rehearsed on a copy of the dev DB: forward, back and forward again; the snapshots of the figures are identical, only the new settings row comes and goes. That copy has no cash report, so `days_without_slips` says 0 there; the real count must be read on the server.
Browser (Chrome, isolated invented data): 390, 820, 1280 px without sideways overflow or text under 16px; upload with 403, 413, 500,
half file, PDF, no connection, unreadable file, expired login then retry, same file twice; typed cash stayed each time. The edit and
void pages of a staff payment (T-107a) were opened at 390px: fine.

## 9. Open issues (موارد باز)
- Not seen on a real iPhone / Android, and not run on PostgreSQL.
- Finance review: BLOCKER 1 and WARN 2 fixed. Left: only one of two shifts typed (owner's question, BACKLOG §2); service-level check
  of `can_record_plain` (proposed); audit snapshots of a report keep the recorded figures, without the file (on purpose); while
  typing, a register of zero shows «—» instead of the shortage until it is saved.
- `BackupMirrorTests.test_pc_pull…` fails only when started from Git Bash (see T-107b).

## 11. Final status (وضعیت نهایی)
| Field | Value |
|---|---|
| Result | done — waiting for owner acceptance |
| Commit(s) | 1b17472, dfe9d45, e558587, 3f5f772, a31e668, ee7b304 and the closing commit; NOT pushed |
| WORKLOG | W-153 … W-158 |
