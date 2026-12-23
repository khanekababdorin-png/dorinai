# T-087 — Fewer approvals

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/02 (2026-12-23) (direct prompt to Claude Code) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/02 (2026-12-23) (the prompt itself: exits / expenses without approval; old REJECTED exits not counted) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-102; supersedes the approval parts of D-023 (T-005 exit review), the T-008 expense review, D-046 (T-036 «every exit pending»), T-084 `APPROVED_FOR_HOME`. Unchanged: D-092 (bonus approval), D-084 / D-084a (central invoice two sides), D-096 (goods loan) |

## 1. Goal (هدف)
All branches; owner, partner and manager views. (1) Exits count and show as soon as they are recorded, no owner
approval. (2) No owner approval of expenses; old pending ones stay «بررسی‌نشده» for a later AI review. (3) New window
«خرج‌های نیاز به بررسی» (owner + partners, ≤ 5 a week). (4) Bonus, central invoice and goods-loan approvals unchanged.
Keep it simple: the owner updates the server tonight.

## 2. Acceptance criteria
- [x] Checked WORKLOG / BACKLOG first: nothing of T-087 was built before (BACKLOG «next — T-087» only) → no duplicate.
- [x] Exits: no new ExitReview row, no pending step, no decide path; partner own total + all exit totals = every live exit (old pending / no status included); old REJECTED left out and listed for the owner.
- [x] Card / cash balances unchanged — before / after on the same invented data (old code vs new code), §7.
- [x] Who may record / see exits (T-074) unchanged (T-074 tests green).
- [x] Expenses: approval queue, buttons, menu items, counts and «منتظر شما» chips removed; old pending stay `pending` = «بررسی‌نشده»; nothing deleted.
- [x] «خرج‌های نیاز به بررسی»: owner + partners home, in the place of the old notice; managers never; ≤ 5 a week, strongest only, never filled; big date / amount / branch; tap = description, card, who recorded, one-sentence reason; «دیدم» per user; rules in ONE module; tried on invented data (§7).
- [x] Home page not slowed (≤ 5 queries for the window; rules ≈ 6 ms on 1,300 rows).
- [x] finance-reviewer.md updated; finance-reviewer run.

## 3. Constraints
No server update. No change to bonus / invoice / goods-loan approvals. Nothing deleted from the data. One new migration
(label + the «دیدم» table).

## 7. Implementation report (گزارش اجرا)
**Exits** — `finance.services.counted_exits` is THE rule of which exits count in exit totals (live; all review statuses
except an old REJECTED). Used by `partner_exits` and `home_exits` (owner / partner / manager windows). `rejected_exits`
lists the old rejected ones (owner's home «خروج‌ها»: one line + a table in the sheet). `on_exit_saved`, `decide_exit`,
`pending_exit_count` and `APPROVED_FOR_HOME` removed. The card row no longer shows «در انتظار تأیید / تأیید مالک»; an old
rejected exit shows «رد مالک — در جمع خروج‌ها حساب نمی‌شود». The exits statement shows who recorded and when.
Card balances, `computed_balance`, `source_status`, `CardDay` and the card's hidden-exit total are not touched
(they never read ExitReview). «خروج مرکزی» (central expense) not affected.

Before / after (same invented data, opening 10,000,000; exits A 100,000 pending, A 200,000 approved, F 400,000
owner-recorded, M 800,000 no status, M 1,600,000 rejected) — run on a temporary copy of the old code and on the new code:

| | old code | new code |
|---|---|---|
| card balance (`computed_balance` / `source_status`) | 6,900,000 | 6,900,000 |
| box A / F / M | 300,000 / 400,000 / 2,400,000 | 300,000 / 400,000 / 800,000 |
| A + F + M | 3,100,000 | 1,500,000 (rejected 1,600,000 left out) |
| partner A own total (old rule: approved only) | 200,000 | 300,000 |

Dev database: no exits at all, so no real rejected exit to list here; on the server they appear on the owner's home
(«خروج‌ها» → «خروج‌هایی که قبلاً رد کرده بودید»).

**Expenses** — `review.decide`, `revoke`, `pending_count` removed; `on_expense_saved` keeps writing the marker
(`pending` label now «بررسی‌نشده», migration `branch/0030`). Owner pages / URLs removed: `/owner/expense-reviews/…`,
`/owner/standing-approvals/…/revoke/`, `/owner/exit-reviews/…` and their 6 templates. Owner menu: the heading
«بررسی و پیام‌ها» is now «پیام‌ها» (messages only). «منتظر شما»: no «خروج» / «خرج» chip.

**«خرج‌های نیاز به بررسی»** — `apps/branch/expense_flags.py` (ONE module, constants at the top, entry `week_flags`,
pure `score_expenses` that an AI can replace). Week = Jalali Saturday–Friday; an expense belongs to the week of its last
event (date / recorded / changed). Rules: (1) ≥ 3 × the branch's usual for the kind AND ≥ 1.5 × its largest in 90 days;
(2) the same against the other branches (only when the branch's own history does not hold such amounts); (3) duplicate:
same branch, ≤ 1 day apart, same amount, similar description, not routine (< 3 similar in the 30 days before); (4) large
(≥ 20,000,000 and ≥ 3 × the branch's usual) with an empty / generic description; (5) recorded or changed ≥ 10 days after
its date, not by the owner. Floor 3,000,000 rial; history rules need ≥ 6 earlier expenses of the kind (≥ 30 in the
branch for rule 4). Never salary / staff payments, «پرداخت به مرکزی» expenses, voided ones, exits, the central office.
`ExpenseFlagSeen` = «دیدم» per user (`home:flag_seen`, POST, owner / partner, other branch 404).

Invented data (3 branches, 12 kinds, ≈ 93 expenses a week, 26 weeks, 13 measured weeks, a few planted anomalies):
seed 1: 0–3 items a week, average 1.6 (20 of 21 shown were planted anomalies); seed 2: 0–2 a week, average 1.1
(11 of 14 planted). Never more than 5. A first version gave 2.5 a week with many false alarms on «متفرقه» / «تعمیرات»;
the «largest in 90 days» condition removed them. Note: while managers enter many old days (backfill period open, D-079),
rule 5 will show those first.

Look (own choice, reported): the window uses the home's raised-window style; date / amount / branch in large text;
details open in place (works without scripts); 52px tap rows; «دیدم» = 44px button.

## 8. Test results (نتیجه تست)
Full suite once at the end: **782 run, 782 passed, 0 failed** (`manage.py test --parallel`); `manage.py check`: no issues;
`makemigrations --check --dry-run`: no changes. Related tests during work: 159 OK; `branch.tests_t087`: 9 OK. (W-101)

## 9. Open issues
- finance-reviewer: PASS, no BLOCKER. WARNs: (1) «خروج مرکزی» (central expense, owner-only box and chart) still counts an
  old REJECTED one — T-087 applied the rule to the partners' exit totals only; owner to confirm (question in the report).
  (2) A manager's home «خروج‌ها» leaves out an old rejected exit while the cards page still lists it (with the label
  «رد مالک — در جمع خروج‌ها حساب نمی‌شود»). (3) «دیدم» writes no audit row (a personal view choice, not business data).
- Phone (390px) + desktop look of the new window by the owner.
- The old rejected exits: owner decides later (a later task can add «حساب شود / باطل شود»).
- (Answered 1405/10/03 (2026-12-24), D-103, in T-083 step 2: WARN (1) — the rejected «خروج مرکزی» stays counted for
  now; WARN (2) — the manager's label stays; «late only» items now rank last in «خرج‌های نیاز به بررسی».)

## 10. Next step
Owner: update the server (runs migration `branch/0030`), look at the home on phone + desktop; then version 1.6.
