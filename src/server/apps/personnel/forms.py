from django import forms

from apps.core import jalali
from apps.core.fields import AmountField, JalaliDateField
from .models import Employee

_TXT = {"autocomplete": "off"}
_LTR = {"autocomplete": "off", "dir": "ltr", "inputmode": "numeric"}


class EmployeeForm(forms.Form):
    """«ایرانی»: every field required (T-011). «اتباع» (T-011b): only name, hire date and salary required; the rest
    optional. Requirements, formats and the national-ID check are validated in services (THE ONE rule); fields that
    only one nationality uses carry `data-nat` so app.js can hide the other ones (the server ignores them anyway)."""
    first_name = forms.CharField(label="نام", max_length=60, widget=forms.TextInput(attrs=_TXT))
    last_name = forms.CharField(label="نام خانوادگی", max_length=80, widget=forms.TextInput(attrs=_TXT))
    nationality = forms.ChoiceField(label="تابعیت", choices=Employee.Nationality.choices,
                                    initial=Employee.Nationality.IRANIAN, widget=forms.RadioSelect)
    national_id = forms.CharField(label="کد ملی (۱۰ رقم)", max_length=20, required=False,
                                  widget=forms.TextInput(attrs={**_LTR, "data-nat": "iranian"}))
    doc_type = forms.ChoiceField(label="نوع مدرک (اختیاری)", required=False,
                                 choices=[("", "— انتخاب نشده —"), *Employee.DocType.choices],
                                 widget=forms.Select(attrs={"data-nat": "foreign"}))
    doc_number = forms.CharField(label="شماره مدرک (اختیاری)", max_length=40, required=False,
                                 widget=forms.TextInput(attrs={"autocomplete": "off", "dir": "ltr", "data-nat": "foreign"}))
    country = forms.CharField(label="کشور (اختیاری)", max_length=60, required=False,
                              widget=forms.TextInput(attrs={**_TXT, "data-nat": "foreign"}))
    phone = forms.CharField(label="تلفن همراه", max_length=20, required=False,
                            widget=forms.TextInput(attrs={**_LTR, "inputmode": "tel"}))
    relative_phone = forms.CharField(label="تلفن یکی از بستگان", max_length=20, required=False,
                                     widget=forms.TextInput(attrs={**_LTR, "inputmode": "tel"}))
    address = forms.CharField(label="نشانی", max_length=300, required=False,
                              widget=forms.Textarea(attrs={"rows": 2, **_TXT}))
    card_number = forms.CharField(label="شماره کارت بانکی (۱۶ رقم)", max_length=30, required=False,
                                  widget=forms.TextInput(attrs=_LTR))
    sheba = forms.CharField(label="شماره شبا (IR + ۲۴ رقم)", max_length=40, required=False,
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
