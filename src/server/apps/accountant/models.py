"""T-110 part C (owner, D-130) — the accountant's own records: «بررسی شد» and «سؤال دارم». Neither ever writes to the
record it is about; no amount, balance, status or edit right reads them."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import Location

USER = settings.AUTH_USER_MODEL


class Check(models.Model):
    """«بررسی شد» of one branch, day and section, or of one central invoice. `figures` = the fingerprint of the figures at
    that moment, ONLY compared with today's figures (accountant.checks.changes); nothing calculates with it. A mark that
    is taken back or replaced stays, voided."""
    class Kind(models.TextChoices):
        CASH = "cash", "گزارش صندوق"
        CARDS = "cards", "کارت‌ها"
        EXPENSES = "expenses", "خرج‌کرد"
        INVOICE = "invoice", "فاکتور مرکزی"

    kind = models.CharField("بخش", max_length=8, choices=Kind.choices)
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    day = models.DateField("روز", db_index=True)
    invoice = models.ForeignKey("central.CentralInvoice", null=True, blank=True, on_delete=models.PROTECT, related_name="checks")
    figures = models.JSONField(default=dict)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    is_void = models.BooleanField(default=False, db_index=True)
    voided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-day", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["location", "day", "kind"], name="acct_check_one_live_day",
                                    condition=Q(is_void=False, invoice__isnull=True)),
            models.UniqueConstraint(fields=["invoice"], name="acct_check_one_live_invoice",
                                    condition=Q(is_void=False, invoice__isnull=False)),
            models.CheckConstraint(name="acct_check_invoice_kind",
                                   condition=Q(kind="invoice", invoice__isnull=False) | (~Q(kind="invoice") & Q(invoice__isnull=True)))]


class Question(models.Model):
    """«سؤال دارم»: a message of the accountant about one record (files.messaging keeps the texts and the answers). The
    state is read from the conversation (accountant.questions.state_of); only closing is written."""
    message = models.OneToOneField("files.Message", on_delete=models.PROTECT, related_name="question")
    target = models.CharField("درباره‌ی", max_length=12)           # accountant.questions.TARGETS
    object_id = models.PositiveBigIntegerField(null=True, blank=True)
    location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT, related_name="+")     # None = central
    day = models.DateField(null=True, blank=True)
    title = models.CharField("موضوع", max_length=200)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    closed_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-id"]
