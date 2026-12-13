from django import forms

from apps.core import jalali
from apps.core.fields import AmountField, JalaliDateField

_TXT = {"autocomplete": "off"}
_LTR = {"autocomplete": "off", "dir": "ltr", "inputmode": "numeric"}


class EmployeeForm(forms.Form):
    """Every field is required (T-011). Formats and the national-ID check are validated in services."""
    first_name = forms.CharField(label="نام", max_length=60, widget=forms.TextInput(attrs=_TXT))
    last_name = forms.CharField(label="نام خانوادگی", max_length=80, widget=forms.TextInput(attrs=_TXT))
    national_id = forms.CharField(label="کد ملی (۱۰ رقم)", max_length=20, widget=forms.TextInput(attrs=_LTR))
    phone = forms.CharField(label="تلفن همراه", max_length=20, widget=forms.TextInput(attrs={**_LTR, "inputmode": "tel"}))
    relative_phone = forms.CharField(label="تلفن یکی از بستگان", max_length=20,
                                     widget=forms.TextInput(attrs={**_LTR, "inputmode": "tel"}))
    address = forms.CharField(label="نشانی", max_length=300, widget=forms.Textarea(attrs={"rows": 2, **_TXT}))
    card_number = forms.CharField(label="شماره کارت بانکی (۱۶ رقم)", max_length=30, widget=forms.TextInput(attrs=_LTR))
    sheba = forms.CharField(label="شماره شبا (IR + ۲۴ رقم)", max_length=40,
                            widget=forms.TextInput(attrs={"autocomplete": "off", "dir": "ltr"}))
    hire_date = JalaliDateField(label="تاریخ شروع به کار")
    monthly_salary = AmountField(label="حقوق ماهانه (ریال)", allow_zero=False)


class DeactivateForm(forms.Form):
    day = JalaliDateField(label="تاریخ غیرفعال‌سازی")
    reason = forms.CharField(label="دلیل", max_length=300, min_length=3, widget=forms.TextInput(attrs=_TXT))


class ResignForm(forms.Form):
    last_day = JalaliDateField(label="آخرین روز کار")
    reason = forms.CharField(label="دلیل (اختیاری)", max_length=300, required=False, widget=forms.TextInput(attrs=_TXT))


class ReactivateForm(forms.Form):
    start_date = JalaliDateField(label="تاریخ شروع دوباره‌ی کار")
    reason = forms.CharField(label="توضیحات (اختیاری)", max_length=300, required=False, widget=forms.TextInput(attrs=_TXT))


class DaysField(forms.IntegerField):
    """Day counts: Persian or Latin digits, styled text input with a numeric keypad (large tap target on phones)."""

    def __init__(self, **kw):
        kw.setdefault("min_value", 0)
        kw.setdefault("max_value", 31)
        kw.setdefault("widget", forms.TextInput(attrs={"inputmode": "numeric", "dir": "ltr", "autocomplete": "off"}))
        super().__init__(**kw)

    def to_python(self, value):
        return super().to_python(jalali.to_ascii_digits(value or "").strip())


class AttendanceForm(forms.Form):
    off_days = DaysField(label="روز off استفاده‌شده (باید ۲ روز باشد)")
    leave_days = DaysField(label="مرخصی اختیاری استفاده‌شده (سقف ۲ روز)")
    absence_days = DaysField(label="غیبت بدون مجوز (روز)")
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=300, required=False, widget=forms.TextInput(attrs=_TXT))
