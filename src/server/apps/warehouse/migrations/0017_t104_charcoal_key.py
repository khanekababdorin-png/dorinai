# T-104 part 3d (owner, D-123) — DATA ONLY, no schema change (PostgreSQL rule, AGENTS.md §4).
# The warehouse item «زغال» was linked to «مصرف ذغال» of the cash report by its NAME (warehouse.stock.charcoal_item_ids),
# so renaming the item broke the link. From now on the link is the item's fixed key «charcoal» (Item.key never changes
# after creation; renaming changes only the name). This migration gives that key to the ONE existing charcoal item:
# * an item that already has the key «charcoal»: nothing to do;
# * else the kilogram items named «زغال» / «ذغال» (spaces / half-spaces ignored): exactly one → it gets the key;
#   several → the one in the group «charcoal», else the lowest id (written in the edit log); none → nothing.
# * the key is also the item's page address: an old bookmark of that ONE item page stops working (the item list works).
# Nothing else changes: no stock, count, purchase, price or «مصرف ذغال» row is touched, no second record is made.
# Safe to run twice. Reverse: the key goes back to what it was (kept in the edit log line).
import re

from django.db import migrations

KEY = "charcoal"
NAMES = ("زغال", "ذغال")


def _norm(text):
    return re.sub(r"[\s‌‍]+", "", str(text or ""))


def forward(apps, schema_editor):
    Item = apps.get_model("warehouse", "Item")
    Log = apps.get_model("core", "AuditLog")
    if Item.objects.filter(key=KEY).exists():
        return
    cands = [i for i in Item.objects.filter(unit="kg").order_by("pk") if _norm(i.name) in NAMES]
    if not cands:
        return
    pick = next((i for i in cands if i.group_id == "charcoal"), cands[0])
    old = pick.key
    pick.key = KEY
    pick.save(update_fields=["key"])
    Log.objects.create(action="warehouse.item.update", object_type="Item", object_id=str(pick.pk),
                       summary=f"T-104: «{pick.name}» کلید ثابت «{KEY}» گرفت (پیوند با مصرف ذغال)"
                               + (f" — {len(cands)} کالای هم‌نام بود، این یکی انتخاب شد" if len(cands) > 1 else ""),
                       before={"key": old}, after={"key": KEY})


def backward(apps, schema_editor):
    Item = apps.get_model("warehouse", "Item")
    Log = apps.get_model("core", "AuditLog")
    it = Item.objects.filter(key=KEY).first()
    if it is None:
        return
    line = (Log.objects.filter(object_type="Item", object_id=str(it.pk), after={"key": KEY})
            .order_by("-id").first())
    old = (line.before or {}).get("key") if line else None
    if old and not Item.objects.filter(key=old).exists():
        it.key = old
        it.save(update_fields=["key"])


class Migration(migrations.Migration):
    dependencies = [
        ("warehouse", "0016_t105_load_items"),
        ("core", "0008_t090_deleted_record"),
    ]

    operations = [migrations.RunPython(forward, backward)]
