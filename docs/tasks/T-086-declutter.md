# T-086 — Declutter the whole app

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/02 (2026-12-23) (direct prompt to Claude Code; step 1 = survey, step 2 after the owner's OK) |
| Written by | Claude Code from the owner's prompt (no separate PM file) |
| Approved by | Owner, 1405/10/02 (2026-12-23): step-1 list approved with 2 changes (version stays in the header; manager menu with «حساب با مرکزی» + badge) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-101; D-099 / D-100 (new home); D-072 (T-072 header); T-083 step 2 stays on hold |

## 1. Goal (هدف)
Standing rule for the look (owner): **uncluttered, large, easy**. The new home shows information; every other page is
for doing the work quickly. One main job per page, one minimum text size, finger-size buttons, short menus, nothing
removed — only moved. Also: record the approval of the 16 T-085 choices; remove `/owner/old-dashboard/`.

## 2. Acceptance criteria
- [x] Step 1: every page at 390px + desktop with test data (87 page kinds, 7 roles; scratch copy of the dev DB) → list of ≤ 25 lines, then stop.
- [x] 16 T-085 choices recorded as approved (T-085 task file §7, BACKLOG, D-101).
- [x] Standing rule written in the docs (D-101, BUSINESS_RULES end, DEVELOPER_GUIDE).
- [x] Menus: owner 4 + «بیشتر» (owner hub page); branch 4 items + «بیشتر» (branch hub page); manager bar with «داشبورد» first and a badge on «حساب با مرکزی».
- [x] 14px minimum text, 44px controls on every working page (not the home: body.home2 keeps home.css).
- [x] Pages from the list decluttered (see §7 «where things moved»).
- [x] No calculation, balance, access rule or stored data changed — existing tests + before/after number comparison.
- [x] `/owner/old-dashboard/` removed; its tests moved to the new home and to the same service functions.
- [x] Before / after screenshots of the 5 most confusing pages.

## 3. Constraints
Display only. No migration. No outside library. Exit / expense approval pages not touched (the next task removes them).
No server update.

## 7. Implementation report (گزارش اجرا)
### Where things moved (nothing removed)
| Was | Now |
|---|---|
| Owner bar: 7 headings (داشبورد، گزارش صندوق، شعب و مرکزی، بررسی و پیام‌ها، حساب‌ها، پرسنل و فایل‌ها، تنظیمات) + sub-tab «مسابقه» | Bar: داشبورد / گزارش صندوق / شعب و مرکزی / **بیشتر** (badge = reviews + messages + exits waiting). `/owner/more/` lists every other heading with its pages; on those pages the heading's items stay as tabs. «مسابقه» and «تغییر رمز» are headings / items there. |
| Owner «شعب و مرکزی» tabs «شعبه X», «داشبورد مرکزی» | «شهرآرا / فاطمی / شاهین / مرکزی / قرض کالا» (short names; one row on a phone) |
| Branch menu of 6 (… تأمین‌کنندگان، پرسنل، ارسال فایل) | گزارش صندوق / کارت‌ها / حساب با مرکزی / **بیشتر** → `/branch/<b>/more/` (تأمین‌کنندگان، پرسنل، ارسال فایل، تغییر رمز) |
| «تغییر رمز» button in the header | «بیشتر» + a link above the page footer (every page). Version stays under the name (T-072). |
| Sources tables (owner «منابع شعب» + branch «خرج‌کردها و موجودی کارت‌ها»): 10 rows per source | One line per source (name, computed balance, real balance); the breakdown opens with a tap. Owner: «مدیریت منابع این شعبه» (افتتاحیه، افراد مجاز خروج، تغییر نام، فعال/غیرفعال، حذف) and «پوزهای X» and «مقایسه‌ی شعب» fold. Branch panel: balance + «ثبت موجودی واقعی» first; «جزئیات حساب», «هزینه‌ها و خروج‌های این روز», «این عددها چطور حساب می‌شوند؟» fold. |
| Counterparty page: explanation, edit / deactivate / delete at the top; per account 5 rows + 3 buttons | Per account: name, balance, «گردش حساب»; «جزئیات و ثبت (فاکتور، پرداخت، افتتاحیه)» folds (incl. deactivate account). Edit / deactivate / delete counterparty, «پوزهای X», «سابقه‌ی نام» fold below. |
| Users: 7-row card per user | One line (name, role, branch, online); username, exits, last activity / login, edit / password / deactivate open with a tap. |
| «شروع از صفر»: long text + one card per account | Text folds («چطور کار می‌کند؟»); one tappable line per account (label, balance, start); groups fold (first open). |
| «سوابق عملیات»: 50 per page, 6-column cards | 20 per page (older pages with «قدیمی‌تر»), two lines per record (what / when · who · branch · IP). |
| «مسابقه»: grid with narrow boxes (number cut), long text | Rule folds; one wide box per branch per month (desktop: 3 per row); new period and history fold. |
| Cards: summary of 6 rows | Key rows stay (موجودی حقیقی، موجودی واقعی + ثبت، کسر / اضافه); «جزئیات — مجموع خرج‌کرد …» opens the 3 working rows (paper order kept inside). Past days: «ناقص» (hover / long-press: «موجودی واقعی ثبت نشده»). |
| Month strip «کسر / اضافه‌ی تجمعی» (4 boxes, cut on a phone) | One line with this page's own box (the card / «صندوق»); «همه‌ی کارت‌ها» opens the full strip (owner colours and «ریست» unchanged). Cash report row order unchanged. |
| Staff member: 6 buttons before the salary | Main actions stay first (days, bonus / penalty, payment); «ویرایش مشخصات / ترک کار / غیرفعال‌سازی / فعال‌سازی دوباره» → «بیشتر» fold at the bottom. |
| «مانده‌ی همه‌ی حساب‌ها»: 7-column cards | One line per account (name, account, balance); breakdown + «گردش حساب» / «اصلاح افتتاحیه» open with a tap; explanation folds. |
| «حساب شعب با مرکزی» (owner): sums + 3 buttons per branch | Balance + «جزئیات و سوابق» first; sums, «ثبت حواله», «مانده افتتاحیه» fold. |
| «سقف کسری روزانه»: table per branch | One large box per card. |
| Central manager invoices: 5-line explanation + date rule text | One warning line («فقط بعد از تأیید مدیر شعبه…»); the rest and the date rule fold. |
| `/owner/old-dashboard/` + «داشبورد قبلی» in «سایر» | Removed; its 11 test uses now read `/owner/` (new home) and the same service functions (partner_exits, branches_debt, central_supplier_debts, day_summary). |

### My own extra improvements (owner allowed)
- Short branch names in the owner's tab rows, so each row fits a 390px phone; menu items 15px with smaller side padding on phones.
- Every checkbox / radio 22px; every inline link in tables / lists (✎، ابطال، ریست …) 44px tall.
- Source management buttons became real buttons (were small underlined links).
- The new «بیشتر» pages use large 56px buttons.

## 8. Test results (نتیجه تست)
| Check | Command / method | Result |
|---|---|---|
| Related tests during work | `manage.py test <app>` per stage | green after the expected menu-test updates (old menu / wording) |
| Full suite (once, end) | `manage.py test --parallel auto` | **777 passed, 0 failed**; `check`: no issues; `makemigrations --check`: No changes detected |
| After the reviewer WARN fixes | `apps.branch.tests`, `apps.owner.tests_t025`, `apps.branch.tests_multibranch` | 74 passed |
| Numbers before / after | every number (4+ digits, incl. input values) of 305 pages × 7 roles on a scratch copy of the dev DB, same URLs | identical on 304 pages; `/owner/audit/` shows 20 records per page instead of 50 (the rest on «قدیمی‌تر»); control run without changes: only «آخرین ورود» times differ |
| Size check (headless Edge, 390px) | computed font size / control height of every visible element, 84 → 107 page kinds (not the home) | text < 14px: 1086 → 59 elements (the branch name in the header, fixed after); controls < 44px: 1146 → 127 of 2995 (mostly the logo link and inline ✎, fixed after) |
| Speed (scratch DB with 75 days of reports, same machine load, median of 5, 2 rounds) | test client, before = commit 38bd0f8 in a worktree | owner home 534 / 511 → 518 / 510 ms (308 queries both); managers 109–148 → 124–143 ms (+7 queries = the «حساب با مرکزی» badge). Owner home NOT made faster: the hot spot is `parties.services.account` (≈ 13 calls, 75 queries) — money code, not «simple and safe»; left in BACKLOG. |
| Screenshots | before / after, 390 + 1280 px, 5 most confusing pages | `data/dev/t086-compare/index.html` (not in Git) |

## 9. Open issues
- finance-reviewer (/task-close, 1405/10/02): **PASS, no BLOCKER**. WARNs: (1–4) rewritten old-dashboard tests checked context only → fixed: the home's «داده ثبت نشده», «ناقص», 37,000,000, «افتتاحیه ثبت نشده» and the exits per title are asserted on `/owner/`; (5) the owner / central-manager list comparison is by data (pk, balance) instead of identical HTML — accepted (same function); (6) the badge costs ≈ 3 queries per manager page — speed only, measured +7 queries / ≈ +10 ms.
- Owner home speed (≈ 510 ms on the scratch DB on this machine) unchanged; next step = batch `parties.services.account` for the home lists (money code: needs its own task + finance review).
- Exit / expense approval pages not touched (next task removes them).

## 10. Next step
Owner: look at the pages on phone + desktop (local app), confirm or change. Next task: remove the owner's exit and expense approval pages (not touched here).
