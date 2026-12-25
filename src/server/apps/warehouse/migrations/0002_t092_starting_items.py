"""T-092 (owner, D-108): the 12 items of the T-091 preview with ONLY the starting data the owner gave (pack sizes and
price type). Every price, yield, additives cost, overhead share and screw stays EMPTY: the owner enters them himself.
The first version of each item is «از ابتدا» (effective_date empty). Everything stays editable on «کالاها و قیمت‌ها»."""
from decimal import Decimal

from django.db import migrations

D, F = "daily", "fixed"
# key, name, unit, pack_kg, pack_pieces, piece_kg, price type
ITEMS = [
    ("breast-marinated", "سینهٔ مرینیت‌شده", "kg", "10", None, None, D),
    ("breast-plain", "سینهٔ ساده", "kg", "1.3", None, None, D),
    ("thigh-boneless", "ران بی‌استخوان", "kg", "10", None, None, D),
    ("chicken-bone", "مرغ با استخوان", "piece", None, 15, "0.8", D),
    ("chicken-zereshk", "مرغ زرشک‌پلو", "piece", None, None, None, D),
    ("loin", "راسته", "kg", "3", None, None, F),
    ("wing", "بال", "kg", "3", None, None, D),
    ("shoulder", "کتف", "kg", "3", None, None, D),
    ("stew-meat", "گوشت خورشتی", "kg", "1.8", None, None, F),
    ("fish", "ماهی", "piece", None, 4, None, F),
    ("veal", "گوشت گوساله", "kg", "6", None, None, F),
    ("lamb", "گوشت گوسفندی", "kg", "6", None, None, F),
]


def create(apps, schema_editor):
    Item = apps.get_model("warehouse", "Item")
    ItemVersion = apps.get_model("warehouse", "ItemVersion")
    for n, (key, name, unit, pack_kg, pack_pieces, piece_kg, ptype) in enumerate(ITEMS, start=1):
        if Item.objects.filter(key=key).exists():
            continue
        it = Item.objects.create(key=key, name=name, unit=unit, sort_order=n * 10)
        ItemVersion.objects.create(item=it, effective_date=None, price_type=ptype,
                                   pack_kg=Decimal(pack_kg) if pack_kg else None, pack_pieces=pack_pieces,
                                   piece_kg=Decimal(piece_kg) if piece_kg else None,
                                   note="دادهٔ شروع (T-092)؛ قیمت‌ها را مالک وارد می‌کند")


def remove(apps, schema_editor):
    Item = apps.get_model("warehouse", "Item")
    ItemVersion = apps.get_model("warehouse", "ItemVersion")
    keys = [k for k, *_ in ITEMS]
    ItemVersion.objects.filter(item__key__in=keys).delete()
    Item.objects.filter(key__in=keys).delete()


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_t092_items")]
    operations = [migrations.RunPython(create, remove)]
