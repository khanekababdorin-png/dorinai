# T-064 — UI: expense rows, return to the same place, strip below the entry box

| Field | Value |
|---|---|
| Source | Owner prompt 1405/09/28 (2026-12-19) + owner answer to the T-064 question (strip position) |
| Decision | D-080 (UI only; no business, money, access or data change) |
| Scope | all 3 branches + central + owner (shared templates / `app.js`, no per-branch code) |
| Status | [DONE-REVIEW] |

## 1. Duplicate check (before work)

WORKLOG W-038 / W-039 (T-024): «scroll restore on Back» already existed (browser Back / «بازگشت» only). Item 2 is wider
(after save / edit / delete / leaving an edit page, entry box reopened) — built on top of it, nothing duplicated.
Item 1 and 3: nothing earlier.

## 2. What was done

1. **Card page saved rows** (`templates/finance/card.html`, `app.css`): only the title (the row's description / person /
   exit title; no expense category); ONE ✎ — the row's edit page when the day is editable, otherwise the general editor
   ✎ (`owner_pencil`) as before; the amount is the far-left item with a small 🗑 under it. Same rights as before.
2. **Return to the same place, app-wide** (`static/js/app.js` `rememberSubmit` / `isEditLink` / `restoreReturn`,
   `app.css .messages--float`): a POST form or a ✎ / 🗑 / edit / void / delete link remembers page + scroll position (+
   which entry box was open) in this tab's sessionStorage; when the user lands on that page again (the server's
   existing redirect / `?next=` keeps the date) the scroll position is restored and the entry box reopened. Messages
   («ذخیره شد», warnings) then float at the bottom of the screen (success hides after 5 s, warnings stay until tapped).
   Display only; works on every page that uses `base.html`. Without JS everything works as before.
3. **D-080 layout**: month-to-date strip moved from the top of `branch/cash.html` and `finance/card.html` to below the
   entry box; card page: card selector on top, the chosen card's box right under it; the supplier-form hint now sits
   below its form (form field help texts were already below their boxes).

## 3. Questions asked

* Item 3 (strip position touched D-072) → owner chose: strip goes below (D-080).

## 4. Tests

* New `apps/core/tests_t064.py` (7 tests): row title / no category / one ✎ / 🗑 under the amount (3 branches, manager +
  owner), outside-window ✎, strip and selector order on cash + card pages, hint below form, script hooks, delete returns
  to the same card + date.
* Full suite (`--parallel`): 567 run, 567 passed, 0 failed. `check`: no issues. `makemigrations --check`: no changes.
* Browser check NOT done (Chrome extension not connected); JS not syntax-checked by a tool (no Node) — owner check on a
  phone and desktop needed.

## 9. Review notes (finance-reviewer: PASS, 2 WARN, no blocker)

* WARN 1 — **owner decision needed**: on the card page an ordinary expense row now shows only the edit-page ✎ (rule
  «one ✎»). The edit page cannot change an expense's category or the «تسویه حقوق کامل» flag; only the general editor
  can. That general editor ✎ is still on the expense list page (`branch/_expense_table.html`), so no path is lost from
  the app, only from the card page. Options for the owner: accept (fix those from the expense list), or show the second
  ✎ again for those rows.
  **Owner decision 1405/09/29 (2026-12-20): accepted (option A).** The card page keeps ONE ✎; an expense's category and
  the «تسویه حقوق کامل» flag are edited from the expense list (general editor ✎). No code change.
* WARN 2 — fixed: the entry box to reopen is remembered by its own title, not by its position, so a page with a
  different set of boxes never opens the wrong one.

## 5. Owner check

1. Card page: add an expense → the same «+ هزینه» box is open again in front of you, the new row shows only its title,
   one ✎, the amount on the left with a small 🗑 under it.
2. ✎ on a row → save or «بازگشت» → back on the same card, same date, same place.
3. Cash page and card page: the «کسر / اضافه از اول ماه» strip is under the entry box.
