"""Form fields for Persian users: Jalali dates and rial amounts (Persian or Latin digits)."""
from django import forms

from . import jalali
from .money import parse_amount, format_amount


class JalaliDateField(forms.CharField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label", "تاریخ")
        kwargs.setdefault("widget", forms.TextInput(attrs={
            "dir": "ltr", "class": "jdate", "autocomplete": "off",
            # Picked from the Jalali calendar only (static/js/app.js); typing is disabled.
            "readonly": "readonly"}))
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        if hasattr(value, "year"):
            return jalali.format_input(value)
        return value

    def to_python(self, value):
        value = super().to_python(value)
        if not value:
            return None
        try:
            return jalali.parse(value)
        except ValueError as e:
            raise forms.ValidationError(str(e))


class AmountField(forms.CharField):
    def __init__(self, *args, allow_negative=False, allow_zero=True, **kwargs):
        self.allow_negative, self.allow_zero = allow_negative, allow_zero
        kwargs.setdefault("label", "مبلغ (ریال)")
        kwargs.setdefault("widget", forms.TextInput(attrs={
            "inputmode": "numeric" if not allow_negative else "text", "dir": "ltr", "class": "amount",
            "autocomplete": "off"}))
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        if isinstance(value, int):
            return format_amount(value)
        return value

    def to_python(self, value):
        value = super().to_python(value)
        if value in (None, ""):
            return None
        try:
            return parse_amount(value, allow_negative=self.allow_negative, allow_zero=self.allow_zero)
        except ValueError as e:
            raise forms.ValidationError(str(e))
