# T-091b — Small look fixes before the 1.8 server update (look only)

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/04 (2026-12-25) — written by the owner directly |
| Approved by | Owner, 1405/10/04 (2026-12-25) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | `v1.8-final` (new, on this task's final commit; `v1.8` and `v1.8-warehouse-preview` not moved) |
| Related | T-091 (15ef009), D-107 / docs/UI_RULES.md, T-084 (home windows), T-089 (timeline) |

## 1. Goal
Look only, no money logic, no access change, no migration. Version label stays 1.8.
1. Owner home, «حساب با مرکزی» tiles: the truck covered the amount and «ریال». The amount must always be fully
   visible (12+ digits, negative, phone, desktop with 3 tiles side by side, sizes in between).
2. Same check for every other home tile with a picture, in every dashboard.
3. The date tab: no extra lines / small edges at the joint; one smooth shape; 100% / 125% / 150% zoom; Chrome and
   CSS safe for iPhone Safari.
4. Look at the pages at phone and computer size.

## 6. Questions
None (free hand on design).

## 7. Implementation report

### Causes found
- Tile: two columns (text | picture), the amount `white-space: nowrap` and the picture with negative margins → with a
  long amount or a narrow tile (3 side by side at 860–1000px) the number ran under the picture.
- Same in the head of list windows (exits, central expenses): the text side could not shrink.
- Long pills («کسر و اضافه: فیش ثبت نشده», «کسر ۱۲٬۰۰۰٬۰۰۰») also ran under the shop picture in narrow tiles (found
  during the browser check).
- Date tab: it reached only 1px into the window, the window had a 2px white top highlight running under the tab and
  stopping at its feet, the window face was a 165° gradient (its top edge darker than the flat tab colour), and on
  phones the curved feet started inside the window's rounded corner (a small step at the corner).
- Timeline: the ruby date tab sat half over the card's border with square lower corners.

### Choices (design freedom)
- Tiles (`static/css/home.css`): the picture stays beside the name and the status pill only; the amount has its OWN
  full-width row under them (grid areas «name art / meta art / big big»). Nothing can lie on the amount. Its size
  follows the tile width (container units, min ≈17px, max as before) so 12–15 digit and negative amounts stay on one
  line from 360px to 1200px; as a last resort a number wraps rather than hide. Long pills wrap beside the picture;
  narrow tiles get a smaller picture. Pictures slightly smaller (72 / 84 / 92px). Applies to every `.tile`: sales,
  account with Central, comments, warehouse — the same template for owner, partner and branch managers. Central
  manager and accountant have no picture tiles (slim entry only).
- List-window heads (exits, central expenses, parties, alarm): text side may shrink, amount size by width.
- Date tab: tab and its two curved feet reach 4px into the face (no hairline at any zoom), face gradient straight down
  (top edge = tab colour), the white top highlight removed from window and tab, feet kept clear of the rounded corner
  (tab start 34px, phone 30px). Only plain gradients — no mask / clip-path — safe for iPhone Safari.
- Timeline (`static/css/app.css`): the date is now a folder tab of the same card — same background, same 1px outline,
  no line under it; date text in the card's colour (dark red / green / brown, contrast ≥ 4.5:1).

### Browser check
Chrome (Claude in Chrome) on a test page built from the real `app.css` + `home.css` and the real pictures, with
amounts −123٬456٬789٬012, 987٬654٬321٬098٬765, −99٬999٬999٬999٬999, at widths 360, 390, 600, 700, 870, 1000, 1200px:
a script measured every amount, «ریال», pill and title against the picture — no overlap, none outside the window,
every amount on one line. Tab joint zoomed at 100%, 125%, 150%: clean. The real pages behind login were NOT opened
(no test login available to me); iPhone Safari itself not tested (CSS limited to features Safari 16+ supports;
older browsers get a fixed font size fallback).

### Texts deleted
None.

## 8. Test results
- Related: `apps.home apps.core --parallel` 94 run, 94 passed.
- Full suite once, `--parallel`: 854 run, 854 passed; `check`: no issues; `makemigrations --check --dry-run`: no changes.
