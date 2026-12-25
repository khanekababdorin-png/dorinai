"""
Independent account of every MAIN source of a branch (owner decision 1405/09/21). Main sources are
apps.branch.PaymentSource rows; «پوزهای X» (PersonAccount) are never part of this module.

    موجودی محاسباتی = موجودی افتتاحیه + Σ ورودی گزارش صندوق − Σ خرج‌کرد (هزینه‌ها) − Σ خروج‌ها
    (records dated from the opening's start date; earlier records are already inside the opening amount)

Amounts are integers in rial. Nothing is deleted or overwritten: openings and real balances keep every
earlier version (superseded), exits are voided with a reason, and every change is in the audit log.
"""
from django.db import models
from django.db.models import Q

from apps.branch.models import PaymentSource, VoidableModel, USER
from apps.core.models import Location


class VersionedModel(models.Model):
    """A value that is corrected by adding a new version; earlier versions are kept, marked superseded."""
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    note = models.CharField("توضیح / دلیل", max_length=300, blank=True)

    class Meta:
        abstract = True


class SourceOpening(VersionedModel):
    """Opening balance of a main source (owner only)."""
    source = models.ForeignKey(PaymentSource, on_delete=models.PROTECT, related_name="openings")
    amount = models.BigIntegerField("موجودی افتتاحیه (ریال)")
    start_date = models.DateField("تاریخ شروع")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.CheckConstraint(name="source_opening_not_negative", condition=Q(amount__gte=0))]

    def snapshot(self):
        return {"source": self.source.name, "amount": self.amount, "start_date": self.start_date.isoformat(), "note": self.note}


class SourceRealBalance(VersionedModel):
    """The real balance / amount actually deposited of a main source at the end of one day."""
    source = models.ForeignKey(PaymentSource, on_delete=models.PROTECT, related_name="real_balances")
    day = models.DateField("تاریخ", db_index=True)
    amount = models.BigIntegerField("موجودی واقعی (ریال)")

    class Meta:
        ordering = ["-day", "-created_at"]
        constraints = [
            models.CheckConstraint(name="source_real_not_negative", condition=Q(amount__gte=0)),
            # T-074 (owner, D-093): exactly ONE live value per source and day, enforced by the database (double click,
            # two users at once). A correction supersedes the old row first (finance.services.save_real_balance).
            models.UniqueConstraint(fields=["source", "day"], condition=Q(superseded_at__isnull=True),
                                    name="uniq_live_real_balance"),
        ]

    def snapshot(self):
        return {"source": self.source.name, "day": self.day.isoformat(), "amount": self.amount, "note": self.note}


class SourceExit(VoidableModel):
    """«خروج» from one main source. Deducted only from that source; never an operating expense."""

    class Title(models.TextChoices):
        A = "A", "خروج A"
        F = "F", "خروج F"
        M = "M", "خروج M"
        O = "O", "خروج O"
        H = "H", "خروج H"
        C = "C", "خروج مرکزی"   # T-010 (owner 1405/09/23): enabled for Fatemi only, by config (core/0005)

    # T-010a (owner 1405/09/23): titles that are a CENTRAL EXPENSE paid from the branch's source, NOT a partner
    # withdrawal. Still deducted from the source like every exit; left out of every «خروج شرکا» total; counted in
    # «حساب {branch} با مرکزی» as a payment on behalf of central (read by apps.central.services, never copied).
    # A flag of the TITLE; which branch may use it stays config (Location/PaymentSource.exit_titles).
    CENTRAL_EXPENSE_TITLES = frozenset({"C"})

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="source_exits")
    source = models.ForeignKey(PaymentSource, on_delete=models.PROTECT, related_name="exits")
    exit_date = models.DateField("تاریخ", db_index=True)
    title = models.CharField("عنوان خروج", max_length=1, choices=Title.choices)
    amount = models.BigIntegerField("مبلغ (ریال)")
    note = models.CharField("توضیحات", max_length=300, blank=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-exit_date", "-id"]
        constraints = [models.CheckConstraint(name="source_exit_amount_positive", condition=Q(amount__gt=0))]

    @property
    def is_central_expense(self):
        return self.title in self.CENTRAL_EXPENSE_TITLES

    def get_title_display(self):
        """T-093c (owner): today's display name of the letter, also for past days (apps.core.names)."""
        from apps.core.names import exit_label
        return exit_label(self.title)

    def snapshot(self):
        return {"source": self.source.name, "date": self.exit_date.isoformat(), "title": self.title,
                "amount": self.amount, "note": self.note, "is_void": self.is_void, "void_reason": self.void_reason}


class ExitName(models.Model):
    """T-093c (owner, D-111): the display name of one exit letter (A, F, M, O, H). Display only: records, access and
    calculations keep the letter. Empty = «خروج A» as before. Written by services.set_exit_names (owner, audited)."""
    letter = models.CharField("حرف", max_length=1, unique=True)
    name = models.CharField("نام نمایشی", max_length=30, blank=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)


class ExitReview(models.Model):
    """Owner review of a partner exit (owner decision 1405/09/22, T-005). A CONTROL layer only, modelled on the expense
    review (apps/branch/review.py): it never blocks, changes or removes an exit, and NO calculation reads it (balances,
    caps, partner_exits). One row per exit; exits recorded before this feature have no row («بدون بررسی»)."""

    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار تأیید مالک"
        APPROVED = "approved", "تأیید"
        REJECTED = "rejected", "عدم تأیید"
        NOT_REQUIRED = "not_required", "ثبت مالک (بدون نیاز به بررسی)"

    exit = models.OneToOneField(SourceExit, on_delete=models.PROTECT, related_name="review")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="exit_reviews")
    status = models.CharField("وضعیت بررسی", max_length=16, choices=Status.choices, db_index=True)
    decided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField("توضیح مالک", max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def snapshot(self):
        return {"exit_id": self.exit_id, "status": self.status, "note": self.note}
