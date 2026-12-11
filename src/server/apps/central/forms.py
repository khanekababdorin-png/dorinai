from django import forms

from apps.core.fields import AmountField, JalaliDateField
from apps.files.services import ACCEPT_ATTR
from .models import CentralInvoice


class InvoiceForm(forms.Form):
    invoice_date = JalaliDateField(label="تاریخ فاکتور")
    category = forms.ChoiceField(label="نوع اقلام", choices=CentralInvoice.Category.choices)
    description = forms.CharField(label="شرح", max_length=300, widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "invoice.description"}))
    amount = AmountField(label="مبلغ فاکتور (ریال)", allow_zero=False)
    external_ref = forms.CharField(label="شماره‌ی فاکتور مرکزی (اختیاری)", max_length=64, required=False,
                                   widget=forms.TextInput(attrs={"dir": "ltr", "autocomplete": "off"}))
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=500, required=False,
                           widget=forms.Textarea(attrs={"rows": 2, "autocomplete": "off", "data-suggest": "invoice.note"}))
    file = forms.FileField(label="تصویر یا فایل فاکتور (اختیاری)", required=False,
                           widget=forms.ClearableFileInput(attrs={"accept": ACCEPT_ATTR}))
