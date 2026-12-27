"""T-094 (owner) part B — «آنالیز غذاها» (OWNER ONLY). Imported at the end of warehouse.models."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from .models import Item

USER = settings.AUTH_USER_MODEL

# ------------------------------------------------------------------ T-094 (owner) part B: «آنالیز غذاها» — OWNER ONLY
# One table for all branches, matched by the dish CODE of the sales files. What one sold dish takes from the cold storage
# of the branch that sold it. Read by warehouse.use; written only by warehouse.dishes (owner). Nobody else ever sees it.

class Unit3(models.TextChoices):
    # T-099 (owner): a row is in «گرم» (kg item) or «عدد» (piece item, or a dish inside a dish) only. SKEWER stays
    # for the history and the old rows the T-099 migration could not convert; nothing new is saved with it.
    SKEWER = "skewer", "سیخ"
    PIECE = "piece", "عدد"
    GRAM = "gram", "گرم"
    PORTION = "portion", "عدد"          # T-095: a dish inside a dish (count or fraction of the inner dish)


class Dish(models.Model):
    """A dish of the sales files, by its code. A code that appears in a file but has no row here is «بدون آنالیز»."""
    code = models.CharField("کد غذا", max_length=40, unique=True)
    name = models.CharField("نام", max_length=200, blank=True)
    # T-095 (owner): the name the owner typed for the page (empty = the best name of the sales files); a dish added by
    # hand; a dish no longer sold is hidden from the list (its records stay, nothing is deleted).
    shown_name = models.CharField("نام نمایشی", max_length=200, blank=True)
    by_hand = models.BooleanField(default=False)
    hidden = models.BooleanField("دیگر فروخته نمی‌شود", default=False)
    # T-099 (owner): a koobideh dish (110 / 150 / 180 = codes 5 / 30 / 4). Same page and rows as any dish, but its rows
    # are CONFIDENTIAL: only the owner sees them, the log writes only «تغییر کرد».
    secret = models.BooleanField("محرمانه", default=False)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class DishVersion(models.Model):
    """The analysis of one dish from `effective_from` (null = from the start). Never edited: a change is a new version.
    «از امروز به بعد» = from today (an earlier version stays for the days before); «اصلاح از اول» = supersedes every
    version (the days since the last counts are read again). `no_stock` = «از سردخانه کم نمی‌کند»."""
    dish = models.ForeignKey(Dish, on_delete=models.PROTECT, related_name="versions")
    effective_from = models.DateField(null=True, blank=True)
    no_stock = models.BooleanField(default=False)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["dish", "effective_from", "id"]


class KoobidehSize(models.Model):
    """A size of the koobideh skewer (only its weight in the dish name, e.g. «۱۱۰ گرمی»). What one skewer takes is
    CONFIDENTIAL: KoobidehVersion / KoobidehRow, typed by the owner only."""
    code = models.SlugField(max_length=20, unique=True)
    name = models.CharField(max_length=60)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.name


class DishRow(models.Model):
    """One row of a dish version: an item (unit skewer / piece / gram of ready goods) or a number of koobideh skewers of
    one size (`koob`). `qty` null = not known yet (the dish then is incomplete for that item, never zero).
    T-095: or another dish (`sub`, unit «پرس», a count or a fraction) — read at the day of use, so a change of the inner
    dish changes every dish that contains it; loops are refused when saving (dishes.save_dish)."""
    version = models.ForeignKey(DishVersion, on_delete=models.PROTECT, related_name="rows")
    item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    koob = models.ForeignKey(KoobidehSize, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    sub = models.ForeignKey(Dish, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit = models.CharField(max_length=8, choices=Unit3.choices, default=Unit3.SKEWER)
    qty = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    # T-099 (owner): the skewer count the owner typed before «سیخ» was removed (kept, shown beside the row; never read)
    was_skewers = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["version", "sort_order", "id"]
        constraints = [
            models.CheckConstraint(name="wh_dishrow_one_kind",          # T-095: item, koobideh or a dish
                                   condition=(Q(item__isnull=False) & Q(koob__isnull=True) & Q(sub__isnull=True)) |
                                             (Q(item__isnull=True) & Q(koob__isnull=False) & Q(sub__isnull=True)) |
                                             (Q(item__isnull=True) & Q(koob__isnull=True) & Q(sub__isnull=False))),
            models.CheckConstraint(name="wh_dishrow_qty_positive", condition=Q(qty__isnull=True) | Q(qty__gt=0)),
        ]


class KoobidehVersion(models.Model):
    """CONFIDENTIAL (owner only): what ONE koobideh skewer of one size takes, from `effective_from` (null = from the
    start). The audit log writes only «تغییر کرد», never the content. Empty = koobideh is not deducted."""
    size = models.ForeignKey(KoobidehSize, on_delete=models.PROTECT, related_name="versions")
    effective_from = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["size", "effective_from", "id"]


class KoobidehRow(models.Model):
    version = models.ForeignKey(KoobidehVersion, on_delete=models.PROTECT, related_name="rows")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="+")
    unit = models.CharField(max_length=8, choices=Unit3.choices, default=Unit3.GRAM)
    qty = models.DecimalField(max_digits=10, decimal_places=3)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["version", "sort_order", "id"]
        constraints = [models.CheckConstraint(name="wh_koobrow_qty_positive", condition=Q(qty__gt=0))]
