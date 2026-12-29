# T-105 (owner, D-122) part B — DATA ONLY (the schema is in 0015; PostgreSQL rule, AGENTS.md §4).
# Defines the dry goods, disposables, detergents, drinks and charcoal the owner listed, so he does not type them.
# * Groups: an existing group with the same name (ignoring spaces, half-spaces, ي/ی ك/ک) or one of the keywords is used;
#   only when none fits a group is created. «سردخانه» / «افزودنی‌ها» are never used.
# * Items: matched by the same normalized name in ANY group. An existing item gets NO duplicate and nothing it has is
#   overwritten: only an EMPTY package name / content / grams / note is filled (its unit, group and prices stay).
# * NO price (no version), no stock, no purchase, no debt. «؟» = left empty and the item marked «نیاز به تکمیل» (`todo`).
# * Safe to run twice: a second run finds every group and item and fills nothing.
# The numbers below are only starting values given by the owner (package contents, grams per liter of oil).
import re

from django.db import migrations

PIECE, KG, LITER = "piece", "kg", "liter"
UNSURE = "اندازهٔ بسته قطعی نیست؛ تأیید کنید."
UNKNOWN = "اندازهٔ بسته معلوم نیست؛ بنویسید."
NO_PACK = "بستهٔ خرید معلوم نیست؛ بنویسید."

# code, name, keywords that mean the same group
GROUPS = [
    ("packaging", "ظروف و بسته‌بندی", ("ظروف", "بسته بندی", "یکبار مصرف", "یک بار مصرف")),
    ("food", "مواد غذایی", ("مواد غذایی", "خواربار")),
    ("rice", "برنج", ("برنج",)),
    ("detergent", "شوینده و بهداشتی", ("شوینده", "بهداشتی")),
    ("drinks", "نوشیدنی و ماست", ("نوشیدنی", "نوشابه")),
    ("charcoal", "زغال", ("زغال", "ذغال", "سوخت")),
]

# group code, name, unit, package name, content (None = «؟»), todo note, grams per unit
ITEMS = [
    *[("packaging", f"ظرف {n}", PIECE, "کارتون", 500, "", None) for n in ("۱۰۵", "۲۳۰", "۲۴۰", "۱۱۸", "۱۱۴")],
    ("packaging", "دیس", PIECE, "بسته", 30, "", None),
    ("packaging", "قاشق", PIECE, "کارتون", 2000, UNSURE, None),
    ("packaging", "چنگال", PIECE, "کارتون", 2000, UNSURE, None),
    ("packaging", "پک VIP", PIECE, "بسته", None, UNKNOWN + " (مقوای تخت که جعبه می‌شود؛ در برگه‌ها «پک»)", None),
    ("packaging", "ظرف ریحان", PIECE, "کارتون", 500, "", None),
    ("packaging", "ظرف زیتون", PIECE, "کارتون", 2000, UNSURE, None),
    ("packaging", "ظرف ماست خیار", PIECE, "کارتون", 2000, UNSURE, None),
    ("packaging", "ظرف سوپ", PIECE, "بسته", 100, UNSURE, None),
    ("packaging", "ظرف خورشتی", PIECE, "بسته", 100, UNSURE, None),
    ("packaging", "آملون ۱ کیلویی", PIECE, "بسته", 100, UNSURE, None),
    ("packaging", "لیوان", PIECE, "کارتون", None, UNKNOWN, None),
    ("packaging", "سفره", PIECE, "کارتون", None, UNKNOWN, None),
    ("packaging", "نایلکس کوچک", KG, "گونی", 25, "", None),
    ("packaging", "نایلکس متوسط", KG, "گونی", 25, "", None),
    ("packaging", "نایلکس بزرگ", KG, "گونی", 25, "", None),
    ("packaging", "فویل", KG, "کارتون", 30, "", None),            # 20 to 50; one roll is called 1 kg
    ("packaging", "وکیوم بزرگ", KG, "کارتون", 5, "", None),       # sometimes 3
    ("packaging", "وکیوم کوچک", KG, "کارتون", 5, "", None),
    ("food", "روغن مایع", LITER, "بطری", None, "اندازهٔ بطری معلوم نیست (۱ یا ۳ لیتر)؛ بنویسید.", 920),
    ("food", "روغن سرخ", LITER, "بطری", None, "اندازهٔ بطری معلوم نیست (۱ یا ۳ لیتر)؛ بنویسید.", 920),
    ("food", "روغن جامد", KG, "حلب", 4, "", None),
    ("food", "رب", KG, "حلب", 9, "", None),                       # called «۱۰ کیلویی», really 9 kg
    ("food", "ماست همزده پرچرب", KG, "سطل", 2, "", None),          # sometimes 10
    ("food", "سس مایونز", KG, "سطل", 8, UNSURE, None),
    *[("food", n, KG, "", None, "", None) for n in (
        "سماق", "فلفل سیاه", "فلفل قرمز", "پودر سیر", "لوبیا قرمز", "لوبیا چیتی", "لپه", "عدس", "زرشک", "نمک تک‌نفره",
        "نمک فله", "چاشنی مجاز", "زعفران", "پیاز", "پیاز پوست‌کنده", "زیتون", "ماست موسیر")],
    ("food", "سرکه", PIECE, "کارتون", 4, "", None),
    ("food", "آبلیمو", PIECE, "کارتون", 4, "", None),
    ("food", "چاشنی زعفران", PIECE, "کارتون", None, UNKNOWN, None),
    ("rice", "برنج", KG, "", None, "", None),
    ("detergent", "مایع ظرفشویی", LITER, "", None, NO_PACK, None),
    ("detergent", "پودر ماشین", KG, "", None, "", None),
    ("detergent", "پودر دستی", KG, "", None, "", None),
    ("detergent", "کیسه زباله", KG, "", None, "", None),
    ("detergent", "دستکش لاتکس", PIECE, "بسته", 100, "", None),
    ("detergent", "دستکش پلاستیکی", PIECE, "بسته", 100, "", None),
    ("drinks", "نوشابه بطری", PIECE, "باکس", 24, "", None),
    ("drinks", "نوشابه خانواده", PIECE, "باکس", 6, "", None),
    ("drinks", "آب معدنی کوچک", PIECE, "باکس", 24, "", None),
    ("drinks", "آب معدنی بزرگ", PIECE, "باکس", 6, "", None),
    *[("drinks", n, PIECE, "", None, NO_PACK, None) for n in ("دوغ محلی", "ماست کوزه‌ای", "ماست بورانی بادمجان",
                                                             "ماست بورانی اسفناج")],
    ("charcoal", "زغال", KG, "", None, "", None),
]

_FA = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def norm(text):
    """Names without the differences of spaces, half-spaces, ي/ی ك/ک, ۀ/ه, marks and Persian / Latin digits."""
    s = str(text or "").replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه").replace("ة", "ه").translate(_FA)
    return re.sub(r"[\s​-‏‪-‮⁦-⁩﻿ـً-ْ]+", "", s).lower()


def run(apps, schema_editor):
    from django.conf import settings
    if getattr(settings, "WAREHOUSE_LOAD_T105", True):        # off only for the test database (settings)
        load(apps, schema_editor)


def load(apps, schema_editor):
    Group = apps.get_model("warehouse", "ItemGroup")
    Item = apps.get_model("warehouse", "Item")
    Log = apps.get_model("core", "AuditLog")
    groups = {}
    existing = [g for g in Group.objects.exclude(code__in=("cold", "additive"))]
    order = (Group.objects.order_by("-sort_order").values_list("sort_order", flat=True).first() or 0)
    for code, name, words in GROUPS:
        g = next((x for x in existing if norm(x.name) == norm(name) or x.code == code), None)
        g = g or next((x for x in existing if any(norm(w) in norm(x.name) for w in words)), None)
        if g is None:
            order += 10
            g = Group.objects.create(code=code, name=name, sort_order=order)
            Log.objects.create(action="warehouse.group.create", object_type="warehouse.itemgroup", object_id=str(g.pk),
                               summary=f"T-105: گروه «{name}» ساخته شد", after={"code": code, "name": name})
            existing.append(g)
        groups[code] = g
    by_name = {norm(i.name): i for i in Item.objects.all()}
    last = Item.objects.order_by("-sort_order").values_list("sort_order", flat=True).first() or 0
    for code, name, unit, pack, content, todo, grams in ITEMS:
        it = by_name.get(norm(name))
        if it is not None:                         # never a duplicate, never overwrite what the owner typed
            changed = []
            if not it.pack_name and pack and it.buy_unit == it.unit and it.group_id not in ("cold", "additive"):
                it.pack_name = pack
                changed.append("pack_name")
                if it.pack_content is None and content is not None:
                    it.pack_content = content
                    changed.append("pack_content")
            if it.grams_per_unit is None and grams is not None and it.unit == unit:
                it.grams_per_unit = grams
                changed.append("grams_per_unit")
            if not it.todo and todo and "pack_name" in changed:
                it.todo = todo
                changed.append("todo")
            if changed:
                it.save(update_fields=changed)
                Log.objects.create(action="warehouse.item.update", object_type="warehouse.item", object_id=str(it.pk),
                                   summary=f"T-105: «{it.name}» — فقط خانه‌های خالی پر شد ({', '.join(changed)})",
                                   after={f: str(getattr(it, f)) for f in changed})
            continue
        last += 10
        n = Item.objects.count() + 1
        key = f"item-{n}"
        while Item.objects.filter(key=key).exists():
            n += 1
            key = f"item-{n}"
        it = Item.objects.create(key=key, name=name, unit=unit, buy_unit=unit, group_id=groups[code].code,
                                 pack_name=pack, pack_content=content, grams_per_unit=grams, todo=todo,
                                 sort_order=last, is_active=True)
        Log.objects.create(action="warehouse.item.create", object_type="warehouse.item", object_id=str(it.pk),
                           summary=f"T-105: کالای «{name}» (گروه {groups[code].name}) تعریف شد — بدون قیمت",
                           after={"name": name, "unit": unit, "group": groups[code].code, "pack_name": pack,
                                  "pack_content": None if content is None else str(content)})
        by_name[norm(name)] = it


class Migration(migrations.Migration):
    dependencies = [
        ("warehouse", "0015_t105_packages"),
        ("core", "0008_t090_deleted_record"),
    ]

    operations = [migrations.RunPython(run, migrations.RunPython.noop)]
