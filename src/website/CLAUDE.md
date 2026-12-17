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
* Background: the v1 background pattern.
* Hero images: the owner's food-tray photos.
* Forbidden: crown, arch/dome frames, boteh / eslimi ornaments.
* Persian RTL, responsive (phone ≈390px first, tablet, desktop); never break the desktop design.

## Host files — never delete
* Never delete `.php` files, `google*.html` verification files, or uploaded files on the host.

## Git
* Commit only website paths: `git commit -- src/website ...` (or other paths the owner named). Never `git add -A`.
* Push to the current feature branch only. Never merge into `main`, never force-push, never `--no-verify`.
* Scan the diff for secrets before committing.

## Reporting
* Report to the owner in short, simple Persian.
