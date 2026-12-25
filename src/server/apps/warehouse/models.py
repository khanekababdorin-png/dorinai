"""T-092 (owner, D-108) — warehouse stage 1: items, prices, «شروع رسمی». No stock yet.

* Item            one good (name, unit kg / piece, active). Added, edited and deactivated by the owner (no code).
* ItemVersion     every change of the price data is a NEW version with an effective date (null = «از ابتدا»); a
                  version is never edited or deleted. An invoice line keeps the version it was priced with, so a new
                  version (or a new pack weight) never changes an old invoice (central.CentralInvoiceLine).
* WarehouseSetting one row: the owner-only switch «شروع رسمی» (off until the owner turns it on).

Every field of a version may be empty: an empty field never blocks saving, the item then simply has no computed price
(warehouse.pricing says which field is missing). No recipe, ingredient or real price is written in code, tests, docs or
logs: the owner enters every price himself.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

USER = settings.AUTH_USER_MODEL


class Item(models.Model):
    class Unit(models.TextChoices):
        KG = "kg", "کیلو"
        PIECE = "piece", "عدد"

    key = models.SlugField("کلید", max_length=40, unique=True)       # address of the item's preview pages
    name = models.CharField("نام کالا", max_length=100)
    unit = models.CharField("واحد", max_length=8, choices=Unit.choices, default=Unit.KG)
    is_active = models.BooleanField("فعال", default=True)
    sort_order = models.PositiveIntegerField("ترتیب", default=0)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-is_active", "sort_order", "id"]

    def __str__(self):
        return self.name

    @property
    def is_piece(self):
        return self.unit == self.Unit.PIECE

    def snapshot(self):
        return {"key": self.key, "name": self.name, "unit": self.unit, "is_active": self.is_active,
                "sort_order": self.sort_order}


class ItemVersion(models.Model):
    """The price data of one item from `effective_date` on. Never edited: a change = a new version."""

    class PriceType(models.TextChoices):
        FIXED = "fixed", "ثابت"
        DAILY = "daily", "روز"

    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="versions")
    effective_date = models.DateField("از تاریخ", null=True, blank=True, db_index=True)   # null = from the start
    price_type = models.CharField("نوع قیمت", max_length=8, choices=PriceType.choices, blank=True)
    purchase_price = models.BigIntegerField("قیمت خرید هر کیلو (ریال)", null=True, blank=True)
    yield_kg = models.DecimalField("کیلوی آماده از ۱۰۰ کیلو خرید", max_digits=8, decimal_places=3, null=True, blank=True)
    additives_cost = models.BigIntegerField("هزینهٔ افزودنی‌ها برای ۱۰۰ کیلو خرید (ریال)", null=True, blank=True)
    pack_kg = models.DecimalField("وزن هر بسته (کیلو)", max_digits=8, decimal_places=3, null=True, blank=True)
    pack_pieces = models.PositiveIntegerField("تعداد در هر بسته", null=True, blank=True)
    piece_kg = models.DecimalField("وزن معمول یک عدد (کیلو)", max_digits=8, decimal_places=3, null=True, blank=True)
    overhead = models.BigIntegerField("سهم هزینهٔ مرکزی هر کیلو آماده (ریال)", null=True, blank=True)
    screw_percent = models.DecimalField("پیچ تنظیم (درصد)", max_digits=6, decimal_places=2, null=True, blank=True)
    note = models.CharField("توضیح", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    PRICE_FIELDS = ("purchase_price", "yield_kg", "additives_cost", "overhead", "screw_percent")
    DATA_FIELDS = ("price_type", "purchase_price", "yield_kg", "additives_cost", "pack_kg", "pack_pieces", "piece_kg",
                   "overhead", "screw_percent")

    class Meta:
        ordering = ["item", "effective_date", "id"]
        constraints = [
            models.CheckConstraint(name="wh_version_yield_positive", condition=Q(yield_kg__isnull=True) | Q(yield_kg__gt=0)),
            models.CheckConstraint(name="wh_version_pack_kg_positive", condition=Q(pack_kg__isnull=True) | Q(pack_kg__gt=0)),
            models.CheckConstraint(name="wh_version_piece_kg_positive",
                                   condition=Q(piece_kg__isnull=True) | Q(piece_kg__gt=0)),
            models.CheckConstraint(name="wh_version_money_not_negative", condition=(
                (Q(purchase_price__isnull=True) | Q(purchase_price__gte=0)) &
                (Q(additives_cost__isnull=True) | Q(additives_cost__gte=0)) &
                (Q(overhead__isnull=True) | Q(overhead__gte=0)))),
            models.CheckConstraint(name="wh_version_screw_above_minus_100",
                                   condition=Q(screw_percent__isnull=True) | Q(screw_percent__gt=-100)),
        ]

    def snapshot(self):
        def v(x):
            return str(x) if x is not None and not isinstance(x, (int, str)) else x
        return {"item": self.item_id, "effective_date": self.effective_date.isoformat() if self.effective_date else None,
                **{f: v(getattr(self, f)) for f in self.DATA_FIELDS}, "note": self.note}


class WarehouseSetting(models.Model):
    """ONE row (pk=1): «شروع رسمی». Off: the central manager may type the final amount of an item invoice. On: nobody
    types an amount for an item invoice any more (also not the owner); mistakes are corrected only by item / packs."""
    official_start = models.BooleanField("شروع رسمی", default=False)
    changed_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    changed_at = models.DateTimeField(null=True, blank=True)

    def snapshot(self):
        return {"official_start": self.official_start}
