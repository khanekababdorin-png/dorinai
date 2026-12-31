# UI rules — standing rules for every page (DORIN AI)

Owner, 1405/10/04 (2026-12-25), T-091 (D-107). They apply to EVERY page of EVERY dashboard, now and in later tasks.
They merge and extend the T-089 rules (D-105, [docs/architecture/ui-redesign-v2.md](architecture/ui-redesign-v2.md)
§T-089), which stay valid. Linked from [AGENTS.md](../AGENTS.md) §4a. Numbers, rules and access never change because
of a design change.

## 1. Page
1. No crowded pages. One job per page.
2. No useless explanations and no repeated titles. A hint stays only if it helps; short and simple (T-089).
3. Classic, dignified tone; dark ruby and gold; no emoji, no greetings, no childish effects.
4. All branches look and work the same (one template, one engine — D-023).

## 2. Text
5. No small text: ONE minimum size `--t-min` = 16px (`static/css/app.css`); bold and clear, strong contrast;
   amounts, names and titles clearly bigger (`--t-amount`, `--t-big`).

## 3. Numbers and lists
6. First view shows only the name and the amount; details open on tap.
7. The same number never appears twice on a page.
8. One row per item: name on the right, amount on the left (component `.sumline`).
9. Tiles of one list have the same shape (component `.party-list` tile).
10. History = ONE timeline, newest first, date tab on top of each entry, red and green (component `.timeline` /
    `.tl`, e.g. `templates/central/_timeline.html`). Past days through «همهٔ روزها».

## 4. Entering data
11. The system computes; people enter the REAL value; the difference sits right under it — shortage red, surplus
    green. Missing data is «داده ثبت نشده» / «ناقص» (or «—» on a preview), never zero and never an invented number.
12. Everything already known is filled in automatically.
12a. (T-104, D-123) Every form that writes data warns BEFORE saving through the one window `core/_prewarn.html`
    (`apps/core/prewarn.py`): all warnings of the form together, one short sentence each with the typed and the usual
    figure (never a figure the role may not see), «اصلاح» / «ثبت با همین مقدار» (words since T-107d); nothing when all is normal; an
    empty optional field is only a «نیاز به تکمیل» mark, never a window. Pilot: warn only.

## 5. Devices
13. Phone first (≈390px), including iPhone Safari; then desktop. Never break the desktop design.
14. Safari: no window, sheet or timeline whose height can become 0 (no `flex: 1` bodies; give min-heights) (T-089).

## 6. Components (reuse, do not invent a new style)
Cash report, cards and timelines are the reference. Shared classes live in the T-089 layer of `static/css/app.css`:
`.sumline` (row), `.party-list` (tile), `.sumbox` (big summary), `.timeline` / `.tl` (history), `.pill`, `.card`.
The home page windows use `static/css/home.css` (`.win`, `.tile`). T-091b: a picture never lies on an amount or a
pill (the amount has its own full-width row; size follows the tile width); a date tab is one shape with its window or
card (same colour, no line or edge at the joint, clean at 125% / 150% zoom). A switched-off control (preview) keeps full
contrast: dashed border, light background, no low opacity (T-091 `.wh-off`, `.wh-btn-off`, `.wh-tile-off`).
T-093e: pictures stay fully inside their window; windows side by side have the same height; text on red is ivory; text
contrast is at least 4.5:1 (small gold-brown text = `#6b4e1f`, not `--logo-gold-dark`); a void or old record is grey or
dashed, never faded; a comparison («بیشتر از معمول») is shown only when there is a usual amount above 0.
T-099 (D-118): a home is one job per tile with its state under the name (`.wh-jobs` / `.wh-job`, `templates/warehouse/_jobs.html`);
pick lists are tiles (`.wh-pick`); whole numbers get + / − (`.wh-step`); a day is chosen with chips («امروز / دیروز / پریروز»);
a long entry is one item per page with a summary before saving (`static/js/countwiz.js`). Every menu stays one row on a
phone (short words: `core.context_processors.SHORT_LABELS`).
