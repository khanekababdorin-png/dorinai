from django import forms
from django.db import models

from apps.branch.models import PaymentSource
from apps.central.models import CentralOpening
from apps.core.fields import AmountField, JalaliDateField
from apps.core.names import OWNER, named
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
                                 help_text=named("تأمین‌کننده‌ی مرکزی را مالک تعریف می‌کند؛ حساب تأمین‌کننده‌ی شعبه را در "
                                                 "«تأمین‌کنندگان» باز کنید."))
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


class _AccountSelect(forms.Select):
    """T-057 (D-067): each supplier option carries data-acc = the sides it has an active account on («central» /
    «branch»), so app.js lists only the people of the side chosen first. The server checks again (pay_supplier)."""
    sides = {}
    debts = {}          # T-092b: {counterparty id: Account} — ONLY the central accounts ticked for this manager

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opt = super().create_option(name, value, label, selected, index, subindex, attrs)
        pk = getattr(value, "value", value)
        if pk in self.sides:
            opt["attrs"]["data-acc"] = " ".join(sorted(self.sides[pk]))
        a = self.debts.get(pk)
        if a is not None:            # shown by app.js under the list when «مرکزی» is chosen; never for an unticked one
            from apps.parties.services import central_debt_text
            opt["attrs"]["data-debt-text"] = central_debt_text(a)
            if a.balance is not None:
                opt["attrs"]["data-debt"] = str(a.balance)
        return opt


class SupplierPaymentForm(forms.Form):
    """T-014 / T-014a (D-032, D-033), T-057 (owner, D-067): «پرداخت به تأمین‌کننده» in a card. FIRST the side —
    «مرکزی» (expense + barat: lowers the branch's debt to central) or «شعبه» (a payment on the branch's own account with
    that person: lowers only that debt, never central's) — then the person of that side. The side is required and is
    never silently swapped (parties.services.pay_supplier)."""
    TARGETS = [("central", "مرکزی"), ("branch", "شعبه")]
    target = forms.ChoiceField(label="پرداخت بابت حساب", choices=[("", "انتخاب کنید")] + TARGETS,
                               widget=forms.Select(attrs={"data-pay-side": ""}),
                               error_messages={"required": "اول «مرکزی» یا «شعبه» را انتخاب کنید."})
    counterparty = forms.ModelChoiceField(label="شخص / تأمین‌کننده", queryset=None, empty_label="انتخاب کنید",
                                          widget=_AccountSelect(attrs={"data-pay-party": "", "data-no-choice": "", "data-quick-party": ""}))
    amount = AmountField(label="مبلغ (ریال)", allow_zero=False)
    day = JalaliDateField(label="تاریخ")
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=300, required=False,
                           widget=forms.TextInput(attrs={"autocomplete": "off"}))
    client_token = forms.CharField(widget=forms.HiddenInput, max_length=64)

    def __init__(self, *args, location=None, user=None, **kwargs):
        from apps.parties.services import manager_central_debts, supplier_choices, supplier_sides
        super().__init__(*args, **kwargs)
        self._location = location
        qs = supplier_choices(location)
        self.fields["counterparty"].queryset = qs
        self.fields["counterparty"].widget.sides = supplier_sides(location, list(qs.values_list("pk", flat=True)))
        # T-092b (owner): central's current debt beside each TICKED counterparty (branch manager, own branch only)
        self.fields["counterparty"].widget.debts = manager_central_debts(user, location) if user is not None else {}

    def clean(self):
        from apps.parties.services import account_for_target
        d = super().clean()
        cp, target = d.get("counterparty"), d.get("target")
        if cp and target and account_for_target(cp, self._location, target) is None:
            self.add_error("counterparty", f"«{cp.name}» حساب فعال {'با مرکزی' if target == 'central' else 'با این شعبه'} "
                                           f"ندارد؛ طرف دیگر را انتخاب کنید یا از {OWNER} بخواهید حساب را بسازد.")
        return d


# ------------------------------------------------------------------ T-100 (owner): goods exits and the share balance

class GoodsExitForm(forms.Form):
    """A goods exit (finance.goods enforces who may record whom; this form only offers those people)."""
    title = forms.ChoiceField(label="شخص", widget=forms.RadioSelect)
    item = forms.ModelChoiceField(label="کالا", queryset=None, empty_label="— انتخاب کالا —")
    qty = forms.CharField(label="مقدار (کیلو یا عدد، به واحد همان کالا)", max_length=20, widget=forms.TextInput(
        attrs={"inputmode": "decimal", "dir": "ltr", "autocomplete": "off"}))
    exit_date = JalaliDateField(label="تاریخ")
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=300, required=False,
                           widget=forms.TextInput(attrs={"autocomplete": "off"}))
    client_token = forms.CharField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, people=(), items=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].choices = list(people)
        self.fields["item"].queryset = items
        self.fields["item"].label_from_instance = lambda it: f"{it.name} ({it.get_unit_display()})"

    def clean_qty(self):
        from apps.warehouse import pricing
        try:
            v = pricing.parse_qty(self.cleaned_data["qty"])
        except (ValueError, pricing.LineError) as e:
            raise forms.ValidationError(str(e) or "مقدار را درست بنویسید.")
        if v is None or v <= 0:
            raise forms.ValidationError("مقدار باید بیشتر از صفر باشد.")
        return v


class ShareOpeningForm(forms.Form):
    """Owner only: the start date and the TOTAL each side had withdrawn before it (one amount field per side; rial,
    never divided by the share — T-102; saved exactly as typed)."""
    start_date = JalaliDateField(label="تاریخ شروع")
    note = forms.CharField(label="توضیح (اختیاری)", max_length=300, required=False)

    def __init__(self, *args, sides=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.sides = list(sides)
        for s, label in self.sides:
            self.fields[f"side_{s.pk}"] = AmountField(label=f"کل برداشت {label} پیش از تاریخ شروع (ریال، تقسیم‌نشده بر سهم)")

    def amounts(self):
        return {s.pk: self.cleaned_data[f"side_{s.pk}"] for s, _ in self.sides}
