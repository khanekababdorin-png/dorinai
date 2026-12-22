# Website feed — contract for the owner dashboard (T-080)

Status: [DONE-REVIEW] — written 1405/10/02 (2026-12-23) by the website session. **Not tested with PHP** (PHP is not
installed on the development computer); first real test = on the host after the owner uploads it.

This file is for app.engineer. It is **never uploaded** to the host and holds **no secret**.
The endpoint is `src/website/host-only/site-feed.php` (read-only; it never writes).

## Request

| Item | Value |
|---|---|
| URL | `https://khanekababdorin.ir/site-feed.php` (same folder as `inbox.php`) |
| Method | `GET` only |
| Transport | HTTPS only |
| Auth header | `X-Dorin-Key: <key>` — the key is held by the owner (D-018): the app reads it from its `.env`, never from code, docs or the URL. Compared with `hash_equals`. |
| Query (all optional, clamped, never an error) | `limit` 1–200 (default 50) comments · `after` = return only comments with `id` greater than this · `before` = only comments with `id` smaller than this (paging to older) · `days` 1–366 (default 365) statistics window |

## Response 200 (`application/json; charset=utf-8`, `Cache-Control: no-store`, `X-Robots-Tag: noindex`)

```json
{
  "ok": true,
  "version": 1,
  "generated_at": "2026-12-23T01:40:00+03:30",
  "timezone": "Asia/Tehran",
  "comments": {
    "items": [
      {"id": 57, "time": "2026-12-22 21:14:03", "kind": "نظر", "branch": "شعبه فاطمی",
       "name": "", "phone": "", "message": "…"}
    ],
    "total": 57,
    "has_more": false
  },
  "stats": {
    "first_event": "2026-12-11",
    "from": "2025-12-24",
    "to": "2026-12-23",
    "days": [
      {"date": "2026-12-22", "visits": 41,
       "clicks": {"shahrara": {"tel": 3, "gmaps": 1, "neshan": 0},
                  "fatemi":   {"tel": 2, "gmaps": 0, "neshan": 1},
                  "shahin":   {"tel": 0, "gmaps": 0, "neshan": 0},
                  "unknown":  {"tel": 0, "gmaps": 0, "neshan": 0}}}
    ]
  }
}
```
(Example values are made up.)

### Fields

* `comments.items` — newest first. Only the fields the current `inbox.php` shows: `time` (Asia/Tehran,
  `YYYY-MM-DD HH:MM:SS`, Gregorian), `kind` (`نظر` / `پیشنهاد` / `انتقاد`), `branch` (free text from the form, may be
  empty), `name` and `phone` (optional, may be empty), `message`. No IP, nothing else.
* `id` — the line number in the host file `messages.jsonl`. That file is append-only, so an `id` never changes;
  ids are increasing but may have gaps (broken lines are skipped).
* Selection: the newest `limit` comments with `after < id < before`. `has_more = true` means older comments exist in
  that range: call again with `before` = the smallest `id` you received.
  New-comment sync: `?after=<largest id you already have>`; if `has_more` is true, page with `before` as above.
* `comments.total` — number of valid comments in the whole file.
* `stats.first_event` — date (Gregorian, Asia/Tehran) of the first recorded event, or `null` when there is none.
  Days before it have **no data** → show «داده ثبت نشده», never zero.
* `stats.days` — only days that have at least one event, ascending. A day between `max(first_event, from)` and `to`
  that is missing from the list had zero recorded events.
* `visits` — one per browser session (sessionStorage), counted by `app.js` on the live domain only.
* `clicks.<branch>.tel|gmaps|neshan` — phone, Google Maps and Neshan clicks; `unknown` = a click whose branch could
  not be identified. Instagram clicks and the `src` source are stored on the host but not part of this feed.
* Dates are Gregorian; the dashboard shows them in Jalali.

## Errors (body is always `{"ok": false, "error": "<code>"}`)

| HTTP | `error` | Meaning |
|---|---|---|
| 503 | `unavailable` | Key file missing, unreadable or key shorter than 32 characters — every request is refused |
| 405 | `method` | Not a GET |
| 403 | `forbidden` | Not HTTPS, header missing or key wrong (same answer for all three) |
| 500 | `error` | Unexpected failure (no detail is shown) |

Missing, empty or partly broken data files are not errors: empty lists / `null` are returned.

## Limits

* At most the last 200 MB of `events.jsonl` are read; lines longer than 64 KB are skipped; 20 s time limit.
* Suggested polling from the app: not more than once every few minutes; cache the result on the app side.

## Host files (owner)

* Endpoint: `httpdocs/site-feed.php` (must be in the same folder as `inbox.php`, so it finds the same data folder).
* Key file: `dorin-private/site-feed-key.php` next to `httpdocs` (preferred), or `httpdocs/dorin-private/site-feed-key.php`
  protected by its own `.htaccess`. Content: `<?php return ['key' => '…'];` — created by the owner only.

## Note for app.engineer

`src/website/host-only/` should be added to `DEV_ONLY_PATTERNS` in `apps/website/services.py`, so that this contract
file is never exported or served by the website preview (`*.php` is already excluded by `HOST_ONLY_PATTERNS`).
