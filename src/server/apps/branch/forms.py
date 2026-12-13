from django import forms
from django.db.models import Q

from apps.core.fields import AmountField, JalaliDateField
from .models import PaymentSource


class SourceSelect(forms.Select):
    """Marks payment sources that need a note so the page can show the note field.
    Driven by PaymentSource.requires_note — no branch-specific names in code."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opt = super().create_option(name, value, label, selected, index, subindex, attrs)
        instance = getattr(value, "instance", None)
        if instance is not None and instance.requires_note:
            opt["attrs"]["data-requires-note"] = "1"
        return opt


class ExpenseForm(forms.Form):
    expense_date = JalaliDateField(label="تاریخ")
    expense_time = forms.TimeField(label="ساعت", input_formats=["%H:%M", "%H:%M:%S"],
                                   widget=forms.TimeInput(format="%H:%M", attrs={"type": "time", "dir": "ltr"}))
    amount = AmountField(label="مبلغ (ریال)", allow_zero=False)
    description = forms.CharField(label="شرح هزینه", max_length=300,
                                  widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "expense.description"}))
    payment_source = forms.ModelChoiceField(label="منبع پرداخت", queryset=PaymentSource.objects.none(),
                                            empty_label="— انتخاب منبع —", widget=SourceSelect)
    source_note = forms.CharField(label="توضیح منبع", max_length=150, required=False,
                                  widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "expense.source_note"}))
    # T-011a: only used for «تسویه حقوق {نام}» (shown by app.js when the description starts with it).
    salary_month = forms.ChoiceField(label="ماه حقوق (برای تسویه حقوق)", required=False)

    def __init__(self, *args, location=None, current_source=None, **kwargs):
        super().__init__(*args, **kwargs)
        from django.utils import timezone
        from apps.personnel import services as personnel
        today = timezone.localdate()
        choices = personnel.salary_month_choices(today)
        cur = self.initial.get("salary_month")
        if cur and cur not in dict(choices):
            choices.append((cur, cur))
        self.fields["salary_month"].choices = choices
        self.fields["salary_month"].initial = "%d/%02d" % personnel.default_salary_month(today)
        # Only this branch's active sources: a manager can never pick another branch's source.
        # When editing an older expense, its (possibly deactivated) source stays selectable.
        q = Q(is_active=True)
        if current_source is not None:
            q |= Q(pk=current_source.pk)
        self.fields["payment_source"].queryset = PaymentSource.objects.filter(q, location=location)

    def clean(self):
        d = super().clean()
        src = d.get("payment_source")
        if src and src.requires_note and not d.get("source_note", "").strip():
            self.add_error("source_note", "برای این منبع، توضیح منبع پرداخت را بنویسید.")
        if src and not src.requires_note:
            d["source_note"] = ""
        return d


class VoidForm(forms.Form):
    reason = forms.CharField(label="دلیل ابطال", max_length=300, min_length=3,
                             widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "void.reason"}))


class LegacyReceivableForm(forms.Form):
    customer_name = forms.CharField(label="نام مشتری (اختیاری)", max_length=120, required=False,
                                    widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "receivable.customer_name"}))
    customer_phone = forms.CharField(label="شماره تماس (اختیاری)", max_length=30, required=False,
                                     widget=forms.TextInput(attrs={"dir": "ltr", "inputmode": "tel"}))
    amount = AmountField(label="مبلغ مانده‌ی بدهی (ریال)", allow_zero=False)
    created_on = JalaliDateField(label="تاریخ ایجاد بدهی")
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=300, required=False,
                           widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "receivable.note"}))
