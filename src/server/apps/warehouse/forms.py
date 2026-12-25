"""T-092 (owner, D-108): the owner's item form and the parser of the «فروش به شعبه» rows. Every field may be empty."""
from decimal import Decimal, InvalidOperation

from django import forms

from apps.core import jalali
from apps.core.fields import AmountField, JalaliDateField
from apps.core.money import parse_amount
from apps.core.names import named
from . import pricing
from .models import Item, ItemVersion


class QtyField(forms.CharField):
    """A kg / percent number typed with Persian or Latin digits («۱٫۵», «1.5»); empty = None."""

    def __init__(self, *args, allow_negative=False, whole=False, **kwargs):
        self.allow_negative, self.whole = allow_negative, whole
        kwargs.setdefault("required", False)
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "decimal", "dir": "ltr", "autocomplete": "off"}))
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        if isinstance(value, Decimal):
            return format(value.normalize(), "f")
        return value

    def to_python(self, value):
        value = super().to_python(value)
        if value in (None, ""):
            return None
        s = jalali.to_ascii_digits(str(value)).strip().replace("٫", ".").replace("/", ".").replace("،", ".")
        s = s.replace(",", ".").replace("−", "-")
        try:
            v = Decimal(s)
        except InvalidOperation:
            raise forms.ValidationError("عدد نامعتبر است (مثلاً ۲ یا ۱٫۵).")
        if not v.is_finite() or (v < 0 and not self.allow_negative):
            raise forms.ValidationError("عدد منفی مجاز نیست.")
        if self.whole and v != v.to_integral_value():
            raise forms.ValidationError("عدد صحیح بنویسید.")
        if v != v.quantize(Decimal("0.001")) or abs(v) > Decimal("99999"):
            raise forms.ValidationError("عدد نامعتبر است (حداکثر سه رقم اعشار).")
        return int(v) if self.whole else v


class ItemForm(forms.Form):
    """Name / unit / active of the item + the price data (a change = a new version from «از تاریخ»)."""
    name = forms.CharField(label="نام کالا", max_length=100, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    unit = forms.ChoiceField(label="واحد", choices=Item.Unit.choices)
    is_active = forms.BooleanField(label="فعال", required=False, initial=True)
    effective_date = JalaliDateField(label="از تاریخ (این تغییر از این روز به بعد)")
    price_type = forms.ChoiceField(label="نوع قیمت", required=False,
                                   choices=[("", "—")] + [(v, named(l)) for v, l in ItemVersion.PriceType.choices])
    purchase_price = AmountField(label="قیمت خرید هر کیلو (ریال)", required=False)
    yield_kg = QtyField(label="کیلوی آماده از ۱۰۰ کیلو خرید")
    additives_cost = AmountField(label="هزینهٔ افزودنی‌ها برای ۱۰۰ کیلو خرید (ریال)", required=False)
    overhead = AmountField(label="سهم هزینهٔ مرکزی هر کیلو آماده (ریال)", required=False)
    screw_percent = QtyField(label="پیچ تنظیم (درصد)", allow_negative=True)
    pack_kg = QtyField(label="وزن هر بسته (کیلو)")
    pack_pieces = QtyField(label="تعداد در هر بسته", whole=True,
                           widget=forms.TextInput(attrs={"inputmode": "numeric", "dir": "ltr", "autocomplete": "off"}))
    piece_kg = QtyField(label="وزن معمول یک عدد (کیلو)")
    note = forms.CharField(label="توضیح (اختیاری)", max_length=300, required=False,
                           widget=forms.TextInput(attrs={"autocomplete": "off"}))

    VERSION_FIELDS = ItemVersion.DATA_FIELDS

    # T-093a (owner): group (fixed on creation from the list the owner came from), buying unit, «second output»
    buy_unit = forms.ChoiceField(label="واحد خرید", choices=Item.BuyUnit.choices, initial=Item.BuyUnit.KG,
                                 required=False)          # empty = unchanged (a new item: کیلو)
    second_output = forms.ModelChoiceField(label="خروجی دوم (اختیاری)", required=False, queryset=Item.objects.none(),
                                           empty_label="— ندارد —")

    def __init__(self, *args, item=None, group=Item.Group.COLD, **kwargs):
        super().__init__(*args, **kwargs)
        self.group = group
        qs = Item.objects.filter(group=Item.Group.COLD, is_active=True)
        if item is not None:
            qs = (qs | Item.objects.filter(pk=item.second_output_id)).exclude(pk=item.pk) if item.second_output_id                 else qs.exclude(pk=item.pk)
        self.fields["second_output"].queryset = qs.order_by("sort_order", "id")
        if group == Item.Group.ADDITIVE:
            self.fields["purchase_price"].label = "قیمت شروع هر واحد خرید (ریال)"
            self.fields["name"].label = "نام افزودنی"
            for f in ("unit", "second_output"):
                self.fields[f].required = False
        else:
            self.fields["purchase_price"].label = "قیمت خرید هر کیلو (ریال) — «روز»: فقط تا اولین خرید"


def parse_additive_rows(post):
    """The owner's additive rows of a cold item: [(Item, Decimal)] (empty rows skipped). Raises ValidationError."""
    adds, amounts = post.getlist("add_item"), post.getlist("add_amount")
    out = []
    lookup = {str(i.pk): i for i in Item.objects.filter(group=Item.Group.ADDITIVE)}
    for n, a in enumerate(adds):
        a = (a or "").strip()
        raw = amounts[n] if n < len(amounts) else ""
        if not a and not (raw or "").strip():
            continue
        if a not in lookup:
            raise forms.ValidationError(f"ردیف افزودنی {jalali.to_fa_digits(n + 1)}: افزودنی را از فهرست انتخاب کنید.")
        try:
            amount = pricing.parse_qty(raw)
        except pricing.LineError as e:
            raise forms.ValidationError(f"ردیف افزودنی {jalali.to_fa_digits(n + 1)}: {e}")
        if amount is None or amount <= 0:
            raise forms.ValidationError(f"ردیف افزودنی {jalali.to_fa_digits(n + 1)}: مقدار را بنویسید.")
        out.append((lookup[a], amount))
    return out


class OfficialStartForm(forms.Form):
    on = forms.BooleanField(required=False)
    confirm = forms.BooleanField(label="می‌دانم که بعد از روشن شدن، مبلغ فاکتور کالا دیگر دستی نوشته نمی‌شود.",
                                 required=False)


def parse_sale_post(post):
    """The «فروش به شعبه» form → (invoice_date, [LineInput], typed final amount or None, external_ref, note).
    Raises pricing.LineError with a Persian message. Empty rows are skipped."""
    from apps.central.services import LineInput
    raw_day = (post.get("invoice_date") or "").strip()
    if not raw_day:
        raise pricing.LineError("تاریخ فاکتور را انتخاب کنید.")
    try:
        day = jalali.parse(raw_day)
    except ValueError:
        raise pricing.LineError("تاریخ فاکتور نامعتبر است.")
    items, packs, partials = post.getlist("item"), post.getlist("packs"), post.getlist("partial")
    lines = []
    for n, item in enumerate(items):
        item = (item or "").strip()
        p_raw = packs[n] if n < len(packs) else ""
        q_raw = partials[n] if n < len(partials) else ""
        if not item:
            if (p_raw or "").strip() or (q_raw or "").strip():
                raise pricing.LineError(f"ردیف {jalali.to_fa_digits(n + 1)}: کالا را انتخاب کنید.")
            continue
        if not item.isdigit():
            raise pricing.LineError("کالا را از فهرست انتخاب کنید.")
        full = pricing.parse_qty(p_raw, whole=True)
        partial = pricing.parse_qty(q_raw)
        lines.append(LineInput(item_id=int(item), full_packs=int(full or 0), partial=partial or None))
    typed = None
    raw_amount = (post.get("final_amount") or "").strip()
    if raw_amount:
        try:
            typed = parse_amount(raw_amount, allow_zero=False)
        except ValueError as e:
            raise pricing.LineError(str(e))
    return day, lines, typed, (post.get("external_ref") or "").strip()[:64], (post.get("note") or "").strip()[:500]


ROW_KEYS = ("g_item", "g_name", "g_qty", "g_price", "g_second", "g_rfull", "g_rpart", "g_srfull", "g_srpart")


def parse_purchase_post(post, *, need_account=True):
    """T-093a «ثبت خرید» → (day, account id or None, [purchases.RowInput], external_ref, message). Empty rows are
    skipped. Raises pricing.LineError with a Persian message. Item value: an id, or «new» (+ g_name)."""
    from .purchases import RowInput
    raw_day = (post.get("purchase_date") or "").strip()
    if not raw_day:
        raise pricing.LineError("تاریخ خرید را انتخاب کنید.")
    try:
        day = jalali.parse(raw_day)
    except ValueError:
        raise pricing.LineError("تاریخ خرید نامعتبر است.")
    acc = (post.get("account") or "").strip()
    if need_account and not acc.isdigit():
        raise pricing.LineError("تأمین‌کننده را انتخاب کنید.")
    cols = {k: post.getlist(k) for k in ROW_KEYS}
    rows = []
    for n in range(len(cols["g_item"])):
        v = {k: ((cols[k][n] if n < len(cols[k]) else "") or "").strip() for k in ROW_KEYS}
        label = f"ردیف {jalali.to_fa_digits(n + 1)}"
        if not v["g_item"] and not any(v[k] for k in ("g_name", "g_qty", "g_price")):
            continue
        if v["g_item"] not in ("new", "") and not v["g_item"].isdigit():
            raise pricing.LineError(f"{label}: کالا را از فهرست انتخاب کنید.")
        try:
            price = parse_amount(v["g_price"], allow_zero=False) if v["g_price"] else None
        except ValueError as e:
            raise pricing.LineError(f"{label}: {e}")
        try:
            rf = pricing.parse_qty(v["g_rfull"], whole=True)
            srf = pricing.parse_qty(v["g_srfull"], whole=True)
            rows.append(RowInput(
                item_id=int(v["g_item"]) if v["g_item"].isdigit() else None,
                name=v["g_name"][:100] if v["g_item"] in ("new", "") else "",
                qty=pricing.parse_qty(v["g_qty"]), price=price, second=pricing.parse_qty(v["g_second"]),
                real_full=int(rf) if rf is not None else None, real_partial=pricing.parse_qty(v["g_rpart"]),
                second_real_full=int(srf) if srf is not None else None,
                second_real_partial=pricing.parse_qty(v["g_srpart"])))
        except pricing.LineError as e:
            raise pricing.LineError(f"{label}: {e}")
    return (day, int(acc) if acc.isdigit() else None, rows, (post.get("external_ref") or "").strip()[:60],
            (post.get("message") or "").strip()[:300])
