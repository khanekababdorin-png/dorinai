# T-111 — Warning page (request 38), last checks, version 2.1

Status: review. Decision D-131, history W-176. NOT pushed (owner says when). Owner's prompt of 1405/10/11 (2027-01-01).

| Part | What | State |
|---|---|---|
| 1 (request 38) | «ثبت با وجود هشدار» says what was recorded and the figures of every warning | done |
| 2 | Two migration tests on PostgreSQL, void by clicking, look at three widths | done |
| 3 | One version, number 2.1 | done |

## Part 1
* What was stored before: an `AuditLog` line `warning.accepted` with the kinds of warning and, for some, the sentence; mostly no figure.
* Now: `core.WarningDetail` (migration `core/0011_t111_warning_detail`, one new empty table, no data change) keeps the record as entered
  and the figures of each warning. Read only by the owner's page; the audit log stays as it was (other roles may read it).
* `apps/owner/warned.py` (what a record is, where it opens, what happened later), `owner.views.warnings_page` / `warning_open`,
  `templates/owner/warnings.html`, facts in `core/prewarn.py`, `finance/prechecks.py`, `warehouse/prechecks.py`, `salesfiles/views.py`.
* Tests: `owner/tests_t111.py`, `core/tests_t104_prewarn.py`.

Choices made (for the owner's report):
1. The figures stand in a separate owner-only table, not in the audit log.
2. No button «all seen»: every item is seen on its own. An earlier «دیدم» of the whole list still counts.
3. The way back is a link at the top of the opened page; it goes away after returning to the list or the home page.
4. A proposed change of a confirmed invoice shows the proposed figure and the state of the proposal.
5. An old item that was edited later shows its earlier amount and day only when the edit history holds them; its card then stays unnamed.
6. A problem while describing a record never stops the saving of the record.
7. The page belongs to «داشبورد» in the menu (it used to keep the last visited heading marked).

## Part 2
* The tests gave the migrations a schema editor without `execute`. `core.testing.data_editor` has one; a new test runs both migrations
  the way PostgreSQL asks for. Tests only. Not run on a real PostgreSQL (none on this PC).
* Separate test database, invented data, real mouse clicks in a headless Edge, branch manager of Fatemi, 10 kg × 150,000 rial:

| Invoice | After saving | After void |
|---|---|---|
| unpaid (1280 px) | debt +1,500,000, card same, stock +10 kg | all three as before |
| paid by card (390 px; the balance warning was confirmed) | debt same, card −1,500,000, stock +10 kg | all three as before |

* The page at 390, 820 and 1280 px, both lists: nothing outside the screen, nothing cut, no text under 16 px. Five items opened on their
  own day and branch and came back to the same item. Found and fixed: a Latin username moved the day number to its other side.

## Part 3
* `src/server/VERSION` = 2.1; current documents corrected; old WORKLOG entries unchanged (D-131 explains). Neither tag was on GitHub.
* Local tags after the last commit: `v2.1` moved there, `v2.2` deleted (approved by the owner).

## Result
Full suite once (`manage.py test --parallel`): 1719 run, 1 skipped, 3 failed. Two were guard tests that caught this task (the page imported a helper of the loans app; it names a sales-file record): fixed, then `owner`, `loans`, `salesfiles` and `core.tests_t104_prewarn` run again: 201 run, 1 failed. That one, `salesfiles.tests_t105 BackupMirrorTests`, failed before too: Windows on this PC blocks PowerShell scripts. check: no issues; makemigrations --check: no changes.

Migration `core/0011` tried on a copy of the PC dev DB (forward and back): only the new empty table, every figure the same.
No money logic changed, so no finance review (owner's rule).

Not seen: a real phone, a real PostgreSQL, the server.
