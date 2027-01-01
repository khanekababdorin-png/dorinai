"""T-110 part H (owner, D-130): the data of the 3D sales display on the home page. The SAME figures as the tiles it replaces:
branch.cash.day_total («کل صندوق بعد از مرجوعی») from the page's own cash windows; the script only draws (static/js/salestage.js).

* `night` ....... one night of one branch: sales or None; `ok` = a complete report. A missing / incomplete night is never zero.
* `total` ....... a period: the sum of the known nights, how many are not complete, and the comparison, which uses only the nights that
                  are complete on BOTH sides. The gold ring (the other period) is drawn only when every night could be compared.
* Owner and partners: three branches, percentages. A MANAGER: the own branch only, no percentage and nothing of last month (the
  contest's growth): only the amount against the same weekday a week before — here on the server, not in the script."""
from datetime import timedelta

from django.urls import reverse

from apps.branch.cash import day_total
from apps.core import jalali
from apps.core.money import format_amount
from apps.core.templatetags.fa import jshort

from .charts import branch_css

NIGHT, WEEK, MONTH = "night", "week", "month"
COLOURS = {"b1": "#b47a14", "b2": "#930f37", "b3": "#0f5560", "b0": "#5e4b50"}      # the sample's towers; fixed per branch
SHORT = {5: "شنبه", 6: "یک", 0: "دو", 1: "سه", 2: "چهار", 3: "پنج", 4: "جمعه"}
UNITS = ((10_000_000_000, "میلیارد تومان", 2), (10_000_000, "میلیون تومان", 0), (10_000, "هزار تومان", 0), (1, "ریال", 0))
PART = 10                                                   # nights side by side on a phone; a month has up to three parts
MISSING, INCOMPLETE = "داده ثبت نشده", "ناقص"


def _half_up(a, b):
    """a ÷ b (b > 0), rounded half away from zero, in whole numbers."""
    return (2 * abs(a) + b) // (2 * b) * (-1 if a < 0 else 1)


def unit_of(value):
    return next(u for u in UNITS if abs(value) >= u[0] or u[0] == 1)


def rounded(value, unit):
    size, _, digits = unit
    n = _half_up(value, size // 10 ** digits if size >= 10 ** digits else 1)
    text = f"{n // 10 ** digits:,}" + (f".{n % 10 ** digits:0{digits}d}" if digits else "")
    return jalali.to_fa_digits(text).replace(",", "٬").replace(".", "٫")


def exact(value):
    return f"{jalali.to_fa_digits(format_amount(value))} ریال"


def compared(now, before, versus, boss):
    """{css, text}: a percentage for the owner / partners, only an amount for a manager."""
    x = now - before
    percent = _half_up(x * 100, before) if before > 0 else None
    if percent == 0 if boss and percent is not None else abs(x) < 10_000_000:
        return {"css": "z", "short": "برابر", "text": f"برابر با {versus}"}
    size = f"{jalali.to_fa_digits(abs(percent))}٪" if boss and percent is not None else f"{rounded(abs(x), unit_of(x))} {unit_of(x)[1]}"
    return {"css": "u" if x > 0 else "w", "short": f"{'▲' if x > 0 else '▼'} {size}", "text": f"{'▲' if x > 0 else '▼'} {size} {'بیشتر از' if x > 0 else 'کمتر از'} {versus}"}


def _pill(t):
    if not t.has_report:
        return None
    if t.over_short is None:
        return {"css": "quiet", "text": "کسر و اضافه: فیش ثبت نشده"}
    if not t.over_short:
        return {"css": "quiet", "text": "بدون کسر و اضافه"}
    return {"css": "bad" if t.over_short < 0 else "good", "text": f"{'کسر' if t.over_short < 0 else 'اضافه'} {exact(abs(t.over_short))}"}


class Nights:
    """Every night of one branch, read once from the page's cash window."""

    def __init__(self, loc, window):
        self.loc, self.window, self._days = loc, window, {}

    def __call__(self, day):
        if day not in self._days:
            self._days[day] = day_total(self.loc, day, self.window)
        return self._days[day]

    def sales(self, day):
        """The sales of a COMPLETE night, else None (never used in a comparison)."""
        t = self(day)
        return t.sales if t.has_report and t.complete else None


def total(pairs):
    """pairs = [(Nights, day, the day it is compared with or None)] → the figures of a period."""
    known, open_, now, before, n = 0, 0, 0, 0, 0
    seen = False
    for nights, day, other in pairs:
        t = nights(day)
        if t.sales is not None and t.has_report:
            known, seen = known + t.sales, True
        open_ += nights.sales(day) is None
        a, b = nights.sales(day), nights.sales(other) if other else None
        if a is not None and b is not None:
            now, before, n = now + a, before + b, n + 1
    return {"value": known if seen else None, "open": open_, "now": now, "before": before, "pairs": n, "all": n == len(pairs)}


def _figure(value):
    if value is None:
        return {"big": "", "unit": "", "exact": ""}
    u = unit_of(value)
    return {"big": rounded(value, u), "unit": u[1], "exact": exact(value)}


def _sum_view(tot, versus, boss):
    """Big number, exact amount, comparison and what is missing, of a period."""
    out = {**_figure(tot["value"]), "state": MISSING if tot["value"] is None else "", "delta": None, "note": ""}
    if tot["value"] is not None and tot["open"]:
        out["note"] = f"{jalali.to_fa_digits(tot['open'])} گزارش کامل نیست یا ثبت نشده"
    if versus and tot["pairs"] and tot["before"] > 0:
        out["delta"] = compared(tot["now"], tot["before"], versus, boss)
        if not tot["all"]:
            out["delta"]["text"] += " (فقط شب‌های کامل)"
    return out


def _periods(day):
    """{period: [(day, the day it is compared with)]}"""
    saturday = day - timedelta(days=(day.weekday() - 5) % 7)
    first = jalali.month_start(day)
    before = jalali.month_start(first - timedelta(days=1))
    span = lambda a: [a + timedelta(days=i) for i in range((day - a).days + 1)]            # noqa: E731
    week = lambda d: d - timedelta(days=7)                                                # noqa: E731
    same = lambda d: before + (d - first) if before + (d - first) < first else None       # noqa: E731
    return {NIGHT: [(day, week(day))], WEEK: [(d, week(d)) for d in span(saturday)], MONTH: [(d, same(d)) for d in span(first)]}


def build(day, is_today, locs, windows, boss):
    """The JSON of the page; only the branches in `locs` (services.home_locations) are ever read."""
    if not locs:
        return None
    css = branch_css(locs)
    periods, nights = _periods(day), {l.pk: Nights(l, windows[l.pk]) for l in locs}
    when = "امروز" if is_today else "دیشب"
    weekday = f"{jalali.WEEKDAYS[day.weekday()]}ٔ قبل"
    labels = {NIGHT: when, WEEK: "این هفته", MONTH: "این ماه"}
    versus = {NIGHT: weekday, WEEK: "همین روزهای هفتهٔ قبل", MONTH: "همین روزهای ماه قبل"}
    rings = {NIGHT: "حلقهٔ طلایی: همین روز در هفتهٔ قبل", WEEK: "حلقهٔ طلایی: همین روزهای هفتهٔ قبل", MONTH: "حلقهٔ طلایی: همین روزهای ماه قبل"}
    short = lambda d: jshort(d, "noweek")                                                  # noqa: E731
    tabs = {k: jshort(day) if k == NIGHT else short(p[0][0]) if len(p) == 1 else f"{short(p[0][0])} تا {short(day)}" for k, p in periods.items()}
    out = {"boss": boss, "periods": [{"key": k, "label": labels[k], "tab": tabs[k]} for k in periods], "all": {}, "branches": {}}

    if boss and len(locs) > 1:
        for k, days in periods.items():
            each = {l.pk: total([(nights[l.pk], d, o) for d, o in days]) for l in locs}
            view = _sum_view(total([(nights[l.pk], d, o) for l in locs for d, o in days]), versus[k], True)
            unit = unit_of(max([t["value"] or 0 for t in each.values()]))
            cols = []
            for l in locs:
                t = each[l.pk]
                mine = _sum_view(t, versus[k], True)
                cols.append({"id": l.code, "name": l.name, "colour": COLOURS[css[l.pk]], "shop": 1, "v": t["value"],
                             "p": t["before"] if t["all"] else None, "t": "ثبت نشده" if t["value"] is None else rounded(t["value"], unit),
                             "sub": {"css": mine["delta"]["css"], "text": mine["delta"]["short"]} if mine["delta"] else None, "flag": INCOMPLETE if t["value"] is not None and t["open"] else ""})
            out["all"][k] = {"title": f"فروش {labels[k]}، {'هر سه شعبه' if len(locs) == 3 else 'همهٔ شعبه‌ها'}", **view, "cols": cols, "ring": rings[k],
                             "units": f"عدد روی ستون‌ها: {unit[1]}",
                             "foot": [_foot(l, nights[l.pk](day), day) for l in locs] if k == NIGHT else []}

    for l in locs:
        n = nights[l.pk]
        shown = {NIGHT: [day - timedelta(days=i) for i in range(6, -1, -1)], **{k: [d for d, _ in periods[k]] for k in (WEEK, MONTH)}}
        who = f" {l.name}" if boss else " شما"
        views = {}
        for k, days in shown.items():
            if k == NIGHT:
                view = None                                         # always one chosen night
            else:
                view = {"title": f"فروش {labels[k]}{who}", **_sum_view(total([(n, d, o) for d, o in periods[k]]),
                                                                       versus[k] if boss or k == WEEK else None, boss)}
            views[k] = {"sum": view, "nights": [d.isoformat() for d in days]}
        every = sorted({d for days in shown.values() for d in days})
        out["branches"][l.code] = {"name": l.name, "colour": COLOURS[css[l.pk]], "part": PART, "views": views,
                                   "nights": {d.isoformat(): _night(l, n, d, boss, f"فروش {when}{who}" if d == day else jshort(d)) for d in every}}
    return out


def _foot(loc, t, day):
    return {"name": loc.name, "state": MISSING if not t.has_report else "" if t.complete else INCOMPLETE, "pill": _pill(t),
            "url": f"{reverse('branch:cash', args=[loc.code])}?date={jalali.format_input(day)}#cash"}


def _night(loc, nights, day, boss, title):
    t, other = nights(day), day - timedelta(days=7)
    value = t.sales if t.has_report else None
    a, b = nights.sales(day), nights.sales(other)
    delta = compared(a, b, f"{jalali.WEEKDAYS[day.weekday()]}ٔ قبل", boss) if a is not None and b else None
    jy, jm, jd = jalali.to_jalali(day)
    unit = unit_of(value) if value is not None else None
    return {**_figure(value), "title": title, "v": value, "p": b if a is not None else None, "delta": delta, "note": "",
            "state": MISSING if not t.has_report else INCOMPLETE if value is None or not t.complete else "",
            "t": rounded(value, UNITS[1]) if value is not None else "—", "week": SHORT[day.weekday()], "date": jalali.to_fa_digits(jd),
            "say": f"{jshort(day)}، {rounded(value, unit)} {unit[1]}" if value is not None else f"{jshort(day)}، {MISSING if not t.has_report else INCOMPLETE}",
            "foot": [_foot(loc, t, day)]}
