"""T-092 (owner, D-108) — warehouse stage 1 writing rules (OWNER ONLY): items, price versions, «شروع رسمی».

* save_item          add / edit / deactivate an item (name, unit, active). Audited.
* add_version        a change of the price data = a NEW ItemVersion with an effective date; never an edit. It only
                     prices LATER invoice lines (a line keeps its version), so old invoices never change.
* set_official_start the switch «شروع رسمی»: on = nobody types the amount of an item invoice any more.
Business rule of the price: warehouse.pricing (the one place). Item invoices themselves: central.services.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.money import format_amount
from . import pricing
from .models import Item, ItemVersion, WarehouseSetting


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


@transaction.atomic
def save_item(request, item: Item | None, *, name, unit, is_active=True):
    _require_owner(request.user)
    name = (name or "").strip()
    if not name:
        raise BusinessError("نام کالا را بنویسید.")
    if unit not in Item.Unit.values:
        raise BusinessError("واحد را انتخاب کنید (کیلو یا عدد).")
    if item is None:
        last = Item.objects.order_by("-sort_order").values_list("sort_order", flat=True).first() or 0
        item = Item.objects.create(key=_next_key(), name=name[:100], unit=unit, is_active=bool(is_active),
                                   sort_order=last + 10, created_by=request.user)
        audit.log(request, "warehouse.item.create", obj=item, after=item.snapshot(), summary=f"کالای تازه: {item.name}")
        return item
    item = Item.objects.select_for_update().get(pk=item.pk)
    before = item.snapshot()
    item.name, item.unit, item.is_active = name[:100], unit, bool(is_active)
    if item.snapshot() == before:
        return item
    item.updated_by, item.updated_at = request.user, timezone.now()
    item.save()
    what = "غیرفعال شد" if before["is_active"] and not item.is_active else (
        "دوباره فعال شد" if not before["is_active"] and item.is_active else "اصلاح شد")
    audit.log(request, "warehouse.item.update", obj=item, before=before, after=item.snapshot(),
              summary=f"کالا «{item.name}» {what}")
    return item


@transaction.atomic
def add_version(request, item: Item, *, effective_date, data: dict, note=""):
    """A new price version from `effective_date`. Empty fields are allowed (the item then has no computed price).
    Returns the new version, or None when nothing differs from the version in force on that date."""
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
    if cur is not None and all(getattr(cur, f) == clean[f] for f in ItemVersion.DATA_FIELDS):
        return None                                  # same data as the version already in force: nothing new
    v = ItemVersion.objects.create(item=item, effective_date=effective_date, note=(note or "").strip()[:300],
                                   created_by=request.user, **clean)
    p = pricing.price_of(v, item.unit)
    price = (f"قیمت فروش هر کیلو {format_amount(p.per_kg)} ریال" if p.per_kg is not None
             else "بدون قیمت محاسبه‌شده (" + "، ".join(p.missing) + ")")
    audit.log(request, "warehouse.item.version", obj=v, before=cur.snapshot() if cur else None, after=v.snapshot(),
              summary=f"نسخهٔ تازهٔ «{item.name}» از {jalali.format_date(effective_date)} — {price}")
    return v


def item_rows(day=None):
    """Owner list: every item with the version in force on `day` (default today) and its price."""
    day = day or timezone.localdate()
    out = []
    for it in Item.objects.all().order_by("-is_active", "sort_order", "id"):
        v = pricing.version_for(it, day)
        out.append({"item": it, "version": v, "price": pricing.price_of(v, it.unit)})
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
