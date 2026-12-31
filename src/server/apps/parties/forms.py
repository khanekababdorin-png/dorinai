
from django import forms

from apps.core.fields import AmountField, JalaliDateField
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

    def __init__(self, *args, acc=None, **kwargs):
        super().__init__(*args, **kwargs)
        if acc is not None:              # T-075 (owner): «فاطمی به X بدهکار است» … — labels only, same values
            self.fields["direction"].choices = acc.direction_choices


ENTRY_KINDS = [(k, v) for k, v in CounterpartyEntry.Kind.choices if k in ("invoice", "payment")]


class CentralPurchaseForm(forms.Form):
    """T-075 (owner): «فاکتور خرید مرکزی» — only the supplier (central accounts only), invoice date and amount.
    The «باز هم ثبت شود» button (name confirm_similar) follows the similar-invoice warning; client_token = one save."""
    account = forms.ModelChoiceField(label="تأمین‌کننده‌ی مرکزی", queryset=None, empty_label="انتخاب کنید",
                                     widget=forms.Select(attrs={"data-quick-party": "", "data-no-choice": ""}))
    entry_date = JalaliDateField(label="تاریخ فاکتور")
    amount = AmountField(label="مبلغ (ریال)", allow_zero=False)
    client_token = forms.CharField(widget=forms.HiddenInput, max_length=64, required=False)

    def __init__(self, *args, accounts=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["account"].queryset = accounts
        self.fields["account"].label_from_instance = lambda a: a.counterparty.name


class SupplierReturnForm(forms.Form):
    """T-088 (owner): «مرجوعی بار» — goods central hands back to a CENTRAL supplier. Supplier, return date and amount
    are required; the delivery it belongs to, the description and the weight are optional (information only)."""
    account = forms.ModelChoiceField(label="تأمین‌کننده‌ی مرکزی", queryset=None, empty_label="انتخاب کنید",
                                     widget=forms.Select(attrs={"data-quick-party": "", "data-no-choice": ""}))
    entry_date = JalaliDateField(label="تاریخ مرجوعی")
    return_of = forms.ModelChoiceField(label="مربوط به کدام بار (اختیاری)", queryset=None, required=False,
                                       empty_label="— مشخص نیست —")
    description = forms.CharField(label="شرح", max_length=300, required=False,
                                  widget=forms.TextInput(attrs={"autocomplete": "off", "placeholder": "مثلاً ضایعات مرغ"}))
    weight_kg = forms.DecimalField(label="وزن (کیلوگرم)", required=False, min_value=0, max_digits=9,
                                   decimal_places=2,
                                   widget=forms.TextInput(attrs={"inputmode": "decimal", "dir": "ltr", "autocomplete": "off"}))
    # T-093b (owner, D-112): optional item — with its weight the same goods also leave central's stock
    stock_item = forms.ModelChoiceField(label="کالا (اختیاری)", queryset=None, required=False, empty_label="— بدون کالا —",
                                        help_text="با انتخاب کالا، همین وزن از موجودی سردخانه‌ی مرکزی هم کم می‌شود.")
    # T-107b (D-127): weight / count × unit price = the total (calculated on the server); or the agreed total typed
    count = forms.IntegerField(label="تعداد (کالای عددی)", required=False, min_value=1, max_value=999999,
                               widget=forms.TextInput(attrs={"inputmode": "numeric", "dir": "ltr", "autocomplete": "off"}))
    unit_price = AmountField(label="قیمت واحد — فی (ریال)", allow_zero=False, required=False)
    amount = AmountField(label="مبلغ توافقی (ریال، اختیاری)", allow_zero=False, required=False,
                         help_text="فقط اگر با تأمین‌کننده روی مبلغ دیگری توافق شده است.")
    client_token = forms.CharField(widget=forms.HiddenInput, max_length=64, required=False)

    field_order = ["account", "entry_date", "stock_item", "weight_kg", "count", "unit_price", "amount", "return_of", "description"]

    def __init__(self, *args, accounts=None, deliveries=None, items=None, **kwargs):
        super().__init__(*args, **kwargs)
        for name, mark in (("account", "account"), ("entry_date", "date"), ("stock_item", "item"), ("weight_kg", "weight"),
                           ("count", "count"), ("unit_price", "price"), ("amount", "amount")):
            self.fields[name].widget.attrs["data-ret"] = mark
        self.fields["stock_item"].queryset = items
        self.fields["account"].queryset = accounts
        self.fields["account"].label_from_instance = lambda a: a.counterparty.name
        self.fields["return_of"].queryset = deliveries
        from apps.core import jalali
        from apps.core.money import format_amount
        self.fields["return_of"].label_from_instance = (
            lambda e: f"{e.account.counterparty.name} — {jalali.format_date(e.entry_date)} — {format_amount(e.amount)} ریال"
                      + (" (باطل‌شده)" if e.is_void else ""))

    def clean_weight_kg(self):
        w = self.cleaned_data.get("weight_kg")
        if w is not None and w <= 0:
            raise forms.ValidationError("وزن باید بیشتر از صفر باشد (یا خالی بماند).")
        return w

    def clean(self):
        d = super().clean()
        acc, rof = d.get("account"), d.get("return_of")
        if acc and rof and rof.account_id != acc.pk:
            self.add_error("return_of", "این بار مال تأمین‌کننده‌ی انتخاب‌شده نیست.")
        item, counted = d.get("stock_item"), d.get("count") is not None
        if item and not counted and d.get("weight_kg") is None and not {"weight_kg", "count"} & set(self.errors):
            from apps.warehouse.returns import by_count
            self.add_error("count" if by_count(item) else "weight_kg",
                           "برای کم شدن از موجودی، مقدار کالا را هم بنویسید (یا کالا را خالی بگذارید).")
        if d.get("amount") is None and d.get("unit_price") is None and not {"amount", "unit_price"} & set(self.errors):
            self.add_error("unit_price", "قیمت واحد را بنویسید (یا مبلغ توافقی را).")
        return d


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
    kind = forms.ChoiceField(label="نوع", choices=ENTRY_KINDS, widget=forms.RadioSelect)   # T-075: no write-offs here
    entry_date = JalaliDateField(label="تاریخ")
    amount = AmountField(label="مبلغ (ریال)", allow_zero=False)
    description = forms.CharField(label="شرح", max_length=300, required=False, widget=forms.TextInput(
        attrs={"autocomplete": "off", "data-suggest": "party_entry.description"}))
    external_ref = forms.CharField(label="شماره‌ی فاکتور / سند (اختیاری)", max_length=60, required=False,
                                   widget=forms.TextInput(attrs={"autocomplete": "off", "dir": "auto"}))
    payment_source = forms.ModelChoiceField(label="منبع پرداخت (برای پرداخت الزامی)", queryset=None, required=False,
                                            empty_label="— انتخاب منبع —",
                                            help_text="مبلغ پرداخت از موجودی همین منبع شعبه کم می‌شود.")
    client_token = forms.CharField(widget=forms.HiddenInput, max_length=64, required=False)   # T-075: one save

    def __init__(self, *args, owner_scope=False, sources=None, **kwargs):
        super().__init__(*args, **kwargs)
        if sources is None:              # central account: invoices only (payments come from «پوز X» / barat)
            self.fields["kind"].choices = [(k, v) for k, v in ENTRY_KINDS if k == "invoice"]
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
