# T-052 — Compact cash / card pages, absence by date

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/26 (2026-12-17) (prompt given directly to Claude Code) |
| Written by | Claude Code (no PM file; the owner's prompt is §1) |
| Approved by | Owner, 1405/09/26 (2026-12-17) (the prompt; item 4 = «OWNER DECISION») |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-062 (new); D-061 / T-051; D-044, D-046(4) / T-036; T-050 §7 point 5 |

## 1. Goal (owner prompt, short)
All 3 branches + central where relevant, mobile first, must stay readable:
1. Cash and card pages: each item one horizontal row, details open with + / an expander, so first to last item fits
   on a phone. The date sits next to the page / section title and clearly looks changeable; no separate big date
   fields. Example: EO card header = «EO» right, date left; no extra notes under کسر / اضافه.
2. Past days under cash / card: each day a slim but bold box; no «محاسبه‌ی سیستم» text. Cash: date + sales amount
   (larger) + کسر red / اضافه green. Cards: date + real balance (not entered → «ناقص» warning) + small کسر / اضافه
   under it, only when the real balance is entered.
3. Remove the notes at the end of the «حساب با مرکزی» table; remove the branch selector in the owner cash report.
4. OWNER DECISION: absence also per date (same page / pattern as T-051 off / leave, half day allowed); salary rules
   unchanged; old count-only records untouched. New D-number (D-062).

Duplicate check (WORKLOG / BACKLOG / code): only the one-line saved rows on the card pages existed (T-036, D-046(4));
everything else was new.

## 2. Acceptance criteria
- [x] Date chip beside the section title on the cash report and every card page (tap = calendar, → / ← day, «امروز
      نیست ↺» on a past day); the big date block, the separate date field and the per-form date banners removed.
- [x] Card page: entry forms closed by default (+ هزینه …), saved rows one line, real-balance correction behind ✎,
      the «در گزارش صندوق» and formula notes removed.
- [x] Cash page: column hints removed; on phones ✎ / ✕ are icons on the row's line; اضافه green, کسر red.
- [x] Past-day boxes as specified (cash: «کل صندوق» as the sales figure; cards: real or «ناقص», diff only with real).
- [x] «حساب با مرکزی»: formula note removed (branch page and owner view share `central/_balance.html`).
- [x] Owner menu «گزارش صندوق» = the three branches only (`owner:cash` URL still works).
- [x] Absence per date, half day; deduction unchanged for whole days; old counts kept; monthly form removed.

## 5. Implementation report (Claude Code)
- Personnel: `AttendanceDay.Kind.ABSENCE` (migration 0009, choices only); `services.month_absence`,
  `has_off_leave_dates`; `month_salary` derives each kind on its own; absence deduction `half_day_pay`; off rule
  limited to off↔off and off↔leave. Removed: `AttendanceForm`, `AbsenceForm`, `views.attendance_edit`, URL
  `personnel:attendance`. Page title «آف، مرخصی و غیبت»; person window link «ثبت آف / مرخصی / غیبت (با تاریخ)».
- UI: new `templates/branch/_datechip.html`; `finance/card.html`, `branch/cash.html`, `central/_balance.html`;
  `finance/cards.past_days` adds `real` / `diff` (`amount` unchanged); `core/context_processors.owner_groups`; CSS.
- Interpretations (owner may change): «sales amount» = the day's «کل صندوق» (the figure the old list showed); the
  compact layout applies to the cash and card pages named in the prompt (other pages with a date filter unchanged).

## 6. Test results
New `apps/personnel/tests_t052.py` (3: absence dates / old counts, page in branch + central, card past days). Older
tests adjusted (superseded notes): `personnel/tests.py`, `tests_t051.py`, `tests_t047.py`. Related during work:
personnel 90 OK; `apps.branch apps.finance apps.central apps.core` 268 OK. Full suite once, `manage.py test apps
--parallel`: **495 tests OK**; `check`: no issues; `makemigrations --check --dry-run`: no changes.

## 9. finance-reviewer (PASS)
- Fixed: DEVELOPER_GUIDE absence line marked superseded; test for card past days («ناقص», diff) added.
- WARN kept: card past days compute `card_day` and `card_balance` per day (speed only, 30 days; acceptable in the pilot).

## 8. Open issues / next step
- Owner: preview on phone + desktop (steps in the report).
- T-050 §7 points 3, 4, 7, 8 still open.
