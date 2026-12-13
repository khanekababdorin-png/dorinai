from django import forms
from django.db import models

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

    def __init__(self, *args, titles=None, **kwargs):
        super().__init__(*args, **kwargs)
        if titles is not None:            # only the branch's own titles (finance.services.exit_titles)
            self.fields["title"].choices = titles


class RealBalanceForm(forms.Form):
    amount = AmountField(label="موجودی واقعی (ریال)")
    note = forms.CharField(label="توضیح (اختیاری)", max_length=300, required=False)


class SourceAddForm(forms.Form):
    name = forms.CharField(label="نام منبع", max_length=100, widget=forms.TextInput(
        attrs={"autocomplete": "off", "data-suggest": "source.name", "data-suggest-scope": "owner"}))
    kind = forms.ChoiceField(label="نوع منبع", choices=[(k, v) for k, v in PaymentSource.Kind.choices if k != "other"])
    reason = forms.CharField(**REASON)


class SourceExitTitlesForm(forms.Form):
    titles = forms.MultipleChoiceField(label="افراد مجاز به خروج از این منبع", required=False,
                                       widget=forms.CheckboxSelectMultiple)
    reason = forms.CharField(**REASON)

    def __init__(self, *args, choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["titles"].choices = choices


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


class AccountChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, acc):
        return f"{acc.counterparty.name} — {'تأمین‌کننده‌ی مرکزی' if acc.is_central else 'حساب همین شعبه'}"


class PersonForm(forms.Form):
    """«پوز X» of one branch. Its owner is picked as an ACCOUNT (owner 1405/09/23): a central supplier's central
    account, or a supplier account of THIS branch. Every «اشخاص» row of the POS is a payment on that account.
    No balance is shown here."""
    account = AccountChoiceField(label="صاحب پوز / حساب", queryset=None, empty_label="انتخاب کنید",
                                 help_text="تأمین‌کننده‌ی مرکزی را مالک تعریف می‌کند؛ حساب تأمین‌کننده‌ی شعبه را در "
                                           "«تأمین‌کنندگان» باز کنید.")
    pos_name = forms.CharField(label="نام پوز", max_length=100, required=False,
                               help_text="خالی بماند تا «پوز <نام طرف‌حساب>» نمایش داده شود.")

    def __init__(self, *args, location=None, current=None, lock_account=False, **kwargs):
        from apps.parties.models import PartyAccount
        from apps.parties.services import pos_account_choices
        super().__init__(*args, **kwargs)
        qs = pos_account_choices(location)
        if current is not None:            # keep the current (maybe deactivated) account selectable
            qs = (PartyAccount.objects.filter(models.Q(pk__in=qs.values("pk")) | models.Q(pk=current.pk))
                  .select_related("counterparty", "location"))
        self.fields["account"].queryset = qs
        if lock_account:
            self.fields["account"].disabled = True
            self.fields["account"].help_text = ("این پوز سابقه‌ی ثبت دارد؛ حساب آن عوض نمی‌شود تا سوابق به حساب "
                                                "دیگری نرود. برای حساب دیگر، پوز X جدید بسازید.")


class _BothSelect(forms.Select):
    """Marks suppliers with BOTH an own-branch and a central account (data-both) so app.js shows «بابت»."""
    both = frozenset()

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opt = super().create_option(name, value, label, selected, index, subindex, attrs)
        pk = getattr(value, "value", value)
        if pk in self.both:
            opt["attrs"]["data-both"] = "1"
        return opt


class SupplierPaymentForm(forms.Form):
    """T-014 / T-014a (owner 1405/09/23, D-032, D-033): «پرداخت به تأمین‌کننده» inside a source card (the source is in
    the URL). One save: «بابت حساب شعبه» = payment on the branch's own account; «بابت حساب مرکزی» = expense + barat
    (parties.services.pay_supplier). The choice is used only when the supplier has both accounts."""
    TARGETS = [("branch", "بابت حساب شعبه"), ("central", "بابت حساب مرکزی")]
    counterparty = forms.ModelChoiceField(label="تأمین‌کننده", queryset=None, empty_label="انتخاب کنید",
                                          widget=_BothSelect(attrs={"data-has-targets": ""}))
    target = forms.ChoiceField(label="بابت کدام حساب", choices=TARGETS, initial="branch", required=False,
                               widget=forms.Select(attrs={"data-target-select": ""}))
    amount = AmountField(label="مبلغ (ریال)", allow_zero=False)
    day = JalaliDateField(label="تاریخ")
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=300, required=False,
                           widget=forms.TextInput(attrs={"autocomplete": "off"}))
    client_token = forms.CharField(widget=forms.HiddenInput, max_length=64)

    def __init__(self, *args, location=None, **kwargs):
        from apps.parties.services import supplier_choices, suppliers_with_both
        super().__init__(*args, **kwargs)
        qs = supplier_choices(location)
        self.fields["counterparty"].queryset = qs
        self.fields["counterparty"].widget.both = frozenset(suppliers_with_both(location, list(qs.values_list("pk", flat=True))))


CentralSupplierPaymentForm = SupplierPaymentForm          # T-014 name
