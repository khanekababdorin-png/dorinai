# T-084 — New dashboard home, part 1 of 2

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/02 (2026-12-23) (direct prompt to Claude Code) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/02 (2026-12-23) (prompt + 4 answers, D-099) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-099; D-093 (T-074 exits), D-073 / D-085 (card warnings), D-096 (Central account), D-094 (counterparties); design `docs/design/dashboard-v2-sample.html` |

## 1. Goal (هدف)
A new home page for the owner, the partner and the three branch managers (Shahin, Shahrara, Fatemi): last night's real
sales shown large and calm, the main balances in raised windows, details one tap away. Display and navigation only.
Part 2 (T-085): sales contest, targets, charts, central-expenses window.

## 2. Acceptance criteria (from the owner's prompt)
- [x] Cash report: labels right, every «+» in one fixed column, no wrap under the label (all branches, phone + desktop).
- [x] Windows in order a) sales b) account with Central c) counterparties d) exits e) card shortages, by role.
- [x] 15:00 Tehran rule; missing report = «داده ثبت نشده»; کسر / اضافه always in words; no total of the three branches.
- [x] Exits strictly by T-074; approve / record only where the right already exists; no window for «هیچ».
- [x] Card shortages: owner + partner only, hidden when none.
- [x] Owner: one «منتظر شما» line; nothing needed removed (moved list in §7).
- [x] Every number from the existing service functions; server-side access; no other branch's data in a manager's HTML.
- [x] Tests for roles, isolation, 15:00, debt order, missing report, numbers; speed before / after.
- [x] Offline, no outside library, prefers-reduced-motion, RTL, 360–390px + desktop.

## 3. Constraints
No calculation, balance, permission or stored record changes. Central manager and accountant pages unchanged.
T-083 step 2 (version 1.6) on hold until the owner says OK.

## 6. Questions for PM / owner (asked and answered 1405/10/02)
1. Which letter is the partner's own exit? → **The owner picks it in the user form** (A / F / M; display only).
2. «فروش» figure? → **«کل صندوق بعد از مرجوعی»** (the former owner dashboard's «فروش»).
3. Old dashboard items without a window? → **A closed «سایر» part at the bottom.**
4. Partner month total? → **Only approved exits.**

---
<!-- Below: written by Claude Code. -->

## 7. Implementation report (گزارش اجرا)
- Inspected first: WORKLOG / BACKLOG for an earlier dashboard v2 or T-084 (none; `ui-redesign-v2.md` is a different,
  not-built plan), the approved sample, the owner dashboard, cash report, exit rules (T-074), counterparty and Central
  balance services.
- **New app `apps/home`** (no models): `services.report_day` (15:00 rule), `home_locations` (who sees which branch),
  `build` (reads only allowed branches; every figure from existing functions), view `home:dashboard` (`/home/`, partner
  + managers; others 404). `owner:dashboard` renders the same page for the owner.
- **Service additions (read only, no figure changes)**: `branch.cash.DayTotal.sales` (same formula as
  `day_summary.sales`); `parties.services.branch_supplier_debts`, `largest_debt_first`; `finance.services.home_exits`.
- **Owner answers built**: partner letter in the user form (`accounts.forms`, field `exit_letter` already existed — no
  migration; `exit_scope` ignores it for partners, so access is unchanged); approved = owner-approved or legacy «ثبت مالک».
- **Navigation**: `/` → `/home/` for managers and partners (was the cash report); «داشبورد» first in the manager menu
  and in the partner switcher; «تأیید» of an exit on the home page returns to the home page (`next`, local only).
- **Look**: `static/css/home.css`, `static/js/home.js` (switch + detail windows; without scripts all content is on the
  page), static isometric drawings (`templates/home/_art.html`, from the sample, one drawing for every branch, no smoke /
  pulse / confetti / spinning), approved boteh pattern copied unchanged to `static/img/`, dimmed by a ruby veil. Motion:
  one soft rise on load and a press-down on tap; none with prefers-reduced-motion.
- **Removed from the dashboards / moved** (owner page):
  - «مجموع سه شعبه» (sales and expenses totals) — removed (owner: no total of the three branches).
  - Per-branch «فروش» cards → window a). Debt cards «بدهی شعب به مرکزی» → window b) (its «جمع طلب مرکزی از شعب»
    stays on «حساب شعب با مرکزی»); «بدهی مرکزی به تأمین‌کنندگان مرکزی» → window c) (Central tab; total stays on
    «مانده‌ی همه‌ی حساب‌ها» / «خرید مرکزی»).
  - «خروج شرکا» boxes → window d) (owner total = the same boxes).
  - «کسری تجمعی کارت‌ها» alert → window e).
  - Pending bonuses, cash shortages «دیدم», pending central invoices + change proposals, exits / expenses to review,
    «نظر جدید» → «منتظر شما» (same forms, in detail windows, or a link to the existing review page).
  - Daily expenses per branch, month-to-date strip (with «ریست» and «سقف کسری روزانه»), smart guess, central expenses
    paid from branch sources, site section, links «داشبورد مرکزی» / «حساب شعب با مرکزی» → closed «سایر».
  - The 4th card «مرکزی» (counts + links) → «منتظر شما» + «سایر» links. Date picker → not on the home (history behind a
    tap; `?date=` still works in the address).
  - The former page is still reachable at `/owner/old-dashboard/` (link at the bottom of «سایر») until T-085.
- Files: see the commit (`git show --stat`).

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Related tests during work | `manage.py test apps.home` (+ the touched modules) | 15 new T-084 tests pass |
| Full suite (once, end) | `manage.py test --parallel` | **742 passed, 0 failed** |
| Django check | `manage.py check` | no issues |
| Migrations | `manage.py makemigrations --check --dry-run` | No changes detected (no migration in this task) |
| Older tests updated | 17 tests that read the former dashboard / the old manager landing | items that moved are checked on the new page; former-page internals (totals, boxes, four cards) on `/owner/old-dashboard/` |
| Bug found by the visual check, fixed | owner exits window per-letter chips showed ۰ | fixed in `home_exits`, test added |
| Speed, dev DB, median of 5 (same run) | test client | owner home **127 ms / 299 queries** vs former page 89 ms / 214 queries (first baseline before any change: 249 ms / 214 — machine was busier); managers' home 18–23 ms / 39–43 queries vs their former first page (cash report) 28–32 ms / 50–63 queries |
| UI | headless Edge, 390px (iframe) + 1280px, test data | three sales windows on the first phone screen; cash «+» column straight; no browser extension connected, so no live click-through |

## 9. Open issues
- finance-reviewer (/task-close, 1405/10/02): **PASS, no BLOCKER**. WARNs: (1) owner statement could list exits whose
  title was later removed from a branch while the total did not → fixed (statement built from the same box titles);
  (2) `partner_exits` docstring said «OWNER ONLY» → updated; (3) no test for the new local-only `next` of
  `exit_review_decide` → test added (foreign URL falls back to the review list); (4) a partner's own figure leaves out
  exits with no review row at all (recorded before T-005) — consistent with D-099, left as is.
- `/owner/old-dashboard/` is a temporary safety copy; remove in T-085.
- The dev database has no cash reports, so the local page shows «داده ثبت نشده» everywhere; the windows with figures
  were checked with test data.
- T-071 leftover (owner page queries) is partly unchanged: the counterparty lists use the one `account` calculation per
  account (now also for the three branches).

## 10. Next step
Owner: look at the page locally (phone + desktop), pick each partner's letter in the user form, then decide T-085.
