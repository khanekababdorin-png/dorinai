"""T-110 part D (owner, D-130): the calculations of «تحلیل فروش» — ONE set of rules for all sections, sums in the database,
single rows only for the lists behind a tap. Only the uploaded sales files; no money account, no AI, no guess.

* a sale ............ `sums.work_out`, THE ONE definition: no staff row, no row and no receipt whose total is 0
* receipt ........... one invoice number in one file (never mixed between two files or branches); invoice layout, night files
* `median` .......... of an even number: the average of the two middle ones, whole rial
* big order ......... a receipt ABOVE `big_limit()` (the owner's setting, rial)
* nights ............ only nights with a counted file are in an average; `pairs` = a comparison uses nights that exist on both sides
* totals of a month . analysis.sources: a month file and night files are never added
* drinks / sides .... by code: 300–399 = drinks, 200–299 = side items, everything else = a main dish (`is_side`)
Missing is None («داده ثبت نشده»), never 0. The sections are in `sections.py`, the drawings in `plots.py`."""
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property

from django.apps import apps as django_apps
from django.db.models import Count, Q, Sum

from apps.core import appsettings, audit, jalali
from apps.core.models import AppSetting
from . import sepidz, sums
from .analysis import DAY, MONTH, WEEK, bounds, shown_names, sources
from .models import Kind, Layout, SalesFile, SalesRow
from .services import live_files

BIG_START = 100_000_000                  # rial = 10 million toman


# ------------------------------------------------------------------ settings (owner writes, partners follow)

def big_limit() -> int:
    v = appsettings.get(appsettings.SALES_BIG_ORDER, "")
    return int(v) if v.isdigit() and int(v) > 0 else BIG_START


def off_keys() -> set:
    return {k for k in appsettings.get(appsettings.SALES_SECTIONS_OFF, "").split(",") if k}


def save_settings(request, off, limit) -> None:
    """Only the keys that are off are stored, so a section added later is on by itself."""
    if not request.user.is_owner:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    before = {"off": sorted(off_keys()), "big_order": big_limit()}
    after = {"off": sorted(off), "big_order": limit}
    if before == after:
        return
    for key, value in ((appsettings.SALES_SECTIONS_OFF, ",".join(sorted(off))), (appsettings.SALES_BIG_ORDER, str(limit))):
        obj, _ = AppSetting.objects.update_or_create(key=key, defaults={"value": value, "updated_by": request.user})
    audit.log(request, "sales.analysis_settings", obj=obj, before=before, after=after, summary="بخش‌های تحلیل فروش")


# ------------------------------------------------------------------ small rules

def is_drink(code):
    return bool(re.fullmatch(r"3\d\d", code))


def is_side(code):
    return bool(re.fullmatch(r"[23]\d\d", code))


def codes_of(text) -> list:
    """The codes of a receipt sum, each once, sorted."""
    return [c for c in text.split(sums.SEP) if c]


def half_up(a, b) -> int:
    """a ÷ b as a whole rial, half up; never a float."""
    return (2 * int(a) + int(b)) // (2 * int(b))


def median(values):
    v = sorted(values)
    if not v:
        return None
    m = len(v) // 2
    return v[m] if len(v) % 2 else half_up(v[m - 1] + v[m], 2)


def common(prices):
    """{price: quantity} → the most frequent price (the higher one when two are equal)."""
    return max(prices, key=lambda p: (prices[p], p)) if prices else None


def number_of(text):
    from .gaps import _LATIN
    t = str(text or "").strip().translate(_LATIN)
    return int(t) if t.isascii() and t.isdigit() and len(t) < 18 else None


IS_DISCOUNTED = Q(is_free=False, total=0) & ~Q(file__layout=Layout.SHORT)            # 100 % discount: sections 7 and 13 only


class Data:
    """One period of the chosen branches. Everything is read once, when a section first asks for it."""

    def __init__(self, locs, period, day: date, today: date):
        from apps.home.charts import branch_css
        self.locs, self.period, self.day, self.today = list(locs), period, day, today
        self.css = branch_css(self.locs)
        self.first, self.last = bounds(period, day)
        if period == MONTH:
            self.old_first, self.old_last = bounds(MONTH, self.first - timedelta(days=1))
        else:
            self.old_first, self.old_last = self.first - timedelta(days=7), self.last - timedelta(days=7)
        self.big = big_limit()

    # ---- files
    @cached_property
    def _nights(self):
        out = {l.pk: {} for l in self.locs}
        low = min(self.old_first, self.first - timedelta(days=7))
        for f in live_files().filter(kind=Kind.DAY, location__in=self.locs, period_start__range=(low, self.last)):
            out[f.location_id][f.period_start] = f
        return out

    def night(self, loc, day) -> SalesFile | None:
        return self._nights[loc.pk].get(day)

    @cached_property
    def days(self):
        """The nights of the period up to today."""
        return [self.first + timedelta(days=n) for n in range((min(self.last, self.today) - self.first).days + 1)]

    def files(self, loc=None):
        """The counted night files of the period."""
        return [f for l in ([loc] if loc else self.locs) for d in self.days if (f := self.night(l, d))]

    def receipts_files(self, loc=None):
        return [f for f in self.files(loc) if f.layout == Layout.INVOICE]

    @cached_property
    def sources(self):
        """{branch id: (files, from a month file)} for the totals (analysis.sources, the one rule)."""
        if self.period != MONTH:
            return {l.pk: (self.files(l), False) for l in self.locs}
        return {l.pk: sources(l, MONTH, self.first, self.last) for l in self.locs}

    @cached_property
    def loc_of(self):
        """{file id: branch} of every file read here."""
        by = {l.pk: l for l in self.locs}
        out = {f.pk: by[pk] for pk, nights in self._nights.items() for f in nights.values()}
        out.update({f.pk: by[pk] for pk, (fs, _) in self.sources.items() for f in fs})
        return out

    @cached_property
    def day_of(self):
        return {f.pk: d for nights in self._nights.values() for d, f in nights.items()}

    @staticmethod
    def money(f):
        """A file's total in rial, None when it has no amounts."""
        return f.total if f is not None and sepidz.has_money(f.layout) else None

    def total(self, loc):
        got = [self.money(f) for f in self.sources[loc.pk][0]]
        got = [v for v in got if v is not None]
        return sum(got) if got else None

    def before(self, d):
        """The night `d` is compared with: the same weekday a week earlier; in a month the same day of the month before."""
        if self.period != MONTH:
            return d - timedelta(days=7)
        o = self.old_first + (d - self.first)
        return o if o <= self.old_last else None

    def pairs(self, loc):
        """[(file now, file before)] of the nights that exist on both sides, both with amounts."""
        out = []
        for d in self.days:
            o = self.before(d)
            a, b = self.night(loc, d), self.night(loc, o) if o else None
            if self.money(a) is not None and self.money(b) is not None:
                out.append((a, b))
        return out

    # ---- rows (the definition of a sale: sums.work_out)
    def _once(self, name, files, work):
        known, key = self.__dict__.setdefault("_read", {}), (name, tuple(sorted(f.pk for f in files)))
        if key not in known:
            known[key] = work(files) if files else []
        return known[key]

    def item_sums(self, files):
        """[(file, code, name, group, unit price, quantity, rial)] of the sales."""
        return self._once("item", files, sums.items)

    def by_item(self, files):
        """[(file, code, name, quantity, rial)]: one line per item and file."""
        def work(fs):
            box = {}
            for f, c, n, _, _, q, t in self.item_sums(fs):
                x = box.setdefault((f, c, n), [Decimal(0), 0])
                x[0] += q
                x[1] += t
            return [(*k, *v) for k, v in box.items()]
        return self._once("by_item", files, work)

    def receipt_sums(self, files):
        """[(file, invoice number, rial, quantity, codes)] of the receipts that are sales."""
        return self._once("receipt", files, sums.receipts)

    def receipts(self, files):
        return [r[:3] for r in self.receipt_sums(files)]

    def by_price(self, files):
        """{(file, code): {unit price: quantity}} of the sales with a price."""
        out = defaultdict(lambda: defaultdict(Decimal))
        for f, c, _, _, p, q, _ in self.item_sums(files):
            if p > 0:
                out[(f, c)][p] += q
        return out

    def big_receipts(self):
        """[(file, number, rial)] above the limit, in the period."""
        return [r for r in self.receipts(self.receipts_files()) if r[2] > self.big]

    def rows_of(self, receipts):
        """{(file, number): [(code, name, quantity, rial)]} of a few receipts."""
        keys = {(f, n) for f, n, *_ in receipts}
        out = {k: [] for k in keys}
        if keys:
            for f, n, c, name, q, t in (SalesRow.objects.filter(file__in={f for f, _ in keys}, invoice_no__in={n for _, n in keys}, is_free=False).exclude(total=0)
                                        .order_by("file_id", "line").values_list("file_id", "invoice_no", "code", "name", "quantity", "total")):
                if (f, n) in keys:
                    out[(f, n)].append((c, name, q, t))
        return out

    @cached_property
    def shown(self):
        return shown_names()

    def names(self, *found):
        """{code: name} from [(file, code, name, …)] lists: the owner's shown name, else the newest one read."""
        out, when = {}, {}
        for rows in found:
            for f, c, n, *_ in rows:
                d = self.day_of.get(f, date.min)
                if n and d >= when.get(c, date.min):
                    out[c], when[c] = n, d
                out.setdefault(c, c)
        return {c: self.shown.get(c) or n for c, n in out.items()}

    @cached_property
    def skewers(self):
        """Only numbers of skewers come from the dish analysis, nothing else (warehouse.skewers)."""
        return django_apps.get_app_config("warehouse").skewers()

