"""T-081 (owner, D-098): reading the website feed (contract: src/website/host-only/SITE-FEED-CONTRACT.md, endpoint
site-feed.php — both owned by the website session and never changed here).

Rules:
- Server to server, HTTPS only, GET, header «X-Dorin-Key». Address + key ONLY from .env (DORIN_SITE_FEED_URL,
  DORIN_SITE_FEED_KEY). The key is never in code, git, logs, URLs, pages, the database or an error message: errors
  are stored as short codes only; the header is unredirected and redirects are refused.
- Short timeout, at most one attempt every 10 minutes (one caller wins an atomic update), answer size limited.
- Called only from the owner's site panel, which the dashboard loads AFTER it opens — never slows the dashboard.
- The last good copy stays in the database; on failure it is shown with its date.
- Comments are stored as plain text (lengths cut); templates show them escaped, never as HTML or links.
"""
import datetime
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.core import jalali
from .models import SiteComment, SiteFeedState

TIMEOUT = 6                      # seconds (connect + each read)
MIN_INTERVAL = datetime.timedelta(minutes=10)
MAX_BYTES = 2 * 1024 * 1024      # an answer larger than this is refused
MAX_PAGES = 5                    # paging to older comments per refresh (× 200)
PAGE_LIMIT = 200                 # the contract's maximum
STATS_DAYS = 366                 # the contract's maximum
BRANCHES = (("shahin", "شاهین"), ("shahrara", "شهرآرا"), ("fatemi", "فاطمی"))
CLICK_KINDS = ("tel", "gmaps", "neshan")
# T-095 / T-107c: the visits chart in px, drawn at real size for 16px numbers and (turned) dates; it scrolls sideways
SLOT_W, DIGIT_W, BAR_W, TOP_H, BAR_H, DATE_H = 28, 11, 14, 26, 110, 112
TEHRAN = ZoneInfo("Asia/Tehran")
PERIODS = {"1m": (30, "۱ ماه"), "3m": (90, "۳ ماه"), "6m": (180, "۶ ماه"), "1y": (365, "۱ سال")}
CUT = {"kind": 20, "branch": 100, "name": 100, "phone": 30, "message": 4000}


class FeedError(Exception):
    """`code` is a short fixed word — safe to store and show (never contains the key or a server message)."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def configured() -> bool:
    url, key = settings.SITE_FEED_URL, settings.SITE_FEED_KEY
    return bool(url and key and url.lower().startswith("https://"))


def state() -> SiteFeedState:
    return SiteFeedState.objects.get_or_create(pk=1)[0]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise FeedError("redirect")              # never follow: the key must go to the configured address only


def _opener():
    return urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))


def fetch(params: dict) -> dict:
    """One GET to the feed. Returns the parsed JSON (ok == true) or raises FeedError(code)."""
    if not configured():
        raise FeedError("not_configured")
    url = settings.SITE_FEED_URL + "?" + urllib.parse.urlencode(params)
    if not url.lower().startswith("https://"):
        raise FeedError("not_https")
    req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json", "User-Agent": "DORIN-app"})
    req.add_unredirected_header("X-Dorin-Key", settings.SITE_FEED_KEY)
    try:
        with _opener().open(req, timeout=TIMEOUT) as resp:
            body = resp.read(MAX_BYTES + 1)
    except FeedError:
        raise
    except urllib.error.HTTPError as e:
        raise FeedError(f"http_{int(e.code)}") from None
    except (urllib.error.URLError, TimeoutError, OSError, ssl.SSLError):
        raise FeedError("unreachable") from None
    if len(body) > MAX_BYTES:
        raise FeedError("too_large")
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise FeedError("bad_data") from None
    if not isinstance(data, dict) or data.get("ok") is not True:
        raise FeedError("bad_data")
    return data


# ------------------------------------------------------------------ validation of the answer (never trusted)

def _int(v, default=0):
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 10 ** 9 else default


def _date(v):
    try:
        return datetime.date.fromisoformat(v) if isinstance(v, str) else None
    except ValueError:
        return None


def _time(v):
    try:
        return datetime.datetime.strptime(v, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TEHRAN) if isinstance(v, str) else None
    except ValueError:
        return None


def clean_comment(item):
    if not isinstance(item, dict) or not _int(item.get("id")):
        return None
    msg = item.get("message")
    if not isinstance(msg, str) or not msg.strip():
        return None
    out = {"remote_id": item["id"], "sent_at": _time(item.get("time"))}
    for k, n in CUT.items():
        v = item.get(k)
        out[k] = (v if isinstance(v, str) else "").replace("\x00", "").strip()[:n]
    return out


def clean_stats(raw):
    if not isinstance(raw, dict):
        return {}
    days = []
    for d in (raw.get("days") or [])[:400] if isinstance(raw.get("days"), list) else []:
        if not isinstance(d, dict) or _date(d.get("date")) is None:
            continue
        clicks = d.get("clicks") if isinstance(d.get("clicks"), dict) else {}
        days.append({"date": d["date"], "visits": _int(d.get("visits")),
                     "clicks": {b: sum(_int((clicks.get(b) or {}).get(k)) for k in CLICK_KINDS)
                                if isinstance(clicks.get(b), dict) else 0 for b, _ in BRANCHES},
                     # T-095 (owner): the split per kind (phone, Google Maps, Neshan) the feed already sends
                     "kinds": {b: {k: _int((clicks.get(b) or {}).get(k)) for k in CLICK_KINDS}
                               if isinstance(clicks.get(b), dict) else {k: 0 for k in CLICK_KINDS} for b, _ in BRANCHES}})
    first, frm, to = _date(raw.get("first_event")), _date(raw.get("from")), _date(raw.get("to"))
    return {"first_event": first.isoformat() if first else None, "from": frm.isoformat() if frm else None,
            "to": to.isoformat() if to else None, "days": days}


# ------------------------------------------------------------------ refresh (at most once every 10 minutes)

def _claim(now) -> bool:
    """Exactly one caller per 10 minutes gets True (atomic UPDATE; safe with two tabs / two workers)."""
    state()
    cutoff = now - MIN_INTERVAL
    return SiteFeedState.objects.filter(pk=1).filter(
        Q(last_attempt_at__isnull=True) | Q(last_attempt_at__lte=cutoff)).update(last_attempt_at=now) == 1


def refresh(now=None) -> bool:
    """Fetch new comments + statistics if due. Never raises; on failure only a short error code is kept and the last
    good copy stays. Returns True when a fetch was made and succeeded."""
    if not configured():
        return False
    now = now or timezone.now()
    if not _claim(now):
        return False
    try:
        last = SiteComment.objects.aggregate(m=Max("remote_id"))["m"] or 0
        data = fetch({"limit": PAGE_LIMIT, "after": last, "days": STATS_DAYS})
        items = list(_items(data))
        pages = 1
        while data.get("comments", {}).get("has_more") is True and items and pages < MAX_PAGES:
            data_more = fetch({"limit": PAGE_LIMIT, "after": last, "before": min(c["remote_id"] for c in items),
                               "days": 1})
            more = list(_items(data_more))
            if not more:
                break
            items += more
            pages += 1
            data["comments"]["has_more"] = data_more.get("comments", {}).get("has_more")
        stats = clean_stats(data.get("stats"))
    except FeedError as e:
        SiteFeedState.objects.filter(pk=1).update(last_error=e.code[:40])
        return False
    with transaction.atomic():
        for c in items:
            try:
                with transaction.atomic():
                    SiteComment.objects.get_or_create(remote_id=c["remote_id"], defaults=c)
            except IntegrityError:
                pass
        total = data.get("comments", {}).get("total")
        SiteFeedState.objects.filter(pk=1).update(last_success_at=now, last_error="", stats=stats,
                                                  comments_total=_int(total))
    return True


def _items(data):
    comments = data.get("comments") if isinstance(data.get("comments"), dict) else {}
    raw = comments.get("items") if isinstance(comments.get("items"), list) else []
    for item in raw[:PAGE_LIMIT]:
        c = clean_comment(item)
        if c is not None:
            yield c


# ------------------------------------------------------------------ comments (seen = opened by the owner)

def unseen_count() -> int:
    return SiteComment.objects.filter(seen_at__isnull=True).count()


def mark_seen(ids, now=None):
    SiteComment.objects.filter(pk__in=ids, seen_at__isnull=True).update(seen_at=now or timezone.now())


# ------------------------------------------------------------------ charts (real data only, display only)

def chart(stats: dict, period: str):
    """Visits over time (buckets) and clicks per branch for the chosen period, from the stored statistics.
    Days before the first recorded event have NO data (never shown as zero); a day after it without events = 0."""
    days_n, label = PERIODS.get(period, PERIODS["1m"])
    to = _date(stats.get("to")) if stats else None
    if to is None:
        return None
    start = to - datetime.timedelta(days=days_n - 1)
    first = _date(stats.get("first_event"))
    if first is None:
        return {"period": period, "label": label, "empty": True, "to": to, "start": start}
    data_from = max(start, first)
    by_day = {d["date"]: d for d in stats.get("days", [])}
    daily = []
    day = data_from
    while day <= to:
        daily.append((day, by_day.get(day.isoformat(), {"visits": 0, "clicks": {}})))
        day += datetime.timedelta(days=1)
    buckets = _buckets(daily, period)
    peak = max((b["visits"] for b in buckets), default=0)
    n = max(len(buckets), 1)
    slot_w = max(SLOT_W, DIGIT_W * len(str(peak)) + 8)    # T-107c: the 16px counts of neighbours never touch
    for i, b in enumerate(buckets):                       # SVG geometry (no inline style: the CSP forbids it)
        b["pct"] = round(BAR_H * b["visits"] / peak) if peak else 0
        slot = (n - 1 - i) * slot_w                      # RTL: oldest on the right
        b["x"], b["cx"] = slot + (slot_w - BAR_W) / 2, slot + slot_w / 2
        b["y"] = TOP_H + BAR_H - b["pct"]
        b["ty"] = b["y"] - 4                              # the count above the bar
        b["ly"] = TOP_H + BAR_H + 8                       # the date under the bar (turned)
    visits_total = sum(d["visits"] for _, d in daily)
    clicks = []
    for c, name in BRANCHES:
        row = {"code": c, "name": name, "total": sum((d.get("clicks") or {}).get(c, 0) for _, d in daily)}
        has_kinds = bool(daily) and all("kinds" in d for _, d in daily if d.get("visits") or d.get("clicks"))
        for k in CLICK_KINDS:
            row[k] = sum(((d.get("kinds") or {}).get(c) or {}).get(k, 0) for _, d in daily) if has_kinds else None
        clicks.append(row)
    top = max((c["total"] for c in clicks), default=0)
    for c in clicks:
        c["pct"] = round(100 * c["total"] / top) if top else 0
    all_clicks = sum(c["total"] for c in clicks)
    return {"period": period, "label": label, "empty": False, "to": to, "start": start, "data_from": data_from,
            "partial": first > start, "buckets": buckets, "peak": peak, "width": n * slot_w, "bar_w": BAR_W,
            "height": TOP_H + BAR_H + DATE_H, "base_y": TOP_H + BAR_H, "daily": period == "1m",
            "visits_total": visits_total, "clicks": clicks, "clicks_total": all_clicks,
            # T-095 (owner): clicks per 100 visits of the period, and this week against the week before
            "per100": round(all_clicks * 100 / visits_total, 1) if visits_total else None,
            "week": _weeks(by_day, to, first)}


def _weeks(by_day, to, first):
    """{"visits": (this, previous), "clicks": (this, previous)} — the 7 days ending `to` against the 7 before; a week
    that starts before the first recorded day is None (never shown as zero)."""
    def total(end):
        start = end - datetime.timedelta(days=6)
        if start < first:
            return None
        v = c = 0
        d = start
        while d <= end:
            x = by_day.get(d.isoformat()) or {}
            v += x.get("visits", 0)
            c += sum((x.get("clicks") or {}).values())
            d += datetime.timedelta(days=1)
        return v, c
    this, prev = total(to), total(to - datetime.timedelta(days=7))
    return {"visits": (this[0] if this else None, prev[0] if prev else None),
            "clicks": (this[1] if this else None, prev[1] if prev else None)}


def _buckets(daily, period):
    """1 month: one bar per day; 3 / 6 months: per 7 days; 1 year: per Jalali month."""
    out = []
    if period == "1m":
        for day, d in daily:
            jy, jm, jd = jalali.to_jalali(day)
            out.append({"label": jalali.to_fa_digits(f"{jy}/{jm:02d}/{jd:02d}"), "title": jalali.format_date(day),
                        "visits": d["visits"], "we": day.weekday() in (3, 4)})      # T-095: Thursday, Friday
    elif period in ("3m", "6m"):
        for i in range(0, len(daily), 7):
            chunk = daily[i:i + 7]
            out.append({"label": jalali.format_date(chunk[0][0]).rsplit(" ", 1)[0],
                        "title": f"{jalali.format_date(chunk[0][0])} تا {jalali.format_date(chunk[-1][0])}",
                        "visits": sum(d["visits"] for _, d in chunk)})
    else:
        groups = {}
        for day, d in daily:
            jy, jm, _ = jalali.to_jalali(day)
            groups.setdefault((jy, jm), 0)
            groups[(jy, jm)] += d["visits"]
        for (jy, jm), v in groups.items():
            out.append({"label": jalali.MONTHS[jm - 1], "title": f"{jalali.MONTHS[jm - 1]} {jalali.to_fa_digits(jy)}",
                        "visits": v})
    return out
