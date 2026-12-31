[APP] Version 2.2: everything that was left out, one run (requests 22 to 30 of my list, without 27, the voice message, which is not to be built)
First check docs/WORKLOG.md, docs/BACKLOG.md and git log for parts already built; skip them and say so. Read AGENTS.md, docs/UI_RULES.md and .claude/agents/finance-reviewer.md. Start only when version 2.1 is finished and committed (tag v2.1 exists) and no tracked file has uncommitted changes (untracked files are fine); otherwise change nothing, tell me in one line and stop. Use the next free T, D and W numbers.
I am travelling: do not stop to ask. Take the safest option, go on, and list your choices in the report. If a part cannot be finished safely, leave that part out completely, note it in BACKLOG and go on.


HOW TO WORK
- This is a long run on purpose; the "3 to 4 items per task" rule does not apply here. Work in the order A, B, C, D, F, G, H, I (there is no part E). One commit per part, more where a part says so. After every commit the app works, the related tests are green and nothing half built is visible, so that a stop at any point leaves working parts.
- After each part write its state into the task file: done, choices, tests, what comes next. If the run is interrupted and I send this text again, continue after the last finished part.
- DO NOT PUSH the branch or the tag in this run, not in /task-close either; I will tell you when. No merge to main, no server update.
- Names of files and functions below were checked against tag v2.1 (632ac5a).
- This text is docs/tasks/version-2.2-prompt.md and the 3D sample is docs/design/sales-3d-sample/ (5 files); both were put there for this run and are not committed yet. Commit the text with your first part and the sample with part H.
- Read DEVELOPER_GUIDE §13 with its stage 2 (warnings) and §19 (pages without per-row queries) before the first line of code. They hold for every part:
  * Warnings: a new form that writes data saves inside transaction.atomic(), then calls prewarn.saved(request, obj, warns, location). Its checks go into finance/prechecks.py (money) or warehouse/prechecks.py (goods), its limits into prewarn.LIMITS. Enter it in apps/core/prewarn_registry.py as USES, as OWN (its own preview, reason beside it) or as NONE (no typed figure, reason beside it); PENDING stays empty. The browser's check request (X-Prewarn-Check) runs the save and rolls it back: nothing outside the database (file, message, log) may happen in it. A figure the reader may not see is left out of the warning. Buttons stay «اصلاح» / «ثبت با همین مقدار».
  * Speed: each thing is read once per page, in a batch; the single function and the batch share one formula. Use what exists: warehouse.stock.Reader (passed as reader=), warehouse.dishes.Book, pricing.priced_many / latest_purchases, parties.services.accounts, finance.services.ledgers_for, branch.cash.cash_windows, salesfiles.services.nights_totals. No figure is kept between requests. Every new page is added to PAGES in apps/core/tests_t109.py (ceiling + no growth).

REQUEST NUMBERS: A = 22 + 23, B = 25, C = 24, D = 26, F = 29, G = 30, H = 28, I = version.

==================== PART A (22, 23) - BRANCH GOODS INVOICES, BY THE MANAGER AND THE ACCOUNTANT, NEVER TWICE
WHY: goods that a branch buys itself (e.g. soft drinks, by count) enter no stock today; branch stock knows only what came from central. Typing them takes managers long, and the paper reaches the central accounting office only every 2 to 3 days. This is the branch «ثبت خرید» of D-116 (BACKLOG, finance-reviewer T-095 d), extended with the accountant.

MY DECISIONS
- Branch goods invoices may be entered by that branch's manager, the accountant (all three branches) and the owner. It must be possible to separate this later.
- The same invoice can never be entered twice.
- The accountant never changes, moves, voids or deletes a record of anybody else. Only their own entries.
- An unpaid invoice entered by the accountant becomes a debt only after the branch manager (or the owner) confirms it.
- Salaries / personnel stay closed for the accountant.

A1. THE INVOICE
One form «ثبت فاکتور خرید» per branch, same page for all roles: supplier, REAL invoice date (may be days ago, no future day), invoice number (optional), rows (item, number of packages and/or loose units, price, row total), automatic total, optional discount / delivery cost so that the total equals the paper.
- Packages as in T-105: «نوشابه بطری، ۱۰ باکس» = 240 pieces; the usual content is prefilled and can be changed for that row. The price may be typed per package or per unit.
- The most used items of that branch first. An unknown item may be typed; it never blocks and goes to the owner's existing list of unknown items; its goods count from the invoice date once the owner connects it.
- Meat and chicken of the cold storage are bought only by central: do not offer them here. Never show additives lists, yields, overhead, adjusting percent, central's purchase prices or anything of koobideh.
- Suppliers: those with an account with THIS branch, or a typed name when it was paid on the spot. A supplier that only has a central account is refused with one clear sentence (goods of central suppliers come through central's purchase and its invoice to the branch). Nobody gets a new right to create suppliers.
TRAPS in the present code:
- warehouse.Purchase hangs one-to-one on a CENTRAL supplier entry. warehouse.stock._purchase_moves, warehouse.pricing.latest_purchases / latest_purchase, warehouse.purchases.form_catalog and yield_stats, and the price comparison read ALL PurchaseLine rows as central's. A branch invoice must never enter central's stock, prices, yields or lists: use separate records, or filter every reader, and prove it with tests.
- form_catalog returns the owner's price and central's last price: do not send it to a branch manager or the accountant. Prefill only that branch's own last price.
STOCK: the goods enter that branch's stock on the invoice date, read live by warehouse.stock (`_load` with the shared Reader) as one more source, once, with its own row in the item history. Same base rules as today: a late invoice corrects all later days by itself, a typed count never changes. If the branch's warehouse is still switched off, the invoice is recorded and counts when it is switched on.

A2. THE MONEY, ONCE
Every invoice has exactly ONE money state, always visible:
a) «وصل به ثبت مدیر»: it belongs to a record that already exists: a plain expense of the branch, or an INVOICE entry on the branch's supplier account. Linking changes nothing in that record. One expense may cover several invoices up to its amount; one invoice has one money record.
b) «پرداخت شد از …»: entered by the manager or owner in the same form with one of that branch's own sources = one expense, made once.
c) «هنوز پرداخت نشده»: by the manager or owner = one INVOICE entry on the branch's supplier account; the later payment is the existing supplier payment, never a second expense.
d) «منتظر پول»: what the accountant saves when no record is found. No expense, no debt, no balance changes.
- The accountant's form has no payment source. After supplier, date and amount it looks for the manager's record (same branch, near date, same amount, same supplier or similar text) and shows the candidates; only one exact match is preselected. Different amount: may be linked, the difference is shown, nobody's figure is changed.
- A supplier PAYMENT entry or a «پوز» row is not an invoice: never link the goods to it as if it closed the matter, because the account still needs the invoice. In that case the state is d) and the manager's confirmation makes the INVOICE entry.
- The branch manager and the owner see «فاکتورهای منتظر شما» with one tap per invoice: «هنوز پرداخت نشده», «پرداخت شد از …», or «قبلاً ثبت کرده‌ام» (choose the record; the best one is already selected). If the supplier has no account with the branch, «هنوز پرداخت نشده» explains that the owner must open one.
- When the manager records an expense or a supplier invoice whose amount and date fit a waiting invoice, ask once «این پولِ همان فاکتور … است؟» and link it instead of leaving two.
- Money that was MADE by the invoice (b, c) and the invoice are one document: edit, void, owner delete and restore move both. Money that was only LINKED (a) is never touched by the invoice: void of the invoice only unlinks; if the manager later edits or voids the linked record, the invoice stays, the difference is shown, or it goes back to d).
- The page «جمع هر هزینه در ماه» (home:expense_month, branch/expense_month.py, D-129) sums branch.Expense by its «شرح». An expense made by an invoice (b) is counted there once, follows edit, void and restore, and gets a steady «شرح» (the supplier's name, without number or date) so that one supplier stays one title. A waiting (d) or unpaid (c) invoice is not in it.
- The owner-only rule of D-129 for a «فاکتور بدون کالا» is about central's invoice to a branch and stays as it is; the supplier INVOICE entries of a branch stay as they are too.
- check_links and check_balances must know the new records.

A3. NEVER TWICE
- One list per branch, shared by manager and accountant, for whoever comes first. While the supplier and date are typed, the form shows that branch's recent invoices of the supplier.
- Same branch + supplier + invoice number (Persian / Latin digits, spaces and leading zeros ignored) = REFUSED, with a link to the existing one. This is the one hard block; typed INVOICE entries of the supplier account count too.
- No number, or another number, but the same total, or the same items and quantities, within 3 days = the existing one is shown in the usual warning window with its usual two buttons, and the sentence says that saving means it is another invoice. Use core.prewarn for this and for the usual warnings (package typed as unit, price far from that branch's last one); no second window for one thing.
- Goods that came by central's invoice are not a purchase: warn when the same items came from central within 3 days.
- Checked on the server under a lock, also for two people saving at the same moment, and with the one-time token against a double tap.
- When the second person has the same paper in hand, one button «همین است» marks the existing invoice as «کاغذ رسید» instead of a new entry. It changes nothing in the record.

A4. WHO
- One setting per branch, owner only: «ثبت فاکتور کالا: مدیر و حسابدار / فقط مدیر / فقط حسابدار», now «مدیر و حسابدار» for all three. Enforced on the server; it never touches old records.
- The accountant edits or voids only their own invoices; the manager their own by today's edit window; the owner all. A manager who finds a mistake in the accountant's invoice has one button «نیاز به اصلاح» with a short reason, and the other way round. An accountant's edit of an invoice whose debt the manager has already confirmed changes the debt only after a new confirmation.
- accounts.middleware.AccountantGuard stays the one list: add exactly the new pages and POSTs by name, everything else stays refused. Partner: looks only. Central manager: no access. Another branch's manager: refused, also by direct address.

A5. «هنوز نهایی نیست»
Until the paper arrives, stock is too low and a count shows a false surplus. The accountant has one button per branch: «فاکتورها تا تاریخ … کامل است» (can be moved back). While a count day is later than that date, its shortage / surplus carries the short label «هنوز نهایی نیست»; nothing is hidden or recalculated by the label. If there is no active accountant, no label. The accountant does not see the shortage pages.

TESTS A
Each branch x manager, accountant, owner, partner, central manager, another branch's manager, by page and by direct address. Money states a to d: cards, cash, expenses, supplier balance, debt to central identical before and after an accountant's entry; expense never counted twice; confirm twice = one debt. Payment entry already there: invoice still needed, balance right. Duplicates: same number in other digits, same total, same items, two simultaneous saves (PostgreSQL behaviour), double tap. Late invoice before and after a count. 10 boxes = 240. Central's stock, latest price, yields and price comparison identical before and after a branch purchase. Edit, void, owner delete, restore. No hidden price or recipe in any response.

==================== PART B (25) - MISSING INVOICE NUMBERS OF A NIGHT'S SALES FILE (D-116; not the purchase invoices)
- When a counted night file with invoice numbers has gaps between its first and last number, that branch's manager sees one neutral line «برای کامل شدن حساب انبار» with the numbers. For each: «ثبت اشتباه بود» (no effect), or «پخته و برگشت خورد» (dish + count, which becomes waste through the dish analysis, on that night, once).
- The same for all branches, no accusing word, no red, never blocks, may stay empty. Only the owner sees counts and the trend per branch.
- Replacing, voiding, restoring or re-dating the file: an answer whose number is now in the file has no effect any more; nothing counted twice. A file without invoice numbers: no line.
- The manager sees only that it was saved, never the amounts of the analysis (koobideh above all, also not in logs or responses).
- ONE function finds the missing numbers; part D uses the same one, never a second rule. Numbers that are not whole numbers, or a jump of more than 200, are not listed one by one: one line «شماره‌ها پیوسته نیست».

TESTS B: no gap, one, several, both answers, file replaced / voided / re-dated, waste once, stock before and after, no analysis amount in the response.

==================== PART C (24) - THE ACCOUNTANT: CONTROL, QUESTIONS, DASHBOARD
WHY: the accountant of the whole group (three branches and central) controls, but must not be able to change or move a manager's entry. Today the role only looks (T-077, D-097).

C1. «بررسی شد»
- The accountant marks one branch and day as checked, separately for «گزارش صندوق», «کارت‌ها» and «خرج‌کرد», and single central invoices to the branches.
- The mark is its own record. It never writes to the checked record and changes no amount, balance, status or edit right. Anybody may still edit as before.
- If something in the checked day changes afterwards (edit, void, new late entry), the mark becomes «بعد از بررسی تغییر کرد» by itself, with what changed: old and new figure, who, when. For this keep a fingerprint of the checked figures, not a second copy that anything calculates with.
- What the accountant may not see stays unseen here too: exits only as the one total; no name, letter or single amount of a partner's exit in the list of changes, not even indirectly.
- The accountant can undo their own mark. Owner and partners see the marks; managers do not get a feeling of being watched: no red, no counter for them.

C2. «سؤال دارم»
- Beside a day, an expense, a card row, a supplier entry, a branch goods invoice or a central invoice: one button, one short sentence, sent. It uses the existing messages (files.messaging), with a link to the record.
- It goes to the manager of that branch; for central's own records to the central manager. The owner sees every question and answer (partners as today). This replaces «accountant → owner only» of D-111. The accountant may also write to those managers and the owner freely; a branch manager answers the accountant, but another branch's manager never sees it.
- The link opens only what the receiver may see anyway.
- States: «منتظر پاسخ», «پاسخ داده شد», «بسته شد» (closed by the accountant or the owner). The manager sees an open question in «منتظر شما», in neutral words. A question never blocks anything.

C3. THE ACCOUNTANT'S DASHBOARD
Replace the chooser as first page; the pages behind it stay. First view, nothing more:
1. «ثبت فاکتور خرید» as the main button (branch chosen first, kept for the next paper, so a pile of papers is quick: after saving, the empty form of the same branch opens again).
2. One tile per branch: how many days wait for checking, invoices «منتظر پول», «فاکتورها تا …», open questions. A tap opens that branch's list.
3. One tile for central: central's debts, central invoices waiting, unchecked ones.
4. «امروز»: a short list made from the live records, not from a fixed plan: yesterday's three cash reports (missing or ready to check), days changed after checking, answers that arrived, and once a week the supplier balances to compare with their statements.
Days before the accountant's first check day are not counted as arrears: ask for that start date once.
The owner gets one line in the dashboard, only when there is something: open questions without an answer for 2 days, invoices «منتظر پول» older than 3 days.
Salaries, sales files, shortage pages, recipes, additives and exit details stay closed. AccountantGuard stays the one list; add only the new pages and POSTs by name.

TESTS C
Every role x every new page and POST, by direct address too. Accountant: every existing POST outside the list is still refused; no managers' record changes through any path (compare the records before and after). Mark, later edit, void, late entry, undo; an exit changed on a checked day shows no detail. Question: right receiver, other branch blind, owner sees all, link without a new right, states. Dashboard counts = the lists behind them, with empty data too. Missing numbers: no gap, one, several, both answers, file replaced, waste once, stock before and after, no analysis amount in the response. check_balances: 0 different.

==================== PART D (26) - THE FULL «تحلیل فروش» PAGE
WHY: a one-time analysis of the sales files of 1 to 6 Dey, made outside the app, was much more useful to me than today's page. I want ALL of it in the app, calculated by the app itself as soon as a sales Excel is in, shown as charts that are easy to read, with an on / off switch per section, so that later I turn off what I do not use. No AI and no written advice here; no guesses in the texts.
Extend the present page (salesfiles.analysis, sales:analysis, templates/salesfiles/analysis.html). Nothing it shows today may be lost. Owner and partners only, everybody else 404 as today.

D1. FRAME
- Period: «شب» / «۷ شب» / «ماه», previous / next, date. It opens on «۷ شب» ending on the last night that has a file. «۷ شب» = the 7 nights ending on the chosen day (replaces Saturday to Friday), so every weekday is in it once; it is compared with the 7 nights before.
- First view: sections 1 to 4, open. Sections 5 to 16: one closed row each (title only), opened by a tap.
- Every section has the same shape: title, ONE short result sentence made from the numbers, ONE chart, and «عددهای دقیق» on tap (table, exact rial, item codes). Charts in million toman. Long lists: the first 10, the rest on tap.
- Branch filter on top: all three together (each in its fixed colour, charts.branch_css) or one branch.
- Charts: reuse apps/home/charts.py and the .chart / .key / .sf-bar classes (inline SVG, no library, no inline style because of the CSP, table beside every chart). Vertical bars for nights, horizontal bars for ranks, one stacked bar per branch for shares, low / average / high bars for ranges, coloured squares for files. No pie, no 3D here. Readable at 390px without scrolling sideways, text at least 16px, never by colour alone.
- Missing is never zero: a branch without a file is «داده ثبت نشده»; a night without a file is a gap in the chart; nights used are named («از ۵ شب»). Only nights with a file count in an average. A comparison uses only nights that exist on both sides.
- Month: totals follow the present `sources` rule (a month file and night files are never added). Sections that need invoices or single nights use the night files of that month and say from how many nights; without them: «این بخش فایل شبانه لازم دارد». The short layout has no amounts, the items layout has no invoices and no groups: say it, no zero.

D2. ONE SET OF RULES for all sections (write them once, in one place)
- Sales = «جمع کل» after discount, in rial. Staff rows (zero price, is_free) are never sales.
- A row with an amount but a total of 0 (100% discount) and a receipt whose total is 0 are not sales either: not in number of receipts, average, middle, ranks, skewers or pairs. They appear in sections 7 and 13.
- Receipt = one invoice number in one file. Middle receipt = median; with an even number the average of the two middle ones, whole rial.
- Big order = receipt ABOVE a limit; start value 100,000,000 rial (10 million toman), changed by me in the settings.
- Items by code, shown name as today (shown_names).

D3. SECTIONS (in this order; each has a fixed short key)
1 «فروش هر شب»: a bar per night and branch, with a thin mark = the same weekday last week; best and weakest night, share of each branch. Flat and small: the home page is the place of last night's sales, do not build a second copy of it here.
2 «تعداد و مبلغ فیش»: receipts per night; average, middle, and average without big orders, per branch.
3 «پرفروش‌ها»: first 10 by amount, switch «مبلغ / تعداد», 20 and all on tap, share of sales; beside each the change per night against the previous period (up / down). The present sudden changes (7 against 28 nights) stay here on tap.
4 «سیخ و پرس برای آماده‌سازی»: koobideh skewers 110 / 150 / 180 sold per night and branch; low, average and high night, with and without big orders; nominal kilos (skewers x 110 / 150 / 180 g); staff skewers apart. Below: portions per night of barg (1, 101), lamb (2, 102), saffron breast (7, 109), thigh (8, 110, 513, 515), chef's chicken (9, 112), bone-in chicken (6, 111, 125, 512), wings (15, 16), shoulder (17, 35), trout (18, 118).
   Skewers per dish come from «آنالیز غذاها», with the analysis in force on that night: count the koobideh dishes (codes 5 / 30 / 4) inside each dish, all levels, old `koob` rows too. ONLY the number of skewers may leave that function: never an item, a gram or anything of what koobideh is made of, not in the response, the log or an error. A sold dish without analysis is listed as «بدون آنالیز», not guessed. Expected result: 105 = two 110; 106, 107, 108, 100, 401 = one 110; 104 = one 180.
5 «سفارش‌های بزرگ»: number, amount and share, per branch and per night; the most ordered dishes in them; every order with its content on tap.
6 «همراه غذا»: % of receipts with a drink (first and biggest), tomato (202 to 204), bread or service (205 to 207), separate rice (209, 124), any rice (separate, or a dish of group «چلوکباب»), platter (222); per branch.
7 «نیاز به نگاه»: one row per kind with its number, 0 = hidden, list on tap: missing invoice numbers (function of part B); receipts and rows with 100% discount; two receipts with exactly the same items and amounts, at least 2 different items, at most 3 numbers apart, same night; two big orders at most 10 numbers apart whose items differ in at most one; 15 or more drinks / side items and no main dish; nights without any staff meal; the same item with two prices in one branch on one night; one code with clearly different names in two branches. Neutral words, no red, «به‌تنهایی نشانهٔ خطا نیست» once.
8 «رشد واقعی»: this period against the one before: the whole change, split into «گرانی» and «فروش بیشتر یا کمتر». Price effect = sold quantity x (price now - price before), per branch and item; price before = that branch's most frequent price on its last night before this period, at most 28 nights back; an item without one counts with its own price, and the share of sales that could be compared is written.
9 «کم‌فروش‌ها»: items with at most 10 sold per 7 nights in all branches together (scaled to the nights with a file, rounded up), and apart from them items sold in the 60 nights before but not at all in this period. Not for a single night.
10 «سهم گروه‌ها»: share of each group of the file, per branch.
11 «با هم سفارش می‌شوند»: 15 most frequent pairs, and the pairs that belong together most (from 0.5% of receipts, at least 5): «از هر ۱۰ خریدار …، چند نفر … هم گرفته‌اند», and how many times more than by chance. Receipts with more than 40 different items stay out, as today.
12 «قیمت‌ها»: the same item on the same night with a different price between branches (last night on which at least two branches sold it), and price changes within the period for the 15 best sellers. Some differences between branches are on purpose: neutral words.
13 «غذای پرسنل»: quantity per item and branch, nights with and without; 100% discounts. An estimated value at menu price for codes with a clear sold twin (500=5, 501=7, 502=8, 503=28, 504=209, 505=300, 508=203), called «تخمین با قیمت منو، نه هزینه»; the others only as a quantity.
14 «اندازهٔ فیش‌ها»: number and share of receipts and of sales up to 500 thousand, to 1, 2, 3, 5, 10 million toman and above; and how many items make 80% of sales.
15 «توضیح‌های مشتری»: the most frequent notes on dishes, with their number and branch.
16 «فایل‌ها»: nights x branches as coloured squares: there, missing, waiting for a date; receipts, rows and total on tap, link to the branch's files; rows where price x quantity differs from the amount, if any.

D4. SWITCHES
- Page «بخش‌های تحلیل فروش», from «تنظیمات» and from a small button on the page: one switch per section, all ON at the start, and the big-order limit in toman. Only I change it; it holds for me and the partners. A new section added later is on by itself.
- Off = the section is not shown, not calculated and not reachable by its address. Nothing is deleted; on again = everything as before. Store only the keys that are off, in core.AppSetting (no migration), with an audit line.

D5. LIVE AND FAST
- The analysis is there as soon as a file is in. Read live: upload, replacement, void, restore, new date and a held file show at once, in every section. After an upload by me, one link «دیدن تحلیل این شب».
- The present `build` reads every row of the period into Python: a month would be tens of thousands of rows. Do the sums in the database (group by night, branch, item, receipt); read single rows only for the lists behind a tap.
- The page loads sections 1 to 4 only. Each other section has its own address and is loaded when it is opened, one request at a time (it also works without JavaScript, as a link). A section that is off costs nothing.
- Test data: 120 nights x 3 branches x about 700 rows. Target on your machine: first view under 300 ms, any section for a month under 400 ms, and the query count does not grow with the nights. Report the times.
- If and only if a section misses the target, you may store small sums per file, made in the same transaction as the file's rows: a file's rows never change after saving (a correction is a new file), so such a sum cannot go stale. Then one function writes them, the page reads only counted files, a command rebuilds and compares them, and the registry of T-101 lists them. Say so in the report.

TESTS D (invented data, results worked out by hand): every section for one night, 7 nights, a month; one, two and three branches; no file, one night missing, short layout, items layout, month file with and without night files; staff rows, 100% discount, even and odd number of receipts, receipt exactly at the big-order limit, an item with two prices, invoice numbers equal in two branches (never mixed), a dish inside a dish. Sums of the sections agree with each other and with the files. Replace, void, restore, re-date, hold: every section follows. Each switch on and off. Every role by direct address. No koobideh content in any response.

==================== PART F (29) - BAGS AND CONTAINERS FROM EVERY INVOICE
All branches are takeaway only. Each sales invoice uses a bag, and loose kebabs use containers by the number of skewers in the invoice. The containers of dishes that always use the same one (chelo) stay in «آنالیز غذاها», as today.
- One page for me, «کیسه و ظرف هر فاکتور» in «انبار», one table for all branches: (a) which bag and how many per invoice; (b) steps «از چند سیخ تا چند سیخ» = which container and how many; above the last step the steps repeat; (c) how many skewers each loose dish counts: starts with 1 for codes 1 to 14, 30, 36, 512 and 513 as a suggestion that I confirm.
- I have not given the numbers yet. As long as (a) or (b) is empty, that part takes NOTHING from the stock, and the page says «هنوز پر نشده». Never fill in a guess. When I save, I choose as in the dish analysis: «از امروز به بعد» or «از اول»; older versions stay.
- Rows with a note: «ظرف مشتری» = no container for that row (the bag stays); «تقسیم بر ۲» (any number, Persian or Latin digits) = that row's skewers are packed in that many equal parts, each with its own container; «تقسیم بر» without a number = like no note.
- Staff rows use neither bag nor container. A receipt with only staff rows: nothing.
- Never twice: a dish whose own analysis already has a container is not counted among the loose skewers.
- Same way as the present sales use (warehouse.use): nothing stored, read live, once, in the history of the item as «مصرف فروش»; a replaced or voided file corrects itself; counts stay the base. A night whose file has no invoices (items or short layout) is «ناقص» for these items only.
- Because it is an estimate, the shortage / surplus of these items carries the word «تخمینی». When a branch has at least 4 counts, show its usual range beside it and point out only what lies outside.
- Speed: only when the rules are filled and such an item is asked for, only the nights after the last count, grouped in the database. The warehouse pages must stay as fast as after T-109.
TESTS F: rules empty = stock identical to before, for every item; bag only; each step, its limits and above the last; every note; staff rows; a dish with its own container; two versions; file replaced; night without invoices; before and after a count; central's stock untouched.

==================== PART G (30) - COMPARISON OF THE BRANCH WAREHOUSES
The page «مقایسه‌ی شعبه‌ها» exists as an empty preview (warehouse/parts.py "compare"). Build it, for me only, as before.
- Only branches whose warehouse is switched on AND that have at least two counts. The others are named in one line «هنوز راه نیفتاده», without numbers. With one such branch: its own numbers and «با راه افتادن شعبهٔ دوم مقایسه می‌شود».
- Always in percent, because the branches have different sizes, amounts on tap. Between two counts, per item: use = sales use; کسری = shortage / use; ضایعات = waste / (use + waste); بازدهی = use / (use + waste + shortage). A surplus is shown as a surplus and never lowers another item's shortage.
- First view: three simple bars per branch (کسری، ضایعات، بازدهی) for cold storage, by the rial value of the items at the central to branch price of that day, period = the last two counts; month and other groups on tap. Then the items with the biggest difference between branches, and an item short three counts in a row.
- An incomplete period («ناقص»: missing night, dish without analysis, unfinished count, «هنوز نهایی نیست» of part A) is marked and does not enter the comparison. Never zero for missing. Use zero = no percentage.
- It reads the same calculations as «کسری و اضافه»; no second formula. Neutral words. Bags and containers of part F carry «تخمینی» here too.
TESTS G: 0, 1, 2 and 3 running branches; incomplete, surplus, use zero, count edited later, branch switched off again; figures equal to «کسری و اضافه»; every other role refused by direct address.

==================== PART H (28) - 3D SALES DISPLAY ON THE HOME PAGE
I like the sample; build it like that. Sample with invented numbers: docs/design/sales-3d-sample/ (index.html, stage.js). If the folder is missing, skip this part and say so; do not invent another look.
- One tower per branch with a small shop on top, a gold ring = the same weekday last week. Tap a tower = its last 7 nights. «دیشب» / «این هفته» / «این ماه», total, rounded amount in million / milliard toman, exact rial on tap. Owner and partners: all three branches. A manager: only the own branch, as nights.
- The warning «کل فیش با فایل فروش برابر نیست» (slips_wrong, T-107d) and the other notices above the sales stay where they are.
- It REPLACES the sales tiles and their sheet on the home page (home.html): same figures from the cash reports, nothing shown twice. Keep there: «کسر و اضافه» of the night, «ناقص», «داده ثبت نشده», the way to that day's cash report. The tiles stay as the view without WebGL and without JavaScript. The page «تحلیل فروش» stays the place for everything deeper; one link leads there (owner and partners).
- Never count a missing or incomplete report as zero, neither in totals nor in comparisons.
- The server sends a manager only the own branch, no percentage, and no comparison with last month (it would reveal the growth of the contest): only the amount of difference with the same weekday last week.
- Plain WebGL from our own script, no library; it draws only while something moves; reduced motion = the final picture at once; the page must not open slower: the numbers are there first as text, the picture comes after.
- 3D elsewhere: not in this run.
TESTS H: each role's response holds only its own branches; missing, incomplete; no WebGL; reduced motion; same figures as before.

==================== PART I - CHECK AND VERSION 2.2
- You may back up the PC development database and apply the pending migrations to it, and run the app locally on a SEPARATE test database with invented data. Never open or change my real amounts for this.
- Walk through the new pages as every role: open, branch switch, back, save, edit, void. The chosen date stays; the main dashboard is always current. Look at 390, 820 and 1280px: nothing cut, crowded or overlapping, no text under 16px.
- check_balances on the test data: 0 different. check_links: nothing new. makemigrations --check: nothing missing. The main pages are not slower than in v2.1: the ceilings in apps/core/tests_t109.py stay as they are, none is raised, and you compare the times.
- Change the shown version from 2.1 to 2.2 everywhere it appears. Commit and tag v2.2 on the final commit, locally. If the tag exists, stop on this item and tell me. Do this also when a part was left out.

STANDING RULES
- LIVE UPDATE EVERYWHERE: one change shows at once in every related place (cash, cards, personnel, debts, warehouse, reports), for every role, by the existing "one document, always equal" rule. Never keep a second copy of a figure.
- All three branches (Shahin, Shahrara, Fatemi) work the same; also check the owner, partner, central manager and accountant views.
- You have a free hand on design, layout and small usability: classic and dignified, ruby + gold, text at least 16px, no crowded page, one job per page, details on tap, phone first (iPhone Safari and Android Chrome, 390px), then 820 and 1280. Follow docs/UI_RULES.md. After saving return to the same date and scroll position.
- No other change to money rules or access. Old records never change by themselves; what they affect is listed in the report instead.
- The server is PostgreSQL, development is SQLite: schema and data in separate migrations, never edit a committed one, no test that depends on row order.
- No real amounts, names or secrets in tests, docs or the report. Leave unrelated uncommitted and untracked files alone, stage files by name.
- If the system refuses to start the app or a test database, do not work around it: do the rest and say what was not seen.
- This task changes access on purpose, only as written above.
- Every new form that writes data is in the warning registry (see HOW TO WORK).
- Commit only on the current feature branch, one commit per part.

TESTS IN GENERAL: related tests while working; the full suite once at the end with --parallel, not again in /task-close. Run finance-reviewer once after parts A to C and once after parts F and G, and add the new rules of A, B, C, F and G to its file (those of A replace T-095 d).
DOCS: WORKLOG, BUSINESS_RULES (D-097 «view only» is replaced as in parts A and C; D-111; D-116), DEVELOPER_GUIDE (rules of the sales analysis in one table), BACKLOG (tick the open T-095 / D-116 lines branch «ثبت خرید» and missing invoice numbers), CURRENT_TASK, PILOT_RELAXATIONS (both may enter), task file.
REPORT: short, simple Persian, first line [APP]. Answer EVERY number from 22 to 30 except 27 on its own line with done, partly or not done; when partly or not done, what is missing and why. Then: choices you made for me, test results, times of the sales analysis, what was not seen on a real phone, what I have to fill in myself, ALL new migrations since tag v2.1, last commit and tag, exact server steps if any, anything left open.
Finish with /task-close, without its push step.
