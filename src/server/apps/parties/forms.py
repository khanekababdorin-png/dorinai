import uuid

from django import forms

from apps.core.fields import AmountField, JalaliDateField
from apps.core.money import format_amount
from .models import CounterpartyEntry, CounterpartyOpening

REASON = dict(label="دلیل / توضیح تغییر", max_length=300, widget=forms.TextInput(attrs={"autocomplete": "off"}))


class CounterpartyForm(forms.Form):
    name = forms.CharField(label="نام طرف‌حساب / تأمین‌کننده", max_length=100,
                           widget=forms.TextInput(attrs={"autocomplete": "off"}))
    note = forms.CharField(label="توضیحات (اختیاری)", max_length=300, required=False)
    # T-006a (owner decision 1405/09/23, D-025): the same REQUIRED choice as the branch form (BranchAccountForm),
    # replacing the old «تأمین‌کننده‌ی مرکزی است» checkbox. "branch" also needs the branch the account is with.
    scope = forms.ChoiceField(label="نوع طرف حساب", widget=forms.RadioSelect,
                              choices=[("central", "طرف حساب مرکزی"), ("branch", "طرف حساب خود شعبه")],
                              help_text="مرکزی = بدهی آشپزخانه / انبار مرکزی به این طرف حساب (مشترک همه‌ی شعب). "
                                        "خود شعبه = حساب جدا فقط با شعبه‌ی انتخاب‌شده.")
    branch = forms.ModelChoiceField(label="شعبه (برای «طرف حساب خود شعبه» الزامی)", queryset=None, required=False,
                                    empty_label="— شعبه را انتخاب کنید —")

    def __init__(self, *args, branches=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].queryset = branches

    def clean(self):
        d = super().clean()
        if d.get("scope") == "branch" and not d.get("branch"):
            self.add_error("branch", "برای «طرف حساب خود شعبه» شعبه را انتخاب کنید.")
        if d.get("scope") == "central":
            d["branch"] = None
        return d


class CounterpartyEditForm(forms.Form):
    name = CounterpartyForm.base_fields["name"]
    note = CounterpartyForm.base_fields["note"]
    reason = forms.CharField(**REASON)


class ReasonForm(forms.Form):
    reason = forms.CharField(**REASON)


class OpeningForm(forms.Form):
    direction = forms.ChoiceField(label="وضعیت حساب", choices=CounterpartyOpening.Direction.choices,
                                  widget=forms.RadioSelect)
    amount = AmountField(label="مبلغ افتتاحیه (ریال)", required=False)
    start_date = JalaliDateField(label="تاریخ شروع")
    note = forms.CharField(**REASON)


class BranchAccountForm(forms.Form):
    """OWNER ONLY (T-005): open a counterparty account from a branch page. Required choice «طرف حساب مرکزی» /
    «طرف حساب خود شعبه» (= the existing central / branch account kind); pick an existing name or type a new one."""
    scope = forms.ChoiceField(label="نوع طرف حساب", widget=forms.RadioSelect,
                              choices=[("central", "طرف حساب مرکزی"), ("branch", "طرف حساب خود شعبه")],
                              help_text="مرکزی = بدهی آشپزخانه / انبار مرکزی به این طرف حساب (مشترک همه‌ی شعب). "
                                        "خود شعبه = حساب جدا فقط با همین شعبه.")
    counterparty = forms.ModelChoiceField(label="تأمین‌کننده‌ی ثبت‌شده", queryset=None, required=False,
                                          empty_label="— از فهرست انتخاب کنید —")
    new_name = forms.CharField(label="یا نام تأمین‌کننده‌ی جدید", max_length=100, required=False,
                               widget=forms.TextInput(attrs={"autocomplete": "off"}))

    def __init__(self, *args, queryset=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["counterparty"].queryset = queryset

    def clean(self):
        d = super().clean()
        if bool(d.get("counterparty")) == bool((d.get("new_name") or "").strip()):
            raise forms.ValidationError("یا یک تأمین‌کننده از فهرست انتخاب کنید یا نام جدید بنویسید (فقط یکی).")
        return d


class EntryForm(forms.Form):
    kind = forms.ChoiceField(label="نوع", choices=CounterpartyEntry.Kind.choices, widget=forms.RadioSelect)
    entry_date = JalaliDateField(label="تاریخ")
    amount = AmountField(label="مبلغ (ریال)", allow_zero=False)
    description = forms.CharField(label="شرح", max_length=300, required=False, widget=forms.TextInput(
        attrs={"autocomplete": "off", "data-suggest": "party_entry.description"}))
    external_ref = forms.CharField(label="شماره‌ی فاکتور / سند (اختیاری)", max_length=60, required=False,
                                   widget=forms.TextInput(attrs={"autocomplete": "off", "dir": "auto"}))
    payment_source = forms.ModelChoiceField(label="منبع پرداخت (برای پرداخت الزامی)", queryset=None, required=False,
                                            empty_label="— انتخاب منبع —",
                                            help_text="مبلغ پرداخت از موجودی همین منبع شعبه کم می‌شود.")

    def __init__(self, *args, owner_scope=False, sources=None, **kwargs):
        super().__init__(*args, **kwargs)
        if sources is None:              # central account: invoices only (payments come from «پوز X» / barat)
            self.fields["kind"].choices = [(k, v) for k, v in CounterpartyEntry.Kind.choices if k == "invoice"]
            del self.fields["payment_source"]
        else:
            self.fields["payment_source"].queryset = sources
        if owner_scope:        # owner pages use the owner suggestion endpoint
            self.fields["description"].widget.attrs.update({"data-suggest": "party_entry.description_all",
                                                            "data-suggest-scope": "owner"})


    def clean(self):
        d = super().clean()
        if d.get("kind") == "payment" and not d.get("payment_source"):
            self.add_error("payment_source", "برای پرداخت، منبع پرداخت را انتخاب کنید.")
        return d


class BaratForm(forms.Form):
    source = forms.ChoiceField(label="پرداخت واقعی (منبع)")
    account = forms.ModelChoiceField(label="تأمین‌کننده‌ی مرکزی", queryset=None, required=False,
                                     empty_label="— فقط برای پرداخت از هزینه —",
                                     help_text="برای پوز X، تأمین‌کننده همان صاحب پوز است و لازم نیست انتخاب شود.")
    amount = AmountField(label="مبلغ برات (ریال)", allow_zero=False)
    description = forms.CharField(label="شرح و توضیحات", max_length=300, required=False, widget=forms.TextInput(
        attrs={"autocomplete": "off", "data-suggest": "barat.description"}))
    client_token = forms.CharField(widget=forms.HiddenInput, max_length=64)

    def __init__(self, *args, sources=(), accounts=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["source"].choices = [("", "— انتخاب کنید —")] + [
            (s.key, f"{s.label} (قابل استفاده: {format_amount(s.src.remaining)} ریال)") for s in sources]
        self.fields["account"].queryset = accounts
        if not self.is_bound:
            self.initial.setdefault("client_token", uuid.uuid4().hex)


class BaratEditForm(forms.Form):
    description = forms.CharField(label="شرح و توضیحات", max_length=300, required=False)


class LedgerFilterForm(forms.Form):
    """GET filters of «گردش حساب»: branch (central accounts only) and date range (all optional)."""
    branch = forms.ChoiceField(label="شعبه", required=False)
    date_from = JalaliDateField(label="از تاریخ", required=False)
    date_to = JalaliDateField(label="تا تاریخ", required=False)

    def __init__(self, *args, branches=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].choices = [("", "همه‌ی شعب")] + [(b.code, f"شعبه {b.name}") for b in branches]
        self.fields["branch"].widget.attrs["aria-label"] = "شعبه"
        for name in ("date_from", "date_to"):
            self.fields[name].widget.attrs.update({"placeholder": self.fields[name].label,
                                                   "aria-label": self.fields[name].label})

    def clean(self):
        d = super().clean()
        if d.get("date_from") and d.get("date_to") and d["date_from"] > d["date_to"]:
            raise forms.ValidationError("«از تاریخ» نباید بعد از «تا تاریخ» باشد.")
        return d
