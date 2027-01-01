"""T-093c item 12 (owner, D-111): «تحلیل فروش» — numbers from the uploaded sales files only, look only.
T-110 part D (D-130): the sections and their rules are in report.py / sections*.py; here only what both use.

Rules, one function each:
* `sources` ........ which files a period uses. Day / week: the live night files. Month: the live MONTH file of the branch
                     when there is one, and then NOT its night files; otherwise the night files of that month
* `trend` .......... last 7 nights against the 28 nights before, per branch, night files only, only with enough nights
A branch without a file is «داده ثبت نشده», never zero."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Sum

from apps.core import jalali
from .models import Kind, Layout, SalesFile, SalesRow
from .services import live_files

DAY, WEEK, MONTH = "day", "week", "month"
PERIODS = ((DAY, "شب"), (WEEK, "۷ شب"), (MONTH, "ماه"))
TOP = 5                               # first view; the rest on tap
PAIR_MIN = 3                          # bought together in at least this many invoices
PAIR_MAX_ITEMS = 40                   # a longer invoice is a banquet, not «bought together»
RECENT, BEFORE = 7, 28                # nights
RECENT_MIN, BEFORE_MIN = 5, 14        # nights with a file needed for «enough history»
RISE, FALL = Decimal("1.5"), Decimal("0.5")
TREND_MIN = 2                         # at least this many a night (in the higher of the two periods)


def bounds(period, day: date):
    if period == WEEK:                                     # T-110 part D (replaces شنبه … جمعه): the 7 nights ending on `day`
        return day - timedelta(days=6), day
    if period == MONTH:
        first = jalali.month_start(day)
        return first, jalali.month_start(first + timedelta(days=32)) - timedelta(days=1)
    return day, day


def sources(loc, period, first, last):
    """(files, from_month) — THE ONE place that decides which files count: never a month file and night files together."""
    if period == MONTH:
        month = live_files(loc).filter(kind=Kind.MONTH, period_start=first).first()
        if month:
            return [month], True
    return list(live_files(loc).filter(kind=Kind.DAY, period_start__range=(first, last))), False


def shown_names() -> dict:
    """T-104 part 3c (owner): {dish code: the name the owner gave it in «آنالیز غذاها»} — DISPLAY ONLY; rows are still
    matched by code. A confidential dish (koobideh) keeps the name read from the file."""
    from django.apps import apps as django_apps          # read only, names only (the sales files import no other app)
    Dish = django_apps.get_model("warehouse", "Dish")
    return {c: n for c, n in Dish.objects.exclude(shown_name="").filter(secret=False)
            .values_list("code", "shown_name")}


def _named(names: dict) -> dict:
    shown = shown_names()
    return {c: shown.get(c) or n for c, n in names.items()}


def fmt_qty(q):
    q = Decimal(q)
    text = f"{q.quantize(Decimal(1)):,}" if q == q.to_integral_value() else f"{q.quantize(Decimal('0.01')).normalize():,f}"
    return jalali.to_fa_digits(text.replace(",", "٬").replace(".", "٫"))


def latest_night(locs, today):
    return (SalesFile.objects.filter(is_live=True, held=False, kind=Kind.DAY, location__in=locs, period_start__lte=today)
            .order_by("-period_start").values_list("period_start", flat=True).first()) or today - timedelta(days=1)


def _width(value, top):
    return max(round(100 * float(value) / float(top)), 1) if value and value > 0 and top else 0


@dataclass
class Trend:
    location: object
    enough: bool
    rises: list = field(default_factory=list)      # [(name, average before, average now)]
    falls: list = field(default_factory=list)


def trend(locs, end: date) -> list:
    """Average a night of every item: the last 7 nights against the 28 nights before (nights with a file only)."""
    split, start = end - timedelta(days=RECENT - 1), end - timedelta(days=RECENT + BEFORE - 1)
    out = []
    for loc in locs:
        nights = list(live_files(loc).filter(kind=Kind.DAY, period_start__range=(start, end)).values_list("period_start", flat=True))
        now_n = sum(d >= split for d in nights)
        old_n = len(nights) - now_n
        t = Trend(loc, now_n >= RECENT_MIN and old_n >= BEFORE_MIN)
        out.append(t)
        if not t.enough:
            continue
        now, old, names = defaultdict(Decimal), defaultdict(Decimal), {}
        rows = (SalesRow.objects.filter(file__is_live=True, file__held=False, file__kind=Kind.DAY, file__location=loc, is_free=False,
                                        file__period_start__range=(start, end))
                .values("code", "name", "file__period_start").annotate(q=Sum("quantity")).order_by("file__period_start"))
        for r in rows:
            names[r["code"]] = r["name"] or names.get(r["code"], r["code"])
            (now if r["file__period_start"] >= split else old)[r["code"]] += r["q"]
        for code, name in _named(names).items():                # T-104 part 3c: shown name, matched by code
            a, b = old[code] / old_n, now[code] / now_n
            if max(a, b) < TREND_MIN or a <= 0:                # an item without sales before is new, not «suddenly risen»
                continue
            if b >= a * RISE:
                t.rises.append((name, a, b))
            elif b <= a * FALL:
                t.falls.append((name, a, b))
        t.rises.sort(key=lambda x: (-(x[2] - x[1]), x[0]))
        t.falls.sort(key=lambda x: (x[2] - x[1], x[0]))
        t.rises, t.falls = t.rises[:TOP], t.falls[:TOP]
    return out
