"""T-110 part F (owner, D-130) — bags and containers a branch's receipts took: an ESTIMATE («تخمینی»), read live from the night
files, nothing stored. Joined to the night's one «مصرف فروش» in warehouse.use.moves; only branches, never central.

* Each of the three parts takes effect only when the owner filled it. Bag: needs part «bag». Containers: need the steps («box») AND
  the skewers of the loose dishes («dish»). Empty = nothing leaves the stock.
* `pack` ........ the containers of n skewers: the step n falls in; above the last step the steps repeat.
* `note_of` ..... «ظرف مشتری» = no container for that row; «تقسیم بر ۲» = that row's skewers in so many equal parts, each with its own
                  container. Any other note changes nothing.
* A staff row (zero price) takes nothing. A receipt with only staff rows takes nothing.
* A dish whose own analysis already has a container (a step's container, or an item called ظرف / آملون / دیس / پک) is not counted.
* A night whose file has no receipts (items or short layout) is «ناقص» for these items only."""
import re
from collections import defaultdict
from decimal import ROUND_CEILING, Decimal

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.salesfiles.models import Layout
from apps.salesfiles.services import night_rows
from .dishes import FROM_START, TODAY, _in_force, _owner, _supersede, amount_in_unit
from .models_dishes import Unit3
from .models_packs import PackRow, PackVersion

BAG, BOX, DISH = PackVersion.Part.BAG, PackVersion.Part.BOX, PackVersion.Part.DISH
SUGGESTED = (*map(str, range(1, 15)), "30", "36", "512", "513")          # one skewer each, until the owner confirms
MAX_PARTS = 50
_BOX_NAME = re.compile("ظرف(?!شو)|آملون|دیس|پک")


def unit_of(item):
    return Unit3.PIECE if item.is_piece else Unit3.GRAM


def note_of(text):
    """(customer's own container, number of equal parts)."""
    from apps.salesfiles.sepidz import norm
    t = jalali.to_ascii_digits(norm(text))
    m = re.search(r"تقسیمبر(\d{1,3})(?!\d)", t)
    n = int(m.group(1)) if m else 1
    return "ظرفمشتری" in t, n if 1 <= n <= MAX_PARTS else 1


def pack(steps, n):
    """[PackRow-like (first, last, item, qty)] → {item: pieces} for n skewers (a part of a skewer counts as a whole one)."""
    n, out = int(Decimal(n).to_integral_value(ROUND_CEILING)), defaultdict(Decimal)
    if n <= 0 or not steps:
        return {}
    top = steps[-1].last
    times, rest = divmod(n, top)
    for count, size in ((times, top), (1, rest)):
        row = next((r for r in steps if r.first <= size <= r.last), None) if count and size else None
        if row is not None:
            out[row.item] += count * row.qty
    return dict(out)


class Rules:
    """The live versions of the three parts, read once."""

    def __init__(self):
        self.parts = {BAG: [], BOX: [], DISH: []}
        for v in PackVersion.objects.filter(superseded_at__isnull=True).prefetch_related("rows__item"):
            self.parts[v.part].append(v)
        self.item_ids = {r.item_id for p in (BAG, BOX) for v in self.parts[p] for r in v.rows.all()}
        if not self.parts[DISH]:                         # steps without the skewers of the dishes take nothing
            self.item_ids = {r.item_id for v in self.parts[BAG] for r in v.rows.all()}

    def on(self, part, day):
        v = _in_force(self.parts[part], day)
        return list(v.rows.all()) if v is not None else []


def own_container(use, steps, items):
    """Does the dish's own analysis already hold a container?"""
    mine = {r.item_id for r in steps}
    return use is not None and any(i in mine or (i in items and _BOX_NAME.search(items[i].name)) for i in use.items)


def nights(place, first, last, ids, book, rules):
    """({(item id, day): amount}, {(item id, day)} not known) for the items of `ids`. Grouped in the database, only when asked."""
    ids = set(ids) & rules.item_ids
    out, soft = defaultdict(Decimal), set()
    if not ids or first > last:
        return out, soft
    rows = night_rows(place, first, last).order_by()
    days = {}
    for day, layout in rows.values_list("file__period_start", "file__layout").distinct():
        days[day] = layout == Layout.INVOICE
    sold = rows.filter(is_free=False, quantity__gt=0, file__layout=Layout.INVOICE)
    bags = {d: rules.on(BAG, d) for d in days}
    boxes = {d: (rules.on(BOX, d), {r.code: r.qty for r in rules.on(DISH, d)}) for d in days}
    for day, readable in days.items():
        steps, dishes = boxes[day]
        if not readable:
            soft |= {(r.item_id, day) for r in [*bags[day], *(steps if dishes else [])] if r.item_id in ids}

    def take(item, day, qty):
        if item.pk in ids:
            amount = amount_in_unit(item, unit_of(item), qty)
            if amount is None:
                soft.add((item.pk, day))
            else:
                out[(item.pk, day)] += amount

    if any(r.item_id in ids for rs in bags.values() for r in rs):
        for day, n in sold.values_list("file__period_start").annotate(n=Count("invoice_no", distinct=True)):
            for r in bags[day]:
                take(r.item, day, r.qty * n)
    if any(r.item_id in ids for rs, _ in boxes.values() for r in rs):
        # the days with the same steps and the same loose dishes are read together, added up per receipt by the database
        alike = defaultdict(list)
        for day, (steps, dishes) in boxes.items():
            if steps and dishes and days[day]:
                loose = frozenset((c, q) for c, q in dishes.items() if not own_container(book.on(c, day), steps, book.items))
                alike[(steps[0].version_id, loose)].append(day)
        special = Q(note__contains="تقس") | Q(note__contains="ظرف")      # every other note is like no note
        for (_, loose), same in alike.items():
            steps, weight = boxes[same[0]][0], dict(loose)
            mine = sold.filter(file__period_start__in=same, code__in=list(weight))
            receipts, sizes = defaultdict(Decimal), defaultdict(int)       # sizes: {(day, skewers): how many packings}
            by_weight = defaultdict(list)
            for code, q in weight.items():
                by_weight[q].append(code)
            for w, codes in by_weight.items():
                for day, no, q in (mine.filter(code__in=codes).exclude(special)
                                   .values_list("file__period_start", "invoice_no").annotate(q=Sum("quantity"))):
                    receipts[(day, no)] += w * q
            # a note belongs to its own row («تقسیم بر ۲» of two rows = two packings), so these are read row by row
            for day, no, code, note, q in mine.filter(special).values_list("file__period_start", "invoice_no", "code", "note", "quantity"):
                own, parts = note_of(note)
                if own:
                    continue
                if parts > 1:
                    sizes[(day, weight[code] * q / parts)] += parts
                else:
                    receipts[(day, no)] += weight[code] * q
            for (day, _no), n in receipts.items():
                sizes[(day, n)] += 1
            for (day, n), times in sizes.items():
                for item, q in pack(steps, n).items():
                    take(item, day, q * times)
    return out, soft
    rows = night_rows(place, first, last).order_by()
    days = {}
    for day, layout in rows.values_list("file__period_start", "file__layout").distinct():
        days[day] = layout == Layout.INVOICE
    sold = rows.filter(is_free=False, quantity__gt=0, file__layout=Layout.INVOICE)
    bags = {d: rules.on(BAG, d) for d in days}
    boxes = {d: (rules.on(BOX, d), {r.code: r.qty for r in rules.on(DISH, d)}) for d in days}
    for day, readable in days.items():
        steps, dishes = boxes[day]
        if not readable:
            soft |= {(r.item_id, day) for r in [*bags[day], *(steps if dishes else [])] if r.item_id in ids}

    def take(item, day, qty):
        if item.pk in ids:
            amount = amount_in_unit(item, unit_of(item), qty)
            if amount is None:
                soft.add((item.pk, day))
            else:
                out[(item.pk, day)] += amount

    if any(r.item_id in ids for rs in bags.values() for r in rs):
        for day, n in sold.values_list("file__period_start").annotate(n=Count("invoice_no", distinct=True)):
            for r in bags[day]:
                take(r.item, day, r.qty * n)
    if any(r.item_id in ids for rs, _ in boxes.values() for r in rs):
        codes = {c for _, d in boxes.values() for c in d}
        receipts = defaultdict(list)
        loose_rows, key = sold.filter(code__in=codes), ("file__period_start", "invoice_no", "code", "note")
        # a note belongs to its own row («تقسیم بر ۲» of two rows = two packings), so rows with a note are not added up
        for day, no, code, note, q in [*loose_rows.filter(note="").values_list(*key).annotate(q=Sum("quantity")),
                                       *loose_rows.exclude(note="").values_list(*key, "quantity")]:
            steps, dishes = boxes[day]
            if steps and code in dishes and not own_container(book.on(code, day), steps, book.items):
                receipts[(day, no)].append((dishes[code] * q, note))
        for (day, _), lines in receipts.items():
            steps, loose = boxes[day][0], Decimal(0)
            for skewers, note in lines:
                own, parts = note_of(note) if note else (False, 1)
                if own:
                    continue
                if parts == 1:
                    loose += skewers
                    continue
                for item, q in pack(steps, skewers / parts).items():
                    take(item, day, q * parts)
            for item, q in pack(steps, loose).items():
                take(item, day, q)
    return out, soft


# ------------------------------------------------------------------ the owner's page

def current(part, today=None):
    """The rows in force today, or [] («هنوز پر نشده»)."""
    return Rules().on(part, today or timezone.localdate())


def _check(part, rows):
    """rows = PackRow objects, not saved."""
    if not rows:
        raise BusinessError("دست‌کم یک ردیف بنویسید.")
    for r in rows:
        if r.qty is None or r.qty <= 0:
            raise BusinessError("تعداد هر ردیف را بنویسید (بیشتر از صفر).")
        if part != DISH and (r.item is None or not r.item.is_active):
            raise BusinessError("کالای هر ردیف را از فهرست انتخاب کنید.")
    if part == BOX:
        rows.sort(key=lambda r: (r.first or 0))
        at = 1
        for r in rows:
            if not r.first or not r.last or r.last < r.first:
                raise BusinessError("«از چند سیخ» و «تا چند سیخ» هر پله را درست بنویسید.")
            if r.first != at:
                raise BusinessError(f"پله‌ها باید از ۱ شروع شوند و پشت سر هم باشند: پله‌ی بعدی باید از {jalali.to_fa_digits(at)} شروع شود.")
            at = r.last + 1
    if part == DISH and len({r.code for r in rows}) != len(rows):
        raise BusinessError("یک کد دو بار آمده است.")


def _shot(rows):
    return [{"item": r.item_id, "first": r.first, "last": r.last, "code": r.code, "qty": str(r.qty)} for r in rows]


@transaction.atomic
def save(request, part, rows, mode):
    """A new version of one part: «از امروز به بعد» or «از اول», exactly as in the dish analysis."""
    _owner(request.user)
    if part not in PackVersion.Part.values:
        raise BusinessError("بخش نامعتبر است.")
    _check(part, rows)
    live = PackVersion.objects.filter(part=part, superseded_at__isnull=True)
    now, today = timezone.now(), timezone.localdate()
    old = _in_force(list(live.prefetch_related("rows")), today)
    if mode not in (TODAY, FROM_START):
        raise BusinessError("یکی را انتخاب کنید: «از امروز به بعد» یا «از اول».")
    start = None if mode == FROM_START else today          # also on the first save: the owner chooses
    _supersede(live if start is None else live.filter(effective_from__gte=today), request.user, now)
    v = PackVersion.objects.create(part=part, effective_from=start, created_by=request.user)
    for r in rows:
        r.version = v
        r.save()
    audit.log(request, "warehouse.packs", obj=v, before={"rows": _shot(old.rows.all())} if old else None,
              after={"rows": _shot(rows), "from": str(start or "")}, summary=f"{v.get_part_display()} ({'از اول' if start is None else 'از امروز به بعد'})")
    return v
