"""T-095 (owner) part D — interchangeable items («کالاهای جایگزین»). OWNER ONLY: staff never see a group or a share.
Imported at the end of warehouse.models.

* SwapGroup: several items that replace each other. The use of the group TOTAL is fixed (the dish analysis); the split
  between the items is only an estimate from the owner's usual share. Shortage / surplus is judged on the group total.
* SwapMember: one item in one group (an item is in at most one group), with the owner's usual share in percent.
* BackWaste: a branch's «پشت‌چرخی» — only kg, on the day it is thrown away. The owner links this kind to ONE group
  (SwapGroup.takes_back_waste); its kg then lowers that group's total one to one. Until linked it is stored and lowers
  nothing; a later link counts back (every record is read again)."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from .models import Item, StockVoidable

USER = settings.AUTH_USER_MODEL


class SwapGroup(models.Model):
    name = models.CharField("نام گروه", max_length=100)
    is_active = models.BooleanField("فعال", default=True)
    takes_back_waste = models.BooleanField("پشت‌چرخی از این گروه کم می‌شود", default=False)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["takes_back_waste"], condition=Q(takes_back_waste=True),
                                               name="wh_swap_one_back_waste_group")]

    def __str__(self):
        return self.name

    def snapshot(self):
        return {"name": self.name, "is_active": self.is_active, "takes_back_waste": self.takes_back_waste,
                "members": [[m.item_id, None if m.share is None else str(m.share)]
                            for m in self.members.all() if m.active]}


class SwapMember(models.Model):
    group = models.ForeignKey(SwapGroup, on_delete=models.PROTECT, related_name="members")
    item = models.OneToOneField(Item, on_delete=models.PROTECT, related_name="swap")
    share = models.DecimalField("سهم معمول (درصد)", max_digits=6, decimal_places=2, null=True, blank=True)
    # finance review: a member taken out of its group is never deleted — it is switched off (history in the audit log)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["group", "id"]
        constraints = [models.CheckConstraint(name="wh_swap_share_range",
                                              condition=Q(share__isnull=True) | (Q(share__gte=0) & Q(share__lte=100)))]


class BackWaste(StockVoidable):
    """«پشت‌چرخی» of a branch: kg thrown away on `day`. No item, no money."""
    location = models.ForeignKey("core.Location", on_delete=models.PROTECT, related_name="+")
    day = models.DateField("تاریخ", db_index=True)
    kg = models.DecimalField("کیلو", max_digits=10, decimal_places=3)
    client_token = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-day", "-id"]
        constraints = [models.CheckConstraint(name="wh_backwaste_kg_positive", condition=Q(kg__gt=0))]

    def snapshot(self):
        return {"location": self.location_id, "day": self.day.isoformat(), "kg": str(self.kg), "is_void": self.is_void,
                "void_reason": self.void_reason}
