"""T-094 (owner) part C — the SALES USE of a branch: what the sold dishes took from its OWN stock, read from its night
files (salesfiles.services.night_rows: live night files only, never a month file, never a replaced or voided one)
through «آنالیز غذاها» (warehouse.dishes). NOTHING is stored: stock.load asks here on every read, so saving, replacing
or deleting a night file changes the stock by itself.

* Quantities are summed by dish code over the whole night: zero-price rows (staff meals) count; the same dish at two
  prices is one code. The analysis in force on the night's own day is used.
* stock.load asks only for the nights after the earliest base of the place, and stock.ItemStock.state adds a night only
  when it is AFTER the item's base: a file of the count day or earlier never lowers that stock.
* A dish without analysis, a row whose amount is not known, or koobideh before the owner filled it: nothing is
  deducted for it (never a guessed number); the item's night is marked `soft` (its count difference is «ناقص»)."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.salesfiles import services as sales
from apps.salesfiles.gaps import cooked
from apps.salesfiles.services import night_rows

Q3 = Decimal("0.001")


def sales_start():
    """The first night the sales files are expected (1405/10/01): older nights are never «missing»."""
    return sales.START


def night_days(place) -> set:
    """The days of this branch that have a live NIGHT file (a month file never fills a night)."""
    far = date(9999, 12, 31)
    return set(night_rows(place, sales_start() - timedelta(days=3660), far).values_list("file__period_start", flat=True).distinct())


def sold(place, first, last):
    """[(day, code, quantity)] of the live night files first..last, summed by code (free rows included)."""
    rows = (night_rows(place, first, last).values("file__period_start", "code").annotate(q=Sum("quantity"))
            .order_by("file__period_start", "code"))
    return [(r["file__period_start"], r["code"], r["q"]) for r in rows]


def moves(place, first, last, ids, *, book=None, shares=None, packs=None):
    """[(item id, stock.Move)] — one «مصرف فروش» per item and night (first..last). `book` / `shares`: already read by the
    page (stock.Reader)."""
    from . import dishes
    from .stock import Move
    if first > last:
        return []
    from . import swap
    ids = set(ids)
    book = book or dishes.Book()
    per = defaultdict(lambda: [Decimal(0), False])
    open_days = set()
    shares = swap.shares() if shares is None else shares       # T-095: members of complete interchangeable groups
    wanted = ids | (set(shares) if shares and ids & set(shares) else set())
    # T-110 part B: «پخته و برگشت خورد» of a missing invoice number — the same dish analysis, in the night's one total
    for day, code, qty in [*sold(place, first, last), *cooked(place, first, last)]:
        u = book.on(code, day)
        if u is None or u.koob_missing or u.sub_missing:
            # a sold dish without analysis, or koobideh not filled yet: we cannot know which items it took, so the
            # night is incomplete for EVERY item of the place (neutral — never which dish or which koobideh item)
            open_days.add(day)
        if u is None or u.status == dishes.NO_STOCK:
            continue
        for item_id, a in u.items.items():
            if item_id not in wanted:
                continue
            if a is None:
                per[(item_id, day)][1] = True
            else:
                per[(item_id, day)][0] += a * Decimal(qty)
    for day in open_days:
        for item_id in wanted:
            per[(item_id, day)][1] = True
    if shares and ids & set(shares):
        per = swap.split_nights(per, shares)
    # T-110 part F: bags and containers of the receipts (an estimate), in the same one «مصرف فروش» of the night
    from .packs import Rules, nights
    amounts, unknown = nights(place, first, last, ids, book, packs or Rules())
    for key in set(amounts) | unknown:
        cell = per[key] if key in per else per.setdefault(key, [Decimal(0), False])
        cell[0], cell[1] = cell[0] + amounts.get(key, 0), cell[1] or key in unknown
    out = []
    for (item_id, day), (amount, soft) in sorted(per.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if item_id not in ids:
            continue
        out.append((item_id, Move("use", day, -1, {}, amount.quantize(Q3), None, True, soft=soft)))
    return out


def notes(place, rows, user):
    """Neutral notes of a branch's stock page: up to which night the sales are counted, nights without a file, sold
    dishes without a (complete) analysis. The owner also gets the link to «آنالیز غذاها»; nobody sees which dish used
    what. None when no item has a base yet."""
    from . import dishes
    bases = [r["state"].base_day for r in rows if r["state"].base_day is not None]
    if not bases:
        return None
    first = min(bases)
    today = timezone.localdate()
    ups = [r["state"].upto for r in rows if r["state"].upto is not None]
    missing = sorted({d for r in rows for d in r["state"].missing_nights}, reverse=True)
    book = dishes.Book()
    unanalysed, koob = set(), False
    for day, code, _q in sold(place, first, today):
        u = book.on(code, day)
        if u is None:
            unanalysed.add(code)
        elif u.koob_missing or u.status == dishes.PARTIAL:
            koob = koob or u.koob_missing
            if not u.only_koob:
                unanalysed.add(code)
    return {"upto": min(ups) if ups else None, "missing": missing, "unanalysed": len(unanalysed), "koob": koob,
            "owner": bool(getattr(user, "is_owner", False))}
