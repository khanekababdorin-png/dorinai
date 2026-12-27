# T-099 (owner) part B — DATA ONLY (the schema is in 0013; PostgreSQL rule, AGENTS.md §4).
# 1. Every LIVE dish row in «سیخ» of a kg item becomes grams with the SAME stock result:
#    grams = skewers × 1000 ÷ «سیخ از هر کیلو» of the item, 3 decimals, half up (2.9 → 344.828). Also in dishes the
#    owner edited. The typed skewer count is kept in `was_skewers` (never lost). No factor: the amount stays EMPTY
#    (not known, never a guess) and the row keeps the typed count in `was_skewers`.
# 2. Koobideh 110 / 150 / 180 become the dishes 5 / 30 / 4 (marked `secret`: rows owner only, the log says only
#    «تغییر کرد»). Their rows = the owner's koobideh rows of that size (same dates); an untouched starting dish only.
# 3. A dish with a «سیخ کوبیده» row gets the koobideh dish with the same count IN PLACE of that row (never beside it).
#    A dish the owner saved himself is not changed here (its old row keeps working exactly as before).
# Nothing is deleted: the old koobideh tables stay as they are. Superseded versions are history and stay as typed.
from decimal import ROUND_HALF_UP, Decimal

from django.db import migrations
from django.utils import timezone

SIZE_DISH = {"k110": "5", "k150": "30", "k180": "4"}
Q3 = Decimal("0.001")
NOTE = "T-099 تبدیل سیخ به گرم و کوبیده به غذا"


def grams(qty, item):
    """(grams or None) of `qty` skewers of `item` — None when the item has no «سیخ از هر کیلو» or qty is empty."""
    if qty is None or item is None or item.unit != "kg" or not item.skewers_per_kg:
        return None
    return (Decimal(qty) * 1000 / Decimal(item.skewers_per_kg)).quantize(Q3, rounding=ROUND_HALF_UP)


def _snap(rows):
    return [{"item": r.item_id, "dish": r.sub.code if r.sub_id else None, "koob": r.koob.code if r.koob_id else None,
             "unit": r.unit, "qty": None if r.qty is None else str(r.qty)} for r in rows]


def convert(apps, schema_editor):
    Dish = apps.get_model("warehouse", "Dish")
    Version = apps.get_model("warehouse", "DishVersion")
    Row = apps.get_model("warehouse", "DishRow")
    Size = apps.get_model("warehouse", "KoobidehSize")
    KVersion = apps.get_model("warehouse", "KoobidehVersion")
    KRow = apps.get_model("warehouse", "KoobidehRow")
    Log = apps.get_model("core", "AuditLog")
    now = timezone.now()

    def edited(code):
        return (Version.objects.filter(dish__code=code, created_by__isnull=False).exists()
                or Log.objects.filter(action="warehouse.dish", after__code=code, actor__isnull=False).exists())

    live_rows = Row.objects.filter(version__superseded_at__isnull=True).select_related("item", "koob", "sub",
                                                                                       "version__dish")
    before = {}                    # version id → rows before (for the log)

    def remember(v):
        if v.pk not in before:
            before[v.pk] = (v, _snap(Row.objects.filter(version=v).select_related("sub", "koob").order_by("sort_order", "id")))

    # 1. skewer → grams (every live row of a kg item)
    for r in live_rows.filter(unit="skewer", item__isnull=False):
        remember(r.version)
        r.was_skewers, r.qty, r.unit = r.qty, grams(r.qty, r.item), "gram"
        r.save(update_fields=["was_skewers", "qty", "unit"])

    # 2. the koobideh dishes
    sizes = {s.code: s for s in Size.objects.all()}
    targets = {}
    for scode, dcode in SIZE_DISH.items():
        size = sizes.get(scode)
        if size is None:
            continue
        d = Dish.objects.filter(code=dcode).first() or Dish.objects.create(code=dcode)
        if not d.secret:
            d.secret = True
            d.save(update_fields=["secret"])
        targets[size.pk] = d
        if edited(dcode):
            continue                                  # the owner saved this dish himself: left as it is
        live = list(Version.objects.filter(dish=d, superseded_at__isnull=True))
        rows = list(Row.objects.filter(version__in=live))
        untouched = (len(live) <= 1 and all(v.effective_from is None and not v.no_stock for v in live)
                     and all(r.koob_id == size.pk and r.qty == 1 for r in rows) and len(rows) <= 1)
        if not untouched:
            continue
        for v in live:
            v.superseded_at = now
            v.save(update_fields=["superseded_at"])
        for kv in KVersion.objects.filter(size=size, superseded_at__isnull=True).order_by("effective_from", "id"):
            v = Version.objects.create(dish=d, effective_from=kv.effective_from, created_by=kv.created_by)
            for n, k in enumerate(KRow.objects.filter(version=kv).select_related("item").order_by("sort_order", "id")):
                if k.unit == "skewer":
                    Row.objects.create(version=v, item=k.item, unit="gram", qty=grams(k.qty, k.item),
                                       was_skewers=k.qty, sort_order=n)
                else:
                    Row.objects.create(version=v, item=k.item, unit="gram" if k.unit == "gram" else "piece",
                                       qty=k.qty, sort_order=n)
        Log.objects.create(action="warehouse.dish", object_type="Dish", object_id=str(d.pk), summary="کوبیده تغییر کرد",
                           after={"code": dcode, "from": NOTE, "dish": "تغییر کرد"})

    # 3. «سیخ کوبیده» rows → the koobideh dish, same count, in place (not in a dish the owner saved himself)
    for r in Row.objects.filter(version__superseded_at__isnull=True, koob__isnull=False).select_related("version__dish"):
        code = r.version.dish.code
        target = targets.get(r.koob_id)
        if target is None or target.code == code or edited(code):
            continue
        remember(r.version)
        r.koob, r.sub, r.unit = None, target, "portion"
        r.save(update_fields=["koob", "sub", "unit"])

    secret_codes = set(SIZE_DISH.values()) | set(Dish.objects.filter(secret=True).values_list("code", flat=True))
    for v, old in before.values():
        if v.dish.code in secret_codes:          # decided from the database / codes, never a stale object
            Log.objects.create(action="warehouse.dish", object_type="DishVersion", object_id=str(v.pk),
                               summary="کوبیده تغییر کرد", after={"code": v.dish.code, "from": NOTE, "dish": "تغییر کرد"})
            continue
        new = _snap(Row.objects.filter(version=v).select_related("sub", "koob").order_by("sort_order", "id"))
        Log.objects.create(action="warehouse.dish", object_type="DishVersion", object_id=str(v.pk), summary=NOTE,
                           before={"rows": old}, after={"code": v.dish.code, "from": NOTE, "rows": new})
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):

    dependencies = [
        ("warehouse", "0013_t099_dish_units"),
        ("core", "0008_t090_deleted_record"),
    ]

    operations = [migrations.RunPython(convert, migrations.RunPython.noop)]
