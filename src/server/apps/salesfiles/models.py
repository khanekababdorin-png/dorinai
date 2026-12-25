"""T-093c part D (owner, D-111): the sales files of Sepidz, in their OWN tables.

They have NO effect on stock, cash, cards or any account: no other app reads them (only the page «تحلیل فروش», and later
the warehouse stage 3). Nothing here is ever added to the sales of the cash report.

* SalesDraft ... a file that was read but not confirmed yet (date not confirmed); removed when confirmed or dropped
* SalesFile .... a confirmed file of one branch: ONE night or ONE Jalali month. At most one live file per branch and
                 period; the same night again replaces the old one (kept, `replaced_by`), a wrong one is voided
* SalesRow ..... the rows of a confirmed file, exactly as read (rial)"""
import os
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import Location


def sales_path(instance, filename):
    """Under MEDIA_ROOT/sales/ (outside public access and git). Written once, never changed: the nightly backup copies
    only new files from this folder (scripts/server/dorin-backup.sh)."""
    d = instance.period_start
    return f"sales/{instance.location.code}/{d:%Y/%m}/{uuid.uuid4().hex}{os.path.splitext(filename)[1].lower()}"


def draft_path(instance, filename):
    return f"sales-draft/{uuid.uuid4().hex}{os.path.splitext(filename)[1].lower()}"


class Layout(models.TextChoices):
    INVOICE = "invoice", "لیست اقلام فاکتور ها"
    ITEMS = "items", "لیست کالاها"


class Kind(models.TextChoices):
    DAY = "day", "یک شب"
    MONTH = "month", "یک ماه کامل"


class ReadResult(models.Model):
    """The short check after reading."""
    original_name = models.CharField("نام فایل", max_length=255)
    size = models.PositiveIntegerField("حجم (بایت)")
    layout = models.CharField("چیدمان", max_length=8, choices=Layout.choices)
    row_count = models.PositiveIntegerField("تعداد ردیف")
    invoice_count = models.PositiveIntegerField("تعداد فاکتور", null=True, blank=True)     # None: «لیست کالاها» has none
    total = models.BigIntegerField("جمع کل (ریال)")
    sha256 = models.CharField("اثر فایل", max_length=64, blank=True, db_index=True)       # the same file for two nights → a warning
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        abstract = True


class SalesDraft(ReadResult):
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    file = models.FileField(upload_to=draft_path, max_length=255)

    class Meta:
        ordering = ["id"]


class SalesFile(ReadResult):
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="sales_files")
    file = models.FileField(upload_to=sales_path, max_length=255)
    kind = models.CharField("دوره", max_length=5, choices=Kind.choices)
    period_start = models.DateField("شب یا اول ماه")            # MONTH: the first day of the Jalali month
    is_live = models.BooleanField(default=True)                  # False = replaced or voided (never counted)
    replaced_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="replaced")
    void_reason = models.CharField("دلیل ابطال", max_length=300, blank=True)
    voided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-period_start", "-id"]
        constraints = [models.UniqueConstraint(fields=["location", "kind", "period_start"], condition=Q(is_live=True),
                                               name="one_live_sales_file_per_period")]

    def snapshot(self):
        return {"location": self.location.code, "kind": self.kind, "period_start": str(self.period_start),
                "layout": self.layout, "rows": self.row_count, "invoices": self.invoice_count, "total": self.total,
                "original_name": self.original_name, "is_live": self.is_live, "replaced_by": self.replaced_by_id,
                "void_reason": self.void_reason}


class SalesRow(models.Model):
    """One row of a file. Items are matched by `code`, never by name. `is_free` = a zero-price row (staff meals): kept,
    always shown separately. The same item may have several rows with different prices."""
    file = models.ForeignKey(SalesFile, on_delete=models.PROTECT, related_name="rows")
    line = models.PositiveIntegerField("ردیف در فایل")
    code = models.CharField("کد کالا", max_length=40)
    name = models.CharField("عنوان", max_length=200)
    group = models.CharField("گروه", max_length=200, blank=True)
    invoice_no = models.CharField("شماره فاکتور", max_length=40, blank=True)
    daily_no = models.CharField("شماره روزانه", max_length=40, blank=True)
    note = models.CharField("مخلفات/توضیحات", max_length=500, blank=True)
    unit_price = models.BigIntegerField("قیمت واحد")
    quantity = models.DecimalField("تعداد", max_digits=14, decimal_places=3)
    amount = models.BigIntegerField("جمع کالا")
    discount = models.BigIntegerField("تخفیف")
    service = models.BigIntegerField("سرویس")
    tax = models.BigIntegerField("مالیات")
    club_credit = models.BigIntegerField("اعتبار مصرفی باشگاه", default=0)
    total = models.BigIntegerField("جمع کل")
    is_free = models.BooleanField(default=False)

    class Meta:
        ordering = ["file", "line"]
        indexes = [models.Index(fields=["file", "code"])]
