from django import forms

from apps.core import jalali
from apps.core.fields import AmountField, JalaliDateField
from .models import Employee, Half, JobRole

# T-047 (owner): half of a date as tap-to-select choice buttons (radio). Start: «بعدازظهر» = half day; end: «صبح».
START_HALF = (("am", "صبح (روز کامل)"), ("pm", "بعدازظهر (نیم‌روز)"))
END_HALF = (("am", "صبح (نیم‌روز)"), ("pm", "بعدازظهر (روز کامل)"))


def _half(label, choices, initial):
    """Not sent = the whole day (start «صبح» / end «بعدازظهر»)."""
    return forms.ChoiceField(label=label, choices=choices, initial=initial, required=False, widget=forms.RadioSelect)

_TXT = {"autocomplete": "off"}
_LTR = {"autocomplete": "off", "dir": "ltr", "inputmode": "numeric"}


class EmployeeForm(forms.Form):
    """T-049 (D-058): required = name (+ national ID for «ایرانی»); every other field optional (format checked when entered;
    supersedes T-011 / T-011b). Requirements, formats and the national-ID check are validated in services (THE ONE rule); fields that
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
    hire_date = JalaliDateField(label="تاریخ شروع به کار (اختیاری؛ بدون آن حقوق محاسبه نمی‌شود)", required=False)   # T-049
    hire_half = _half("شروع از", START_HALF, Half.AM)
    monthly_salary = AmountField(label="حقوق ماهانه (ریال) (اختیاری؛ بدون آن حقوق محاسبه نمی‌شود)", allow_zero=False, required=False)
    # T-057 (owner, D-068): job role from the owner's editable list (active roles + the person's current one)
    role = forms.ModelChoiceField(label="نقش شغلی (اختیاری)", queryset=JobRole.objects.none(), required=False,
                                  empty_label="— انتخاب نشده —", widget=forms.Select(attrs={"data-no-choice": ""}))

    def __init__(self, *args, current_role=None, **kwargs):
        from django.db.models import Q
        super().__init__(*args, **kwargs)
        q = Q(is_active=True) | (Q(pk=current_role.pk) if current_role else Q(pk__in=[]))
        self.fields["role"].queryset = JobRole.objects.filter(q).order_by("sort_order", "name")


class RoleForm(forms.Form):
    """T-057 (owner, D-068): one job role of the editable list."""
    name = forms.CharField(label="نام نقش", max_length=60, widget=forms.TextInput(attrs=_TXT))
    sort_order = forms.IntegerField(label="ترتیب", min_value=0, max_value=999, required=False,
                                    widget=forms.TextInput(attrs=_LTR))
    is_active = forms.BooleanField(label="فعال", required=False, initial=True)


class DeactivateForm(forms.Form):
    day = JalaliDateField(label="تاریخ غیرفعال‌سازی")
    reason = forms.CharField(label="دلیل", max_length=300, min_length=3, widget=forms.TextInput(attrs=_TXT))


class ResignForm(forms.Form):
    last_day = JalaliDateField(label="آخرین روز کار")
    last_half = _half("تا", END_HALF, Half.PM)
    reason = forms.CharField(label="دلیل (اختیاری)", max_length=300, required=False, widget=forms.TextInput(attrs=_TXT))


class ReactivateForm(forms.Form):
    start_date = JalaliDateField(label="تاریخ شروع دوباره‌ی کار")
    start_half = _half("شروع از", START_HALF, Half.AM)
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


class HalfDaysField(forms.DecimalField):
    """T-042 (owner, D-051): off / leave days in half-day steps (۰٫۵); Persian digits and «٫» or «/» accepted."""

    def __init__(self, **kw):
        kw.setdefault("min_value", 0)
        kw.setdefault("max_value", 31)
        kw.setdefault("decimal_places", 1)
        kw.setdefault("max_digits", 4)
        kw.setdefault("initial", 0)
        kw.setdefault("widget", forms.TextInput(attrs={"inputmode": "decimal", "dir": "ltr", "autocomplete": "off"}))
        super().__init__(**kw)

    def to_python(self, value):
        raw = jalali.to_ascii_digits(str(value if value is not None else "")).strip()
        return super().to_python(raw.replace("٫", ".").replace("/", ".").replace(",", "."))

    def validate(self, value):
        super().validate(value)
        if value is not None and (value * 2) % 1:
            raise forms.ValidationError("با گام نیم‌روز وارد کنید (مثل ۱ یا ۱٫۵).")

    def prepare_value(self, value):
        if value is None or value == "":
            return value
        t = str(value)
        return t[:-2] if t.endswith(".0") else t


# (Superseded 1405/09/26 (2026-12-17), T-052 / D-062: AttendanceForm (T-042 counts) and AbsenceForm (T-051 absence
# count) removed — off, leave and absence are all entered per date on the «آف / مرخصی / غیبت» page.)
