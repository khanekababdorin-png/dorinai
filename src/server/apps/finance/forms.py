from django import forms

from apps.branch.models import PaymentSource
from apps.central.models import CentralOpening
from apps.core.fields import AmountField, JalaliDateField
from .models import SourceExit

REASON = dict(label="دلیل / توضیح تغییر", max_length=300, widget=forms.TextInput(attrs={"autocomplete": "off"}))


class ExitForm(forms.Form):
    exit_date = JalaliDateField(label="تاریخ")
    title = forms.ChoiceField(label="عنوان خروج", choices=SourceExit.Title.choices, widget=forms.RadioSelect)
    amount = AmountField(label="مبلغ (ریال)", allow_zero=False)
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=300, required=False,
                           widget=forms.TextInput(attrs={"autocomplete": "off", "data-suggest": "exit.note"}))


class RealBalanceForm(forms.Form):
    amount = AmountField(label="موجودی واقعی (ریال)")
    note = forms.CharField(label="توضیح (اختیاری)", max_length=300, required=False)


class SourceAddForm(forms.Form):
    name = forms.CharField(label="نام منبع", max_length=100, widget=forms.TextInput(
        attrs={"autocomplete": "off", "data-suggest": "source.name", "data-suggest-scope": "owner"}))
    kind = forms.ChoiceField(label="نوع منبع", choices=[(k, v) for k, v in PaymentSource.Kind.choices if k != "other"])
    reason = forms.CharField(**REASON)


class SourceRenameForm(forms.Form):
    name = forms.CharField(label="نام جدید", max_length=100)
    reason = forms.CharField(**REASON)


class ReasonForm(forms.Form):
    reason = forms.CharField(**REASON)


OPENING_NOTE = dict(REASON, widget=forms.TextInput(
    attrs={"autocomplete": "off", "data-suggest": "opening.note", "data-suggest-scope": "owner"}))


class OpeningForm(forms.Form):
    amount = AmountField(label="موجودی افتتاحیه (ریال)")
    start_date = JalaliDateField(label="تاریخ شروع")
    note = forms.CharField(**OPENING_NOTE)


class CentralOpeningForm(forms.Form):
    direction = forms.ChoiceField(label="وضعیت حساب", choices=CentralOpening.Direction.choices, widget=forms.RadioSelect)
    amount = AmountField(label="مبلغ (ریال)", required=False)
    start_date = JalaliDateField(label="تاریخ شروع")
    note = forms.CharField(**OPENING_NOTE)


class PersonForm(forms.Form):
    pos_name = forms.CharField(label="نام پوز", max_length=100, required=False,
                               help_text="خالی بماند تا «پوز <نام شخص>» نمایش داده شود.")
    name = forms.CharField(label="نام شخص صاحب پوز", max_length=100)
