"""T-091 (owner): the «انبار» window — PREVIEW, LOOK ONLY. Every page is built in its final shape, but nothing is
recorded: no model, no migration, no money logic, and no server path accepts warehouse data while its part is off.

THE ONE PLACE of the switches: each later stage turns on ONLY its own part here (and adds that part's model, migration,
service function and POST handler in the same task). While a part is False:
  * every input and button of that part is shown switched off (templates read `enter`, see access.can_enter);
  * every number of that part is a dash «—» (never an invented number);
  * every non-GET request to that part's pages is refused on the server (views.warehouse_view).

T-093b (owner, D-112): a part may be on for CENTRAL ONLY (the value `CENTRAL`): stock, count and waste are live for the
central kitchen and stay the T-091 preview for every branch. `is_on(part, place)` is the one test.
T-094 (owner): the value `PLACE` = on for each place whose owner switch is on (warehouse.PlaceSwitch, «روشن بودن انبار
هر مکان»): Central and Fatemi on, Shahin and Shahrara the preview until the owner switches them on."""

CENTRAL = "central"
PLACE = "place"

PARTS = {
    "items": True,       # کالاها و قیمت‌ها (owner only) — T-092 (D-108): ON (stage 1)
    "stock": PLACE,      # موجودی + each item's history — T-094: per place (owner switch); T-093b: central only
    "count": PLACE,      # شمارش — the same
    "waste": PLACE,      # ضایعات — the same
    "compare": True,     # مقایسه‌ی شعبه‌ها (owner only) — T-110 part G: ON
    "dishes": True,      # آنالیز غذاها (owner only) — T-094: ON
    "purchase": True,    # central shortcut «خرید کالا» → the central purchase page (office:purchases) — ON in T-093b
    "sale": True,        # central shortcut «فروش به شعبه» → the existing branch invoice page (office:branch) — T-092: ON
}


def is_on(part, place=None):
    """True only when the owner-approved stage switched this part on — for this place (T-093b: a CENTRAL part is on only
    for the central kitchen; without a place it counts as off)."""
    state = PARTS.get(part, False)
    if state == CENTRAL:
        return place is not None and place.kind == place.Kind.KITCHEN
    if state == PLACE:
        return place_on(place)
    return bool(state)


def place_on(place):
    """T-094: the owner's switch of this place (warehouse.PlaceSwitch). No row: Central on, a branch off."""
    if place is None:
        return False
    from .models import PlaceSwitch
    row = PlaceSwitch.objects.filter(location_id=place.pk).values_list("stock_on", flat=True).first()
    return place.kind == place.Kind.KITCHEN if row is None else bool(row)


def set_place_on(request, place, on):
    """OWNER ONLY: switch the stock / count / waste of one place on or off (audited). Records are never touched: off =
    the pages show the preview again and accept nothing; on again = everything is read as before."""
    from django.core.exceptions import PermissionDenied
    from django.db import transaction
    from django.utils import timezone
    from apps.core import audit
    from .models import PlaceSwitch
    if not getattr(request.user, "is_owner", False):
        raise PermissionDenied
    with transaction.atomic():
        row, _ = PlaceSwitch.objects.select_for_update().get_or_create(
            location=place, defaults={"stock_on": place.kind == place.Kind.KITCHEN})
        if row.stock_on == bool(on):
            return row
        before = row.snapshot()
        row.stock_on, row.changed_by, row.changed_at = bool(on), request.user, timezone.now()
        row.save()
        audit.log(request, "warehouse.place_switch", obj=row, location=place, before=before, after=row.snapshot(),
                  summary=f"انبار «{place.name}» {'روشن' if on else 'خاموش'} شد")
    return row


# The goods of the warehouse (owner, T-091): NAMES ONLY — no recipe, weight or price is written anywhere.
# The key is only the address of the item's page.
ITEMS = [
    ("breast-marinated", "سینهٔ مرینیت‌شده"),
    ("breast-plain", "سینهٔ ساده"),
    ("thigh-boneless", "ران بی‌استخوان"),
    ("chicken-bone", "مرغ با استخوان"),
    ("chicken-zereshk", "مرغ زرشک‌پلو"),
    ("loin", "راسته"),
    ("wing", "بال"),
    ("shoulder", "کتف"),
    ("stew-meat", "گوشت خورشتی"),
    ("fish", "ماهی"),
    ("veal", "گوشت گوساله"),
    ("lamb", "گوشت گوسفندی"),
]
ITEM_NAMES = dict(ITEMS)


def item_list():
    """The items of the (still switched-off) stock / count / waste preview pages. T-092: read from the owner's item
    list (warehouse.models.Item, active ones) — the names above are only the starting data (migration 0002)."""
    from .models import Item
    rows = [{"key": i.key, "name": i.name}          # T-093a: never an additive (T-093g: every switched-on group)
            for i in Item.objects.filter(is_active=True, group__is_active=True).exclude(group=Item.Group.ADDITIVE)
            .order_by("group__sort_order", "sort_order", "id")]
    return rows or [{"key": k, "name": n} for k, n in ITEMS]


def item_name(key):
    from .models import Item
    it = Item.objects.filter(key=key).exclude(group=Item.Group.ADDITIVE).first()
    return it.name if it else ITEM_NAMES.get(key)
