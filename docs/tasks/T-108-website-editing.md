# T-108 — website changes really show; every text and photo editable

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/10 (2026-12-31) |
| Written by | Claude Desktop (PM), 1405/10/10 (2026-12-31) |
| Approved by | Owner, 1405/10/10 (2026-12-31) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Related | D-125, W-136 … W-141, D-009, T-022, T-081, T-088 |

(T-107 is reserved for version 2.1.)

## 1. Goal
(1) A change the owner makes on the website pages of the app really shows on the public site. (2) Every text, photo and
photo caption of the public site can be edited by the owner in the app.

Cause of «my change does not show»: the host serves `data/*.json` for 14 days and `assets/` for one year from the browser
cache, and `app.js` loaded the data from an address that never changed. The static HTML and the JSON-LD kept old prices.

## 2. Acceptance criteria
- [x] A: data and every local js / css have an address that changes with the content
- [x] B: the export is built from the CURRENT source + the owner's values; nothing is dropped silently
- [x] C: every text editable (exceptions in §7) · [x] D: every photo + description · [x] E: no old values in the page source
- [x] F: clear flow save → publish → download → host
- [x] Old keys, their order and originals unchanged (snapshot of all pages, `testdata/old_numbering.json`)
- [x] Tests, `check`, `makemigrations --check` clean (§8)

## 3. Constraints kept
No merge to main, no server update, no upload, no new package, no migration. Host files (`*.php`, `.htaccess`, `google*.html`) not
touched. Untracked files of others left alone (`site-upload-*.zip`, `yalda-*.jpeg`).

## 7. Implementation report
| Part | Commit | What |
|---|---|---|
| A | caadcf8 | `website/versions.py`; `app.js` `DATA_V`, `cache: 'no-cache'` |
| B | b78d86c | `source.py`, `merge.py`, `build.Site`; zip rebuilt when the source fingerprint changed; «جایی روی سایت ندارد» list |
| C | 7b2d8ab | keys in the source, `places.py`, `facts.py`, `fields.py`, `blocks.py`, `jsonld.py`; edit view + box; `save_values` |
| D | 90da933 | logos, band, posters, photo instead of video, share photo, alts; upload at the place |
| E | 5f42c9c | tests of the static page and search data |
| F | 8264d16 | publish flow, change list, guide |

### Choices made while the owner was travelling
1. An owner value wins over a later change of the same value in the site source. Source photo paths in old saved copies are not owner
   values; only uploaded photos (`assets/img/u/…`) are.
2. A value whose place is gone no longer blocks publishing; it is listed and kept until «این‌ها را کنار بگذار».
3. «ساعت کار» of the whole site had no effect and left the form; the hours come from the branches. When the branches differ, the
   sentences for all branches stay as they are and the owner is told to edit them.
4. The title of a branch page and the footer logo follow the branch name / the site logo, unless an older own value exists.
5. Links are typed as `[ ]` in the text; their number and order must stay, the address never changes.
6. Map place: coordinates or a pasted Google Maps link. Instagram / Neshan links: only their own https addresses.
7. The share photo is always sent as jpeg (WhatsApp / Telegram).
8. The lines of the home slogan may wrap when they are longer than the screen; unchanged look proven at 9 widths.

### Not editable, with the reason (also in `tests_t108_all.py`)
Hidden robot trap of the review form; Neshan / Google Maps icons, background pattern, favicon and site icon, fonts, colours (owner);
the registered name in the search data; the second photo in the search data (`hero-3.webp`, on no page); names for screen readers
(`aria-label`) of buttons; new videos (BACKLOG).

## 8. Test results
| Check | Result |
|---|---|
| Full suite `manage.py test --parallel` | 1427 run, OK (with the process-only `PSExecutionPolicyPreference=RemoteSigned` for the T-105 PowerShell test, as in T-106; a first run without it stopped at that test and gave no result) |
| `manage.py check` / `makemigrations --check --dry-run` | no issues / no changes |
| Secrets scan of every staged diff | no hits |
| Before / after, 12 pages, 390 and 1280 px (headless Edge, local) | text and pixels identical with no edits |
| Blocks written by `app.js` vs the server's static blocks | identical, unedited and with every value changed |
| Edit flow, headless Edge | 390 px: text, photo (4000×3000 turned phone photo → 1200×1600 upright), chooser, lists, publish page; 1280 px: text box, lists |
| Texts twice as long, 390 px | no page wider than the screen; the phone-bar buttons cut a very long word (soft warning) |

Not checked: a real phone, Safari, the live host, PostgreSQL (no migration, only JSON content).

## 9. Open issues
- `app.js` and `blocks.py` write the same markup; whoever changes one changes the other (written in `src/website/CLAUDE.md`).
- New videos cannot be uploaded (BACKLOG, proposed).

## 10. Next step
Owner: `dorin-update`, then «سایت» → publish → download → host (BACKLOG §1).

## 11. Final status
| Field | Value |
|---|---|
| Result | done, waiting for the owner's check |
| WORKLOG | D-125, W-136 … W-141 |
