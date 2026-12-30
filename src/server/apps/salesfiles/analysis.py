"""T-093c item 12 (owner, D-111): «تحلیل فروش» — numbers from the uploaded sales files only, look only.

Rules, one function each:
* `sources` ........ which files a period uses. Day / week: the live night files. Month: the live MONTH file of the branch
                     when there is one, and then NOT its night files; otherwise the night files of that month
* free rows ........ zero-price rows (staff meals) are never a sale: listed apart, never in ranks, pairs or invoices
* items ............ by code; several prices of one item are added up; the name is the newest one read
* invoices ......... only from the invoice layout (a file is one source of invoice numbers)
* `trend` .......... last 7 nights against the 28 nights before, per branch, night files only, only with enough nights
A branch without a file is «داده ثبت نشده», never zero."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations

from django.db.models import Sum

from apps.core import jalali
from . import sepidz
from .models import Kind, Layout, SalesFile, SalesRow
from .services import live_files

DAY, WEEK, MONTH = "day", "week", "month"
PERIODS = ((DAY, "شب"), (WEEK, "هفته"), (MONTH, "ماه"))
TOP = 5                               # first view; the rest on tap
PAIR_MIN = 3                          # bought together in at least this many invoices
PAIR_MAX_ITEMS = 40                   # a longer invoice is a banquet, not «bought together»
RECENT, BEFORE = 7, 28                # nights
RECENT_MIN, BEFORE_MIN = 5, 14        # nights with a file needed for «enough history»
RISE, FALL = Decimal("1.5"), Decimal("0.5")
TREND_MIN = 2                         # at least this many a night (in the higher of the two periods)


def bounds(period, day: date):
    if period == WEEK:                                                 # شنبه … جمعه
        first = day - timedelta(days=(day.weekday() + 2) % 7)
        return first, first + timedelta(days=6)
    if period == MONTH:
        first = jalali.month_start(day)
        return first, jalali.month_start(first + timedelta(days=32)) - timedelta(days=1)
    return day, day


@dataclass
class Branch:
    location: object
    css: str
    files: list = field(default_factory=list)
    from_month: bool = False
    total: int | None = None           # None = no file
    invoices: int | None = None        # None = no invoice layout
    average: int | None = None
    invoice_nights: int = 0            # nights whose invoices are known (night files)
    nights: int = 0                    # nights with a file
    passed: int = 0                    # those of them before today (a file of tonight never hides a missing night)
    expected: int = 0                  # nights of the period that have passed
    width: int = 0                     # chart, percent

    @property
    def missing(self):
        return 0 if self.from_month else max(self.expected - self.passed, 0)


@dataclass
class Item:
    code: str
    name: str = ""
    qty: dict = field(default_factory=dict)        # location pk → quantity
    money: dict = field(default_factory=dict)      # location pk → rial
    cells: list = field(default_factory=list)      # [(Branch, quantity or None, width, rial)]

    @property
    def quantity(self):
        return sum(self.qty.values(), Decimal(0))

    @property
    def total(self):
        return sum(self.money.values())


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


def build(locs, period, day: date, today: date) -> dict:
    from apps.home.charts import branch_css
    css = branch_css(locs)
    first, last = bounds(period, day)
    branches, by_file = [], {}
    for loc in locs:
        files, from_month = sources(loc, period, first, last)
        b = Branch(loc, css[loc.pk], files, from_month, nights=0 if from_month else len(files),
                   passed=0 if from_month else sum(f.period_start < today for f in files),
                   expected=max((min(last, today - timedelta(days=1)) - first).days + 1, 0))
        if any(sepidz.has_money(f.layout) for f in files):     # T-094: a short-layout file has no amounts
            b.total = 0
        with_invoices = [f for f in files if f.layout == Layout.INVOICE]
        b.invoice_nights = len(with_invoices)
        branches.append(b)
        by_file.update({f.pk: (b, f) for f in files})

    items, free, names = {}, {}, {}
    baskets, invoice_money = defaultdict(set), defaultdict(int)
    rows = (SalesRow.objects.filter(file_id__in=list(by_file)).order_by("file__period_start", "file_id", "line")
            .values_list("file_id", "code", "name", "invoice_no", "quantity", "total", "is_free"))
    for file_id, code, name, invoice_no, qty, total, is_free in rows.iterator(chunk_size=5000):
        b, f = by_file[file_id]
        names[code] = name or names.get(code, "")
        box = free if is_free else items
        it = box.get(code) or box.setdefault(code, Item(code))
        pk = b.location.pk
        it.qty[pk] = it.qty.get(pk, Decimal(0)) + qty
        it.money[pk] = it.money.get(pk, 0) + total
        if not is_free and b.total is not None:
            b.total += total
            if f.layout == Layout.INVOICE:
                baskets[(file_id, invoice_no)].add(code)
                invoice_money[(file_id, invoice_no)] += total
    names = _named(names)                                       # T-104 part 3c: the owner's shown name, by code
    for box in (items, free):
        for it in box.values():
            it.name = names[it.code] or it.code

    for b in branches:
        mine = [v for (fid, _), v in invoice_money.items() if by_file[fid][0] is b]
        if b.invoice_nights:
            b.invoices = len(mine)
            b.average = (2 * sum(mine) + len(mine)) // (2 * len(mine)) if mine else None     # whole rial, no float
    top_total = max([b.total or 0 for b in branches] or [0])
    for b in branches:
        b.width = _width(b.total, top_total)

    ranked = sorted((i for i in items.values() if i.quantity > 0), key=lambda i: (-i.quantity, -i.total, i.code))
    peak = max([q for i in ranked for q in i.qty.values()] or [Decimal(0)])
    for i in ranked:
        i.cells = [(b, i.qty.get(b.location.pk, Decimal(0)) if b.files else None,
                    _width(i.qty.get(b.location.pk), peak),
                    i.money.get(b.location.pk, 0) if b.total is not None else None) for b in branches]
    worst = [i for i in reversed(ranked) if i not in ranked[:TOP]][:TOP]
    return {"first": first, "last": last, "branches": branches, "has_data": bool(by_file),
            "best": ranked[:TOP], "worst": worst, "all_items": ranked,
            "free": sorted(free.values(), key=lambda i: (-i.quantity, i.code)),
            "pairs": _pairs(baskets, names), "has_invoices": bool(baskets),
            "trends": trend(locs, min(last, today))}


def _width(value, top):
    return max(round(100 * float(value) / float(top)), 1) if value and value > 0 and top else 0


def _pairs(baskets, names):
    c = Counter()
    for codes in baskets.values():
        if 1 < len(codes) <= PAIR_MAX_ITEMS:
            c.update(combinations(sorted(codes), 2))
    best = sorted(((n, a, b) for (a, b), n in c.items() if n >= PAIR_MIN), key=lambda t: (-t[0], t[1], t[2]))[:2 * TOP]
    return [(names.get(a) or a, names.get(b) or b, n) for n, a, b in best]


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
