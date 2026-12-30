# BACKLOG — open items (DORIN AI)

Created 1405/09/26 (2026-12-17), T-045 (owner). One list of everything still open, collected from `docs/WORKLOG.md`,
`docs/CURRENT_TASK.md`, the task files' «Open issues», `docs/STATUS.md` §17 and `docs/PILOT_RELAXATIONS.md`. The
sources stay the reference for details; this file is the checklist.

**Rule for every future task:** when a task finishes an item here, tick it in the same commit (`[x]`, date, task id) —
never delete the line. A new open item found by a task is added here. Pilot relaxations are listed only as a pointer;
their rows live in `docs/PILOT_RELAXATIONS.md`.

Status words: **owner** = waiting for the owner (action, check or decision) · **PM** = waiting for the project manager ·
**decided** = approved, not built · **proposed** = idea, not approved · `[x]` = done.

## 1. Owner actions on the server / Windows

- [ ] **owner** — T-105 part A (D-121): after the next `dorin-update`, rename the existing sales files on the server: rehearsal, `--apply`, check, one `dorin-backup`, one pull on the PC — exact commands in docs/tasks/T-105-sales-dates-and-warehouse-items.md §5; then «منتظر شما» → «تاریخ فایل فروش».

- [ ] **owner** — `dorin-update` on the server, then the two `install` lines of docs/deploy/update-setup.md §6 once (T-029, T-029b).
- [ ] **owner** — after `dorin-update`: `manage.py check --deploy` shows no issues; if not, send the warning code only (T-035).
- [ ] **owner** — first test backup: `systemctl start dorin-backup` + log check; `df -h` after a few weeks (T-030).
- [ ] **owner** — pull-only key on Windows + server steps (`install-backup.sh --pull-key …`), first restore test; the Windows task logs FAILED until then (T-044, D-054, docs/deploy/backup-setup.md).
- [ ] **owner** — off-site backup to cloud storage: provider and cost approval (D-021, T-030, T-044).
- [ ] **owner** — branch-manager accounts for Shahrara and Fatemi (STATUS §17.1).
- [ ] **owner** — upload `src/website` to the host (T-022); live website forms need a functional check (STATUS §19).
- [ ] **owner** — the live T-029 bug «owner could not open the branch-central page» was not reproduced: send the link, screenshot or `journalctl -u dorin` line (T-029 §9). (1405/09/29, T-067: probably the same cause — the owner's «شعب و مرکزی» branch links opened the cash report; fixed. Check after the next `dorin-update`.)
- [ ] **owner** — T-088: after `dorin-update` to `v1.6.1`, if «سایر» → «سایت، نظرات و آمار» says «به سایت وصل نیست», run `systemctl restart dorin` once (the service reads `.env` only when it starts).

## 2. Owner checks (phone 390px / desktop)
- [ ] T-104 (D-123): phone + tablet + desktop — «سهم خروج‌ها» as a partner and as O / H (only «به نسبت سهم»), as owner (tap a card: the records); the home «خروج‌ها» window as partner / manager; «خروج کالا» as central manager (link on «انبار»); the dish page ✎ name; the warning window on a card page (a 10× amount); «منتظر شما» → «ثبت با وجود هشدار». Back up the dev DB and run `manage.py migrate` (warehouse/0017); then `manage.py check_balances` (0 different). Not seen in a browser by Claude Code.
- [ ] T-105 part B: phone + desktop — «کالاها و قیمت‌ها» → «نیاز به تکمیل» (fill sizes / prices, one save), an item page «بستهٔ خرید», «خرید کالا» with a packaged item (packages, change the content, loose, live total, price per package); confirm or correct the marked sizes (قاشق، چنگال، ظرف زیتون / ماست خیار / سوپ / خورشتی، آملون، سس مایونز) and fill the «؟» ones.
- [ ] T-105 part A: phone (390px) + desktop — «فایل فروش» (no date field; several nights at once), the box in «گزارش صندوق» (only «ثبت شد»), as owner «منتظر شما» → «تاریخ فایل فروش» (one tap confirm / another day), the file page (how the date was found, «برگرداندن فایل» of a voided file).
- [ ] T-102: phone (390px, iPhone Safari), tablet (820px) and desktop — «سهم خروج‌ها» (owner, a partner, O, H: new labels, «جمع برداشت»), «سهم‌ها و شروع» (labels «کل برداشت … تقسیم‌نشده بر سهم», the live preview, the block «شروع از اول ماه» for a mid-month start), the dashboard after choosing an old day on the cash page (cards unchanged, card links open today). Claude Code could not look: starting the app on a separate test database was refused.
- [ ] T-099: phone (390px, iPhone Safari), tablet (820px) and desktop — «انبار» as owner (box «برای بررسی شما», «موجودی همه‌جا», «کسری و اضافه», «تنظیمات انبار»), central manager (menu «شعبه‌ها، خرید، انبار، بیشتر», «خرید کالا» + the two other purchase pages, item invoice with + / − and «دیروز / پریروز»), a branch manager (count one item per page + summary, waste tiles, «پشت‌چرخی»), partner; «آنالیز غذاها» (one list, gram / count, «+ ردیف», koobideh dishes 5 / 30 / 4); fill koobideh on dishes 5 / 30 / 4. Claude Code checked 390 / 820 / 1280 px in headless Edge on a copy (no real iPhone).
- [ ] T-100: phone (390px, iPhone Safari), tablet (820px) and desktop — «سهم خروج‌ها» (as owner, a partner, the O manager), «سهم‌ها و شروع» (enter the three openings when ready: until then no red and no balance), «خروج کالا» (a partner from central, the Fatemi H manager from the branch), the «توضیحات» box at the bottom of «گزارش صندوق», «همه‌ی پیام‌ها» as a partner, the central-expenses window; choose a past day and move between pages — the day must stay. Pick the O / H letters in the user form of the Shahin / Fatemi managers (exit access «فقط خودش») so they see their group.
- [ ] T-095: desktop + phone (390px, iPhone Safari) and tablet (820px) — «آنالیز غذاها» (row editor, search, «+ تعریف جدید»), «کوبیده», «کالاهای جایگزین», branch «ضایعات» → «پشت‌چرخی», «فروش به شعبه» with «بدون هزینه» and «احتمالاً باری ثبت نشده», the merged POS card, the home charts (million toman), «آمار بازدید سایت». Claude Code saw desktop width only (window not resizable); charts not seen with data. Fill koobideh; define the interchangeable groups and link «پشت‌چرخی».

- [ ] T-091b (tag `v1.8-final`): phone (iPhone Safari) + desktop — home tiles: no picture over an amount (owner, partner, branches); date tabs on windows and timelines one clean shape at 100% / 125% / 150%.
- [ ] T-094: phone (iPhone Safari) + desktop — branch «موجودی» / «شمارش» (three inputs) / «ضایعات» as the Fatemi manager, «آنالیز غذاها», «کوبیده», «کالا و قیمت خرید» (central manager), central «ضایعات» choice, switches on «انبار»; fill koobideh and code 200; confirm code 2 (کباب بره → راسته). Claude Code could not open a browser in T-094.
- [ ] T-093g: phone (iPhone Safari) + desktop — «انبار» → «گروه‌ها», «کالاها و قیمت‌ها» group buttons, item form (group first, «+ گروه تازه»), group buttons on «ثبت خرید» / «فروش به شعبه» / موجودی / شمارش / ضایعات; then add the real groups (e.g. disposables, dry goods). Claude Code could not open a browser in T-093g.
- [ ] T-093f: phone (iPhone Safari) + desktop — «گزارش صندوق» → box «فایل فروش» under «مصرف ذغال»: one real Sepidz file of each layout, replace, a file named with another date; type a number, upload, the number must stay. After the first night on the server: the file in `D:\dorinai\backups\server\sales-files\<branch>\<1405-MM>\`. (1405/10/09 T-105: the folder is now `sales-files\<branch>\1405-10-02.xlsx`; no notes / choice in the box any more.)
- [ ] T-093e: phone (iPhone Safari) + desktop — home tiles at 100 / 125 / 150 %, «همه‌ی روزها», void records, long amounts.
- [ ] T-093b: phone (iPhone Safari) + desktop — «انبار» → مرکزی: first count, difference while typing, «ثبت ضایعات», history of an item, «مرجوعی بار» with an item, «شروع از این موجودی» and its undo, owner delete + restore
- [ ] T-093c: phone (iPhone Safari) + desktop — supplier tiles, «پیام‌ها» (send, reply, file), display names in the user form and «نام خروج‌ها», «فایل فروش» with ONE real Sepidz file of each layout (the reader was tested with invented files only), «تحلیل فروش», free space line.
- [ ] T-093a: phone (iPhone Safari) + desktop — «خرید مرکزی» → «ثبت خرید» (supplier, rows, live total and packs, «شمارش واقعی فرق دارد؟», 25 % message + «فرستادن برای مالک»), «کالاها و قیمت‌ها» (additives, «+ افزودنی تازه», additive rows, «خروجی دوم», «بازده واقعی»), «در انتظار شما». Only desktop checked by Claude (the window could not be narrowed). Define the additives, set «خروجی دوم» on the raw breast item.
- [ ] T-092b: phone (iPhone Safari) + desktop — home charts (three colours, «فروش / هزینه» switch, numbers beside the bars), «بیشتر» → «آمار بازدید سایت», comments page button, owner exits window (A F M O H); user form: tick central counterparties for each branch manager, then as that manager the debt beside the name on a card payment / cash report and «بدهی مرکزی» on the home page.
- [ ] T-092: phone (iPhone Safari) + desktop — «شروع از این موجودی» (only the preview card after «نمایش مانده‌ی جدید», page at the top); «کالاها و قیمت‌ها» (owner): enter your prices, check the computed price; «فروش به شعبه» (central manager) and the item invoice on the branch side; turn on «شروع رسمی» when you decide. Not checked at 390px by Claude (the browser window could not be narrowed).
- [ ] T-091 (tag `v1.8-warehouse-preview`): phone (iPhone Safari) + desktop look of «انبار» in each role — owner (4 parts), central manager, a branch manager, partner, accountant; everything must look switched off but readable.
- [ ] T-090 (version 1.8): phone + desktop look of the card summary (every card), the 🗑 on card rows / expense list / exits windows / salary window / timelines, the confirm page, «بیشتر» → «حذف‌شده‌ها» and «نظرات مشتریان», the home window «نظرات مشتریان».
- [ ] T-089 (version 1.7): phone (iPhone Safari) + desktop look of every changed page — cash report, cards («همه‌ی روزها», real-balance line), employee window, counterparty and «حساب با مرکزی» timelines, owner home exits rows, «شروع از این موجودی», «پاک کردن فاکتورهای تأییدنشده»; 16px text everywhere. Not checked in a browser by Claude Code (dev-DB migration was blocked by the permission check).
- [ ] T-089: on the server, after the update, run the read-only checks in the T-089 task file §10, then use «شروع از این موجودی» where needed (nothing starts by itself).

- [ ] **owner** — T-088: on the real phone (iPhone / Android, also the installed app) and desktop: tap every home window (sales, contest, exits, central costs, charts, «همه‌ی …»), the counterparty list scroll, website preview «بازگشت به برنامه», «خرید مرکزی» → «مرجوعی بار». Only headless Chrome was used.

- [ ] **owner** — real phone + desktop check of: cash report and picker (T-036, T-037), personnel detail (T-038), staff payments (T-039), future dates / receivable payments (T-040), phone layout after `dorin-update` (T-041), salary cycle (T-042). Only headless Chrome was used.
- [ ] **owner** — exact ruby brand colours (T-022).
- [ ] **owner** — T-047 check on phone + desktop: personnel list (names only) → person's window (actions first), half-day start / «ترک کار» wording, choice buttons, counterparty lists, owner dashboard review fold at the bottom.
- [x] 1405/09/26, T-048 (D-057 real month lengths) — **owner** — T-047: day 31 with a half day (leaving «صبح ۳۱» = 29.5 days vs «بعدازظهر ۳۰» = 30) — option «الف» / «ب», T-047 §8.
- [ ] **proposed** — T-047: a way to correct the half of a past employment period's start / end (not in the ✎ editor).
- [ ] **owner** — T-049 check on phone + desktop: central dashboard «پرسنل مرکزی», Fatemi card «+ پرسنل» with «(مرکزی)», Fatemi «حساب با مرکزی» row «پرداخت به پرسنل مرکزی», cash report «+ افزودن ردیف» lists (the earlier failure was not reproduced in a browser).
- [ ] **owner** — T-050 check on phone + desktop: owner central dashboard tab «پرسنل مرکزی», person window «همه‌ی پرداخت‌ها», list group «ترک کار — تسویه‌نشده».
- [ ] **owner** — T-051 check on phone + desktop: «ثبت آف / مرخصی (با تاریخ)» page (big month name, list with edit / delete, refusal text, owner confirm).
- [ ] **owner** — T-052 preview on phone + desktop: cash / card pages (date beside the title, one row per item, past-day boxes), «حساب با مرکزی» without notes, owner cash menu, absence on the «آف / مرخصی / غیبت» page.
- [ ] **owner** — T-056 preview on phone + desktop: date chip (only the date, full, calendar not cut off) on every daily page; cash report one row per inflow in the new order (☰ / + icons, counterparty «+»); dark past-day boxes; compact person panel with the month selector. Not checked in a browser by Claude Code.
- [ ] **decided** — T-047 / D-056 pattern on the remaining lists (users, «پوزهای X», files, receivables) — not built yet; choice buttons already everywhere.

## 3. Owner decisions (questions left in task reports)

- [ ] T-100: (1) should the accountant also see the cash report «توضیحات»? (now no) (2) should partners also see the OLD branch messages from before T-093c? (now owner only) (3) may a partner record goods only for their own letter, or for A, F, M as now?
- [ ] T-089: `src/server/templates/files/_messages.html` is not used anywhere since T-063 (not created by Claude Code in T-089) — delete or keep? Also the untracked `site-upload-*.zip` files and `src/website/assets/img/yalda-*.jpeg` in the repo folder (not created by T-089) — keep, move or delete?

- [ ] **owner** — T-024: A2 line-records interpretation; A6 computed-value override and closing delete.
- [ ] **owner** — T-014a: 3 interpretations (supplier accounts / per-payment choice). (1405/09/27, T-057 / D-067: the per-payment choice is now «مرکزی» / «شعبه» first, required, never swapped.)
- [ ] **owner** — T-029 WARN (a): a POS payment on a day without a report creates a report with all amounts 0 (day looks entered, not «ناقص»); (b) other «اشخاص» rows re-resolve their account.
  1405/09/26, T-053: the auto-created report's untyped fields now show empty (not «۰»); the day stays «ناقص» (T-029a). Part (a) display solved; (b) still open.
- [ ] **owner** — T-029a WARN: a changed row stays on its (possibly deactivated) account without a warning.
- [ ] **owner** — T-037: «two of three columns» refused also for the owner — keep, or warning only?
- [ ] **owner** — T-042: unused-leave bonus for everyone without attendance in a full month — intended? Branch manager may edit salary via ✎ (see PILOT A5). (1405/09/26, T-047: the allowance itself is now the grace rule D-056; the question about the bonus stays.) (1405/10/02, T-074 / D-093: the salary part is closed — salary = owner only.)
- [ ] **owner** — ui-redesign-v2.md §6 points 1–7 (T-027); old dashboard `/branch/<b>/` still reachable by URL, moves to owner Reports (T-028 → T-034).
- [ ] **owner** — STATUS §17: legacy receivables void rule (4), old stored values in calculated fields (5), display currency (6), website release upload method (3, D-022 / T-003 §6).
- [ ] **owner** — end of pilot: decide each row of docs/PILOT_RELAXATIONS.md; D1 (sessions ≤ 30 days + «log out all devices») and B1 (5-day advance = hard block) need code when decided (T-043).
- [ ] **owner** — accept the tasks in «review» (CURRENT_TASK queue: T-001 … T-045).

- [ ] **owner** — T-050 §7: off / leave entry — 8 confusing points listed (total vs add, no dates, off never deducted, bonus when nothing entered, …); choose what to fix.
  1405/09/26, T-051 (D-061): points 1 (total vs add), 2 (no dates) and 6 (month name) solved by off / leave per date; points 3, 4, 5, 7, 8 still open. (1405/09/26, T-052 / D-062: point 5 — absence now per date with half days — solved.)

- [x] 1405/09/26, T-054 (D-063: keep) — **owner** — T-053 §7: when last night's real card balance is missing, the next day starts from the system's computed balance (a computed carry-over, labelled «محاسبه‌ی سیستم») — keep, or show «ناقص» until the real balance is entered (money rule, needs a decision).

- [ ] **owner** — T-053 §9: saving the cash report also confirms an auto-created column (removes «ناقص») even when nothing was typed in it — keep, or keep «ناقص» until something is typed?

- [x] 1405/09/27, T-061 (D-077: POS / bank cards only; «کارت نقدی» = cash report only) — **owner** — T-055 §9: card shortage alert also for «کارت نقدی» (beside the cash-report alert) — keep, or POS / bank cards only? (T-060 / D-073: the card alert is now month-to-date; «کارت نقدی» still has its own cell and alert — question unchanged.)

- [ ] **owner** — T-060: preview the month-to-date strip (cash page, card page, owner dashboard) and «سقف کسری روزانه» (تنظیمات).

- [ ] **owner** — T-063: check on a phone (390px) and desktop — new header, image viewer (✕ / back / tap outside), pull-to-refresh at the top of a page (not checked in a browser by Claude Code).
- [ ] **owner** — T-063 §9: with the «پیام به مالک» box removed the branch manager no longer sees the owner's replies to old messages — OK? PDFs open in the device's own viewer (inside the page only if the security headers are relaxed for PDFs — needs approval).
- [ ] **owner** — T-063 / D-079: the backfill period is now open with no end date (default `"open"`). When deploying, check that the server `.env` does not set `DORIN_BRANCH_BACKFILL_UNTIL` to an old date (that would close it there). Closing it later = owner decision (PILOT_RELAXATIONS C2).

- [x] 1405/09/27, T-062 follow-up (D-076: videos excluded, backup ≈ 0.11 GB) — **owner** — T-062: the flash «DorinAI» has 3.8 GB, the backup needs ~15.3 GB (≈16 GB of brand videos in `docs/brand/originals/videos`): bigger flash (4 copies ≈ 61 GB), or exclude the videos?
- [x] 1405/09/27, T-062 follow-up (D-076: forms / logo kept + .gitignore, DSC_5041 / .shots deleted, zip kept) — **owner** — T-062: untracked files not made by Claude Code in T-060 / T-062 — `docs/forms/` (4 form photos), `site-upload-1218.zip`, `src/server/static/img/logo.png.jpeg`, `src/website/assets/img/DSC_5041.JPG`, deleted `src/website/upload-ready/assets/img/icon-512.png`, ignored `src/website/.shots/` (115 screenshots, website sessions): keep / commit / delete?

- [x] 1405/09/27, T-058 (D-070: free text, no list) — **owner** — T-057 §5: which other job roles to add (the «…» of the prompt; owner adds them on «نقش‌های شغلی»).
- [x] 1405/10/02, T-073 (D-092: managers / partners record bonuses, counted only after owner approval; penalty unchanged) — **owner** — T-057 §5: may the branch manager enter پاداش / جریمه (built: yes, like off / leave), or owner only?
- [ ] **owner** — T-057 §3.1: earlier card payments «بابت حساب شعبه» to central-only suppliers were saved as central payments (old fallback, now fixed); check whether any needs correcting (owner ✎).
- [ ] **owner** — T-059: a partner may NOT confirm a central invoice they recorded themselves (both sides) — keep this guard?
- [ ] **owner** — T-059: check as a partner on phone + desktop: switcher, each branch's menu, central pages; create the partner user.
- [ ] **owner** — T-058: check on phone + desktop: role field with suggestions, «نقش جدید از تاریخ», role history in the person window, overtime refused on a non-cashier date.
- [ ] **proposed** — T-058: role suggestions on the CENTRAL staff form for the central manager (the suggest URL is branch-only; not opened to avoid sharing branch texts).
- [ ] **owner** — T-073: check on phone + desktop: owner dashboard «پاداش‌های در انتظار تأیید شما» (تأیید / رد), status pills on the person window and «پاداش / جریمه» page, «وضعیت تأهل» / «بیمه» on the form and window, «علت ترک کار».
- [ ] **owner** — T-074: in the user form choose which Shahin manager records «O» (both start with «هیچ»); phone + desktop check: card / sources pages as Fatemi, Shahin «O», Shahin «هیچ», Shahrara (only own exit + «خروج درین» / no exits), salary read only for managers, cashier window without «نیم‌روز», «موجودی واقعی» edit; after the next server update run `manage.py cashier_full_day_report` (read only) and read the migration output (duplicate real balances, expected none).
- [x] 1405/10/02 (2026-12-23) T-075 owner answers (D-095): central manager sees central supplier debts (view only, built); no write-off cap; central-side edit rule and «opening first» approved.
- [ ] **owner** — T-075: phone + desktop check: «طرف‌حساب‌ها» two boxes with balances, opening labels with names, deactivation refused with open balance + «حذف اختلاف و غیرفعال‌کردن», central dashboard «خرید مرکزی» (warning, edit, void), cards supplier list on iPhone.
- [ ] **owner** — T-081: add `DORIN_SITE_FEED_URL=` and `DORIN_SITE_FEED_KEY=` (empty) to `.env.example` (Claude Code may not open `.env*`); on the server put the real values in `.env` (key = the same as the host key file), then `manage.py site_feed_check`; phone + desktop check of the dashboard site section and «نظرات مشتریان».
- [ ] **owner** — T-084: phone + desktop check of the new home (owner, partner, each branch manager): sales / «حساب با مرکزی» windows and the 15:00 switch, counterparty switch and order, exits window per user, card warning, «منتظر شما», «سایر»; cash report «+» column (all branches); in the user form pick each partner's own letter (A / F / M) for «خروج شما».
- [ ] **owner** — T-077: create the «حسابدار» user in the user form; phone + desktop check as accountant (picker, cash report, cards with «مجموع خروج‌ها», expenses, counterparties, «بدهی مرکزی», «فاکتورهای مرکزی»); check the 3 built choices in docs/tasks/T-077 §6 (own password change allowed, «خروج مرکزی» inside the total, branch switcher).
- [x] 1405/10/02 (2026-12-23) T-077 (D-097) — owner approved both T-076 defaults — confirm 2 defaults — (1) loan / return date: any past day or today, never a future day; (2) «برگشت کالا به مرکزی», balance details, owner buttons and «سوابق حساب» inside «پرداخت‌ها به مرکزی».
- [ ] **owner** — T-076: phone + desktop check: «حساب با مرکزی» 4 titles (sign / colour of «مانده حساب کل»), «قرض کالا» record → approve → partial return → settled, central dashboard tab «قرض کالا», owner «شعب و مرکزی» → «قرض کالا».
- [ ] **proposed** — T-076: `reset_test_data` (dev only) does not clear goods loans yet; add `GoodsLoanChange`, `GoodsLoanReturn`, `GoodsLoan` to its list if the owner wants loans removed by a dev reset.
- [ ] **owner** — T-057: check on phone + desktop: card «پرداخت به تأمین‌کننده» (مرکزی / شعبه → person), person panel rows پاداش / جریمه / اضافه‌کاری.

## 4. Approved or queued work (not started)
- [ ] **decided** (owner T-104, D-123) — **هشدار پیش از ثبت — مرحله ۲**: T-104 built the ONE mechanism (`apps/core/prewarn.py`) and connected the card page (expense, supplier payment, exit) and «خروج کالا». Still to connect (state PENDING in `apps/core/prewarn_registry.py`, the guard test lists them): cash report (total far from «کل فیش» / the sales Excel, closed day), branch expense page and ✎, central invoices / payments / returns (payment larger than the debt, supplier payment on the wrong side), loans, openings, personnel pay, warehouse definitions (similar name, unit, package size / price / factor far, sale price below purchase, unit or package change with records, dish rows: 1 gram, kilo as gram, same item twice) and warehouse entries (purchase price far from the last, package count as units, same document twice, count far from stock). Move the older own warnings (OWN: duplicate expense on the expense page, similar names, purchase 25 % lock, dish «این مقدار درست است؟») into the same window — never two warnings for one thing. Add the dish analysis / count / waste pages to the registry (their views are dispatched by `warehouse_view` and are not found by the scan yet).
- [ ] **owner** — T-099 questions (task file §10): merge «کالا و قیمت خرید» (central manager, pilot) into «کالاها و قیمت‌ها» (changes who sees which field); accountant on «موجودی همه‌جا» / «کسری و اضافه»; rial value of a central shortage (now the central-to-branch price).
- [ ] (owner T-095, D-116, not built) **Branch «ثبت خرید»**: lines item / quantity / price, automatic total, paid from one of the branch's sources or «هنوز پرداخت نشده» (supplier debt); one entry = expense (or supplier invoice), branch stock and the item's branch price, nothing counted twice, never central's price; unknown items typed; reuse `warehouse.purchases`. Rule in `.claude/agents/finance-reviewer.md` T-095 (d). Own task + finance review.
- [ ] (owner T-095, D-116, not built) **Missing invoice numbers in a branch's sales file**: one neutral line for that manager («برای کامل شدن حساب انبار») — wrong entry, or cooked and returned (dish + count become waste through the analysis); never blocks; only the owner sees counts and trend.
- [ ] (owner T-095, not built) «+ تعریف جدید» on MONEY pages (counterparty / supplier choice in the cash report, expenses, supplier pages): those create counterparties with their own access rules (T-075 / D-095) — needs a decision which roles may create there.

- [x] 1405/10/02 (2026-12-23) T-085 (D-100) — home page part 2: sales contest, sales targets, charts, central-expenses window; «سایر» emptied of the central expenses. (`/owner/old-dashboard/` kept — see the next line.)
- [x] 1405/10/02 (2026-12-23) T-086 (D-101) — declutter: short menus + «بیشتر» pages, manager badge on «حساب با مرکزی», 14px / 44px minimum on every working page, sources / counterparty / users / «شروع از صفر» / audit / contest / cards / staff / balances / central pages decluttered (nothing removed, only moved; task file §7), `/owner/old-dashboard/` removed.
- [x] 1405/10/02 (2026-12-23) T-087 (D-102) — fewer approvals: exits count at once (old REJECTED left out of exit totals, listed for the owner), no expense approval (old pending stay «بررسی‌نشده»), new «خرج‌های نیاز به بررسی» (≤ 5 a week). Was: **next (owner, 1405/10/02)** — T-087: fewer approvals (removes the owner's exit / expense approval pages); then version 1.6.
- [ ] **owner** — T-087: decide about the old exits you had rejected (listed on the home «خروج‌ها»); phone + desktop look of «خرج‌های نیاز به بررسی».
- [x] 1405/10/03 (2026-12-24) T-083 step 2 (D-103) — version 1.6 («نسخه ۱.۶», no «آزمایشی»; pilot rules unchanged), tag `v1.6`; T-087 answers (rejected «خروج مرکزی» stays counted, manager label stays, «late only» ranked last); migrations rehearsed on a dev copy. Was: **next (owner)** — version 1.6.
- [ ] **owner** — v1.6: run `dorin-update` on the server, then the read-only checks in docs/tasks/T-083-version-1-6.md.
- [ ] **owner** — T-086: phone + desktop check of the decluttered pages and menus (local app; before / after pictures in data/dev/t086-compare/index.html).
- [ ] **proposed** — T-086: owner home speed — batch `parties.services.account` for the home counterparty lists (money code: own task + finance-reviewer).
- [ ] **owner** — (1405/10/02, T-086: the 16 choices are APPROVED by the owner; still open: start the contest + phone/desktop check) T-085: confirm or change the 16 choices in docs/tasks/T-085-dashboard-home-part2.md §7; start the contest («مسابقه») and enter Mehr / Aban / Azar 1405 for the 3 branches; phone + desktop check of the contest, targets, charts, central-expenses window.
- [ ] **proposed** — T-085 (finance-reviewer WARN): extend `apps.home.tests_t085.DailyExpensesTests` with plain central payments, central-staff expenses, own-supplier «اشخاص» / bank PAYMENT rows and a covered report.
- [x] 1405/10/02 (2026-12-23) T-086 — done: `/owner/old-dashboard/` removed, its tests read the new home. (was: **proposed** — T-085: remove `/owner/old-dashboard/` (17 older tests read it; move their checks to the new page first).)
- [ ] **proposed** — T-085: owner home ≈ 200 ms with 100 days of reports (goal 150 ms): cache daily sales per branch per day if it matters on the server.
- [ ] **decided / PM** — UI redesign v2, one task per menu item, T-030…T-034 (D-042, D-043); PM to renumber (T-030 is now the backup task). Includes the owner «محدودیت» switch (T-034).
- [ ] **decided** — B1: advance leaving < 5 days' pay becomes a hard block after the pilot (D-051(c)).
- [ ] **decided** — mandatory expense category comes back after the pilot (D-042 / PILOT B12).
- [x] 1405/09/29 (2026-12-20) T-064 — owner accepted option A: card-page expense rows keep one ✎; category / «تسویه حقوق کامل» are fixed from the expense list's general editor ✎ (task file §9).
- [x] 1405/09/29 (2026-12-20) T-065 — owner accepted option A: voided central invoices stay only in «سوابق حساب» (task file §9).
- [ ] **owner** — T-066 §9 Q1: managers still get the cash (D-065) / card (D-073) shortage warnings and red strip cells — remove for managers (report owner + partners only)?
- [ ] **owner** — T-066 §9 Q2: void of a CONFIRMED central invoice — direct (as now) or a proposal approved by the other side?
- [ ] **proposed** — T-066 3B: smart guess also by past-day patterns per field (same weekday average), later.
- [x] 1405/09/29 (2026-12-20) T-067 — owner menu: «شعب و مرکزی» → branch → «حساب با مرکزی» no longer opens the cash report; owner dashboard shows 4 cards (3 branches + مرکزی); personnel documents (D-087); smaller version tag.
- [ ] **owner** — T-067 check on phone + desktop: owner menu «شعب و مرکزی», the 4 dashboard cards, add / edit person with camera / gallery documents, version tag. (§9 questions answered 1405/09/29: both yes, D-088.)
- [x] 1405/09/29 (2026-12-20) T-068 — «مصرف ذغال» row in the cash report (D-089).
- [ ] **owner** — T-068 check on phone + desktop: «مصرف ذغال» row below the cash box, third value filled automatically.
- [ ] **proposed** — T-068: show charcoal in reports / the future warehouse module (store only for now).
- [ ] **proposed** — T-091 (D-107): warehouse stages — switch on one part at a time in `apps.warehouse.parts.PARTS` (items and prices, stock, weekly count, waste, comparison, dish analysis, the two central shortcuts), each with its own model, migration, service, POST handler and owner approval of the formulas (selling price, central share, adjusting screw are not defined yet).
- [x] 1405/10/05 (2026-12-26) T-093f — sales file of one night from «گزارش صندوق», tidy readable storage, backup sends each sales file once (D-113).
- [x] 1405/10/05 (2026-12-26) T-093e — look check of every page in every role, unused CSS and code removed.
- [x] 1405/10/05 (2026-12-26) T-093b — central stock, «در راه», weekly count, waste, item on «مرجوعی بار», «شروع از این موجودی», owner delete / restore (D-112). Two real Sepidz files tried on a scratch copy: one layout fixed.
- [ ] **proposed** — T-093b leftovers: items on a branch's «برگشت کالا به مرکزی» (now amount only, so central's stock does not rise); stock of additives.
- [x] (T-094, D-115: stage 3 built — branch stock, count, waste, sales file; still open: «مقایسهٔ شعبه‌ها» (1405/10/07 T-099: replaced by «کسری و اضافه», D-118) and the branch proposing item-line edits) **proposed** — T-092 (D-108): warehouse stage 2 (central purchase «خرید کالا» + central stock) and stage 3 (branch stock, weekly count, waste, sales file); both read `CentralInvoiceLine.live()`. Open question for later: may the BRANCH propose an edit of item lines (now: central edits, branch confirms / sends back / proposes a void).
- [x] 1405/10/01 (2026-12-22) T-071 — T-067 speed fixes done (D-090): cards past days / month strip / guess read once (card page ≈ 750 → ≈ 50 ms), cash report window (≈ 500–1000 → ≈ 80 ms), owner dashboard shares one read per branch (≈ 2.8 s → ≈ 0.2 s; measured on invented data), owner menu once per page, WebP logo, cache-first for versioned static files; every figure proven identical (task file §8). Was: **proposed** — T-067 speed fixes (task file §10, need approval): (1) cards past-days box computed once per window (≈800 → <100 ms), (2) cash report window prefetch, (3) owner dashboard month strip, (4) owner menu computed once per request, (5) smaller logo + service worker cache-first for hashed static files.
- [ ] **owner** — T-071 check on phone + desktop: card, cash and owner dashboard pages faster, logo looks the same; optional on the server after the update: `manage.py check_balances` (read only) must end with «0 different».
- [ ] **proposed** — T-071 leftovers (not done): owner dashboard still ≈ 250 queries from the debt cards (`central_supplier_debts`, `branches_debt`), `day_summary` and the per-card allowance lookups; a further read-once pass is possible later.
- [x] 1405/10/01 (2026-12-22) T-072 — login page simplified, header (name + version + branch, no clock, date without year), «مصرف ذغال» in kg or حلب (stored in kg), menus keep the chosen day (D-091).
- [ ] **owner** — T-072 check on phone + desktop: login page, header, «مصرف ذغال» with «حلب», moving between cash report / cards / branches keeps the day (phone width not checked in a browser).
- [ ] **queued, not approved** — T-015 cleanup item 3 (R2): expense create/void logic into branch services.
- [ ] **decided** — deployment pieces still open: DNS record `app`, PostgreSQL install, public website to the VPS (D-022) (STATUS §19).

## 5. Technical follow-ups (proposed, need approval)
- [ ] **proposed** — T-093g finance-reviewer WARN (older behaviour): refuse a price version dated on or before the item's latest purchase day when it changes the rule (group move / yield), so editing an old purchase never recounts it.

- [ ] **proposed** — T-036 finance-reviewer WARNs: tests for `removable=False` and the stored-lines branch of `_person_group`; optional `select_related` in `current_person_lines`.
- [ ] **proposed** — T-036: pending counts still include voided exits/expenses never decided.
- [ ] **proposed** — T-015 report: D3–D6 duplicate helpers, O1–O4 oversized files, N1–N3 naming (docs/reviews/T-015-code-cleanup-report.md).
- [x] 1405/09/26 (2026-12-17) T-045 — cleanup list (task file §7.4) decided by the owner (D-055): keep `update_barat`, `is_central_expense`, `my-password/`, `_parked_T-026/`; prototype and empty folders deleted.
- [ ] **proposed** — PROJECT_MASTER long-term items (STATUS §19 [PROPOSED]): owner dashboard with profit/liquidity, inventory, Sepidz import (sales files by upload: done in T-093c), POS, HR, CRM, offline mode, Python 3.15 dependency check.

- [ ] **proposed** — T-101 finance-reviewer WARNs (not done): ~~a manager's ✎ on a confirmed invoice proposes only the invoice fields of a proposal (others are dropped without a message)~~ (1405/10/09 (2026-12-30) T-104 part 3: done — a note before saving and a message naming each unchanged field); a loan test for a branch whose stock switch is off.
- [ ] **proposed** — T-101: old mismatched records found by `manage.py check_links` on the server → the owner picks the right figure in the app (expense page box; home «سند ناهمسان»). A live expense whose supplier barat AND payment are both voided is listed only by the command, not on the home list.
- [x] 1405/10/09 (2026-12-30) T-104 part 1 — the line «فقط وقتی این خروج‌ها در مبلغ‌ها نیامده‌اند» beside «شروع از اول ماه» (owner decided). Was: **proposed** — T-102 finance-reviewer WARN: one more line beside «شروع از اول ماه» so a tap never counts them twice; owner decides.

## 6. Done (ticked)
- [x] 1405/10/09 (2026-12-30) T-105 part B — dry goods, disposables, detergents, drinks and «زغال» loaded into «انبار» (data migration, no price), buying packages with a content per purchase line, price per base unit, لیتر, unit lock, owner «نیاز به تکمیل» quick list, «زغال» from «مصرف ذغال» (D-122).
- [x] 1405/10/09 (2026-12-30) T-105 part A — sales files: the app finds the sales date (exact «کل فیش», collected money, time until 12:00, invoice numbers; groups of files; held for the owner when doubtful; recheck on cash entry), names by sales date (sales/<branch>/1405-10-02.xlsx, old/ for replaced / voided), `sales_files_tidy` for existing files, server store mirror + PC rename by SHA-256 (D-121).
- [x] 1405/10/07 (2026-12-28) T-102 — «سهم خروج‌ها»: the opening reads as a withdrawal («برداشت ماه‌های قبل» + «برداشت این ماه» = «جمع برداشت», never «مانده»), exits before a mid-month start shown with «شروع از اول ماه», opening form = total amounts + live preview (same calculation); the main dashboard always shows now (never a chosen day, card links carry their day); the T-101 mismatch guard in the reverse direction (D-120).
- [x] 1405/10/07 (2026-12-28) T-101 — one change, every place (D-119): supplier payment = one document (expense + barat + central payment), plain whole payments follow, moved cash reports take their settlement / customer debts, ✎ = the normal page (staff person, link by id, end of work, invoice proposal, owner closes a proposal), stale purchase requests closed, goods loans with an item move stock, goods exit price later, read-only `check_links`, registry + guard test.
- [x] 1405/10/07 (2026-12-28) T-099 — the simple warehouse after the approved sample: «انبار» in every main menu, count one item per page + summary, empty bain / skewers = none, waste with one tap, purchase one job per page, item invoice + / − and «دیروز / پریروز», owner «موجودی همه‌جا» / «کسری و اضافه» / «برای بررسی شما» / «تنظیمات انبار», dish analysis with gram / count, koobideh = dishes 5 / 30 / 4 (D-118).
- [x] 1405/10/06 (2026-12-27) T-095 — navigation keeps its place (all roles, walking test), «آنالیز غذاها» / «کوبیده» easy, dish inside dish, additives stocked, interchangeable items + «پشت‌چرخی», «+ تعریف جدید» in warehouse lists, «بدون هزینه», forgotten-load hint, POS card, charts in million toman, site visits / clicks (D-116).
- [x] 1405/10/05 (2026-12-26) T-094 — branch stock / count / waste with the owner switch per place, «آنالیز غذاها» (koobideh confidential), automatic sales use from the night files, «دسترسی باز پایلوت», central waste choice (D-115). Closes the stage 3 item of T-092 except «مقایسهٔ شعبه‌ها».
- [x] 1405/10/05 (2026-12-26) T-093g — warehouse groups managed by the owner (create / rename / order / off, count method and rhythm), group-first item form, group buttons on every warehouse page, simple groups stocked and counted at Central (D-114).
- [x] 1405/10/05 (2026-12-26) T-093c — every shortage red, guess removed, «پوزهای X» owner only, display names, messages with chosen recipients, Sepidz sales files + «تحلیل فروش», backup of new files only, free space line (D-111).
- [x] 1405/10/04 (2026-12-25) T-093a — warehouse stage 2 first half: item groups / additives (owner only), «ثبت خرید» (one supplier invoice, no payment), latest purchase price stored on branch lines, 25 % lock, packs from the yield, second output, goods and debt together (D-110). Part of the T-092 proposed «stage 2» item (central purchase) done; central stock left for T-093b.
- [x] 1405/10/04 (2026-12-25) T-092b — combined home charts with the axis outside the bars (manager: own branch only), «آمار بازدید سایت» link + button + message, exits window always A F M O H, central debt of ticked counterparties for branch managers (D-109); dev DB backed up and migrated.
- [x] 1405/10/04 (2026-12-25) T-092 — «شروع از این موجودی» preview card only, home debt tiles on today, check_balances snapshot (D-108); warehouse stage 1: items and price versions (owner), «فروش به شعبه» item invoices with computed + final amount, «شروع رسمی» (off). Part of the T-091 proposed «warehouse stages» item (items and prices, central sale) done.
- [x] 1405/10/04 (2026-12-25) T-090 — owner-only «حذف مالک» with restore (replaces the T-037 hard delete, D-106), card summary in a fixed order, «نظرات مشتریان» in «بیشتر» and on the owner home; version 1.8 (`v1.8`).
- [x] 1405/10/03 (2026-12-24) T-089 — access (partner exit form, person-per-source exit block), real balance = new base (D-105, replaces D-063), «شروع از این موجودی» for every account incl. employees, bulk clear of unconfirmed central invoices, branch / owner page changes, 16px minimum text + design layer, cleanup; version 1.7 (`v1.7`).
- [x] 1405/10/03 (2026-12-24) T-088 — fixes after v1.6 (D-104): home windows open on every phone (no dark empty tap), worker renewed per release, preview «بازگشت به برنامه», site section button or one sentence, counterparty list scrolls in its window, daily «month beside last month» chart removed, «مرجوعی بار» (central → supplier); version 1.6.1.
- [x] 1405/10/02 (2026-12-23) T-084 — new home page part 1 (owner, partner, branch managers): sales / Central account / counterparties / exits / card-warning windows, 15:00 rule, «منتظر شما», closed «سایر», partner letter in the user form; cash report «+» column (D-099).

- [x] 1405/09/25 (2026-12-16) T-035 — «- Copy.html» duplicates: none existed; 9 empty root scaffold folders removed.
- [x] 1405/09/26 (2026-12-17) T-043 — owner ✎ on central payments keeps the double-use cap (T-042 follow-up).
- [x] 1405/09/26 (2026-12-17) I-011 — VPS SSH/firewall hardening by the owner (STATUS §17.2).
- [x] 1405/09/26 (2026-12-17) T-044 — owner chose the pull option «الف», Windows task registered (D-054).
- [x] 1405/09/26 (2026-12-17) T-045 — this backlog created; dead code removed (see the task file).
- [x] 1405/09/26 (2026-12-17) T-045 — T-015 X5: `src/prototypes/owner-dashboard/` deleted (D-055).
- [x] 1405/09/26 (2026-12-17) D-055 — standing work rules in AGENTS.md §4a.
- [x] 1405/09/26 (2026-12-17) T-049 — central staff paid by Fatemi, personnel with missing data (PILOT A10), cash-report counterparty picker; AGENTS.md tool-use rule (D-058).
- [x] 1405/09/26 (2026-12-17) T-050 — owner central dashboard «پرسنل مرکزی», all payments in the person's window, «ترک کار — تسویه‌نشده» until full settlement (D-060); AGENTS.md speed rules already present (D-055).
- [x] 1405/09/26 (2026-12-17) T-051 — off / leave per date with the off rule (D-061).
- [x] 1405/09/26 (2026-12-17) T-052 — compact cash / card pages, absence per date (D-062).
- [x] 1405/09/26 (2026-12-17) T-053 — no guessed «۰» on auto-created cash reports; staff payment titles on the cards; owner confirmed «کل صندوق» in the cash past-days box.
- [x] 1405/09/26 (2026-12-17) T-054 — D-063 card carry-over kept, D-064 empty fields never block, D-065 cash shortage warning + owner alert.
- [x] 1405/09/27 (2026-12-18) T-056 — date chip only the date (no arrows / «امروز»), header title + date only; cash report one row per inflow, fixed order, one row colour (second request of T-052 item 1); dark past-day boxes; compact person panel + month selector.
- [x] 1405/09/26 (2026-12-17) T-055 — threshold 1,500,000 rial + card shortage alert (D-066); date chip on every single-day page; central manager sees branch debt (D-042, PILOT D2); cash-report check counts only central rows.
- [x] 1405/09/27 (2026-12-18) T-060 — month-to-date strip (D-072), card alert on the month-to-date shortage (D-073, replaces the daily card alert), owner «سقف کسری روزانه» (D-074).
- [x] 1405/09/27 (2026-12-18) T-062 — flash backup script + launcher (D-075), cleanup of Claude Code's own temp files.
- [x] 1405/09/27 (2026-12-18) T-061 — «کارت نقدی» out of the card-shortage logic (D-077); version 1.4 pilot (`v1.4-pilot`).
- [x] 1405/09/28 (2026-12-19) T-063 — UI fixes (D-078): image viewer that closes, pull-to-refresh, strip without «مجاز», new header, «پیام به مالک» box removed.
- [x] 1405/09/28 (2026-12-19) T-064 — UI (D-080): card rows title only / one ✎ / 🗑 under the amount; return to the same page, date and scroll position after save / edit / delete; month strip below the entry box, card selector on top.
- [x] 1405/09/29 (2026-12-20) T-065 — UI (D-081): «حساب با مرکزی» one «منتظر تأیید» button with count, confirmed invoices as slim rows with a date tab, «سوابق حساب» one button at the bottom.
- [x] 1405/09/29 (2026-12-20) T-066 — card reset buttons (D-082), two-sided edit proposals of confirmed central invoices (D-084), smart guess for big differences (D-083, 3A).
- [x] 1405/09/29 (2026-12-20) T-066 owner answers — void request of a confirmed invoice (D-084a), shortage alerts owner + partners only (D-085), cash-report column transfer / clear day + bold heads (D-086).
- [x] 1405/10/02 (2026-12-23) T-073 — «علت ترک کار», «وضعیت تأهل» / «بیمه», owner approval of manager / partner bonuses (D-092).
- [x] 1405/10/02 (2026-12-23) T-075 — counterparties: real-name labels, two-box list with balances, no deactivation with an open balance + owner write-off, central manager's purchase invoices (D-094).
- [x] 1405/10/02 (2026-12-23) T-081 — website comments + visit / branch-click charts on the owner dashboard (owner only, HTTPS feed, last good copy), «نظر جدید» notice, host-only never exported (D-098).
- [x] 1405/10/02 (2026-12-23) T-077 — accountant «حسابدار» view only (3 branches + Central, exits only «مجموع خروج‌ها», server-enforced); write-off direction in words and rows apart (D-097).
- [x] 1405/10/02 (2026-12-23) T-076 — «حساب با مرکزی» in 4 titles (signed «مانده حساب کل», display only) + goods loans «قرض کالا» between the 4 places (giver records, receiver approves; quantity only) (D-096).
- [x] 1405/10/02 (2026-12-23) T-074 — exits per user («خروج درین»), cashier shift = one full day from 1405/10/01, monthly salary owner only (PILOT A5 restricted), one live «موجودی واقعی» per day (D-093).
