# T-022 — Public website redesign (design v4) applied to `src/website`

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/09/23 (2026-12-14) |
| Written by | Claude Code from the owner's prompts (no separate PM task file existed) |
| Approved by | Owner approved design v4, 1405/09/23 |
| Implementer | Claude Code (VS Code) |
| Branch | feature/shahin-central-account-files |
| Related | CLAUDE.md §14 «Brand and design», «Public website content»; D-022 (site moves to VPS later) |

## 1. Goal (هدف)
The owner found the public site plain and wanted a richer, «3D» look in the brand identity. After three preview variants and several rounds, design v4 was approved and must now be the real site, consistent on all pages.

## 2. Acceptance criteria (معیار پذیرش)
- [x] `index.html` = design v4 (tray-photo hero, gold 3-line slogan, 3D «پرطرفدارها» carousel, static framed About photo, covers, catering band, review box)
- [x] Same header (centred Nastaliq wordmark), brand colours, paisley background, font (Vazirmatn) and buttons on every other page; their content, links, SEO tags and «ورود کارکنان» kept
- [x] No CDN/external library; RTL; `prefers-reduced-motion` respected; checked at ≈390px and desktop
- [x] `.php`, `google*.html`, `favicon.svg` untouched; photo originals kept in `docs/brand/originals/`
- [x] `src/website/_preview/` deleted
- [x] Phone links `tel:+98…`
- [x] Tests / check / makemigrations / secrets scan / commit — via `/task-close`

## 3. Constraints (محدودیت‌ها)
- Must NOT change: `.php` files, `google*.html`, `favicon.svg`, the live host, DNS.
- Out of scope: uploading to Plesk (the owner does it by hand), the owner-panel code (`apps/website`).

## 4. Scope and plan
- New: `assets/css/theme.css`, `assets/js/home.js`, `assets/img/pattern-boteh.svg`, `logo-nastaliq.png`, `hero-tray-1.webp`, `hero-tray-2.webp`, `about-chicken-tray.webp`.
- Modified: all 9 pages (theme link, wordmark, theme-color, `tel:+98`, `app.js` cache version; `index.html` new `<main>` + `home.js`), `assets/js/app.js` (`telNo`, carousel layout for `data-render="popular"`).
- `styles.css` and `enhance.css` unchanged (theme.css overrides them).

## 7. Implementation report (گزارش اجرا)
- Inspected: all pages (identical header/footer/phone bar), `app.js` `data-render` hooks, `apps/website` slot logic and tests.
- Kept the shared header/footer markup (owner-panel text slots, `data-render` footer phones, the staff-link test) and restyled it in `theme.css`; inner pages show their content on bone «paper» panels over the ruby paisley background.
- `app.js`: `renderPopular` renders the v4 carousel when the container has `data-layout="carousel"` (still from `data/menu.json`); fires `dorin:popular` for `home.js`. `telNo()` writes `tel:+98…` for branch/footer phones.
- Assets no longer referenced by any page/CSS/JS/data (kept, not deleted): `assets/img/hero-1.webp`, `hero-2.webp`, `hero-4.webp`, `grill-poster.webp`, `name-gold.png`, `assets/video/grill.mp4`.
- Owner choice after the first commit attempt was blocked (sensitive-data check): `docs/brand/originals/` is git-ignored (kept only locally, never deleted) and added to the local backup (`scripts/backup.ps1 --brand`, `brand-originals.zip`, checksummed in `manifest.json`). Tested: real backup run (brand=5) + `verify` OK.
- Decision needing approval: the 3-line home headline uses `<br>`, so it is no longer editable as plain text in the owner panel («متن صفحه‌ها»).

## 8. Test results (نتیجه تست)
| Check | Command | Result |
|---|---|---|
| Test suite | `manage.py test` | 307 run, 307 passed, 0 failed |
| Django check | `manage.py check` | no issues |
| Migrations | `manage.py makemigrations --check --dry-run` | no changes |
| Finance review | — | not needed (no money code touched) |
| Secrets scan | staged diff | brand photo originals excluded from Git (owner); no IPs, keys, passwords, tokens or IDs; only the public branch phone numbers (already on the site), link format changed to +98 |
| Manual/UI | Chrome, 375–390px and 1366–1440px | all 9 pages: no horizontal scroll, mobile menu works, 73 internal links/assets → 200, all phone links `tel:+98…` |

## 9. Open issues
- Exact ruby hex values to be confirmed by the owner (CLAUDE.md «Brand and design»).
- Not tested on a real iPhone/Android device.

## 10. Next step
The owner uploads the files listed in the final report to Plesk `httpdocs`.
