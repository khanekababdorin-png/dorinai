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
    # T-107a part 3 (D-126): one form = one record (apps/core/once.py)
    client_token = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)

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


# ------------------------------------------------------------------ T-100 (owner): goods exits and the share balance

class GoodsExit(VoidableModel):
    """T-100 (owner): a partner takes GOODS instead of money. A, F, M take from CENTRAL (location = the central kitchen);
    O and H from THEIR OWN branch (location = that branch; which letters a branch has is config, Location.exit_titles).
    The goods leave that place's stock (warehouse.stock reads these records; a branch only while its stock is on). The
    value = the central-to-branch sale price of one unit on `exit_date`, stored with the record (unit_price / value);
    no price = both None, shown «بدون قیمت», never counted as zero. It never touches cash, a card, a branch ↔ central
    or a supplier balance: no money calculation reads this table except the partner-exit displays. Voided (owner
    «حذف» = restorable, or «ابطال» by its writer), never deleted; audited."""
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="goods_exits")
    title = models.CharField("شخص", max_length=1, choices=SourceExit.Title.choices)
    item = models.ForeignKey("warehouse.Item", on_delete=models.PROTECT, related_name="+")
    exit_date = models.DateField("تاریخ", db_index=True)
    unit = models.CharField("واحد", max_length=8)
    qty = models.DecimalField("مقدار", max_digits=12, decimal_places=3)
    unit_price = models.BigIntegerField("قیمت هر واحد (ریال)", null=True, blank=True)
    value = models.BigIntegerField("ارزش (ریال)", null=True, blank=True)
    note = models.CharField("توضیحات", max_length=300, blank=True)
    client_token = models.CharField(max_length=64, null=True, blank=True, unique=True, editable=False)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-exit_date", "-id"]
        constraints = [models.CheckConstraint(name="goods_exit_qty_positive", condition=Q(qty__gt=0))]

    @property
    def priced(self):
        return self.value is not None

    @property
    def qty_text(self):
        """«۲٫۵ کیلو» / «۳ عدد» (warehouse.stock.amount_text)."""
        from apps.warehouse.stock import amount_text
        return amount_text(self.qty, piece=self.unit == "piece")

    @property
    def place_label(self):
        return "مرکزی" if self.location.kind == Location.Kind.KITCHEN else f"شعبه {self.location.name}"

    def get_title_display(self):
        from apps.core.names import exit_label
        return exit_label(self.title)

    def snapshot(self):
        return {"location": self.location_id, "title": self.title, "item": self.item_id, "date": self.exit_date.isoformat(),
                "unit": self.unit, "qty": str(self.qty), "unit_price": self.unit_price, "value": self.value,
                "note": self.note, "is_void": self.is_void, "void_reason": self.void_reason}


class ShareGroup(models.Model):
    """T-100 (owner): one group of the share balance of exits (display only, no money moves). location None = every
    branch plus the goods taken from central (group 1: A, F, M); a branch = only that branch's exits and goods (Shahin:
    O ↔ Dorin, Fatemi: H ↔ Dorin). Created by data migration finance/0008; the sides' weights are owner settings."""
    code = models.SlugField(max_length=32, unique=True)
    name = models.CharField("نام", max_length=60)
    location = models.ForeignKey(Location, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.name


class ShareSide(models.Model):
    """One side of a group: one person (letters "A") or Dorin as ONE sum (letters "AFM", label «درین»). weight = its
    share (A 1, F 2, M 3; O 25, Dorin 75; H 15, Dorin 85). Only the owner changes a weight (finance.shares)."""
    group = models.ForeignKey(ShareGroup, on_delete=models.PROTECT, related_name="sides")
    letters = models.CharField("حرف‌ها", max_length=8)
    label = models.CharField("نام", max_length=30, blank=True)
    weight = models.PositiveIntegerField("سهم")
    sort_order = models.PositiveSmallIntegerField(default=0)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [models.CheckConstraint(name="share_side_weight_positive", condition=Q(weight__gt=0))]

    @property
    def is_dorin(self):
        return len(self.letters) > 1


class ShareOpening(models.Model):
    """T-100 (owner): the opening of one group — a start date and what each side had withdrawn BEFORE it (rial,
    {side pk: amount}). Exits count from the start date. A change adds a new version (the old one superseded); «برگشت»
    writes the previous version again (is_undo) or leaves none. Audited. Owner only (finance.shares)."""
    group = models.ForeignKey(ShareGroup, on_delete=models.PROTECT, related_name="openings")
    start_date = models.DateField("تاریخ شروع")
    amounts = models.JSONField("برداشت پیش از شروع", default=dict)
    note = models.CharField("توضیح", max_length=300, blank=True)
    previous = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    is_undo = models.BooleanField(default=False)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["group"], condition=Q(superseded_at__isnull=True),
                                               name="one_live_share_opening")]

    def amount_of(self, side):
        try:
            return int(self.amounts.get(str(side.pk), 0) or 0)
        except (TypeError, ValueError):
            return 0

    def snapshot(self):
        return {"group": self.group.code, "start_date": self.start_date.isoformat(), "amounts": self.amounts,
                "note": self.note, "is_undo": self.is_undo}
