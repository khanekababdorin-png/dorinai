"""
Branch personnel (T-011, owner decision 1405/09/23).

- Employee: one person working in ONE branch. Every field is required (validated in services/forms). Never deleted:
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


class Employee(models.Model):
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="employees")
    first_name = models.CharField("نام", max_length=60)
    last_name = models.CharField("نام خانوادگی", max_length=80)
    national_id = models.CharField("کد ملی", max_length=10)
    address = models.CharField("نشانی", max_length=300)
    relative_phone = models.CharField("تلفن یکی از بستگان", max_length=11)
    phone = models.CharField("تلفن همراه", max_length=11)
    card_number = models.CharField("شماره کارت بانکی", max_length=16)
    sheba = models.CharField("شماره شبا", max_length=26)
    hire_date = models.DateField("تاریخ شروع به کار")
    monthly_salary = models.BigIntegerField("حقوق ماهانه (ریال)")
    is_active = models.BooleanField("فعال", default=True, db_index=True)
    deactivated_on = models.DateField("تاریخ غیرفعال‌سازی", null=True, blank=True)
    deactivation_reason = models.CharField("دلیل غیرفعال‌سازی", max_length=300, blank=True)
    deactivated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-is_active", "last_name", "first_name", "id"]
        constraints = [models.CheckConstraint(name="employee_salary_positive", condition=Q(monthly_salary__gt=0))]

    def __str__(self):
        return self.full_name

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    def snapshot(self):
        return {"first_name": self.first_name, "last_name": self.last_name, "national_id": self.national_id,
                "address": self.address, "relative_phone": self.relative_phone, "phone": self.phone,
                "card_number": self.card_number, "sheba": self.sheba, "hire_date": self.hire_date.isoformat(),
                "monthly_salary": self.monthly_salary, "is_active": self.is_active,
                "deactivated_on": self.deactivated_on.isoformat() if self.deactivated_on else None,
                "deactivation_reason": self.deactivation_reason}


class EmploymentPeriod(models.Model):
    """T-011a (owner 1405/09/23): one period of employment. Reactivation = a NEW period; earlier periods are never
    overwritten. Pay is computed only for days inside a period. end_date = last working day (inclusive)."""

    class EndKind(models.TextChoices):
        RESIGN = "resign", "ترک کار"
        DEACTIVATE = "deactivate", "غیرفعال‌سازی (اصلاح اشتباه)"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="periods")
    start_date = models.DateField("تاریخ شروع")
    end_date = models.DateField("آخرین روز کار", null=True, blank=True)
    end_kind = models.CharField("نوع پایان", max_length=16, choices=EndKind.choices, blank=True)
    end_reason = models.CharField("دلیل", max_length=300, blank=True)
    created_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")  # null = migration
    created_at = models.DateTimeField(auto_now_add=True)
    ended_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["start_date", "id"]

    def snapshot(self):
        return {"employee": self.employee_id, "start_date": self.start_date.isoformat(),
                "end_date": self.end_date.isoformat() if self.end_date else None, "end_kind": self.end_kind,
                "end_reason": self.end_reason}


class Attendance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="attendance")
    jyear = models.PositiveSmallIntegerField("سال شمسی")
    jmonth = models.PositiveSmallIntegerField("ماه شمسی")
    off_days = models.PositiveSmallIntegerField("روز off استفاده‌شده")
    leave_days = models.PositiveSmallIntegerField("مرخصی اختیاری استفاده‌شده")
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
        return {"employee": self.employee_id, "month": f"{self.jyear}/{self.jmonth:02d}", "off_days": self.off_days,
                "leave_days": self.leave_days, "absence_days": self.absence_days, "note": self.note}
