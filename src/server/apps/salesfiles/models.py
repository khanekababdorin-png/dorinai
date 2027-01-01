"""T-093c part D (owner, D-111): the sales files of Sepidz, in their OWN tables.

They have NO effect on cards or any account and are never added to the sales of the cash report. The warehouse reads the
night quantities (T-094); T-107c (owner, D-128): the cash report reads the total of a counted night file as «کل فیش» when
nobody typed one (branch.cash.day_total, read live, never copied).
(Superseded 1405/10/10 (2026-12-31): «no other app reads them».)

* SalesDraft ... a file that was read but not confirmed yet (date not confirmed); removed when confirmed or dropped
* SalesFile .... a confirmed file of one branch: ONE night or ONE Jalali month. At most one live file per branch and
                 period; the same night again replaces the old one (kept, `replaced_by`), a wrong one is voided
* SalesRow ..... the rows of a confirmed file, exactly as read (rial)
* SalesUploadRefusal ... T-107c: the owner's small log of refused uploads (never content of a file)"""
import os
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core import jalali
from apps.core.models import Location


def period_stem(kind, start):
    """T-105 (owner, D-121): the Jalali sales date with Latin digits — «1405-10-02» (a month file «1405-08»)."""
    jy, jm, jd = jalali.to_jalali(start)
    return f"{jy:04d}-{jm:02d}" if kind == Kind.MONTH else f"{jy:04d}-{jm:02d}-{jd:02d}"


def sales_name(code, kind, start, n=1, ext=".xlsx"):
    """T-105 (owner, D-121; replaces the T-093f month folders): sales/<branch>/<Jalali date>.xlsx, e.g.
    sales/shahin/1405-10-02.xlsx, a month file sales/shahin/1405-08.xlsx. n > 1 = a second live file of the same branch
    and date (one waiting for the owner): «-2», «-3» … Only Latin letters, digits, «_» and «-» (safe on Linux, Windows
    and in the backup lists). The ONE place that moves files to these names: salesfiles.names."""
    return f"sales/{code}/{period_stem(kind, start)}{f'-{n}' if n > 1 else ''}{ext}"


def old_name(code, kind, start, pk, ext=".xlsx"):
    """T-105: a replaced or voided file never keeps the name of a live one: sales/<branch>/old/<date>_f<id>.xlsx."""
    return f"sales/{code}/old/{period_stem(kind, start)}_f{pk}{ext}"


def sales_path(instance, filename):
    """First save only: a temporary unique name under sales/<branch>/; salesfiles.names gives the final name in the same
    transaction (and puts it back if anything fails)."""
    return f"sales/{instance.location.code}/.new/{uuid.uuid4().hex}{os.path.splitext(filename)[1].lower() or '.xlsx'}"


def draft_path(instance, filename):
    return f"sales-draft/{uuid.uuid4().hex}{os.path.splitext(filename)[1].lower()}"


class Layout(models.TextChoices):
    INVOICE = "invoice", "لیست اقلام فاکتور ها"
    ITEMS = "items", "لیست کالاها"
    SHORT = "short", "کد، کالا، تعداد"          # T-094: no money at all — its amounts are «داده ثبت نشده», never 0


class DateSource(models.TextChoices):
    PERSON = "person", "انتخاب شخص (پیش از T-105)"
    AUTO = "auto", "پیدا شده توسط برنامه"
    OWNER = "owner", "تأیید مالک"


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
    # T-105 (owner, D-121): the app finds the sales date itself (salesfiles.dating); managers never enter it.
    held = models.BooleanField("منتظر تأیید مالک", default=False)    # doubtful date: kept, NO stock / analysis effect
    date_source = models.CharField("تاریخ از", max_length=8, choices=DateSource.choices, default=DateSource.PERSON)
    date_note = models.CharField("دلیل تاریخ", max_length=300, blank=True)       # why this date (owner only)
    suggest = models.JSONField("پیشنهاد برای مالک", default=dict, blank=True)    # {"day", "days": [[day, diff]]}
    summed = models.BooleanField(default=False, editable=False)      # T-110 part D5: its small sums are stored (salesfiles.sums)
    flag = models.CharField("ناهمخوانی بعدی", max_length=300, blank=True)       # a later contradiction (owner only)

    class Meta:
        ordering = ["-period_start", "-id"]
        constraints = [models.UniqueConstraint(fields=["location", "kind", "period_start"],
                                               condition=Q(is_live=True, held=False),
                                               name="one_counted_sales_file_per_period")]

    @property
    def counted(self):
        """Live and not waiting for the owner: only such a file lowers stock and enters «تحلیل فروش»."""
        return self.is_live and not self.held

    def snapshot(self):
        return {"location": self.location.code, "kind": self.kind, "period_start": str(self.period_start),
                "layout": self.layout, "rows": self.row_count, "invoices": self.invoice_count, "total": self.total,
                "original_name": self.original_name, "is_live": self.is_live, "replaced_by": self.replaced_by_id,
                "void_reason": self.void_reason, "held": self.held, "date_source": self.date_source,
                "file": self.file.name}


class SalesUploadRefusal(models.Model):
    """T-107c part 1 (owner, D-128): one refused upload of a sales file — who, when, name, size, the type its first bytes
    show, why, and the browser. NO content of the file. Shown to the owner only («فایل فروش»), last 30 days."""
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField("زمان", auto_now_add=True, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    file_name = models.CharField("نام فایل", max_length=255, blank=True)
    size = models.BigIntegerField("حجم (بایت)", null=True, blank=True)
    kind = models.CharField("نوع از بایت‌های اول", max_length=40, blank=True)
    code = models.CharField("کد دلیل", max_length=20)
    reason = models.CharField("دلیل", max_length=300)
    browser = models.CharField("مرورگر", max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]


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


class SalesItemSum(models.Model):
    """T-110 part D5: the SALES of one item at one price in one file (salesfiles.sums is the one writer; never edited)."""
    file = models.ForeignKey(SalesFile, on_delete=models.CASCADE, related_name="item_sums")
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=200)
    group = models.CharField(max_length=200, blank=True)
    unit_price = models.BigIntegerField()
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    total = models.BigIntegerField()


class SalesReceiptSum(models.Model):
    """T-110 part D5: one receipt that is a sale: its total, quantity and the codes in it («|105|300|»)."""
    file = models.ForeignKey(SalesFile, on_delete=models.CASCADE, related_name="receipt_sums")
    invoice_no = models.CharField(max_length=40)
    total = models.BigIntegerField()
    quantity = models.DecimalField(max_digits=16, decimal_places=3)
    codes = models.TextField()


# ------------------------------------------------------------------ T-110 part B (D-130): missing invoice numbers

class GapAnswer(models.Model):
    """What a missing invoice number of a night was. Never edited or deleted: a new answer voids the one before it.
    Which file it counts for is decided on every read (salesfiles.gaps.in_force)."""
    class What(models.TextChoices):
        WRONG = "wrong", "ثبت اشتباه بود"
        COOKED = "cooked", "پخته و برگشت خورد"

    file = models.ForeignKey(SalesFile, on_delete=models.PROTECT, related_name="gap_answers")
    day = models.DateField("شب", db_index=True)                # the night of the file when it was answered
    number = models.PositiveBigIntegerField("شماره فاکتور")
    what = models.CharField("جواب", max_length=8, choices=What.choices)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    is_void = models.BooleanField(default=False, db_index=True)
    voided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["day", "number", "id"]
        constraints = [models.UniqueConstraint(fields=["file", "number"], condition=models.Q(is_void=False),
                                               name="sales_gap_one_live_answer")]

    def snapshot(self):
        return {"file": self.file_id, "day": self.day.isoformat(), "number": self.number, "what": self.what,
                "dishes": [[d.code, str(d.qty)] for d in self.dishes.all()], "is_void": self.is_void}


class GapDish(models.Model):
    """A dish of a «پخته و برگشت خورد» number: only code and count; its goods are read through the dish analysis."""
    answer = models.ForeignKey(GapAnswer, on_delete=models.PROTECT, related_name="dishes")
    code = models.CharField("کد غذا", max_length=40)
    qty = models.DecimalField("تعداد", max_digits=8, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(name="sales_gap_qty_positive", condition=models.Q(qty__gt=0))]
