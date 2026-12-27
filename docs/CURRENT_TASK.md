# Current task

Pointer only. Details live in the task file.

| Field | Value |
|---|---|
| Active task | [T-095 — Overnight: navigation, dish analysis, warehouse, charts](tasks/T-095-overnight-nav-dishes-warehouse-charts.md) |
| Status | review |
| Next step owner | Owner (T-095 urgent fix fc66699: run `dorin-update` on the server again — warehouse/0010 now passes `migrate` on PostgreSQL (W-118); T-095: phone + tablet + desktop look of the pages in the task file §8 (Claude Code saw desktop only); fill koobideh; define the interchangeable groups and link «پشت‌چرخی»; decide the 3 open items (branch «ثبت خرید», missing invoice numbers, «+ تعریف جدید» on money pages); dev DB migrated, backup `backups/pre-T095/`; server update later with the 4 migrations in the task file §6; T-094: phone + desktop look of branch «موجودی / شمارش / ضایعات» (Fatemi manager), «آنالیز غذاها», «کوبیده» (fill it), code 200, confirm code 2, «کالا و قیمت خرید» (central manager), central «ضایعات» choice, the switches on «انبار»; dev DB migrated, backup `backups/pre-T094/`; server update later with the 5 migrations in the task file §6; T-093g: phone + desktop look of «گروه‌ها», the item form and the group buttons, then add the real groups; dev DB migrated, backup `backups/pre-T093g/`; server update later with `warehouse/0005` + `0006`; T-093f: phone + desktop look of the box «فایل فروش» in «گزارش صندوق» with one real Sepidz file of each layout; nothing to do on the server; T-093e: phone + desktop look, then the one server update — the 12 migrations are listed in the task file §7; T-093b: first count of central, phone + desktop look; dev DB migrated, backup `backups/pre-T093b/`; T-093c: phone + desktop look, one real sales file of each layout, display names; dev DB migrated, backup `backups/pre-T093c/`; T-093a: phone + desktop look of «خرید مرکزی» → «ثبت خرید», «کالاها و قیمت‌ها» (additives, additive rows, «خروجی دوم», «بازده واقعی»), «در انتظار شما»; define the additives and set «خروجی دوم»; dev DB migrated, backup `backups/pre-T093a/`; T-092b: phone + desktop look of the home charts, «آمار بازدید سایت», the exits window; tick central counterparties per branch manager in the user form and look as that manager; local preview `.\scripts\run_dev.ps1` (dev DB migrated, backup `backups/pre-T092b/`); T-092: phone + desktop look of «شروع از این موجودی», «کالاها و قیمت‌ها», «فروش به شعبه» and the item invoice on the branch side; enter the prices; «شروع رسمی» when ready — no server update in this task; T-091b: tag `v1.8-final` = the commit for the 1.8 server update — after `dorin-update`, phone (iPhone Safari) + desktop look of the home tiles (no picture over an amount) and the date tabs at 100% / 125% / 150%; T-091: tag `v1.8-warehouse-preview` — after `dorin-update`, look at «انبار» on phone + desktop in each role (owner, central manager, a branch manager, partner, accountant); T-090: version 1.8 tagged `v1.8` — run `dorin-update`, then the read-only checks in the T-090 task file §10; phone + desktop look of the card summary, 🗑 and «حذف‌شده‌ها», «نظرات مشتریان»; T-089: version 1.7 tagged `v1.7` — run `dorin-update`, then the read-only checks in the T-089 task file §10; phone + desktop look of the changed pages; «شروع از این موجودی» where needed; answer the 2 cleanup questions in BACKLOG §3; T-088: version 1.6.1 tagged `v1.6.1` — run `dorin-update`; if the site section says «به سایت وصل نیست», `systemctl restart dorin` once; phone + desktop check of the home windows, preview «بازگشت به برنامه», «مرجوعی بار»; T-083: the read-only checks in its task file after the update; T-087: decide about the old rejected exits later; T-086: phone + desktop look; T-085: 16 choices approved — start the contest and enter Mehr / Aban / Azar 1405, phone + desktop check; T-084: look at the new home on phone + desktop, pick each partner's letter (A / F / M) in the user form; T-083 step 2 on hold; T-081: add the 2 names to `.env.example`, real values in the server `.env`, `manage.py site_feed_check`, phone / desktop check; T-077: create the accountant user, phone / desktop check, the 3 choices in §6; T-076: defaults approved (D-097), phone / desktop check of the 4 titles and «قرض کالا»; T-075: /task-close, then phone / desktop check of «طرف‌حساب‌ها», write-off, «خرید مرکزی»; T-074: choose the Shahin «O» manager in the user form; phone / desktop check of exits per manager, salary read only, cashier window, real balance edit; after the next server update run `manage.py cashier_full_day_report`; T-073: phone / desktop check — owner dashboard «پاداش‌های در انتظار تأیید شما», status on the person window, تأهل / بیمه, «علت ترک کار»; T-072: phone / desktop check — login, header, «حلب», day kept between pages; T-071: phone / desktop check — card, cash, owner dashboard faster, logo unchanged; optional `manage.py check_balances` on the server after the update; T-068: phone / desktop check; T-067: phone / desktop check; T-066: phone / desktop check incl. cash day tools; T-065 / T-064: check; T-063: 2 questions) |
| Branch | feature/shahin-central-account-files |
| Updated | 1405/10/06 (2026-12-27) by Claude Code (T-095 urgent PostgreSQL fix); previous: T-095, T-094 (review) |

## Queue (not approved unless marked)

| ID | Title | Status |
|---|---|---|
| T-001 | Documentation and task-handoff workflow (incl. T-001a) | review — waiting for owner acceptance |
| T-002 | Backup and VPS-preparation plan (docs only) | review — waiting for owner acceptance |
| T-003 | Public website to VPS: decision and migration plan (docs only) | review — waiting for owner acceptance |
| T-005 | Owner controls: closings any day, exit review, owner-only supplier accounts | review — waiting for owner acceptance (questions answered in D-025) |
| T-006 | Backfill period and counterparty balances (+ T-006a owner form choice) | review — waiting for owner acceptance (questions answered in D-025) |
| T-007 | Branch dashboard: 5 tabs (layout only) | review — waiting for owner acceptance; gaps 1, 2, 5 done in T-008; gap 3 (branch confirms central invoices) done in T-012; gap 4 (text messages) done in T-009 |
| T-008 | Month sales with date picker, per-source expense form, inline invoice | review — waiting for owner acceptance |
| T-009 | Text messages from branch managers to the owner | review — waiting for owner acceptance |
| T-010 | Owner edits counterparties; Fatemi «خروج مرکزی» (+ T-010a central expense) | review — waiting for owner acceptance |
| T-011 | Personnel tab «پرسنل» (+ T-011a salary rules, + T-011b اتباع) | review — waiting for owner acceptance |
| T-012 | Central manager dashboard + central invoice confirmation | reviewed and approved by PM — waiting for owner acceptance |
| T-013 | Money-flow audit (tests + docs only) | review — gaps closed in T-014 |
| T-014 | Close the money-flow gaps C, E, G | review — refined by T-014a |
| T-014a | Separate supplier accounts and per-payment choice | review — waiting for owner acceptance (3 interpretations) |
| T-015 | Developer guide and code-cleanup review (docs only) | review |
| T-016 | Cleanup items 1, 2, 4, 5 + expense warning (D-034) | review — extended by T-016a |
| T-016a | No balance block for any money-out entry (D-034 extended) | review |
| T-017 | Claude Code automation: hooks, /task-close, finance-reviewer | review |
| T-018 | Local backup of the dev data + /migration-dry-run | review — owner registers the scheduled task |
| T-019 | Merge duplicate supplier identities | review |
| T-021 | HTTPS preparation for app.khanekababdorin.ir (docs only) | review — owner runs the steps after DNS `app` exists |
| T-022 | Public website redesign v4 applied to `src/website` | review — owner uploads the files to Plesk `httpdocs` |
| T-023 | One-command app update / rollback on the VPS (scripts + setup doc) | review — owner runs docs/deploy/update-setup.md on the server once |
| T-024 | Pilot fixes + pilot policy (D-039, D-040) | review — all parts done; owner checks on a test day; 390px browser check pending |
| T-025 | Display tweaks: date banner, larger cash totals, debt cards (D-041) | review — owner checks the look on a phone |
| T-026 | One daily page per branch (cash report, cards, central) | cancelled by owner (D-043); code reused in T-028, rest parked locally until T-030 |
| T-027 | UI redesign v2 spec (D-042), CLAUDE.md slimmed, T-026 comparison (docs only) | review |
| T-028 | «گزارش صندوق» page + 6-item branch menu + owner «گزارش صندوق» → branch | review |
| T-029 | «کارت‌ها» pages + owner feedback on T-028 (D-044) | review |
| T-029a | T-029 WARNs: POS-created day «ناقص», direct-payment double submit, rows keep their account | review |
| T-029b | `dorin-update` self-updating (installs new dorin-update/dorin-rollback, re-execs once) | review |
| T-030 | Nightly server backup: `dorin-backup` + 03:00 timer, installed by `dorin-update`; pre-update backup includes uploads | review — owner runs `dorin-update` and one test backup on the server |
| T-035 | HTTPS deploy settings, login lockout per user + IP (D-045), cleanup, slimmer CLAUDE.md | review — owner runs `dorin-update` |
| T-036 | Owner feedback (D-046): cash-report POS groups + picker, «تصمیم نامعتبر» fix, every exit pending, duplicate-expense warning, compact card rows | review — owner checks on a phone (390px) and desktop |
| T-037 | Owner feedback (D-047): rc/rp rows in the cash table, کسر/اضافه = کل صندوق − کل فیش, fixed shift columns, optional category, «پرداخت به مرکزی» label, numeric warning dates, hard delete of expenses | review — owner checks on a phone (390px) and desktop |
| T-038 | Owner feedback (D-048): manager expense delete only today/yesterday, three shift columns when ناهار + شام = جمع, «برات» out of the UI (accounting kept), no «نمایش», phone layout, dorin-backup log | review — owner checks on a phone (390px) and desktop |
| T-039 | Staff payments (D-049): «پرسنل» tab on the cards page + form on the person's page (one expense, counted once; left staff: final settlement only; overpay = warning); app version 1.0 pilot in the footer, CHANGELOG, tag v1.0-pilot | review — owner checks on a phone and desktop; `dorin-update` prints the version |
| T-040 | Pilot (D-050): future dates = owner only (managers refused on the server); «پرداختی وجه مانده» saved without an earlier «وجه مانده» (warning) | review — owner checks a test day |
| T-041 | Phone layout real cause (cash-table columns, LTR cells in stacked cards, cards totals; checked at 360/390 px), CSS/JS cache-busting + sw v15, logo + gold Nastaliq wordmark + «سامانه مدیریت», daily login sentence, version badge, owner sources/POS sub-tabs | review — owner runs `dorin-update`, checks on the phone; tab-order question |
| T-042 | Owner (D-051): monthly salary cycle (last month unsettled → payments settle it; split above its remaining), «مساعده» / «تسویه حقوق» / «تسویه حقوق کامل», 5-day advance warning (block after pilot), half-day آف / مرخصی, leave without cap (deducted above allowance), no attendance = full month, managers ✎ edit/delete own branch (pilot), branch on pending invoices, version 1.1 | review — owner checks on phone and desktop |
| T-043 | Owner (D-052): docs/PILOT_RELAXATIONS.md «موارد پایلوت» (every pilot relaxation, restricted later only with owner approval; linked from CLAUDE.md / AGENTS.md) + owner ✎ on central payments keeps the double-use cap | review |
| T-044 | Owner (D-053): server backup kept as T-030 (03:00, 30 daily + 12 monthly); `db.dump` custom format, `install-backup.sh`, pull-only key option, `pull-server-backup.ps1` → `backups\server` (30), docs/deploy/backup-setup.md | review |
| T-045 | Owner: docs/BACKLOG.md (all open items, ticked by every task; linked from CLAUDE.md / AGENTS.md), cleanup re-check (T-035 parts already done), 4 unused helpers + 1 unused template removed, uncertain list for the owner | review |
| T-030…T-034 | UI redesign v2, one task per menu item (see T-027 §7) — ID T-030 now used by the backup task; PM to renumber | approved by owner (D-043), not started |
| T-047 | Grace leave/off rule, half-day hire / «ترک کار» dates, name-only lists + action-first windows, dashboard review fold (D-056) | review — owner checks on phone and desktop |
| T-048 | Real Jalali month lengths for pay; full month = fixed salary; daily = salary ÷ days of that month (D-057) | review — owner checks |
| T-049 | Central staff paid by Fatemi (one record, lowers Fatemi's debt to central), personnel with missing data (pilot A10), cash-report counterparty picker (D-058) | review — owner phone + desktop check |
| T-058 | Job role as free text with dated history; overtime only on cashier dates (D-070) | review — owner phone + desktop preview |
| T-057 | Cards «پرداخت به تأمین‌کننده» (مرکزی / شعبه first), پاداش / جریمه, job role + cashier overtime (D-067..D-069; roles changed by T-058) | review — owner phone + desktop preview, §5 questions |
| T-095 | Overnight: navigation, dish analysis, warehouse groups, interchangeable items, «بدون هزینه», charts (D-116); version stays 1.8 | review — owner look on phone / tablet / desktop, 3 open items |
| T-094 | Branch cold storage connected to nightly sales (D-115); version stays 1.8 | review — owner look, fill koobideh |
| T-092 | Fixes (start preview, home debt tile today, check_balances snapshot) + warehouse stage 1: items / prices (owner), «فروش به شعبه», «شروع رسمی» (D-108); version stays 1.8 | review — owner phone + desktop look, enter prices |
| T-093b | Central stock, weekly count, waste, item on «مرجوعی بار», «شروع از این موجودی», owner delete / restore (D-112); version stays 1.8 | review — owner phone + desktop look, first count |
| T-093g | Warehouse groups managed by the owner (D-114); version stays 1.8 | review — owner phone + desktop look, add groups |
| T-093e | Look check of every page + cleanup before the server update; version stays 1.8 | review — owner phone + desktop look |
| T-093c | Shortages always red, guess removed, «پوزهای X» owner only, display names, messages with recipients, Sepidz sales files + «تحلیل فروش» (D-111); version stays 1.8 | review — owner phone + desktop look, first real sales file |
| T-093a | Warehouse stage 2 first half: item groups / owner-only additives, «ثبت خرید» (one supplier invoice, no payment), latest purchase price on branch lines, 25 % lock, packs, second output (D-110); version stays 1.8 | review — owner phone + desktop look, define additives |
| T-092b | Four corrections: combined home charts (axis outside the bars; manager own branch only), «آمار بازدید سایت», exits window A F M O H, central debt of ticked counterparties for branch managers (D-109); version stays 1.8 | review — owner phone + desktop look, ticks per manager |
| T-089 | Access, balances, «شروع از این موجودی», bulk clear of pending invoices, look, cleanup (D-105); version 1.7 | review — owner `dorin-update` to `v1.7` + checks in the task file §10 + phone look |
| T-088 | Fixes after v1.6: home windows, preview «بازگشت به برنامه», site comments button, counterparty scroll, daily chart removed, «مرجوعی بار» (D-104); version 1.6.1 | review — owner `dorin-update` to `v1.6.1` + real phone check |
| T-073 | Personnel: «علت ترک کار», «وضعیت تأهل» / «بیمه», owner approval of manager / partner bonuses (D-092) | review — owner phone + desktop check |
| T-056 | Owner UI fixes: date chip, one cash row per inflow, dark past-day boxes, compact person panel | review — owner phone + desktop preview |
| (queued) | Cleanup item 3 of the T-015 report: expense create/void logic into branch services (R2) | queued — deferred by the owner, not approved |
| — | Next Phase 1 step: depends on owner decisions in CLAUDE.md §17 (deployment, website release path, legacy receivables, …) | waiting for owner |

Rules: one active task at a time. PM changes the active task; Claude Code updates only Status, Next step owner and Updated.
