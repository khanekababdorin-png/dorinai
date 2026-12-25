"""T-092 (owner, D-108): the owner's item form and the parser of the «فروش به شعبه» rows. Every field may be empty."""
from decimal import Decimal, InvalidOperation

from django import forms

from apps.core import jalali
from apps.core.fields import AmountField, JalaliDateField
from apps.core.money import parse_amount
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
                                   choices=[("", "—")] + list(ItemVersion.PriceType.choices))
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
