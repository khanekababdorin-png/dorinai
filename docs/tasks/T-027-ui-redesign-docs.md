# T-027 — UI redesign v2 spec, slim CLAUDE.md, compare with T-026 (docs only)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner / PM, 1405/09/24 (2026-12-15) |
| Written by | Claude Code from the PM prompt, 1405/09/24 |
| Approved by | Owner (prompt given in chat) |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | D-042, T-026 (paused), T-012 / D-030 |

## 1. Goal
(1) Record the owner-approved UI architecture v2 as [DECIDED]; (2) slim CLAUDE.md to < ~8 KB by MOVING (not
deleting) content into docs/; (3) compare the paused T-026 work with the new spec and propose a task split.
No feature code.

## 2. Acceptance criteria
- [x] `docs/architecture/ui-redesign-v2.md` with the owner text, status DECIDED, not built
- [x] CLAUDE.md < 8 KB; every former line present in the new docs (checked by script: only the old title line differs)
- [x] T-026 comparison and task split (§7)
- [x] Tests run; only docs committed

## 3. Constraints
Docs only. The uncommitted T-026 code in the working tree is NOT touched and NOT committed.

---

## 7. Implementation report
Changed / created (docs and agent instructions only):
- `docs/architecture/ui-redesign-v2.md` (new) — owner spec §1–§5, notes §6–§8 (points to confirm).
- `CLAUDE.md` — rewritten short form (≈5.8 KB): roles, safety, Git, money/date/access summary, stack/commands, doc rules, map «former § → new file».
- Moved verbatim (section numbers kept): `docs/PROJECT_RULES.md` (§1–10, 12, 16, 18), `docs/BUSINESS_RULES.md` (§14), `docs/architecture/as-built.md` (§15), `docs/STATUS.md` (§11, 13, 17, 19).
- Pointers updated: `AGENTS.md`, `docs/DEVELOPER_GUIDE.md` (header), `.claude/agents/finance-reviewer.md`, `.claude/skills/task-close/SKILL.md`. Older task files and WORKLOG rows still say «CLAUDE.md §N»; they resolve through the map in CLAUDE.md (history not rewritten). `.claude/hooks/guard_files.py` messages still cite «CLAUDE.md §3/§16» (code, left unchanged; resolves through the map).
- Decision records: WORKLOG D-042 + W-041; end of `docs/BUSINESS_RULES.md` §14; `docs/STATUS.md` §19; `docs/CURRENT_TASK.md`.

### T-026 vs the new spec
**Reusable (T-026 working-tree code, uncommitted):**
- `apps/branch/daily.py` section A (`cash_grid` / `save_cash_grid`): rows = fields + «پوز X», columns ناهار/شام/جمع, T-024 derived shift, writes through `save_closing` → base of page 1.
- Section B (`cards` / `save_card`): last-real-balance base, inflow read from the cash report, exits via `save_exit`, real balance via `save_real_balance` → base of page 2 (one page per card instead of one block each).
- Section C (`central_day` / `save_central`): last night's debt, payments, invoices, tonight's debt → base of page 3.
- `templates/branch/daily.html` pieces, CSS T-026 block (date header, grid), `app.js` `updateDayGrid` + phone column switch, `_same_area` in the menu, manager landing redirect, `tests_t026.py` (16 tests) as a test base.

**Must change:**
- One combined page → three separate menu items; branch menu 4 tabs → 6 items; owner menu → 9 headings (Summary, Reports, Settings new).
- Cash: no extra rows; each entry its own editable row also after «ثبت نهایی» (display only); past-days scroll list; remove cash UI from other pages.
- Cards: card picker page, past days with balance only, exit type per row, two-way link card expense ↔ supplier payment / personnel advance.
- Central: confirm/reject on the same page; central manager uses the same page AND sees the debt (D-042).
- New: mandatory expense category = new `Expense` field (additive migration — T-026 had none), suggest key, owner merge.
- Open: edit window vs «every field every day editable» (restriction switch), «no alerts» scope, card names (AH?), missing `docs/forms/*.jpg` (ui-redesign-v2.md §6).
- The 5–6 old menu tests that failed in T-026 must be updated in whichever task changes the menu.

**Proposed task split (one per menu item; [PROPOSED], owner/PM to approve):**
| Task | Scope |
|---|---|
| T-028 | Page 1 Cash report + new 6-item branch menu (old pages hidden) + shared date header / past-days list — from T-026 section A |
| T-029 | Page 2 Cards (picker + one page per card) + mandatory expense category (migration, suggest, two-way links) — from section B |
| T-030 | Page 3 Account with central for branch, central manager (with debt, D-042) and owner — from section C |
| T-031 | Page 4 Suppliers (list with debt, person page, card payment) |
| T-032 | Page 5 Personnel (list with remaining salary, person window, advance ↔ card) |
| T-033 | Page 6 Send files (one page) |
| T-034 | Owner menu: Summary, Reports per category/person/month, Settings (merge categories, restriction switch) |

T-026: proposed status «cancelled — superseded by D-042 / T-028–T-030»; its code stays in the working tree (uncommitted) as source for T-028–T-030. PM/owner decide.

## 8. Test results
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | Working tree (incl. uncommitted T-026 code): 346 run, FAILED (failures=5, errors=1) — the same old menu tests listed in T-026 §8; the same 4 test classes on committed code (HEAD, clean worktree): 50 run, OK. check: no issues; makemigrations --check: no changes. Docs change no code. |
| Secrets scan | staged diff | no secrets found (hits only: moved rule text, local run URL) |
| Manual/UI | — | not applicable (docs only) |

## 9. Open issues
- ui-redesign-v2.md §6 points 1–7 need owner answers before T-028.

## 10. Next step
PM/owner: approve the task split and answer §6 of ui-redesign-v2.md; then T-028.
