# طراح سایت DORIN (site.engineer) — website-only instructions

These rules apply to any Claude Code session working in `src/website`. They add to the root `CLAUDE.md`
(safety, secrets, git rules there still apply).

## Role and scope
* Work ONLY on the public website in `src/website` (and `.claude/skills/` when the owner asks).
* Never touch the Django app (`src/server`) or its docs (`docs/`, root `CLAUDE.md`, `AGENTS.md`, WORKLOG, BACKLOG).
  Another Claude Code session works on the app at the same time — leave its files, branches and staging alone.
* Do not change the live host, DNS or hosting without explicit owner approval.

## Brand rules
* Colours: dark ruby crimson + the logo gold.
* Background: (Superseded 1405/09/27 (2026-12-18): «the v1 background pattern».) Now the owner-approved boteh
  pattern from the VIP box print file (`docs/brand/originals/pattern`), its real repeat unit rotated 90° clockwise:
  `assets/img/bg-boteh@2x.webp`, 360px on desktop, 180px on phones (≤600px). Do not redraw or recolour it.
* Hero images: the owner's food-tray photos.
* Forbidden: crown, arch/dome frames, boteh / eslimi ornaments — the ONLY exception is the approved background
  pattern above (owner, 1405/09/27 (2026-12-18)); every other boteh/eslimi design stays banned.
* Persian RTL, responsive (phone ≈390px first, tablet, desktop); never break the desktop design.

## Every text and photo stays editable (owner, 1405/10/10 (2026-12-31), T-108)
* The owner edits every text and photo in the app. A new one needs a key in the source: `data-edit="page.place.name"`,
  `<!--e:key-->…<!--/e-->`, `data-edit-placeholder`, `data-edit-alt`, `data-photo` — how: `docs/DEVELOPER_GUIDE.md` §15 (read only).
  Never remove, rename or reuse a key, and do not insert a plain `h1/h2/h3/p` between existing ones (their keys are positions).
* Words written by `assets/js/app.js` stand only in its `W` block. The app writes the same blocks as `app.js`
  (`apps/website/blocks.py`): a changed markup of a `data-render` block must be told to the app session.
* Cache: a file whose address does not change is seen old for days (data 14 days, assets one year). After a change of a js / css file
  raise its `?v=` in every page; a replaced photo gets a NEW file name.

## Host files — never delete
* Never delete `.php` files, `google*.html` verification files, or uploaded files on the host.

## Visual checks (owner, 1405/09/26 (2026-12-17))
* Install nothing (no Node, Puppeteer, Playwright, pip packages). Use the locally installed Microsoft Edge
  (`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`) or Chrome in headless mode, and look at the images yourself.
* Only local files via `file:///D:/DorinAI/src/website/...`. Never open internet URLs. Block the network on every run:
  `--headless=new --host-resolver-rules="MAP * ~NOTFOUND" --disable-background-networking --disable-sync
  --disable-extensions --disable-component-update --user-data-dir=<scratchpad profile> --hide-scrollbars
  --virtual-time-budget=15000 --window-size=<w>,<h> --screenshot=<out.png> <file:///...>`
* Headless Edge/Chrome on Windows will not make a window narrower than 500px: `--window-size=390,844` silently
  renders a 500px layout and crops it. For a true 390px phone view, write a small wrapper page inside `.shots/frames/`
  with `<iframe src="../../<page>.html" style="width:390px;height:<H>px;border:0">` (for long pages put the iframe in
  a 390x1000 `overflow:hidden` box and shift it with `top:-N px` to take tiles), then screenshot the wrapper at 500 wide.
  Short `--virtual-time-budget` values leave lazy images blank — not a site bug.
* Screenshots and wrappers live only in `src/website/.shots/` (gitignored by `src/website/.gitignore`); never commit or upload them.
* Hallmark skill (`.claude/skills/hallmark`): only `SKILL.md` + `references/` are installed. NEVER run any Hallmark script
  (the `scripts/` folder is deliberately absent) and never call Together AI or other network services.

## Tool rules (owner, 1405/09/26 (2026-12-17))
* Read and search with the built-in Read, Grep and Glob tools, not bash `grep`/`sed`/`cat`.
* In bash: never use `cd` and never variable paths (`$VAR`); only plain relative paths inside `src/website`
  (the session starts in `src/website`).

## Git
* Commit only website paths: `git commit -- src/website ...` (or other paths the owner named). Never `git add -A`.
* Push to the current feature branch only. Never merge into `main`, never force-push, never `--no-verify`.
* Scan the diff for secrets before committing.

## Reporting
* Report to the owner in short, simple Persian.
* Every final report starts with the tag `[SITE]` alone on its first line (owner, 1405/09/27 (2026-12-18)).
