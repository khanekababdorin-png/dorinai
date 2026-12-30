"""
Branch personnel (T-011, owner decision 1405/09/23).

- Employee: one person working in ONE branch. «ایرانی»: every field is required; «اتباع» (T-011b): only name, hire
  date and salary are required (validated in services/forms). Never deleted:
  «غیرفعال‌سازی» keeps the row with its date and reason. Create / edit / deactivate are audited.
- Attendance: one row per employee per Jalali month (off days used, optional leave used, unexcused absence days).
- Advances («مساعده {نام}») and salary settlements («تسویه حقوق {نام}») are ordinary branch expenses linked by
  `branch.Expense.employee` / `employee_kind`; they keep the normal source deduction and owner review.
- The monthly salary is CALCULATED for display only (services.month_salary); nothing is posted.
"""
from django.db import models
from django.db.models import Q

from apps.branch.models import USER
from apps.core.models import Location


class Half(models.TextChoices):
    """T-047 (owner): which half of a date. A START in the «بعدازظهر» (second half) or an END in the «صبح» (first
    half) makes that date count 0.5 day in all pay math; start «صبح» / end «بعدازظهر» = the whole day."""
    AM = "am", "صبح"
    PM = "pm", "بعدازظهر"


def half_date_label(day, half):
    """«بعدازظهر ۵ دی ۱۴۰۵» / «صبح ۱۲ دی ۱۴۰۵» (T-047 wording)."""
    from apps.core import jalali
    return f"{Half(half).label} {jalali.format_date(day)}" if day else ""


# (Superseded 1405/09/27 (2026-12-18), T-058 / D-070: the owner's job-role list `JobRole` of T-057 is removed; the job
# role is free text with a dated history, `RoleChange` below.)


class Employee(models.Model):
    class Nationality(models.TextChoices):
        IRANIAN = "iranian", "ایرانی"
        FOREIGN = "foreign", "اتباع"

    class DocType(models.TextChoices):
        AMAYESH = "amayesh", "کارت آمایش"
        PASSPORT = "passport", "گذرنامه"
        FARAGIR = "faragir", "کد فراگیر"
        OTHER = "other", "سایر"

    class MaritalStatus(models.TextChoices):          # T-073 (D-092)
        SINGLE = "single", "مجرد"
        MARRIED = "married", "متأهل"

    class Insurance(models.TextChoices):              # T-073 (D-092)
        YES = "yes", "دارد"
        NO = "no", "ندارد"

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="employees")
    first_name = models.CharField("نام", max_length=60)
    last_name = models.CharField("نام خانوادگی", max_length=80)
    # T-011b (owner 1405/09/23): «ایرانی» = every field required (checked in services); «اتباع» = only name, hire date
    # and salary required, the rest optional (blank = not entered). Existing rows were migrated as «ایرانی».
    nationality = models.CharField("تابعیت", max_length=10, choices=Nationality.choices, default=Nationality.IRANIAN)
    national_id = models.CharField("کد ملی", max_length=10, blank=True)
    doc_type = models.CharField("نوع مدرک", max_length=10, choices=DocType.choices, blank=True)
    doc_number = models.CharField("شماره مدرک", max_length=30, blank=True)
    country = models.CharField("کشور", max_length=60, blank=True)
    address = models.CharField("نشانی", max_length=300, blank=True)
    relative_phone = models.CharField("تلفن یکی از بستگان", max_length=11, blank=True)
    phone = models.CharField("تلفن همراه", max_length=11, blank=True)
    card_number = models.CharField("شماره کارت بانکی", max_length=16, blank=True)
    sheba = models.CharField("شماره شبا", max_length=26, blank=True)
    # T-049 (owner pilot relaxation, D-058): hire date and salary may be left empty (= «اطلاعات ناقص»; pay is not computed)
    hire_date = models.DateField("تاریخ شروع به کار", null=True, blank=True)
    hire_half = models.CharField("نیمه‌ی روز شروع", max_length=2, choices=Half.choices, default=Half.AM)   # T-047
    monthly_salary = models.BigIntegerField("حقوق ماهانه (ریال)", null=True, blank=True)
    is_active = models.BooleanField("فعال", default=True, db_index=True)
    deactivated_on = models.DateField("تاریخ غیرفعال‌سازی", null=True, blank=True)
    deactivation_reason = models.CharField("دلیل غیرفعال‌سازی", max_length=300, blank=True)
    deactivated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)
    # T-073 (owner, D-092): information only, never used in pay math. Empty = «ثبت نشده» (old rows until edited).
    marital_status = models.CharField("وضعیت تأهل", max_length=10, choices=MaritalStatus.choices, blank=True)
    insurance = models.CharField("بیمه", max_length=4, choices=Insurance.choices, blank=True)
    # T-067 (owner): the person's documents folder under MEDIA_ROOT/پرسنل/ — set at the first upload, renamed with
    # the person (documents.py). Empty = no documents yet.
    doc_folder = models.CharField("پوشه‌ی مدارک", max_length=150, blank=True)

    class Meta:
        ordering = ["-is_active", "last_name", "first_name", "id"]
        constraints = [models.CheckConstraint(name="employee_salary_positive_or_empty",
                                              condition=Q(monthly_salary__isnull=True) | Q(monthly_salary__gt=0))]

    def __str__(self):
        return self.full_name

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def is_foreign(self):
        return self.nationality == self.Nationality.FOREIGN

    FOREIGN_OPTIONAL = (("doc_type", "نوع مدرک"), ("doc_number", "شماره مدرک"), ("country", "کشور"),
                        ("phone", "تلفن همراه"), ("relative_phone", "تلفن بستگان"), ("address", "نشانی"),
                        ("card_number", "شماره کارت"), ("sheba", "شماره شبا"))
    # T-049 (D-058): for «ایرانی» only name + national ID are required; these may be empty too
    IRANIAN_OPTIONAL = (("phone", "تلفن همراه"), ("relative_phone", "تلفن بستگان"), ("address", "نشانی"),
                        ("card_number", "شماره کارت"), ("sheba", "شماره شبا"))
    PAY_FIELDS = (("hire_date", "تاریخ شروع به کار"), ("monthly_salary", "حقوق ماهانه"))

    @property
    def missing_info(self):
        """T-011b / T-049: fields not yet entered (soft «اطلاعات ناقص» badge only; saving is never blocked)."""
        fields = (self.FOREIGN_OPTIONAL if self.is_foreign else self.IRANIAN_OPTIONAL) + self.PAY_FIELDS
        return [label for k, label in fields if getattr(self, k) in (None, "")]

    # (Superseded 1405/10/09 (2026-12-30), T-106 / D-124: the property `pay_missing` read the current salary for every
    # month; what a MONTH lacks = personnel.services.month_pay_missing (MonthSalary.pay_missing).)

    @property
    def is_central(self):
        """T-049 (D-058): central-kitchen staff (paid from the cards of a branch with Location.pays_central_staff)."""
        return self.location.kind == Location.Kind.KITCHEN

    @property
    def payee_label(self):
        """«نام» / «نام (مرکزی)» — how a payee is listed on a branch's «پرسنل» forms."""
        return f"{self.full_name} (مرکزی)" if self.is_central else self.full_name

    @property
    def hire_label(self):
        return half_date_label(self.hire_date, self.hire_half)

    def snapshot(self):
        return {"first_name": self.first_name, "last_name": self.last_name, "nationality": self.nationality,
                "national_id": self.national_id, "doc_type": self.doc_type, "doc_number": self.doc_number,
                "country": self.country,
                "address": self.address, "relative_phone": self.relative_phone, "phone": self.phone,
                "card_number": self.card_number, "sheba": self.sheba, "hire_date": self.hire_date.isoformat() if self.hire_date else None, "hire_half": self.hire_half,
                "monthly_salary": self.monthly_salary, "is_active": self.is_active,
                "deactivated_on": self.deactivated_on.isoformat() if self.deactivated_on else None,
                "deactivation_reason": self.deactivation_reason,
                "marital_status": self.marital_status, "insurance": self.insurance}


class EmploymentPeriod(models.Model):
    """T-011a (owner 1405/09/23): one period of employment. Reactivation = a NEW period; earlier periods are never
    overwritten. Pay is computed only for days inside a period. end_date = last working day (inclusive)."""

    class EndKind(models.TextChoices):
        RESIGN = "resign", "ترک کار"
        DEACTIVATE = "deactivate", "غیرفعال‌سازی (اصلاح اشتباه)"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="periods")
    start_date = models.DateField("تاریخ شروع")
    end_date = models.DateField("آخرین روز کار", null=True, blank=True)
    # T-047 (owner): start «بعدازظهر» / end «صبح» = that date counts 0.5 day. Existing rows = whole days.
    start_half = models.CharField("نیمه‌ی روز شروع", max_length=2, choices=Half.choices, default=Half.AM)
    end_half = models.CharField("نیمه‌ی روز آخر", max_length=2, choices=Half.choices, default=Half.PM)
    end_kind = models.CharField("نوع پایان", max_length=16, choices=EndKind.choices, blank=True)
    end_reason = models.CharField("دلیل", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")  # null = migration
    created_at = models.DateTimeField(auto_now_add=True)
    ended_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["start_date", "id"]

    @property
    def start_label(self):
        return half_date_label(self.start_date, self.start_half)

    @property
    def end_label(self):
        return half_date_label(self.end_date, self.end_half)

    def snapshot(self):
        return {"employee": self.employee_id, "start_date": self.start_date.isoformat(), "start_half": self.start_half,
                "end_date": self.end_date.isoformat() if self.end_date else None, "end_half": self.end_half,
                "end_kind": self.end_kind, "end_reason": self.end_reason}


class Attendance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="attendance")
    jyear = models.PositiveSmallIntegerField("سال شمسی")
    jmonth = models.PositiveSmallIntegerField("ماه شمسی")
    # T-042 (owner, D-051): half days — off / leave in steps of 0.5 (a half day counts as 0.5 day everywhere).
    off_days = models.DecimalField("روز آف استفاده‌شده", max_digits=4, decimal_places=1)
    leave_days = models.DecimalField("مرخصی استفاده‌شده", max_digits=4, decimal_places=1)
    absence_days = models.PositiveSmallIntegerField("غیبت بدون مجوز (روز)")
    note = models.CharField("توضیحات", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-jyear", "-jmonth"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "jyear", "jmonth"], name="uniq_attendance_month"),
            models.CheckConstraint(name="attendance_month_valid", condition=Q(jmonth__gte=1, jmonth__lte=12)),
        ]

    def snapshot(self):
        return {"employee": self.employee_id, "month": f"{self.jyear}/{self.jmonth:02d}", "off_days": str(self.off_days),
                "leave_days": str(self.leave_days), "absence_days": self.absence_days, "note": self.note}


class AttendanceDay(models.Model):
    """T-051 (owner, D-061) + T-052 (D-062): one off, leave or absence DAY of a person (half day allowed). The monthly off / leave used by the
    pay math are DERIVED from these rows (services.month_off_leave); salary rules unchanged. Never deleted: «حذف» in
    the form = void (kept, audited). At most one live row per person per date. Older months entered as counts only
    (Attendance.off_days / leave_days) stay unchanged."""

    class Kind(models.TextChoices):
        OFF = "off", "آف"
        LEAVE = "leave", "مرخصی"
        ABSENCE = "absence", "غیبت"          # T-052 (owner, D-062): unexcused absence per date too

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="attendance_days")
    day = models.DateField("تاریخ")
    kind = models.CharField("نوع", max_length=8, choices=Kind.choices)
    is_half = models.BooleanField("نیم‌روز", default=False)
    note = models.CharField("توضیحات", max_length=300, blank=True)
    rule_override = models.BooleanField("تأیید مالک برخلاف قاعده‌ی آف", default=False)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)
    is_void = models.BooleanField("حذف‌شده", default=False)
    voided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["day", "id"]
        constraints = [models.UniqueConstraint(fields=["employee", "day"], condition=Q(is_void=False),
                                               name="uniq_live_attendance_day")]

    @property
    def amount(self):
        from decimal import Decimal
        return Decimal("0.5") if self.is_half else Decimal(1)

    def snapshot(self):
        return {"employee": self.employee_id, "day": self.day.isoformat(), "kind": self.kind, "is_half": self.is_half,
                "note": self.note, "rule_override": self.rule_override, "is_void": self.is_void}


class SalaryAdjustment(models.Model):
    """T-057 (owner): one «پاداش» (bonus), «جریمه» (penalty) or «اضافه‌کاری» (overtime) of a person for ONE salary
    month. Display-only pay math (services.month_salary): bonus and overtime ADD to the month's payable, penalty
    SUBTRACTS (D-068). Bonus / penalty: amount + required description + date + salary month. Overtime (D-069): only for
    dates when the person's role was «صندوقدار» (T-058, D-070: RoleChange), one «نیم‌روز» per date, no typed amount — the amount is CALCULATED (not stored) as half a day's
    pay of its salary month (= the month of its date): ⌊(salary ÷ days of that Jalali month)⌋ ÷ 2 (D-057). Never deleted:
    «حذف» = void (kept, audited).
    T-073 (owner, D-092): a BONUS recorded by a manager / partner is «در انتظار تأیید مالک» and is NOT counted until the
    owner approves it; the owner's own bonus is approved at once; a rejected bonus stays (shown, never counted, not
    editable). Penalty / overtime are always «approved» (status unused). Rows before T-073 = approved (migration)."""

    class Approval(models.TextChoices):
        APPROVED = "approved", "تأییدشده"
        PENDING = "pending", "در انتظار تأیید مالک"
        REJECTED = "rejected", "رد شده"

    class Kind(models.TextChoices):
        BONUS = "bonus", "پاداش"
        PENALTY = "penalty", "جریمه"
        OVERTIME = "overtime", "اضافه‌کاری"     # T-074 (D-093): a cashier's shift = 1 day from 1405/10/01, 0.5 before

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="adjustments")
    kind = models.CharField("نوع", max_length=10, choices=Kind.choices)
    day = models.DateField("تاریخ")
    salary_jyear = models.PositiveSmallIntegerField("سال ماه حقوق")
    salary_jmonth = models.PositiveSmallIntegerField("ماه حقوق")
    amount = models.BigIntegerField("مبلغ (ریال)", null=True, blank=True)     # None for overtime (calculated)
    description = models.CharField("توضیحات", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)
    is_void = models.BooleanField("حذف‌شده", default=False)
    voided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)
    approval = models.CharField("وضعیت تأیید", max_length=10, choices=Approval.choices, default=Approval.APPROVED,
                                db_index=True)
    decided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decided_at = models.DateTimeField("زمان تأیید / رد", null=True, blank=True)   # null = before T-073

    class Meta:
        ordering = ["day", "id"]
        constraints = [
            models.CheckConstraint(name="adjustment_month_valid", condition=Q(salary_jmonth__gte=1, salary_jmonth__lte=12)),
            models.CheckConstraint(name="adjustment_amount_by_kind",
                                   condition=(Q(kind="overtime", amount__isnull=True) |
                                              (Q(kind__in=["bonus", "penalty"]) & Q(amount__gt=0)))),
            models.UniqueConstraint(fields=["employee", "day"], condition=Q(kind="overtime", is_void=False),
                                    name="uniq_live_overtime_day"),
        ]

    @property
    def salary_month_label(self):
        from apps.core import jalali
        return f"{jalali.MONTHS[self.salary_jmonth - 1]} {jalali.to_fa_digits(self.salary_jyear)}"

    def snapshot(self):
        return {"employee": self.employee_id, "kind": self.kind, "day": self.day.isoformat(),
                "salary_month": f"{self.salary_jyear}/{self.salary_jmonth:02d}", "amount": self.amount,
                "description": self.description, "is_void": self.is_void, "approval": self.approval}

    @property
    def counts(self):
        """T-073 (D-092): counted in the pay math = live and approved (a pending / rejected bonus is not)."""
        return not self.is_void and self.approval == self.Approval.APPROVED


class RoleChange(models.Model):
    """T-058 (owner, D-070): the person's job role = free text typed by the manager (suggestions from roles already used),
    with a dated HISTORY: each row = the role FROM `from_date` until the next row. The role on a date = the latest row
    with from_date ≤ that date (services.role_on). «اضافه‌کاری» only on dates whose role is «صندوقدار» (normalized match).
    Never deleted; a change on the same date corrects that row (audited)."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="role_changes")
    title = models.CharField("نقش شغلی", max_length=60)
    from_date = models.DateField("از تاریخ")
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")  # null = migration
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["from_date", "id"]
        constraints = [models.UniqueConstraint(fields=["employee", "from_date"], name="uniq_role_change_date")]

    def snapshot(self):
        return {"employee": self.employee_id, "title": self.title, "from_date": self.from_date.isoformat()}


class EmployeeDocument(models.Model):
    """T-067 (owner, D-087): a scanned document / photo of a person (کارت ملی، کارت شناسایی، شناسنامه، عکس).

    - Stored on DORIN's own server under MEDIA_ROOT/پرسنل/<نام کامل>/<نوع مدرک>.jpg (readable names, so the owner can
      find a person's folder in the backup); never in Git, never public — downloads go through an access-checked view.
    - Never deleted: a wrong upload is voided with a reason (the file stays). Upload and void are audited."""

    class Kind(models.TextChoices):
        NATIONAL_CARD = "national_card", "کارت ملی"
        ID_CARD = "id_card", "کارت شناسایی"
        BIRTH_CERT = "birth_cert", "شناسنامه"
        PHOTO = "photo", "عکس پرسنلی"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="documents")
    kind = models.CharField("نوع مدرک", max_length=20, choices=Kind.choices)
    file = models.FileField(max_length=255)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField("حجم (بایت)")
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField("زمان بارگذاری", auto_now_add=True)
    is_void = models.BooleanField("باطل‌شده", default=False, db_index=True)
    voided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    voided_at = models.DateTimeField(null=True, blank=True)
    void_reason = models.CharField("دلیل ابطال", max_length=300, blank=True)

    class Meta:
        ordering = ["kind", "-created_at", "-id"]

    @property
    def file_name(self):
        return self.file.name.rsplit("/", 1)[-1]

    @property
    def is_image(self):
        return self.content_type.startswith("image/") and self.content_type != "image/heic"

    def snapshot(self):
        return {"employee": self.employee_id, "kind": self.kind, "file": self.file.name, "size": self.size,
                "is_void": self.is_void, "void_reason": self.void_reason}


class EmployeeOpening(models.Model):
    """T-089 (owner, D-105) «شروع از این موجودی» for ONE employee — owner only, versioned like the other openings
    (finance.SourceOpening, parties.CounterpartyOpening, central.CentralOpening): a correction adds a new row and the
    old one is superseded; nothing is deleted. The amount is the balance at the START of `start_date` and it CONTAINS
    every salary month before the month of `start_date` (e.g. the unpaid Azar salary) — those months are not
    calculated again (personnel.services.month_salary marks them `inside_opening`), so nothing is counted twice.
    Payments dated from `start_date` on count on top of it (services.employee_balance)."""

    class Direction(models.TextChoices):
        WE_OWE = "we_owe", "دُرین به کارمند بدهکار است (طلب کارمند)"
        EMPLOYEE_OWES = "employee_owes", "کارمند به دُرین بدهکار است (بیش‌پرداخت)"
        SETTLED = "settled", "تسویه (صفر)"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="openings")
    direction = models.CharField("وضعیت", max_length=16, choices=Direction.choices)
    amount = models.BigIntegerField("مبلغ (ریال)")
    start_date = models.DateField("تاریخ شروع")
    note = models.CharField("توضیحات", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_at = models.DateTimeField(null=True, blank=True, db_index=True)
    superseded_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.CheckConstraint(name="employee_opening_not_negative", condition=Q(amount__gte=0))]

    @property
    def signed_amount(self):
        """+ = DORIN owes the employee, − = the employee owes DORIN."""
        return -self.amount if self.direction == self.Direction.EMPLOYEE_OWES else self.amount

    def snapshot(self):
        return {"employee": self.employee_id, "direction": self.direction, "amount": self.amount,
                "start_date": self.start_date.isoformat(), "note": self.note,
                "superseded_at": self.superseded_at.isoformat() if self.superseded_at else None}


class SalaryRate(models.Model):
    """T-106 (owner, D-124): the monthly salary HISTORY of one person. A salary changed on any day of a Jalali month
    counts from the 1st of that month and for every later month; earlier months never change.

    from_month = the 1st (Gregorian date) of a Jalali month; NULL = «از ابتدا» (before any dated row). amount NULL =
    «ثبت نشده» from that month on (pay not computed, never zero). THE ONE reader = services.salary_for; THE ONE writer of a
    normal change = services.set_salary (the owner's confirmed correction of earlier months =
    services.correct_salary_history). Employee.monthly_salary is only a copy of the latest row. Never deleted."""

    class Source(models.TextChoices):
        MIGRATION = "migration", "انتقال حقوق ذخیره‌شده (به‌روزرسانی T-106)"
        ENTRY = "entry", "ثبت حقوق"
        CORRECTION = "correction", "اصلاح حقوق ماه‌های قبل (تأیید مالک)"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="salary_rates")
    from_month = models.DateField("از ماه", null=True, blank=True)
    amount = models.BigIntegerField("حقوق ماهانه (ریال)", null=True, blank=True)
    source = models.CharField("منبع", max_length=12, choices=Source.choices, default=Source.ENTRY)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")  # null = migration
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["employee_id", "from_month", "id"]
        constraints = [
            models.CheckConstraint(name="salary_rate_positive_or_empty",
                                   condition=Q(amount__isnull=True) | Q(amount__gt=0)),
            # NULLs are never equal (PostgreSQL), so the «از ابتدا» row needs its own conditional unique constraint
            models.UniqueConstraint(fields=["employee", "from_month"], condition=Q(from_month__isnull=False),
                                    name="uniq_salary_rate_month"),
            models.UniqueConstraint(fields=["employee"], condition=Q(from_month__isnull=True),
                                    name="uniq_salary_rate_start"),
        ]

    @property
    def month_label(self):
        from apps.core import jalali
        if self.from_month is None:
            return "از ابتدا"
        jy, jm, _ = jalali.to_jalali(self.from_month)
        return f"از {jalali.MONTHS[jm - 1]} {jalali.to_fa_digits(jy)}"

    def snapshot(self):
        return {"employee": self.employee_id, "from_month": self.from_month.isoformat() if self.from_month else None,
                "amount": self.amount, "source": self.source}


class SalaryReview(models.Model):
    """T-106 (owner, D-124): the owner's decision on «اصلاح حقوق ماه‌های قبل» for ONE person — «همین مبلغ درست است»
    (the history rows were written) or «این تغییر اصلاح اشتباه بود؛ ماه‌های قبل همین بماند» (nothing written).
    `fingerprint` = the log entries decided on; the person comes back only when a NEW difference appears. A record of
    a decision only: no pay calculation reads it."""

    class Choice(models.TextChoices):
        APPLY = "apply", "همین مبلغ درست است"
        KEEP = "keep", "این تغییر اصلاح اشتباه بود؛ ماه‌های قبل همین بماند"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="salary_reviews")
    choice = models.CharField("تصمیم", max_length=8, choices=Choice.choices)
    fingerprint = models.TextField("سوابق بررسی‌شده", blank=True)
    rows = models.JSONField("ردیف‌های تأییدشده", null=True, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def snapshot(self):
        return {"employee": self.employee_id, "choice": self.choice, "fingerprint": self.fingerprint, "rows": self.rows}
