"""T-092 (owner, D-108) — warehouse stage 1 writing rules (OWNER ONLY): items, price versions, «شروع رسمی».

* save_item          add / edit / deactivate an item (name, unit, active). Audited.
* add_version        a change of the price data = a NEW ItemVersion with an effective date; never an edit. It only
                     prices LATER invoice lines (a line keeps its version), so old invoices never change.
* set_official_start the switch «شروع رسمی»: on = nobody types the amount of an item invoice any more.
Business rule of the price: warehouse.pricing (the one place). Item invoices themselves: central.services.
T-093a (owner): items have a group («سردخانه» / «افزودنی»), a buying unit and an optional «second output» link; a
cold item's version may carry additive rows (VersionAdditive, OWNER ONLY — the audit log writes only «changed» for
them, never their content). Central purchases: warehouse.purchases.
"""
from dataclasses import dataclass

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.money import format_amount
from . import pricing
from decimal import Decimal

from .models import Item, ItemGroup, ItemVersion, VersionAdditive, WarehouseSetting


def _require_owner(user, pilot=False):
    """Owner only. T-094 `pilot=True`: also the central manager while «دسترسی باز پایلوت» is on (callers: the pilot_*
    functions below, which pass only the fields the pilot opens)."""
    if getattr(user, "is_owner", False):
        return
    if pilot and getattr(user, "is_central_manager", False) and pilot_open():
        return
    raise PermissionDenied


def pilot_open() -> bool:
    from .purchases import pilot_open as _on
    return _on()


@transaction.atomic
def set_pilot_open(request, on: bool):
    """OWNER ONLY: «دسترسی باز پایلوت». Off = the 25 % lock refuses the central side again and the central manager's
    item page closes (404). Records already saved are never touched."""
    _require_owner(request.user)
    s, _ = WarehouseSetting.objects.select_for_update().get_or_create(pk=1)
    if s.pilot_open == bool(on):
        return s
    before = s.snapshot()
    s.pilot_open, s.changed_by, s.changed_at = bool(on), request.user, timezone.now()
    s.save()
    audit.log(request, "warehouse.pilot_open", obj=s, before=before, after=s.snapshot(),
              summary=f"«دسترسی باز پایلوت» {'روشن' if on else 'خاموش'} شد")
    return s


def official_start() -> bool:
    """«شروع رسمی» (off when the row does not exist yet)."""
    s = WarehouseSetting.objects.filter(pk=1).first()
    return bool(s and s.official_start)


@transaction.atomic
def set_official_start(request, on: bool):
    _require_owner(request.user)
    s, _ = WarehouseSetting.objects.select_for_update().get_or_create(pk=1)
    if s.official_start == bool(on):
        return s
    before = s.snapshot()
    s.official_start, s.changed_by, s.changed_at = bool(on), request.user, timezone.now()
    s.save()
    audit.log(request, "warehouse.official_start", obj=s, before=before, after=s.snapshot(),
              summary="«شروع رسمی» فاکتورهای کالا روشن شد: از این به بعد هیچ‌کس مبلغ فاکتور کالا را دستی نمی‌نویسد."
              if on else "«شروع رسمی» فاکتورهای کالا خاموش شد.")
    return s


def _next_key():
    n = (Item.objects.order_by("-id").values_list("id", flat=True).first() or 0) + 1
    key = f"item-{n}"
    while Item.objects.filter(key=key).exists():
        n += 1
        key = f"item-{n}"
    return key


def _redact(item, snap):
    """T-093a (owner): no additive name in any log — an additive's log snapshot has no name."""
    if item.is_additive or (snap or {}).get("group") == Item.Group.ADDITIVE:
        return {k: v for k, v in snap.items() if k != "name"}
    return snap


def log_snapshot(item):
    return _redact(item, item.snapshot())


def _check_second_output(item, second):
    if second is None:
        return
    if not second.is_cold or (item is not None and second.pk == item.pk):
        raise BusinessError("«خروجی دوم» باید یک کالای دیگر از گروه سردخانه باشد.")
    if second.second_output_id is not None:
        raise BusinessError("کالای «خروجی دوم» خودش خروجی دوم دارد؛ فقط یک مرحله مجاز است.")
    if item is not None and Item.objects.filter(second_output=item).exists():
        raise BusinessError("این کالا خودش «خروجی دوم» کالای دیگری است؛ نمی‌تواند خروجی دوم داشته باشد.")


def _group_of(group, item):
    """An ItemGroup from a code / group / None (None = the item's own group, a new item: «سردخانه»)."""
    if isinstance(group, ItemGroup):
        group = group.code                       # always read again (on / off may have changed meanwhile)
    code = group or (item.group_id if item is not None else ItemGroup.COLD)
    g = ItemGroup.objects.filter(code=code).first()
    if g is None:
        raise BusinessError("گروه کالا نامعتبر است.")
    return g


def rows_in_force(item, day=None) -> bool:
    """The item has an additives list now or from a later date (the version in force today or any later one)."""
    from django.db.models import Q
    day = day or timezone.localdate()
    cur = pricing.version_for(item, day)
    later = ItemVersion.objects.filter(item=item, effective_date__gt=day)
    return VersionAdditive.objects.filter(Q(version__in=later) | Q(version=cur)).exists() if cur is not None else \
        VersionAdditive.objects.filter(version__in=later).exists()


def check_move(item, old, new):
    """T-093g (owner): moving an item to another group keeps its history, prices, stock and old invoices exactly as
    they were. A move that would make its present stock, its additives list or a link meaningless is STOPPED with a
    clear message (never guessed). Raises BusinessError."""
    from .models import PurchaseLine
    from .stock import has_records
    n = f"«{item.name}»"
    if not new.is_active:
        raise BusinessError(f"گروه «{new.name}» خاموش است؛ اول آن را روشن کنید.")
    if new.is_additive:                      # an additive is never sold or stocked
        if item.invoice_lines.exists():
            raise BusinessError(f"{n} به شعبه فروخته شده است؛ به «{new.name}» نمی‌رود (فروش به شعبه بی‌معنا می‌شد).")
        if has_records(item):
            raise BusinessError(f"{n} موجودی و سابقهٔ انبار دارد؛ در «{new.name}» موجودی نگه داشته نمی‌شود، پس جابه‌جا نمی‌شود.")
    if old.is_additive:
        if VersionAdditive.objects.filter(additive=item).exists():
            raise BusinessError(f"{n} در فهرست افزودنی کالاهای سردخانه آمده است؛ اول آن را از آن فهرست‌ها بردارید.")
        if PurchaseLine.objects.filter(item=item).exists():
            raise BusinessError(f"{n} خرید دارد و آن خریدها شمارش بسته ندارند؛ در گروه کالا موجودی‌اش بی‌معنا می‌شد. "
                                f"یک کالای تازه در گروه «{new.name}» تعریف کنید.")
    if old.is_cold and not new.is_cold:
        if item.second_output_id or Item.objects.filter(second_output=item).exists():
            raise BusinessError(f"{n} «خروجی دوم» دارد یا خروجی دوم کالای دیگری است (فقط در سردخانه)؛ اول آن پیوند را بردارید.")
        if rows_in_force(item):
            raise BusinessError(f"{n} فهرست افزودنی دارد (فقط در سردخانه)؛ اول ردیف‌های افزودنی را خالی کنید و ذخیره کنید، "
                                f"بعد گروه را عوض کنید.")
    unit = new.fixed_unit
    if unit and item.unit != unit and has_records(item):
        raise BusinessError(f"{n} با واحد «{item.get_unit_display()}» موجودی و سابقه دارد و گروه «{new.name}» "
                            f"«{new.get_count_method_display()}» شمرده می‌شود؛ موجودی‌اش بی‌معنا می‌شد، پس جابه‌جا نمی‌شود.")


@transaction.atomic
def save_item(request, item: Item | None, *, name, unit, is_active=True, group=None, buy_unit=None,
              second_output=None, pilot=False):
    """T-093a: + group, buying unit and the «second output» link (cold items only). An additive is always sold in
    nothing (its `unit` stays kg; only its buying unit matters).
    T-093g: `group` = one of the owner's groups (code or ItemGroup). A new item goes only into a switched-on group; a
    group with a fixed count unit («فقط تعداد» / «فقط وزن») sets the unit. An existing item may move to another group
    (check_move); its records are never touched.
    T-094 `pilot`: the central manager adds a goods item (never an additive, never a move, never a second output)."""
    _require_owner(request.user, pilot)
    if pilot and not request.user.is_owner and item is not None:
        raise PermissionDenied
    name = (name or "").strip()
    if not name:
        raise BusinessError("نام کالا را بنویسید.")
    g = _group_of(group, item)
    if pilot and not request.user.is_owner and (g.is_additive or second_output is not None):
        raise PermissionDenied
    buy_unit = buy_unit or (item.buy_unit if item is not None else Item.BuyUnit.KG)
    if buy_unit not in Item.BuyUnit.values:
        raise BusinessError("واحد خرید را انتخاب کنید.")
    if g.is_additive:
        unit, second_output = Item.Unit.KG, None
    elif not g.is_cold:
        second_output = None                     # «خروجی دوم» belongs to cold storage
    moving = item is not None and item.group_id != g.code
    if (item is None or moving) and not g.is_active:
        raise BusinessError(f"گروه «{g.name}» خاموش است؛ اول آن را روشن کنید.")
    if moving:
        check_move(item, item.group, g)
    if g.fixed_unit and not g.is_additive:
        unit = g.fixed_unit
    if unit not in Item.Unit.values:
        raise BusinessError("واحد را انتخاب کنید (کیلو، عدد یا لیتر).")
    if item is not None and item.buy_unit != buy_unit:
        from .models import PurchaseLine        # T-093g: an old purchase price is never read in another buying unit
        if PurchaseLine.objects.filter(item=item).exists():
            raise BusinessError("واحد خرید این کالا عوض نمی‌شود چون خرید دارد (قیمت‌های قبلی با واحد دیگر خوانده می‌شد)؛ "
                                "یک کالای تازه تعریف کنید.")
    if item is not None and item.unit != unit:
        from .stock import has_records          # T-093b: a count in kg is never read as pieces (or the other way)
        if has_records(item):
            raise BusinessError("واحد این کالا عوض نمی‌شود چون خرید، مرجوعی، شمارش یا ضایعات دارد؛ یک کالای تازه تعریف کنید.")
    _check_second_output(item, second_output)
    if item is None:
        last = Item.objects.order_by("-sort_order").values_list("sort_order", flat=True).first() or 0
        item = Item.objects.create(key=_next_key(), name=name[:100], unit=unit, is_active=bool(is_active),
                                   sort_order=last + 10, created_by=request.user, group=g, buy_unit=buy_unit,
                                   second_output=second_output)
        audit.log(request, "warehouse.item.create", obj=item, after=log_snapshot(item),
                  summary="افزودنی تازه ثبت شد" if item.is_additive else f"کالای تازه: {item.name} (گروه {g.name})")
        return item
    item = Item.objects.select_for_update().get(pk=item.pk)
    before = item.snapshot()
    old_group = item.group
    item.name, item.unit, item.is_active = name[:100], unit, bool(is_active)
    item.group, item.buy_unit, item.second_output = g, buy_unit, second_output
    if item.snapshot() == before:
        return item
    item.updated_by, item.updated_at = request.user, timezone.now()
    item.save()
    what = "غیرفعال شد" if before["is_active"] and not item.is_active else (
        "دوباره فعال شد" if not before["is_active"] and item.is_active else "اصلاح شد")
    if before["group"] != item.group_id:
        what = f"از گروه «{old_group.name}» به «{g.name}» رفت"
    audit.log(request, "warehouse.item.update", obj=item, before=_redact(item, before), after=log_snapshot(item),
              summary=f"یک افزودنی {what}" if item.is_additive else f"کالا «{item.name}» {what}")
    return item


def clean_additive_rows(rows, item=None):
    """[(additive Item, Decimal amount)] — additives only, amount > 0, each additive once. Raises BusinessError."""
    out, seen = [], set()
    for add, amount in rows or []:
        if add is None or not add.is_additive:
            raise BusinessError("در فهرست افزودنی‌ها فقط کالای گروه «افزودنی» انتخاب کنید.")
        if amount is None or amount <= 0:
            raise BusinessError("مقدار هر افزودنی باید بیشتر از صفر باشد.")
        if add.pk in seen:
            raise BusinessError("یک افزودنی دو بار آمده است؛ هر افزودنی یک ردیف.")
        seen.add(add.pk)
        out.append((add, amount))
    if out and item is not None and not item.is_cold:
        raise BusinessError("فهرست افزودنی فقط برای کالای سردخانه است.")
    return out


def _rows_key(rows):
    return sorted((a.pk, Decimal(x).normalize()) for a, x in rows)


def version_rows(version):
    if version is None or version.pk is None:
        return []
    return [(r.additive, r.amount) for r in version.additive_rows.select_related("additive")]


@transaction.atomic
def add_version(request, item: Item, *, effective_date, data: dict, note="", additive_rows=None, pilot=False):
    """A new price version from `effective_date`. Empty fields are allowed (the item then has no computed price).
    Returns the new version, or None when nothing differs from the version in force on that date.
    T-093a: `additive_rows` [(additive, amount)] — None = keep the rows of the version in force; [] = no rows (the typed
    additives cost is used again). The audit log says only «changed» about the rows, never their content.
    T-094 `pilot`: only from pilot_version (the central manager: pack size / fixed purchase price, from today)."""
    _require_owner(request.user, pilot)
    if effective_date is None:
        raise BusinessError("تاریخ شروع این تغییر را انتخاب کنید.")
    clean = {f: data.get(f) for f in ItemVersion.DATA_FIELDS}
    clean["price_type"] = clean["price_type"] or ""
    if clean["price_type"] not in ("",) + tuple(ItemVersion.PriceType.values):
        raise BusinessError("نوع قیمت نامعتبر است.")
    for f in ("yield_kg", "pack_kg", "piece_kg"):
        if clean[f] is not None and clean[f] <= 0:
            raise BusinessError(f"«{pricing.LABELS[f]}» باید بیشتر از صفر باشد (یا خالی بماند).")
    if clean["pack_pieces"] is not None and clean["pack_pieces"] <= 0:
        raise BusinessError("«تعداد در هر بسته» باید بیشتر از صفر باشد (یا خالی بماند).")
    for f in ("purchase_price", "additives_cost", "overhead"):
        if clean[f] is not None and clean[f] < 0:
            raise BusinessError("مبلغ منفی مجاز نیست.")
    if clean["screw_percent"] is not None and clean["screw_percent"] <= -100:
        raise BusinessError("پیچ تنظیم باید بیشتر از منفی ۱۰۰ درصد باشد.")
    cur = pricing.version_for(item, effective_date)
    cur_rows = version_rows(cur)
    rows = cur_rows if additive_rows is None else clean_additive_rows(additive_rows, item)
    rows_changed = _rows_key(rows) != _rows_key(cur_rows)
    if cur is not None and not rows_changed and cur.simple == pricing.is_simple(item) and all(
            getattr(cur, f) == clean[f] for f in ItemVersion.DATA_FIELDS):
        return None                                  # same data as the version already in force: nothing new
    v = ItemVersion.objects.create(item=item, effective_date=effective_date, note=(note or "").strip()[:300],
                                   created_by=request.user, simple=pricing.is_simple(item), **clean)
    for n, (add, amount) in enumerate(rows):
        VersionAdditive.objects.create(version=v, additive=add, amount=amount, sort_order=n)
    from apps.finance.goods import fill_unpriced
    fill_unpriced(request)            # T-101 (D-119): an exit «بدون قیمت» takes the price now valid for its day
    after = v.snapshot()
    if rows_changed:
        after["additive_rows"] = "تغییر کرد"         # never the content (owner, T-093a)
    if item.is_additive:
        summary = f"قیمت شروع یک افزودنی از {jalali.format_date(effective_date)} ثبت شد"
    else:
        p, _inp = pricing.priced(item, v, effective_date)
        price = (f"قیمت فروش هر {'عدد' if item.is_piece else 'کیلو'} {format_amount(p.unit_price)} ریال"
                 if p.unit_price is not None
                 else "بدون قیمت محاسبه‌شده (" + "، ".join(p.missing) + ")")
        summary = (f"نسخهٔ تازهٔ «{item.name}» از {jalali.format_date(effective_date)} — {price}"
                   + (" — فهرست افزودنی‌ها تغییر کرد" if rows_changed else ""))
    audit.log(request, "warehouse.item.version", obj=v, before=cur.snapshot() if cur else None, after=after,
              summary=summary)
    return v


# ------------------------------------------------------------------ T-105 (owner, D-122): packages, «نیاز به تکمیل»

def needs(item, day=None) -> list:
    """`needs_many` for one item."""
    return needs_many([item], day)[item.pk]


def needs_many(items, day=None) -> dict:
    """{item id: [what is missing]}, read together (T-109)."""
    goods = [i for i in items if not (i.is_cold or i.is_additive)]
    prices = pricing.reference_prices(goods, day or timezone.localdate())
    return {i.pk: _needs(i, prices.get(i.pk)) for i in items}


def _needs(item, price) -> list:
    """What the owner still has to fill for a goods item (OWNER ONLY): his own note (`todo`, set by the T-105 load for
    «؟» / uncertain sizes) and a missing price (no purchase and no starting price). Cold storage has its own pages."""
    if item.is_cold or item.is_additive:
        return []
    out = [item.todo] if item.todo else []
    if price is None:
        out.append("قیمت ثبت نشده")
    return out


def need_list(day=None):
    """[(item, [what is missing])] — active goods items with something to fill, by group."""
    items = list(Item.objects.filter(is_active=True).exclude(group__in=(ItemGroup.COLD, ItemGroup.ADDITIVE))
                 .select_related("group").order_by("group__sort_order", "sort_order", "id"))
    missing = needs_many(items, day)
    return [(it, missing[it.pk]) for it in items if missing[it.pk]]


def _positive(value, label):
    if value is not None and value <= 0:
        raise BusinessError(f"«{label}» باید بیشتر از صفر باشد (یا خالی بماند).")
    return value


@transaction.atomic
def save_package(request, item, *, pack_name, pack_content, grams_per_unit, done=False):
    """The owner sets / changes the buying package of a goods item (name + usual content in the item's unit) and the
    grams per liter / piece — any time, no coding. Only later purchase lines are prefilled with it: an old purchase,
    stock or count keeps the content saved on it. `done` = the owner confirmed what the load marked («نیاز به تکمیل»)."""
    _require_owner(request.user)
    item = Item.objects.select_for_update().get(pk=item.pk)
    if item.is_cold or item.is_additive:
        raise BusinessError("بستهٔ خرید فقط برای کالاهای غیر سردخانه است (سردخانه وزن بستهٔ خودش را دارد).")
    name = (pack_name or "").strip()[:20]
    _positive(pack_content, "محتوای هر بسته")
    _positive(grams_per_unit, "گرم در هر واحد")
    if name and item.buy_unit != item.unit:
        raise BusinessError(f"«{item.name}» با «{item.get_buy_unit_display()}» خریده می‌شود؛ بستهٔ تازه فقط برای کالایی است "
                            f"که با واحد خودش خریده می‌شود.")
    if item.is_piece and pack_content is not None and pack_content != pack_content.to_integral_value():
        raise BusinessError(f"«{item.name}»: محتوای هر بسته باید عدد صحیح باشد.")
    before = item.snapshot()
    item.pack_name, item.pack_content = name, (pack_content if name else None)
    item.grams_per_unit = grams_per_unit
    if done:
        item.todo = ""
    if item.snapshot() == before:
        return item
    item.updated_by, item.updated_at = request.user, timezone.now()
    item.save(update_fields=["pack_name", "pack_content", "grams_per_unit", "todo", "updated_by", "updated_at"])
    audit.log(request, "warehouse.item.update", obj=item, before=before, after=item.snapshot(),
              summary=f"کالا «{item.name}»: بستهٔ خرید / گرم در هر واحد اصلاح شد")
    return item


@dataclass
class FillRow:
    item: Item
    unit: str = ""
    pack_name: str = ""
    pack_content: Decimal | None = None
    grams: Decimal | None = None
    price: int | None = None
    done: bool = False


def quick_fill(request, rows) -> int:
    """T-105: the owner's quick list — unit, package, content, grams and purchase price (per item unit, from today, a
    new version) of MANY items in one save. All of it or nothing (an error names the item; the page keeps every typed
    value). Returns the number of items changed. The unit changes only before the item's first record (save_item)."""
    _require_owner(request.user)
    today = timezone.localdate()
    changed = 0
    with transaction.atomic():
        for r in rows:
            it = Item.objects.get(pk=r.item.pk)
            snap = it.snapshot()
            try:
                if r.unit and r.unit != it.unit:
                    it = save_item(request, it, name=it.name, unit=r.unit, is_active=it.is_active, group=it.group_id,
                                   buy_unit=r.unit if it.buy_unit == it.unit else it.buy_unit)
                it = save_package(request, it, pack_name=r.pack_name, pack_content=r.pack_content,
                                  grams_per_unit=r.grams, done=r.done)
                v = None
                if r.price is not None:
                    cur = pricing.version_for(it, today)
                    data = {f: (getattr(cur, f) if cur is not None else None) for f in ItemVersion.DATA_FIELDS}
                    data["purchase_price"] = r.price
                    v = add_version(request, it, effective_date=today, data=data, note="فهرست تکمیل سریع (T-105)")
            except BusinessError as e:
                raise BusinessError(f"«{it.name}»: {e}") from e
            if it.snapshot() != snap or v is not None:
                changed += 1
    return changed


PILOT_FIELDS = ("purchase_price", "pack_kg", "pack_pieces")


@transaction.atomic
def pilot_version(request, item, *, pack=None, purchase_price=None, price_type=None, new=False):
    """T-094 (pilot, «دسترسی باز پایلوت»): the central manager's change of ONE item, from TODAY (later records only): the
    pack size, and the purchase price of a «ثابت» item (a new item: also its price type). Every other price field — yield,
    additives, overhead share, adjusting screw — is copied unchanged from the version in force and never sent to the
    page. The owner sees each change (log + «در انتظار شما»)."""
    _require_owner(request.user, pilot=True)
    if item.is_additive:
        raise PermissionDenied
    today = timezone.localdate()
    cur = pricing.version_for(item, today)
    data = {f: (getattr(cur, f) if cur is not None else None) for f in ItemVersion.DATA_FIELDS}
    if new and price_type is not None:
        if cur is not None:              # the price type is chosen only when the item is created (no version yet)
            raise PermissionDenied
        data["price_type"] = price_type
    if purchase_price is not None:
        if data["price_type"] != ItemVersion.PriceType.FIXED:
            raise BusinessError(f"قیمت خرید «{item.name}» «روز» است و در هر خرید نوشته می‌شود.")
        data["purchase_price"] = purchase_price
    if pack is not None:
        data["pack_pieces" if item.is_piece else "pack_kg"] = int(pack) if item.is_piece else pack
    return add_version(request, item, effective_date=today, data=data, note="مدیر مرکزی (دسترسی باز پایلوت)",
                       pilot=True)


def item_rows(day=None, group=Item.Group.COLD):
    """Owner list: every item of `group` (a code or a group) with the version in force on `day` (default today) and
    its price (warehouse.pricing.priced — the same calculation as everywhere). Additives: their current price per buying
    unit."""
    day = day or timezone.localdate()
    out = []
    items = list(Item.objects.filter(group=group).select_related("group").order_by("-is_active", "sort_order", "id"))
    figures, latest = pricing.priced_many(items, day), pricing.latest_purchases([i for i in items if i.is_additive], day)
    for it in items:
        v, price, inp = figures[it.pk]
        if it.is_additive:
            p, _pday = latest[it.pk]
            out.append({"item": it, "version": v, "buy_price": p if p is not None else (v.purchase_price if v else None),
                        "from_purchase": p is not None})
            continue
        out.append({"item": it, "version": v, "price": price, "inputs": inp})
    return out


def changed_invoices(limit=200):
    """Owner only (the view checks): live item invoices whose final amount differs from the computed one (or that had
    no computed amount), newest first, with the difference (final − computed; None when nothing was computed)."""
    from apps.central.models import CentralInvoice
    from django.db.models import F, Q
    qs = (CentralInvoice.objects.filter(origin=CentralInvoice.Origin.ITEMS, is_void=False, no_charge=False)
          .filter(Q(computed_amount__isnull=True) | ~Q(computed_amount=F("amount")))
          .select_related("location", "created_by").order_by("-invoice_date", "-id")[:limit])
    return [{"inv": i, "diff": None if i.computed_amount is None else i.amount - i.computed_amount} for i in qs]
