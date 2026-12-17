# T-045 — BACKLOG.md, cleanup check, dead-code list

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) |
| Written by | Claude Code from the owner's prompt |
| Approved by | Owner (prompt given in chat) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | T-015 (cleanup report), T-016, T-027, T-035, T-043 |

## 1. Goal (owner prompt, short)
First check WORKLOG/T-035 for parts already done and skip them. (1) `docs/BACKLOG.md` with every open item and its
status, linked from AGENTS.md / CLAUDE.md, ticked by every future task. (2) Slim CLAUDE.md if still large (move, never
delete). (3) Remove the 7 «- Copy.html» files and empty root scaffold folders, only if untracked and truly
empty/duplicate. (4) List unused code/files/tests; delete only clearly dead code with tests green; list the uncertain
ones for approval. No business/financial logic change. Tests, check, makemigrations --check, secrets scan, commit, push.

## 2. Acceptance criteria
- [x] Already-done parts identified and skipped (§7.1)
- [x] docs/BACKLOG.md created and linked; future-task rule written in it and in AGENTS.md §4
- [x] Dead code removed only where no reference exists; uncertain items listed (§7.4)
- [x] Full tests, check, makemigrations --check, secrets scan

## 7. Implementation report
1. **Already done, skipped:** (2) CLAUDE.md is 5.5 KB, under the ~8 KB limit, slimmed in T-027 and T-035 — only one
   link line added. (3) T-035 found no «- Copy.html» file and removed the 9 empty root folders; re-checked today: no
   file with «copy» in its name anywhere in the repo, no empty folder at the repo root. T-015 X1 (`add_entry`), X2
   (`sync_central_pos` / `CentralSupplierPaymentForm` aliases) and X3 (`central-supplier/` URL) were already removed earlier.
2. **docs/BACKLOG.md**: owner actions, owner checks, owner decisions, approved/queued work, technical follow-ups, done.
   Linked from CLAUDE.md §2 and AGENTS.md §1/§4.
3. **Deleted (no reference in code, templates, JS or tests; no business logic):**
   - `templates/parties/_account_row.html` — never included anywhere (a T-015 note said every template was used; no longer true).
   - `apps/finance/cards.py`: `category_label()`, `day_label()` (and the now unused `jalali` import).
   - `apps/parties/services.py`: `central_supplier_accounts()` (query helper, no callers).
   - `apps/branch/cash.py`: `CashDay.open_col()` (T-037 helper, no callers; templates cannot call it with an argument).
4. **Needs owner approval (not deleted):**
   - `apps/parties/services.py: update_barat()` — no caller since the barat pages left the UI (T-038), but it is barat
     accounting code (D-048 «accounting kept») → keep until the owner decides.
   - `apps/finance/models.py: SourceExit.is_central_expense` property — unused, but sits on a money model next to
     `CENTRAL_EXPENSE_TITLES`.
   - `accounts/urls.py`: `my-password/` alias of `password/` (T-015 X4) — may be in bookmarks.
   - `src/prototypes/owner-dashboard/` (tracked, old static prototype, T-015 X5).
   - Empty untracked folders not at the repo root: `src/modules/`, `docs/data-dictioary/` (scaffold, misspelled);
     `data/live/`, `data/sample/` are under `data/` → not touched.
   - `_parked_T-026/` (untracked, 5 files) — parked T-026 code kept by the owner's decision until T-030 (D-043).
   - Not mine, left untouched and not committed: modified `src/website/*.html|css|js|sitemap.xml`, untracked
     `docs/forms/`, `src/website/{fatemi,shahin,shahrara}.html`, `src/website/upload-ready/`, two `*.jpeg` logo copies.
5. No business or financial logic changed; no migration.

6. **Owner decision on §7.4 (chat, 1405/09/26, D-055):** keep `update_barat`, `is_central_expense`, `my-password/`,
   `_parked_T-026/`. Deleted: `src/prototypes/owner-dashboard/` (tracked, 5 files; as-built.md marked superseded) and
   the empty untracked `src/modules/`, `docs/data-dictioary/`. Website changes left untouched. Standing work rules
   (related tests while working, full suite once with `--parallel`, finance-reviewer only for money logic, max 3–4
   items per task) → AGENTS.md §4a, linked from CLAUDE.md §6.

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test` | 455 run, 455 passed, 0 failed |
| `manage.py check` | no issues |
| `makemigrations --check --dry-run` | no changes |

## 9. Open issues
- (Done 1405/09/26: owner decided the §7.4 list, D-055.)

## 10. Next step
Owner: review BACKLOG.md and the §7.4 list.
