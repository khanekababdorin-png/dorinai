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
the koobideh rows exist only in the owner's own database rows.

T-099 (owner): a row is ONE choice + an amount; the unit follows the choice: kg item = «گرم», piece item = «عدد», a dish =
«عدد». «سیخ» is gone (migration warehouse/0014 turned every skewer row into grams with the same stock result). Koobideh
110 / 150 / 180 are the dishes 5 / 30 / 4 (`Dish.secret`): the same page and rows, the rows seen by the owner only, the
log writes only «تغییر کرد». Old «سیخ کوبیده» rows the migration left (a dish the owner saved himself) keep reading the
old koobideh rows until the owner saves that dish again (then they are the koobideh dish)."""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import transaction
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
        if item.unit == Item.Unit.LITER:     # T-105: liters from grams only with the owner's «گرم در هر لیتر»
            return qty / Decimal(item.grams_per_unit) if item.grams_per_unit else None
        return None if item.is_piece else qty / Decimal(1000)
    return None


def needs_grams(item):
    """T-105: a liter item without «گرم در هر لیتر» — its gram rows show «نیاز به تکمیل» (never a wrong number)."""
    return item is not None and item.unit == Item.Unit.LITER and not item.grams_per_unit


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
    sub_missing: bool = False                      # T-095: an inner dish without analysis (or an empty count)

    @property
    def only_koob(self):
        """T-095: incomplete ONLY because the koobideh section is still empty (the list shows them as one line)."""
        return self.koob_missing and not self.sub_missing and all(a is not None for a in self.items.values())


class Book:
    """Every live dish and koobideh version, read once (small tables)."""

    def __init__(self):
        self.items = {i.pk: i for i in Item.objects.all()}
        self.codes = dict(Dish.objects.values_list("pk", "code"))          # T-095: inner dishes by id
        self.secret = set(Dish.objects.filter(secret=True).values_list("pk", flat=True))   # T-099: koobideh dishes
        self.dishes = defaultdict(list)
        for v in (DishVersion.objects.filter(superseded_at__isnull=True).select_related("dish")
                  .prefetch_related("rows")):
            self.dishes[v.dish.code].append(v)
        self.koob = defaultdict(list)
        for v in KoobidehVersion.objects.filter(superseded_at__isnull=True).prefetch_related("rows"):
            self.koob[v.size_id].append(v)
        # T-109: the answer for a code changes only on a day some version starts; the days between two starts share it
        self._starts = sorted({v.effective_from for vs in (*self.dishes.values(), *self.koob.values()) for v in vs
                               if v.effective_from is not None})
        self._known = {}

    def on(self, code, day) -> Use | None:
        """`_on`, worked out once per dish and period (between two starting days of the versions)."""
        key = (code, bisect_right(self._starts, day))
        if key not in self._known:
            self._known[key] = self._on(code, day)
        return self._known[key]

    def _on(self, code, day, _path=()) -> Use | None:
        """None = the code has no analysis at all on that day («بدون آنالیز»). T-095: an inner dish is read on the same
        day (several levels); a loop (refused when saving) is read as «not known», never followed."""
        if code in _path:
            return None
        v = _in_force(self.dishes.get(code, ()), day)
        if v is None:
            return None
        if v.no_stock:
            return Use(NO_STOCK)
        rows = list(v.rows.all())
        if not rows:
            return None
        out, missing_koob, missing_sub = defaultdict(Decimal), False, False
        unknown = set()
        for r in rows:
            if r.sub_id:
                su = self._on(self.codes.get(r.sub_id), day, _path + (code,))
                if su is None or r.qty is None:
                    if r.sub_id in self.secret:         # T-099: an empty koobideh dish = «کوبیده هنوز پر نشده»
                        missing_koob = True
                    else:
                        missing_sub = True
                    continue
                if su.status == NO_STOCK:
                    continue
                missing_koob = missing_koob or su.koob_missing
                missing_sub = missing_sub or su.sub_missing
                for iid, a in su.items.items():
                    if a is None:
                        unknown.add(iid)
                    else:
                        out[iid] += a * Decimal(r.qty)
                continue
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
        status = PARTIAL if (unknown or missing_koob or missing_sub) else DONE
        return Use(status, items, missing_koob, missing_sub)


# ------------------------------------------------------------------ the list (owner page)

def file_codes():
    """{code: newest name} of every row of a live sales file (any branch) — salesfiles.services.codes_seen."""
    from apps.salesfiles.services import codes_seen
    return codes_seen()


def best_names():
    """T-095: {code: best name of the stored live files} (salesfiles.services.best_names) — codes and names only."""
    from apps.salesfiles.services import best_names as _best
    return _best()


def _sort_key(code):
    return (0, int(code), code) if code.isdigit() else (1, 0, code)


def shown_name(code, dish=None, best=None):
    """T-095 (owner): the name a dish is shown with — the owner's own name, else the best name of the stored sales
    files (never a bare number), else the name kept on the dish, else «کد ۳۰، بدون نام»."""
    from apps.core.jalali import to_fa_digits
    from apps.salesfiles.services import _is_number
    if dish is not None and dish.shown_name:
        return dish.shown_name
    if best and best.get(code):
        return best[code]
    if dish is not None and dish.name and not _is_number(dish.name, code):
        return dish.name
    return f"کد {to_fa_digits(code)}، بدون نام"


def dish_list(book=None, *, hidden=False):
    """[{code, name, status, version, rows}] — the table + every code found in a file (no row = «بدون آنالیز»).
    T-095: hidden dishes only with hidden=True (they stay in the table and keep counting)."""
    from apps.salesfiles.services import best_names
    book = book or Book()
    today = timezone.localdate()
    names = file_codes()
    best = best_names()
    dishes = {d.code: d for d in Dish.objects.all()}
    out = []
    for code in sorted(set(dishes) | set(names), key=_sort_key):
        d = dishes.get(code)
        if bool(d is not None and d.hidden) != hidden:
            continue
        v = _in_force(book.dishes.get(code, ()), today)
        later = [x for x in book.dishes.get(code, ()) if x.effective_from and x.effective_from > today]
        use = book.on(code, today)
        status = EMPTY if use is None else use.status
        out.append({"code": code, "name": shown_name(code, d, best), "status": status,
                    "only_koob": bool(use is not None and use.status == PARTIAL and use.only_koob),
                    "version": v, "rows": list(v.rows.all()) if v is not None else [], "later": later,
                    "dish": d, "in_files": code in names, "secret": bool(d is not None and d.secret)})
    return out


def unit_of(item=None, sub=None):
    """T-099 (owner): the ONE unit of a row — a kg item «گرم», a piece item «عدد», a dish «عدد»."""
    if sub is not None:
        return Unit3.PORTION
    return Unit3.PIECE if item.is_piece else Unit3.GRAM


UNIT_WORD = {Unit3.GRAM: "گرم", Unit3.PIECE: "عدد", Unit3.PORTION: "عدد", Unit3.SKEWER: "سیخ"}


def describe_rows(rows, best=None):
    """Short owner text of a version's rows: «۳۴۴٫۸۲۸ گرم راسته + ۱ عدد کباب کوبیده ۱۱۰»."""
    from apps.core.jalali import to_fa_digits
    bits = []
    for r in rows:
        q = "خالی" if r.qty is None else to_fa_digits(format(Decimal(r.qty).normalize(), "f")).replace(".", "٫")
        if r.koob_id:
            bits.append(f"{q} سیخ کوبیده {r.koob.name}")
        elif getattr(r, "sub_id", None):
            bits.append(f"{q} عدد {shown_name(r.sub.code, r.sub, best)}")
        else:
            need = " (نیاز به تکمیل: گرم در هر لیتر)" if (r.unit == Unit3.GRAM and needs_grams(r.item)) else ""
            bits.append(f"{q} {UNIT_WORD.get(r.unit, '')} {r.item.name}{need}")
    return " + ".join(bits)


# T-099 (owner): an amount that is very probably a typing mistake needs one more «بله، درست است»
ODD_GRAM_LOW, ODD_GRAM_HIGH, ODD_COUNT_HIGH = Decimal(5), Decimal(5000), Decimal(30)


def odd_rows(rows):
    """[(row number, text)] of the amounts to confirm: under 5 or over 5000 grams, more than 30 of a counted thing."""
    from apps.core.jalali import to_fa_digits
    out = []
    for n, r in enumerate(rows, start=1):
        if r.qty is None:
            continue
        name = r.item.name if r.item is not None else ("غذا" if r.sub is None else shown_name(r.sub.code, r.sub))
        if r.item is not None and not r.item.is_piece and (r.qty < ODD_GRAM_LOW or r.qty > ODD_GRAM_HIGH):
            out.append((n, f"{to_fa_digits(format(r.qty.normalize(), 'f'))} گرم «{name}»"))
        elif (r.sub is not None or (r.item is not None and r.item.is_piece)) and r.qty > ODD_COUNT_HIGH:
            out.append((n, f"{to_fa_digits(format(r.qty.normalize(), 'f'))} عدد «{name}»"))
    return out


# ------------------------------------------------------------------ writing (owner only)

@dataclass
class RowIn:
    item: Item | None = None
    koob: KoobidehSize | None = None
    unit: str = Unit3.GRAM
    qty: Decimal | None = None
    sub: Dish | None = None                       # T-095: a dish inside this dish
    sub_code: str = ""                            # T-099: a dish of the sales files without a row yet (made on save)


def _check_rows(rows, *, allow_koob=False, allow_empty_qty=True, allow_sub=False):
    seen = set()
    for r in rows:
        if sum(x is not None for x in (r.item, r.koob, r.sub)) != 1:
            raise BusinessError("هر ردیف یکی از این‌ها را دارد: یک کالا، سیخ کوبیده یا یک غذا.")
        if r.koob is not None and not allow_koob:
            raise BusinessError("کوبیده در ردیف‌های کوبیده نمی‌آید.")
        if r.sub is not None and not allow_sub:
            raise BusinessError("اینجا فقط کالا می‌آید.")
        if r.item is not None:
            if not usable_item(r.item):
                raise BusinessError("کالا را از فهرست کالاهای انبار انتخاب کنید.")
            if r.unit != unit_of(r.item):           # T-099: kg item = grams, piece item = pieces; no «سیخ»
                raise BusinessError(f"«{r.item.name}»: واحد آن «{UNIT_WORD[unit_of(r.item)]}» است.")
        if r.qty is not None and r.qty <= 0:
            raise BusinessError("مقدار باید بیشتر از صفر باشد (یا خالی بماند).")
        if r.qty is None and not allow_empty_qty:
            raise BusinessError("مقدار هر ردیف را بنویسید.")
        key = ("k", r.koob.pk) if r.koob is not None else ("d", r.sub.pk) if r.sub is not None else ("i", r.item.pk)
        if key in seen:
            raise BusinessError("یک کالا دو بار آمده است؛ هر کالا یک ردیف.")
        seen.add(key)


def usable_item(item):
    """T-095 part C (owner): a dish may use an item of EVERY warehouse group (spices, dry goods, disposables, additives),
    one item for central and the branches."""
    return item is not None


def _contains(code, target, graph, path=()):
    if code == target:
        return True
    if code in path:
        return False
    return any(_contains(c, target, graph, path + (code,)) for c in graph.get(code, ()))


def check_loop(code, subs):
    """T-095: refuse a dish that would contain itself (directly or through other dishes, any version, any level)."""
    graph = defaultdict(set)
    for vcode, scode in (DishRow.objects.filter(version__superseded_at__isnull=True, sub__isnull=False)
                         .values_list("version__dish__code", "sub__code")):
        graph[vcode].add(scode)
    for s in subs:
        if s.code == code or _contains(s.code, code, graph):
            raise BusinessError(f"«{shown_name(s.code, s)}» خودش این غذا را دارد؛ غذا نمی‌تواند خودش را داشته باشد.")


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
    return [{"item": r.item.pk if r.item else None, "koob": r.koob.code if r.koob else None,
             "dish": r.sub.code if getattr(r, "sub", None) else None, "unit": r.unit,
             "qty": None if r.qty is None else str(r.qty)} for r in rows]


@transaction.atomic
def save_dish(request, code, *, name="", rows, no_stock=False, mode=TODAY) -> DishVersion:
    _owner(request.user)
    code = (code or "").strip()[:40]
    if not code:
        raise BusinessError("کد غذا را بنویسید.")
    rows = [] if no_stock else list(rows)
    for r in rows:              # T-099: a dish of the sales files without a row yet becomes one (no analysis)
        if r.sub is None and r.sub_code and r.item is None and r.koob is None:
            if r.sub_code == code:
                raise BusinessError("غذا نمی‌تواند خودش را داشته باشد.")
            r.sub, made = Dish.objects.get_or_create(code=r.sub_code[:40], defaults={
                "name": (file_codes().get(r.sub_code) or "")[:200], "created_by": request.user})
            if made:
                audit.log(request, "warehouse.dish.info", obj=r.sub, after={"code": r.sub.code, "made_for": code},
                          summary=f"غذای کد {r.sub.code} (از فایل فروش)")
    _check_rows(rows, allow_sub=True)
    check_loop(code, [r.sub for r in rows if r.sub is not None])
    if not no_stock and not rows:
        raise BusinessError("حداقل یک ردیف بنویسید، یا «از سردخانه کم نمی‌کند» را بزنید.")
    dish, _ = Dish.objects.select_for_update().get_or_create(code=code, defaults={"name": (name or "")[:200],
                                                                                  "created_by": request.user})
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
            [RowIn(r.item, r.koob, r.unit, r.qty, r.sub) for r in cur.rows.select_related("item", "koob", "sub")])}
    _supersede(live if start is None else live.filter(effective_from__gte=today), request.user, now)
    v = DishVersion.objects.create(dish=dish, effective_from=start, no_stock=bool(no_stock), created_by=request.user)
    for n, r in enumerate(rows):
        DishRow.objects.create(version=v, item=r.item, koob=r.koob, sub=r.sub,
                               unit=r.unit if r.item else (Unit3.PORTION if r.sub else Unit3.SKEWER),
                               qty=r.qty, sort_order=n)
    when = "اصلاح از اول" if start is None else "از امروز به بعد"
    if dish.secret:             # T-099: koobideh — CONFIDENTIAL, the log never holds an item, an amount or a unit
        audit.log(request, "warehouse.dish", obj=v, after={"code": code, "from": when, "dish": "تغییر کرد"},
                  summary="کوبیده تغییر کرد")
        return v
    audit.log(request, "warehouse.dish", obj=v, before=before,
              after={"code": code, "no_stock": bool(no_stock), "rows": _rows_snapshot(rows), "from": when},
              summary=f"آنالیز غذای کد {code} ({when})")
    return v


@transaction.atomic
def save_koob(request, size: KoobidehSize, *, rows, mode=TODAY) -> KoobidehVersion:
    """CONFIDENTIAL: the log says only «تغییر کرد» — never an item, an amount or a unit."""
    _owner(request.user)
    rows = list(rows)
    _check_rows(rows, allow_empty_qty=False)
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


def _koob_same(size, rows):
    today = timezone.localdate()
    v = _in_force(list(KoobidehVersion.objects.filter(size=size, superseded_at__isnull=True)), today)
    old = [] if v is None else [(r.item_id, r.unit, Decimal(r.qty)) for r in v.rows.all()]
    return old == [(r.item.pk, r.unit, Decimal(r.qty)) for r in rows]


@transaction.atomic
def save_koob_all(request, per_size, *, mode=TODAY) -> int:
    """T-095 (owner): every koobideh size on ONE page with ONE save. `per_size` = {size: [RowIn]}. A size whose rows did
    not change is left as it is; a size left empty stays empty (not deducted). Returns the number of sizes saved.
    CONFIDENTIAL as save_koob: the log says only «تغییر کرد»."""
    _owner(request.user)
    n = 0
    for size, rows in per_size.items():
        rows = list(rows)
        if _koob_same(size, rows) or (not rows and not KoobidehVersion.objects.filter(
                size=size, superseded_at__isnull=True).exists()):
            continue
        if not rows:
            raise BusinessError(f"کوبیده {size.name}: ردیف‌ها را پاک نکنید؛ برای تغییر، مقدار تازه را بنویسید.")
        save_koob(request, size, rows=rows, mode=mode)
        n += 1
    return n


@transaction.atomic
def set_dish_info(request, code, *, shown_name_text=None, hidden=None, by_hand_name=None) -> Dish:
    """T-095 (owner): the shown name of a dish, «دیگر فروخته نمی‌شود» (hide / show again; records stay), or a dish added
    by hand (code + name; «بدون آنالیز» until filled). Logged with before / after."""
    _owner(request.user)
    code = (code or "").strip()[:40]
    if not code:
        raise BusinessError("کد غذا را بنویسید.")
    d = Dish.objects.select_for_update().filter(code=code).first()
    if by_hand_name is not None:
        name = by_hand_name.strip()[:200]
        if not name:
            raise BusinessError("نام غذا را بنویسید.")
        if d is not None and (d.shown_name or d.versions.exists() or d.by_hand):
            raise BusinessError(f"کد {code} از قبل هست؛ آن را از فهرست باز کنید.")
        if d is None:
            d = Dish.objects.create(code=code, name=name, shown_name=name, by_hand=True, created_by=request.user)
            audit.log(request, "warehouse.dish.info", obj=d, after={"code": code, "shown_name": name, "by_hand": True},
                      summary=f"غذای تازه کد {code}")
            return d
        shown_name_text = name
    if d is None:
        d = Dish.objects.create(code=code, created_by=request.user)
    before = {"shown_name": d.shown_name, "hidden": d.hidden}
    if shown_name_text is not None:
        d.shown_name = shown_name_text.strip()[:200]
    if hidden is not None:
        d.hidden = bool(hidden)
    after = {"shown_name": d.shown_name, "hidden": d.hidden}
    if after != before:
        d.save(update_fields=["shown_name", "hidden"])
        audit.log(request, "warehouse.dish.info", obj=d, before=before, after={"code": code, **after},
                  summary=f"غذای کد {code}")
    return d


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
