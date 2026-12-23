"""T-085 (owner): the monthly sales-growth contest — the owner's own inputs only. DISPLAY ONLY: nothing here touches a
balance, a card, cash or a debt; no figure of the app is changed. Records are never deleted (superseded / voided)."""
from django.conf import settings
from django.db import models

from apps.core.models import Location

USER = settings.AUTH_USER_MODEL
PRIZE_DEFAULT = 1_000_000_000        # 100 million toman, in rial (display only)


class ContestPeriod(models.Model):
    """One contest period. The months first_jy/first_jm … (contest month − 1) are each contest month's «own past».
    Contest months start at start_jy/start_jm. Only one period is open (ended_at empty); a new one ends the old one."""
    first_jy = models.PositiveSmallIntegerField("سال اولین ماه پایه")
    first_jm = models.PositiveSmallIntegerField("اولین ماه پایه")
    start_jy = models.PositiveSmallIntegerField("سال اولین ماه مسابقه")
    start_jm = models.PositiveSmallIntegerField("اولین ماه مسابقه")
    prize = models.BigIntegerField("جایزه‌ی ماه (ریال، فقط نمایش)", default=PRIZE_DEFAULT)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def snapshot(self):
        return {"first": f"{self.first_jy}/{self.first_jm}", "start": f"{self.start_jy}/{self.start_jm}",
                "prize": self.prize, "ended_at": self.ended_at.isoformat() if self.ended_at else None}


class ContestMonthSales(models.Model):
    """The owner's total sales of one branch for one earlier month (rial). It wins over the app's own data for that
    month. A change supersedes the row (history kept) and is written to the AuditLog."""
    period = models.ForeignKey(ContestPeriod, on_delete=models.PROTECT, related_name="month_sales")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    jy = models.PositiveSmallIntegerField()
    jm = models.PositiveSmallIntegerField()
    amount = models.BigIntegerField("فروش کل ماه (ریال)")
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["period", "location", "jy", "jm"],
                                               condition=models.Q(superseded_at__isnull=True),
                                               name="uniq_live_contest_month_sales")]


class ContestAnnouncement(models.Model):
    """«اعلام نتیجه» of one contest month by the owner: the final figures as they were at that moment (so the formal
    result shown to everyone does not move later). A mistaken one is voided with a reason, never deleted."""
    period = models.ForeignKey(ContestPeriod, on_delete=models.PROTECT, related_name="announcements")
    jy = models.PositiveSmallIntegerField()
    jm = models.PositiveSmallIntegerField()
    result = models.JSONField("نتیجه")      # {"rows": [{"location_id", "name", "growth", "avg", "base"}], "winners": [id]}
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    is_void = models.BooleanField(default=False)
    void_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["period", "jy", "jm"], condition=models.Q(is_void=False),
                                               name="uniq_live_contest_announcement")]
