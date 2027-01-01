"""T-110 part F (owner, D-130): «کیسه و ظرف هر فاکتور» — OWNER ONLY, one table for all branches. Imported at the end of
warehouse.models. Read by warehouse.packs; never edited: a change is a new version, like «آنالیز غذاها»."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from .models import Item

USER = settings.AUTH_USER_MODEL


class PackVersion(models.Model):
    """One of the three parts from `effective_from` (null = from the start)."""
    class Part(models.TextChoices):
        BAG = "bag", "کیسهٔ هر فاکتور"
        BOX = "box", "ظرف بر اساس تعداد سیخ"
        DISH = "dish", "سیخ هر کباب فله"

    part = models.CharField(max_length=4, choices=Part.choices)
    effective_from = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["part", "effective_from", "id"]


class PackRow(models.Model):
    """bag: item + qty a receipt. box: «از چند سیخ» – «تا چند سیخ» + item + qty. dish: code + qty = skewers of one portion.
    `qty` of an item is in pieces, for an item in kg / liter in grams."""
    version = models.ForeignKey(PackVersion, on_delete=models.PROTECT, related_name="rows")
    item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    first = models.PositiveIntegerField(null=True, blank=True)
    last = models.PositiveIntegerField(null=True, blank=True)
    code = models.CharField(max_length=40, blank=True)
    qty = models.DecimalField(max_digits=10, decimal_places=3)

    class Meta:
        ordering = ["version", "first", "id"]
        constraints = [models.CheckConstraint(name="warehouse_pack_qty_positive", condition=Q(qty__gt=0))]
