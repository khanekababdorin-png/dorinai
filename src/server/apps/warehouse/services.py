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
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.money import format_amount
from . import pricing
from decimal import Decimal

from .models import Item, ItemVersion, VersionAdditive, WarehouseSetting


def _require_owner(user):
    if not getattr(user, "is_owner", False):
        raise PermissionDenied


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


@transaction.atomic
def save_item(request, item: Item | None, *, name, unit, is_active=True, group=None, buy_unit=None,
              second_output=None):
    """T-093a: + group, buying unit and the «second output» link (cold items only). An additive is always sold in
    nothing (its `unit` stays kg; only its buying unit matters)."""
    _require_owner(request.user)
    name = (name or "").strip()
    if not name:
        raise BusinessError("نام کالا را بنویسید.")
    group = group or (item.group if item is not None else Item.Group.COLD)
    if group not in Item.Group.values:
        raise BusinessError("گروه کالا نامعتبر است.")
    buy_unit = buy_unit or (item.buy_unit if item is not None else Item.BuyUnit.KG)
    if buy_unit not in Item.BuyUnit.values:
        raise BusinessError("واحد خرید را انتخاب کنید.")
    if group == Item.Group.ADDITIVE:
        unit, second_output = Item.Unit.KG, None
    if unit not in Item.Unit.values:
        raise BusinessError("واحد را انتخاب کنید (کیلو یا عدد).")
    if item is not None and item.group != group and (
            item.invoice_lines.exists() or Item.objects.filter(second_output=item).exists()
            or VersionAdditive.objects.filter(additive=item).exists()):
        raise BusinessError("گروه این کالا عوض نمی‌شود چون در فاکتور، فهرست افزودنی یا «خروجی دوم» به کار رفته است.")
    if item is not None and item.unit != unit:
        from .stock import has_records          # T-093b: a count in kg is never read as pieces (or the other way)
        if has_records(item):
            raise BusinessError("واحد این کالا عوض نمی‌شود چون خرید، مرجوعی، شمارش یا ضایعات دارد؛ یک کالای تازه تعریف کنید.")
    _check_second_output(item, second_output)
    if item is None:
        last = Item.objects.order_by("-sort_order").values_list("sort_order", flat=True).first() or 0
        item = Item.objects.create(key=_next_key(), name=name[:100], unit=unit, is_active=bool(is_active),
                                   sort_order=last + 10, created_by=request.user, group=group, buy_unit=buy_unit,
                                   second_output=second_output)
        audit.log(request, "warehouse.item.create", obj=item, after=log_snapshot(item),
                  summary="افزودنی تازه ثبت شد" if item.is_additive else f"کالای تازه: {item.name}")
        return item
    item = Item.objects.select_for_update().get(pk=item.pk)
    before = item.snapshot()
    item.name, item.unit, item.is_active = name[:100], unit, bool(is_active)
    item.group, item.buy_unit, item.second_output = group, buy_unit, second_output
    if item.snapshot() == before:
        return item
    item.updated_by, item.updated_at = request.user, timezone.now()
    item.save()
    what = "غیرفعال شد" if before["is_active"] and not item.is_active else (
        "دوباره فعال شد" if not before["is_active"] and item.is_active else "اصلاح شد")
    audit.log(request, "warehouse.item.update", obj=item, before=_redact(item, before), after=log_snapshot(item),
              summary=f"کالا «{item.name}» {what}" if not item.is_additive else f"یک افزودنی {what}")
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
def add_version(request, item: Item, *, effective_date, data: dict, note="", additive_rows=None):
    """A new price version from `effective_date`. Empty fields are allowed (the item then has no computed price).
    Returns the new version, or None when nothing differs from the version in force on that date.
    T-093a: `additive_rows` [(additive, amount)] — None = keep the rows of the version in force; [] = no rows (the typed
    additives cost is used again). The audit log says only «changed» about the rows, never their content."""
    _require_owner(request.user)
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
    if cur is not None and not rows_changed and all(getattr(cur, f) == clean[f] for f in ItemVersion.DATA_FIELDS):
        return None                                  # same data as the version already in force: nothing new
    v = ItemVersion.objects.create(item=item, effective_date=effective_date, note=(note or "").strip()[:300],
                                   created_by=request.user, **clean)
    for n, (add, amount) in enumerate(rows):
        VersionAdditive.objects.create(version=v, additive=add, amount=amount, sort_order=n)
    after = v.snapshot()
    if rows_changed:
        after["additive_rows"] = "تغییر کرد"         # never the content (owner, T-093a)
    if item.is_additive:
        summary = f"قیمت شروع یک افزودنی از {jalali.format_date(effective_date)} ثبت شد"
    else:
        p, _inp = pricing.priced(item, v, effective_date)
        price = (f"قیمت فروش هر کیلو {format_amount(p.per_kg)} ریال" if p.per_kg is not None
                 else "بدون قیمت محاسبه‌شده (" + "، ".join(p.missing) + ")")
        summary = (f"نسخهٔ تازهٔ «{item.name}» از {jalali.format_date(effective_date)} — {price}"
                   + (" — فهرست افزودنی‌ها تغییر کرد" if rows_changed else ""))
    audit.log(request, "warehouse.item.version", obj=v, before=cur.snapshot() if cur else None, after=after,
              summary=summary)
    return v


def item_rows(day=None, group=Item.Group.COLD):
    """Owner list: every item of `group` with the version in force on `day` (default today) and its price
    (warehouse.pricing.priced — the same calculation as everywhere). Additives: their current price per buying unit."""
    day = day or timezone.localdate()
    out = []
    for it in Item.objects.filter(group=group).order_by("-is_active", "sort_order", "id"):
        v = pricing.version_for(it, day)
        if it.is_additive:
            p, pday = pricing.latest_purchase(it, day)
            out.append({"item": it, "version": v, "buy_price": p if p is not None else (v.purchase_price if v else None),
                        "from_purchase": p is not None})
            continue
        price, inp = pricing.priced(it, v, day)
        out.append({"item": it, "version": v, "price": price, "inputs": inp})
    return out


def changed_invoices(limit=200):
    """Owner only (the view checks): live item invoices whose final amount differs from the computed one (or that had
    no computed amount), newest first, with the difference (final − computed; None when nothing was computed)."""
    from apps.central.models import CentralInvoice
    from django.db.models import F, Q
    qs = (CentralInvoice.objects.filter(origin=CentralInvoice.Origin.ITEMS, is_void=False)
          .filter(Q(computed_amount__isnull=True) | ~Q(computed_amount=F("amount")))
          .select_related("location", "created_by").order_by("-invoice_date", "-id")[:limit])
    return [{"inv": i, "diff": None if i.computed_amount is None else i.amount - i.computed_amount} for i in qs]
