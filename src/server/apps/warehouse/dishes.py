"""T-094 (owner) part B — «آنالیز غذاها». OWNER ONLY: every writer here refuses anyone else; the pages are owner only
(access.OWNER_PAGES, 404). Rules, one function each:

* `book` / `Book.on(code, day)` ... the analysis of a dish CODE in force on a day (one table for all branches)
* `amount_in_unit` ............... one row → the amount in the item's own unit (kg or pieces), or None (not known):
                                   skewer ÷ «سیخ از هر کیلوی آماده» of the item; piece = piece; gram ÷ 1000. Never the
                                   raw skewer weight written in a dish name.
* `save_dish` .................... a NEW version: «از امروز به بعد» (from today) or «اصلاح از اول» (every version is
                                   superseded: the days since the last counts are read again). A dish without any
                                   analysis yet always counts back (from the start).
* `save_koob` .................... CONFIDENTIAL koobideh: what one skewer of one size takes. The audit log writes only
                                   «تغییر کرد». Until it is filled, koobideh is not deducted.
* `save_factor` .................. «سیخ از هر کیلوی آماده» of one item.
* `dish_list` .................... every dish of the table + every code found in a live sales file (new codes appear by
                                   themselves as «بدون آنالیز»).
No recipe is written in code: the starting data are in migration warehouse/0008 (codes and amounts the owner gave), and
the koobideh rows exist only in the owner's own database rows."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit
from .models import Item
from .models_dishes import Dish, DishRow, DishVersion, KoobidehRow, KoobidehSize, KoobidehVersion, Unit3

TODAY, FROM_START = "today", "all"
MODES = ((TODAY, "از امروز به بعد"), (FROM_START, "اصلاح از اول"))
NO_STOCK, EMPTY, PARTIAL, DONE = "none", "empty", "partial", "done"


def _owner(user):
    if not getattr(user, "is_owner", False):
        raise PermissionDenied


def amount_in_unit(item, unit, qty):
    """One row in the item's own unit (kg or pieces), or None when it cannot be known (never a guess)."""
    if qty is None or item is None:
        return None
    qty = Decimal(qty)
    if unit == Unit3.SKEWER:
        if item.is_piece or not item.skewers_per_kg:
            return None
        return qty / Decimal(item.skewers_per_kg)
    if unit == Unit3.PIECE:
        return qty if item.is_piece else None
    if unit == Unit3.GRAM:
        return None if item.is_piece else qty / Decimal(1000)
    return None


def _in_force(versions, day):
    """The live version with the latest `effective_from` on or before `day` (null = from the start)."""
    ok = [v for v in versions if v.effective_from is None or v.effective_from <= day]
    return max(ok, key=lambda v: (v.effective_from or date.min, v.pk), default=None)


@dataclass
class Use:
    """What ONE sold dish takes on a day: {item id: amount in the item's unit, or None = not known}."""
    status: str                                    # none / empty / partial / done
    items: dict = field(default_factory=dict)
    koob_missing: bool = False                     # a koobideh size without its (confidential) rows: not deducted


class Book:
    """Every live dish and koobideh version, read once (small tables)."""

    def __init__(self):
        self.items = {i.pk: i for i in Item.objects.all()}
        self.dishes = defaultdict(list)
        for v in (DishVersion.objects.filter(superseded_at__isnull=True).select_related("dish")
                  .prefetch_related("rows")):
            self.dishes[v.dish.code].append(v)
        self.koob = defaultdict(list)
        for v in KoobidehVersion.objects.filter(superseded_at__isnull=True).prefetch_related("rows"):
            self.koob[v.size_id].append(v)

    def on(self, code, day) -> Use | None:
        """None = the code has no analysis at all on that day («بدون آنالیز»)."""
        v = _in_force(self.dishes.get(code, ()), day)
        if v is None:
            return None
        if v.no_stock:
            return Use(NO_STOCK)
        rows = list(v.rows.all())
        if not rows:
            return None
        out, missing_koob = defaultdict(Decimal), False
        unknown = set()
        for r in rows:
            if r.koob_id:
                kv = _in_force(self.koob.get(r.koob_id, ()), day)
                krows = list(kv.rows.all()) if kv is not None else []
                if not krows or r.qty is None:
                    missing_koob = True
                    continue
                for k in krows:
                    a = amount_in_unit(self.items.get(k.item_id), k.unit, k.qty)
                    if a is None:
                        unknown.add(k.item_id)
                    else:
                        out[k.item_id] += a * Decimal(r.qty)
                continue
            a = amount_in_unit(self.items.get(r.item_id), r.unit, r.qty)
            if a is None:
                unknown.add(r.item_id)
            else:
                out[r.item_id] += a
        items = dict(out)
        for i in unknown:
            items[i] = None
        status = PARTIAL if (unknown or missing_koob) else DONE
        return Use(status, items, missing_koob)


# ------------------------------------------------------------------ the list (owner page)

def file_codes():
    """{code: newest name} of every row of a live sales file (any branch)."""
    from apps.salesfiles.models import SalesRow
    out = {}
    for code, last in (SalesRow.objects.filter(file__is_live=True).values("code").annotate(last=Max("id"))
                       .values_list("code", "last")):
        out[code] = last
    names = dict(SalesRow.objects.filter(pk__in=list(out.values())).values_list("code", "name"))
    return names


def _sort_key(code):
    return (0, int(code), code) if code.isdigit() else (1, 0, code)


def dish_list(book=None):
    """[{code, name, status, version, rows}] — the table + every code found in a file (no row = «بدون آنالیز»)."""
    book = book or Book()
    today = timezone.localdate()
    names = file_codes()
    dishes = {d.code: d for d in Dish.objects.all()}
    out = []
    for code in sorted(set(dishes) | set(names), key=_sort_key):
        d = dishes.get(code)
        v = _in_force(book.dishes.get(code, ()), today)
        later = [x for x in book.dishes.get(code, ()) if x.effective_from and x.effective_from > today]
        use = book.on(code, today)
        status = EMPTY if use is None else use.status
        out.append({"code": code, "name": (names.get(code) or (d.name if d else "") or code), "status": status,
                    "version": v, "rows": list(v.rows.all()) if v is not None else [], "later": later,
                    "dish": d, "in_files": code in names})
    return out


def describe_rows(rows):
    """Short owner text of a version's rows: «۱ سیخ راسته + ۱ سیخ کوبیده ۱۱۰ گرمی»."""
    from apps.core.jalali import to_fa_digits
    bits = []
    for r in rows:
        q = "خالی" if r.qty is None else to_fa_digits(format(Decimal(r.qty).normalize(), "f")).replace(".", "٫")
        if r.koob_id:
            bits.append(f"{q} سیخ کوبیده {r.koob.name}")
        else:
            bits.append(f"{q} {r.get_unit_display()} {r.item.name}")
    return " + ".join(bits)


# ------------------------------------------------------------------ writing (owner only)

@dataclass
class RowIn:
    item: Item | None = None
    koob: KoobidehSize | None = None
    unit: str = Unit3.SKEWER
    qty: Decimal | None = None


def _check_rows(rows, *, allow_koob=True, allow_empty_qty=True):
    seen = set()
    for r in rows:
        if (r.item is None) == (r.koob is None):
            raise BusinessError("هر ردیف یا یک کالای سردخانه دارد یا سیخ کوبیده.")
        if r.koob is not None and not allow_koob:
            raise BusinessError("کوبیده در ردیف‌های کوبیده نمی‌آید.")
        if r.item is not None:
            if not r.item.is_goods:
                raise BusinessError("کالا را از فهرست کالاهای انبار انتخاب کنید.")
            if r.unit not in Unit3.values:
                raise BusinessError("واحد را انتخاب کنید: سیخ، عدد یا گرم آماده.")
            if r.unit == Unit3.PIECE and not r.item.is_piece:
                raise BusinessError(f"«{r.item.name}» کیلویی است؛ واحد آن سیخ یا گرم آماده است.")
            if r.unit != Unit3.PIECE and r.item.is_piece:
                raise BusinessError(f"«{r.item.name}» عددی است؛ واحد آن «عدد» است.")
        if r.qty is not None and r.qty <= 0:
            raise BusinessError("مقدار باید بیشتر از صفر باشد (یا خالی بماند).")
        if r.qty is None and not allow_empty_qty:
            raise BusinessError("مقدار هر ردیف را بنویسید.")
        key = ("k", r.koob.pk) if r.koob is not None else ("i", r.item.pk)
        if key in seen:
            raise BusinessError("یک کالا دو بار آمده است؛ هر کالا یک ردیف.")
        seen.add(key)


def _supersede(qs, user, now):
    for v in qs.select_for_update():
        v.superseded_at, v.superseded_by = now, user
        v.save(update_fields=["superseded_at", "superseded_by"])


def _start_day(mode, has_live, today):
    if not has_live or mode == FROM_START:
        return None                                  # an empty dish filled later always counts back
    if mode != TODAY:
        raise BusinessError("یکی را انتخاب کنید: «از امروز به بعد» یا «اصلاح از اول».")
    return today


def _rows_snapshot(rows):
    return [{"item": r.item.pk if r.item else None, "koob": r.koob.code if r.koob else None, "unit": r.unit,
             "qty": None if r.qty is None else str(r.qty)} for r in rows]


@transaction.atomic
def save_dish(request, code, *, name="", rows, no_stock=False, mode=TODAY) -> DishVersion:
    _owner(request.user)
    code = (code or "").strip()[:40]
    if not code:
        raise BusinessError("کد غذا را بنویسید.")
    rows = [] if no_stock else list(rows)
    _check_rows(rows)
    if not no_stock and not rows:
        raise BusinessError("حداقل یک ردیف بنویسید، یا «از سردخانه کم نمی‌کند» را بزنید.")
    dish, _ = Dish.objects.get_or_create(code=code, defaults={"name": (name or "")[:200], "created_by": request.user})
    if name and not dish.name:
        dish.name = name[:200]
        dish.save(update_fields=["name"])
    live = DishVersion.objects.filter(dish=dish, superseded_at__isnull=True)
    has_filled = any(v.no_stock or v.rows.exists() for v in live)
    now, today = timezone.now(), timezone.localdate()
    start = _start_day(mode, has_filled, today)
    before = None
    cur = _in_force(list(live), today)
    if cur is not None:
        before = {"no_stock": cur.no_stock, "rows": _rows_snapshot(
            [RowIn(r.item, r.koob, r.unit, r.qty) for r in cur.rows.select_related("item", "koob")])}
    _supersede(live if start is None else live.filter(effective_from__gte=today), request.user, now)
    v = DishVersion.objects.create(dish=dish, effective_from=start, no_stock=bool(no_stock), created_by=request.user)
    for n, r in enumerate(rows):
        DishRow.objects.create(version=v, item=r.item, koob=r.koob, unit=r.unit if r.item else Unit3.SKEWER,
                               qty=r.qty, sort_order=n)
    when = "اصلاح از اول" if start is None else "از امروز به بعد"
    audit.log(request, "warehouse.dish", obj=v, before=before,
              after={"code": code, "no_stock": bool(no_stock), "rows": _rows_snapshot(rows), "from": when},
              summary=f"آنالیز غذای کد {code} ({when})")
    return v


@transaction.atomic
def save_koob(request, size: KoobidehSize, *, rows, mode=TODAY) -> KoobidehVersion:
    """CONFIDENTIAL: the log says only «تغییر کرد» — never an item, an amount or a unit."""
    _owner(request.user)
    rows = list(rows)
    _check_rows(rows, allow_koob=False, allow_empty_qty=False)
    live = KoobidehVersion.objects.filter(size=size, superseded_at__isnull=True)
    has_filled = any(v.rows.exists() for v in live)
    now, today = timezone.now(), timezone.localdate()
    start = _start_day(mode, has_filled, today)
    _supersede(live if start is None else live.filter(effective_from__gte=today), request.user, now)
    v = KoobidehVersion.objects.create(size=size, effective_from=start, created_by=request.user)
    for n, r in enumerate(rows):
        KoobidehRow.objects.create(version=v, item=r.item, unit=r.unit, qty=r.qty, sort_order=n)
    audit.log(request, "warehouse.koob", obj=v, summary="کوبیده تغییر کرد",
              after={"koob": "تغییر کرد"})
    return v


@transaction.atomic
def save_factor(request, item, value) -> bool:
    """«سیخ از هر کیلوی آماده» of one item (empty = none). Returns True when it changed."""
    _owner(request.user)
    item = Item.objects.select_for_update().get(pk=item.pk)
    if value is not None and value <= 0:
        raise BusinessError("«سیخ از هر کیلو» باید بیشتر از صفر باشد (یا خالی بماند).")
    if item.is_piece and value is not None:
        raise BusinessError(f"«{item.name}» عددی است؛ سیخ از هر کیلو ندارد.")
    if item.skewers_per_kg == value or (item.skewers_per_kg is not None and value is not None
                                        and Decimal(item.skewers_per_kg) == Decimal(value)):
        return False
    before = None if item.skewers_per_kg is None else str(item.skewers_per_kg)
    item.skewers_per_kg, item.updated_by, item.updated_at = value, request.user, timezone.now()
    item.save(update_fields=["skewers_per_kg", "updated_by", "updated_at"])
    audit.log(request, "warehouse.item.skewers", obj=item, before={"skewers_per_kg": before},
              after={"skewers_per_kg": None if value is None else str(value)},
              summary=f"سیخ از هر کیلوی «{item.name}»")
    return True


def koob_sizes():
    """[{size, version, rows}] — owner only (the page checks)."""
    today = timezone.localdate()
    out = []
    for s in KoobidehSize.objects.all():
        live = list(KoobidehVersion.objects.filter(size=s, superseded_at__isnull=True).prefetch_related("rows__item"))
        v = _in_force(live, today)
        out.append({"size": s, "version": v, "rows": list(v.rows.all()) if v is not None else []})
    return out
