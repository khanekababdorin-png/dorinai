"""T-110 part G (owner, D-130) — «مقایسهٔ شعبه‌ها», OWNER ONLY, in percent because the branches differ in size.

No second formula: the shortage / surplus of a period is stock.ItemStock.diff (the one «کسری و اضافه» shows); use and waste are the
same moves that figure was worked out from. An interchangeable group is judged on its total (swap.group_report), as everywhere.

* Ready branch = its warehouse is switched on and it has counts on at least two days. Others are only named.
* Per item, from the base of a count to that count: کسری = shortage ÷ use; ضایعات = waste ÷ (use + waste); بازدهی = use ÷ (use + waste
  + shortage). No use = no percentage. A surplus is a surplus: it never lowers the shortage of another item.
* A period with something missing («ناقص») has no figure and is in no total.
* The three bars of a branch add the items up by rial value: the central-to-branch price of the count's day (finance.goods)."""
from dataclasses import dataclass, field
from decimal import Decimal
from types import SimpleNamespace

from django.utils import timezone

from apps.core import jalali
from . import access, parts, stock, swap
from .models import ItemGroup, StockCount

ZERO = Decimal(0)
LAST, MONTH = "last", "month"
MODES = ((LAST, "دو شمارش آخر"), (MONTH, "این ماه"))
ROW = 3                      # «چند بار پشت سر هم کسری»
TOP = 6                      # items with the biggest difference
MEASURES = (("short", "کسری"), ("waste", "ضایعات"), ("yield", "بازدهی"))


def percent(part, whole):
    return None if not whole else (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal("0.1"))


def rates(use, waste, short):
    """{measure: percent or None} — THE formula of the three measures (amounts of one item, or rial values)."""
    if not use:
        return {k: None for k, _ in MEASURES}
    return {"short": percent(short, use), "waste": percent(waste, use + waste), "yield": percent(use, use + waste + short)}


@dataclass
class Period:
    """One line (an item or an interchangeable group) from a base to a count. diff None = «ناقص», `why` says it."""
    day: object
    diff: Decimal | None = None
    use: Decimal = ZERO
    waste: Decimal = ZERO
    why: str = ""
    uses: dict = field(default_factory=dict)           # {item id: use}, for the price of a group


@dataclass
class Line:
    key: str
    name: str
    piece: object
    estimate: bool
    periods: list
    items: list                                        # the item, or the members of the group
    # of the chosen periods:
    why: str = ""                                      # «ناقص»: no complete period at all
    gap: str = ""                                      # some periods of the month are not complete and were left out
    net: Decimal = ZERO
    use: Decimal = ZERO
    waste: Decimal = ZERO
    value: dict | None = None                          # rial {use, waste, net}; None = no price

    @property
    def short(self):
        return max(-self.net, ZERO)

    @property
    def rates(self):
        return rates(self.use, self.waste, self.short)

    def text(self, x):
        return stock.amount_text(abs(x), self.piece)


def _taken(s, kind, base, day):
    return sum((m.qty(s.piece).total for m in s.moves if m.kind == kind and m.known and m.counted and base < m.day <= day), ZERO)


def _why(s, count):
    if s.final and s.final.open(count.day):
        return "هنوز نهایی نیست"
    if stock.open_fields(count):
        return "شمارش کامل نیست"
    return "مقدار یک ورودی معلوم نیست" if s.expected(count.day).gaps else "فروش همهٔ شب‌ها کامل معلوم نیست"


def item_periods(s, today):
    out = []
    for day in sorted(d for d in s.counts if d <= today):
        c, exp = s.counts[day], s.expected(day)
        if s.in_old_records(day) or exp.qty is None:
            continue                                    # the first count, or inside the owner's start: no period yet
        diff = None if s.final and s.final.open(day) else s.diff(c)
        p = Period(day, diff, why="" if diff is not None else _why(s, c))
        if diff is not None:
            p.use, p.waste = _taken(s, "use", exp.base_day, day), _taken(s, "waste", exp.base_day, day)
            p.uses = {s.item.pk: p.use}
        out.append(p)
    return out


def group_periods(place, group, data, reader, today):
    members = [data[m.item_id] for m in group.members.all() if m.active]
    common = set.intersection(*(set(s.counts) for s in members))
    out = []
    for day in sorted(d for d in common if d <= today):
        bases = [s.expected(day) for s in members]
        if any(s.in_old_records(day) for s in members) or any(b.qty is None for b in bases):
            continue
        final = members[0].final
        rep = swap.group_report(place, group, reader=SimpleNamespace(day=day, load=reader.load))
        diff = None if final and final.open(day) else rep.diff
        p = Period(day, diff)
        if diff is None:
            p.why = next((w for s in members if s.diff(s.counts[day]) is None for w in [_why(s, s.counts[day])]),
                         "هنوز نهایی نیست" if final and final.open(day) else "کالاهای گروه با هم شمرده نشده‌اند")
        else:
            p.uses = {s.item.pk: _taken(s, "use", b.base_day, day) for s, b in zip(members, bases)}
            p.use = sum(p.uses.values(), ZERO)
            p.waste = sum((_taken(s, "waste", b.base_day, day) for s, b in zip(members, bases)), ZERO) + rep.back_kg
        out.append(p)
    return out


def lines_of(place, items, groups, reader, today):
    data = reader.load(place)
    out = []
    for i in items:
        s = data[i.pk]
        if not s.in_swap:
            out.append(Line(f"i{i.pk}", i.name, s.piece, s.estimate, item_periods(s, today), [i]))
    for g in groups:
        ms = [m.item for m in g.members.all() if m.active]
        s = data[ms[0].pk]
        out.append(Line(f"g{g.pk}", g.name, s.piece, any(data[m.pk].estimate for m in ms), group_periods(place, g, data, reader, today), ms))
    return [x for x in out if x.periods]


def _price(line, period, prices):
    """The unit price of a line on the day: of the item; of a group = its members' prices by what each of them used."""
    of = prices[period.day]
    if len(line.items) == 1:
        return of[line.items[0].pk]
    if not period.use or any(of[pk] is None for pk, u in period.uses.items() if u):
        return None
    return sum((of[pk] * u for pk, u in period.uses.items() if u), ZERO) / period.use


def choose(line, days, prices):
    """Add the complete periods of the chosen count days up; one that is not complete stays out and is marked."""
    from apps.finance.goods import value_of
    mine = [p for p in line.periods if p.day in days]
    if not mine:
        return False
    reason, mine = next((p.why for p in mine if p.diff is None), ""), [p for p in mine if p.diff is not None]
    if not mine:
        line.why = reason
        return True
    line.gap = reason
    line.net, line.use, line.waste = (sum((getattr(p, f) for p in mine), ZERO) for f in ("diff", "use", "waste"))
    found = [(p, _price(line, p, prices)) for p in mine]
    if all(price is not None for _, price in found):
        line.value = {k: sum(value_of(getattr(p, f), price) for p, price in found) for k, f in (("use", "use"), ("waste", "waste"), ("net", "diff"))}
    return True


@dataclass
class Branch:
    place: object
    days: list
    lines: list
    values: dict = field(default_factory=dict)
    rates: dict = field(default_factory=dict)
    streaks: list = field(default_factory=list)

    @property
    def incomplete(self):
        return [x for x in self.lines if x.why]

    @property
    def reasons(self):
        return list(dict.fromkeys(x.why for x in self.incomplete))

    @property
    def partly(self):
        return [x for x in self.lines if x.gap]

    @property
    def unpriced(self):
        return [x for x in self.lines if not x.why and x.value is None and (x.use or x.waste or x.net)]

    @property
    def estimate(self):
        return any(x.estimate for x in self.lines if x.value)


def ready_places():
    """(ready branches, the others) — in the fixed order of the places."""
    ready, others = [], []
    for p in access.all_places():
        if access.is_central(p):
            continue
        on = parts.place_on(p) and StockCount.objects.filter(location=p, is_void=False, day__lte=timezone.localdate()).values("day").distinct().count() >= 2
        (ready if on else others).append(p)
    return ready, others


def build(group, mode):
    """Everything the page shows, for one group of items."""
    from apps.finance.goods import unit_prices
    today = timezone.localdate()
    places, others = ready_places()
    items = list(stock.stock_items(group, include_inactive=True))
    ids = {i.pk for i in items}
    groups, extra = [], {}
    shared = swap.shares()
    for g in swap.groups(active_only=True):
        ms = [m.item for m in g.members.all() if m.active]
        if ms and ms[0].pk in shared and ms[0].pk in ids:
            groups.append(g)
            extra.update({i.pk: i for i in ms if i.pk not in ids})
    reader = stock.Reader([*items, *extra.values()], today)
    found = []
    for p in places:
        lines = lines_of(p, items, groups, reader, today)
        counted = sorted({d.day for x in lines for d in x.periods})
        days = [d for d in counted if d >= jalali.month_start(today)] if mode == MONTH else counted[-1:]
        found.append((p, lines, days))
    prices = {d: unit_prices(reader.items, d) for d in {d for _, _, days in found for d in days}}
    branches = []
    for p, lines, days in found:
        b = Branch(p, days, [x for x in lines if choose(x, days, prices)])
        priced = [x for x in b.lines if x.value]
        if priced:
            b.values = {"use": sum(x.value["use"] for x in priced), "waste": sum(x.value["waste"] for x in priced),
                        "short": sum(max(-x.value["net"], 0) for x in priced), "over": sum(max(x.value["net"], 0) for x in priced)}
            b.rates = rates(b.values["use"], b.values["waste"], b.values["short"])
        for x in lines:
            last = x.periods[-ROW:]
            if len(last) == ROW and all(q.diff is not None and q.diff < 0 for q in last):
                b.streaks.append(x)
        branches.append(b)
    return branches, others, differences(branches)


def differences(branches):
    """Items whose shortage percentage differs most between the branches (complete periods with use only)."""
    per = {}
    for b in branches:
        for x in b.lines:
            if not x.why and x.use:
                per.setdefault(x.key, []).append((b, x))
    out = []
    for cells in per.values():
        values = [x.rates["short"] for _, x in cells]
        if len(cells) > 1 and max(values) > min(values):
            out.append({"name": cells[0][1].name, "gap": max(values) - min(values), "cells": cells, "estimate": any(x.estimate for _, x in cells)})
    return sorted(out, key=lambda r: (-r["gap"], r["name"]))[:TOP]


# ------------------------------------------------------------------ the page

def _fa(p):
    return "—" if p is None else jalali.to_fa_digits(f"{p.normalize():f}").replace(".", "٫") + "٪"


def page(request, ctx):
    from django.shortcuts import render
    from django.urls import reverse
    tabs = list(ItemGroup.objects.filter(is_active=True).order_by("sort_order", "id"))
    group = next((g for g in tabs if g.code == request.GET.get("g")), None) or next((g for g in tabs if g.code == "cold"), None) or tabs[0]
    mode = MONTH if request.GET.get("m") == MONTH else LAST
    branches, others, gaps = build(group, mode)
    # shortage and waste are small: their bars are drawn against the largest branch (at least 10 %), the yield against 100 %
    top = {k: Decimal(100) if k == "yield" else max([Decimal(10), *(b.rates[k] for b in branches if b.rates and b.rates[k] is not None)])
           for k, _ in MEASURES}
    boxes = []
    for b in branches:
        bars = [{"key": k, "label": label, "text": _fa(b.rates.get(k)), "width": f"{min(b.rates[k] * 100 / top[k], 100):.1f}",
                 "x": f"{100 - min(b.rates[k] * 100 / top[k], 100):.1f}", "value": b.values["use" if k == "yield" else k]}
                for k, label in MEASURES if b.rates.get(k) is not None]
        rows = [{"x": x, "short": _fa(x.rates["short"]), "waste": _fa(x.rates["waste"]), "yield": _fa(x.rates["yield"]),
                 "use_text": x.text(x.use), "waste_text": x.text(x.waste), "diff_text": x.text(x.net) if x.net else "",
                 "over": x.net > 0} for x in sorted(b.lines, key=lambda x: (bool(x.why), -(x.rates["short"] or 0), x.name))]
        boxes.append({"b": b, "label": access.place_label(b.place), "bars": bars, "rows": rows})
    shown = [{**g, "gap": _fa(g["gap"]).replace("٪", ""), "cells": [
        {"label": access.place_label(b.place), "short": _fa(x.rates["short"]), "amount": x.text(x.net) if x.net else "", "over": x.net > 0,
         "use": x.text(x.use)} for b, x in g["cells"]]} for g in gaps]
    return render(request, "warehouse/compare.html", {
        **ctx, "boxes": boxes, "others": [access.place_label(p) for p in others], "gaps": shown, "bars": any(x["bars"] for x in boxes), "tabs": tabs, "group": group, "mode": mode,
        "modes": MODES, "back": reverse("warehouse:home")})
