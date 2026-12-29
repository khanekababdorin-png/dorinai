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
    """Group / name / unit / active of the item + the price data (a change = a new version from «از تاریخ»).
    T-093g: which fields count depends on the group — cold storage: all; a simple group: buying unit, pack size, price
    type, starting price, overhead share, screw; additives: buying unit and starting price (warehouse.views.item)."""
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

    # T-093g (owner): the group is the FIRST field — one of the owner's groups, or a new group typed right here
    NEW_GROUP = "__new"
    group = forms.ChoiceField(label="گروه", choices=(), required=False)     # empty = the group the page opened with
    new_group = forms.CharField(label="نام گروه تازه", max_length=60, required=False,
                                widget=forms.TextInput(attrs={"autocomplete": "off"}))

    def __init__(self, *args, item=None, group=Item.Group.COLD, **kwargs):
        from .models import ItemGroup
        super().__init__(*args, **kwargs)
        self.group_code = group
        groups =[g for g in ItemGroup.objects.order_by("sort_order", "id")
                  if g.is_active or (item is not None and g.code == item.group_id)]
        self.group_list = groups
        self.fields["group"].choices = [(g.code, g.name + ("" if g.is_active else " (خاموش)")) for g in groups] + [
            (self.NEW_GROUP, "+ گروه تازه")]
        self.fields["unit"].required = False          # a group with a fixed unit sets it (warehouse.services.save_item)
        qs = Item.objects.filter(group=Item.Group.COLD, is_active=True)
        if item is not None:
            qs = (qs | Item.objects.filter(pk=item.second_output_id)).exclude(pk=item.pk) if item.second_output_id                 else qs.exclude(pk=item.pk)
        self.fields["second_output"].queryset = qs.order_by("sort_order", "id")
        self.fields["second_output"].required = False
        self.fields["purchase_price"].label = "قیمت خرید (ریال)"

    def clean(self):
        d = super().clean()
        if d.get("group") == self.NEW_GROUP and not (d.get("new_group") or "").strip():
            self.add_error("new_group", "نام گروه تازه را بنویسید.")
        return d

    def kind_of(self, code):
        """cold / additive / goods (a simple group) of a chosen group code («+ گروه تازه» = goods)."""
        return code if code in (Item.Group.COLD, Item.Group.ADDITIVE) else "goods"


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


class GroupForm(forms.Form):
    """T-093g (owner): one warehouse group — name, order, on / off, how and when it is counted."""
    name = forms.CharField(label="نام گروه", max_length=60, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    sort_order = forms.IntegerField(label="ترتیب (عدد کمتر = اول)", min_value=0, max_value=99999, required=False,
                                    widget=forms.TextInput(attrs={"inputmode": "numeric", "dir": "ltr", "autocomplete": "off"}))
    is_active = forms.BooleanField(label="روشن (در فرم‌های ثبت دیده می‌شود)", required=False, initial=True)
    count_method = forms.ChoiceField(label="روش شمارش", choices=(), widget=forms.RadioSelect)
    count_rhythm = forms.ChoiceField(label="زمان شمارش", choices=(), widget=forms.RadioSelect)

    def __init__(self, *args, group=None, **kwargs):
        from .models import ItemGroup
        initial = kwargs.pop("initial", None) or {}
        if group is not None:
            initial = {"name": group.name, "sort_order": group.sort_order, "is_active": group.is_active,
                       "count_method": group.count_method, "count_rhythm": group.count_rhythm, **initial}
        else:
            initial = {"count_method": ItemGroup.Method.PACKS, "count_rhythm": ItemGroup.Rhythm.WEEKLY, "is_active": True,
                       **initial}
        super().__init__(*args, initial=initial, **kwargs)
        self.group = group
        self.fields["count_method"].choices = ItemGroup.Method.choices
        self.fields["count_rhythm"].choices = ItemGroup.Rhythm.choices
        if group is None:
            del self.fields["sort_order"], self.fields["is_active"]
        elif group.is_system:
            del self.fields["is_active"]             # «سردخانه» / «افزودنی‌ها» are never switched off

    def clean(self):
        d = super().clean()
        g = self.group
        if g is not None:
            if "is_active" not in self.fields:
                d["is_active"] = True
        return d


class CmItemForm(forms.Form):
    """T-094 (pilot): a new item by the central manager — name, group (goods groups only), unit, buying unit, price type,
    the purchase price of a «ثابت» item and the pack size. Nothing else of the price data."""
    name = forms.CharField(label="نام کالا", max_length=100)
    group = forms.ChoiceField(label="گروه")
    unit = forms.ChoiceField(label="واحد", choices=[("kg", "کیلو"), ("piece", "عدد")])
    buy_unit = forms.ChoiceField(label="واحد خرید", choices=[])
    price_type = forms.ChoiceField(label="نوع قیمت", choices=[("daily", "روز (در هر خرید نوشته می‌شود)"), ("fixed", "ثابت")])
    price = None
    pack = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from apps.core.fields import AmountField
        from .groups import goods_groups
        from .models import Item
        self.fields["group"].choices = [(g.code, g.name) for g in goods_groups()]
        self.fields["buy_unit"].choices = Item.BuyUnit.choices
        self.fields["price"] = AmountField(label="قیمت خرید «ثابت» (ریال، هر کیلو یا هر عدد)", required=False)
        self.fields["pack"] = QtyField(label="اندازهٔ بسته (کیلو، یا تعداد برای کالای عددی)")

    def clean(self):
        d = super().clean()
        if d.get("price") is not None and d.get("price_type") != "fixed":
            self.add_error("price", "قیمت خرید فقط برای کالای «ثابت» اینجا نوشته می‌شود.")
        if d.get("unit") == "piece" and d.get("pack") is not None and d["pack"] != d["pack"].to_integral_value():
            self.add_error("pack", "تعداد در هر بسته باید عدد صحیح باشد.")
        return d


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


ROW_KEYS = ("g_item", "g_name", "g_qty", "g_price", "g_second", "g_rfull", "g_rpart", "g_srfull", "g_srpart",
            "g_packs", "g_content", "g_loose")      # T-105: packages, content of this line, loose units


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
        if not v["g_item"] and not any(v[k] for k in ("g_name", "g_qty", "g_price", "g_packs", "g_loose")):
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
                second_real_partial=pricing.parse_qty(v["g_srpart"]),
                packs=int(pk) if (pk := pricing.parse_qty(v["g_packs"], whole=True)) is not None else None,
                loose=pricing.parse_qty(v["g_loose"]), content=pricing.parse_qty(v["g_content"])))
        except pricing.LineError as e:
            raise pricing.LineError(f"{label}: {e}")
    return (day, int(acc) if acc.isdigit() else None, rows, (post.get("external_ref") or "").strip()[:60],
            (post.get("message") or "").strip()[:300])
