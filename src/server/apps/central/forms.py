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


class RejectForm(forms.Form):
    """T-012: «رد / درخواست اصلاح» of an invoice — the reason is required."""
    reason = forms.CharField(label="دلیل درخواست اصلاح", max_length=300, min_length=3,
                             widget=forms.TextInput(attrs={"autocomplete": "off"}))


class CentralInvoiceForm(forms.Form):
    """T-012: the central manager's «ثبت فاکتور» (no categories yet; itemised warehouse invoices come later)."""
    invoice_date = JalaliDateField(label="تاریخ فاکتور")
    amount = AmountField(label="مبلغ فاکتور (ریال)", allow_zero=False)
    external_ref = forms.CharField(label="شماره‌ی فاکتور (اختیاری)", max_length=64, required=False,
                                   widget=forms.TextInput(attrs={"dir": "ltr", "autocomplete": "off"}))
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=500, required=False,
                           widget=forms.Textarea(attrs={"rows": 2, "autocomplete": "off"}))


class ReturnForm(forms.Form):
    """«برگشت کالا به مرکزی»: no payment and no money source; it only reduces the branch's debt."""
    return_date = JalaliDateField(label="تاریخ برگشت")
    category = forms.ChoiceField(label="نوع اقلام", choices=CentralInvoice.Category.choices)
    description = forms.CharField(label="شرح اقلام برگشتی", max_length=300, widget=forms.TextInput(
        attrs={"autocomplete": "off", "data-suggest": "return.description"}))
    amount = AmountField(label="مبلغ (ریال)", allow_zero=False)
    external_ref = forms.CharField(label="شماره‌ی سند برگشت / فاکتور مرجع (اختیاری)", max_length=64, required=False,
                                   widget=forms.TextInput(attrs={"dir": "ltr", "autocomplete": "off"}))
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=500, required=False,
                           widget=forms.Textarea(attrs={"rows": 2, "autocomplete": "off"}))


class TransferForm(forms.Form):
    """Owner only: a central warehouse transfer (حواله) that increases the branch's debt. One number = one record."""
    external_ref = forms.CharField(label="شماره‌ی حواله", max_length=64,
                                   widget=forms.TextInput(attrs={"dir": "ltr", "autocomplete": "off"}))
    invoice_date = JalaliDateField(label="تاریخ حواله")
    category = forms.ChoiceField(label="نوع اقلام", choices=CentralInvoice.Category.choices)
    description = forms.CharField(label="شرح", max_length=300)
    amount = AmountField(label="مبلغ (ریال)", allow_zero=False)
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=500, required=False)
