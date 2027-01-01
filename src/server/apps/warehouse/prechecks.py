"""T-107d (owner, D-129): the warnings BEFORE saving of the WAREHOUSE forms (core.prewarn — warn only, never block, never
change a figure). One function per kind of form; each returns a list of core.prewarn.Warn and is called right AFTER the
service saved, inside the same transaction (core.prewarn.saved). Limits: core.prewarn.LIMITS. Table: DEVELOPER_GUIDE §13.

Hidden figures: the computed stock is named only to the owner and, where it is not a count, to who may open that place's
stock page; a count is warned about without the computed figure (it must stay an honest count); an item of an
interchangeable group is never compared for staff (they do not know the group, T-095); yield, additives, overhead and
the screw appear only on owner pages."""
from decimal import Decimal

from apps.core import jalali, prewarn
from apps.core.money import format_amount
from apps.core.prewarn import LIMITS, Warn, against, rial


def _some(*warns):
    return [w for w in warns if w]


def _amount(item, qty):
    from . import stock
    return stock.amount_text(qty, stock.unit_flag(item))


def _num(x):
    return jalali.to_fa_digits(format(Decimal(x).normalize(), "f"))


# ------------------------------------------------------------------ quantities

def qty_far(item, qty, history, *, what="مقدار", field="qty"):
    """≥ qty_times × (or ≤ ÷ qty_times) the median of at least min_history earlier quantities of the same item and place."""
    from statistics import median
    hist = [Decimal(x) for x in history if x is not None and x > 0][:LIMITS["history_max"]]
    if qty is None or qty <= 0 or len(hist) < LIMITS["min_history"]:
        return None
    u, t = median(hist), LIMITS["qty_times"]
    if qty >= u * t:
        word, tail = "خیلی بیشتر از", "شاید بسته به‌جای واحد نوشته شده"
    elif qty * t <= u:
        word, tail = "خیلی کمتر از", "شاید تعداد بسته به‌جای واحد نوشته شده"
    else:
        return None
    return Warn("qty_far", f"{what} «{item.name}» ({_amount(item, qty)}) {word} همیشه ({_amount(item, u)}) است؛ {tail}.", field,
                against(f"{what} «{item.name}»", Decimal(qty), "معمول همیشه", u, lambda x: _amount(item, x)))


def _stock(place, item, day):
    """The computed stock at the end of `day`, or None (stock of the place off, unknown, or an interchangeable item)."""
    from . import parts, stock
    if place is None or item is None or not parts.place_on(place):
        return None
    s = stock.load(place, [item]).get(item.pk)
    return s.state(day).total if s is not None and not s.in_swap else None


def leaves_stock(user, place, item, day, qty, what, *, counted=True, field="qty"):
    """Goods leave a place that does not have them. counted = the saved record is already in the computed stock."""
    from . import access
    left = _stock(place, item, day)
    if left is None or not qty:
        return []
    left = left if counted else left - qty
    if left >= 0:
        return []
    text = f"با این {what} موجودی «{item.name}» منفی می‌شود"
    if access.can_open(user, "stock", place):
        text += f" (موجودی {_amount(item, left + qty)})" if left + qty > 0 else " (موجودی ندارد)"
    return [Warn("stock_negative", text + ".", field,
                 ((f"{what} «{item.name}»", _amount(item, qty)),
                  ("موجودی در آن لحظه", _amount(item, left + qty) if left + qty else "موجودی نداشت"),
                  ("بیشتر از موجودی", _amount(item, -left))))]


def supplier_return(user, entry):
    """«مرجوعی بار» with an item: leaves central's stock; far from the item's usual returned amount."""
    from apps.finance.goods import central_place
    from apps.parties.models import CounterpartyEntry
    if entry.stock_item is None:
        return []
    hist = (CounterpartyEntry.objects.filter(stock_item=entry.stock_item, kind=CounterpartyEntry.Kind.SUPPLIER_RETURN,
                                             is_void=False).exclude(pk=entry.pk).order_by("-entry_date", "-pk")
            .values_list("stock_qty", flat=True))
    return (_some(qty_far(entry.stock_item, entry.stock_qty, hist, what="مقدار برگشت"))
            + leaves_stock(user, central_place(), entry.stock_item, entry.entry_date, entry.stock_qty, "برگشت"))


def loan(user, row, qty=None, day=None):
    """«قرض کالا» (goods only): far from the usual loans of the same goods, the same loan twice, the lender's stock."""
    from apps.loans.models import GoodsLoan, Status, format_qty
    qty, day = Decimal(qty if qty is not None else row.quantity), day or row.loan_date
    live = GoodsLoan.objects.exclude(pk=row.pk).filter(status__in=(Status.PENDING, Status.APPROVED), unit=row.unit)
    same = live.filter(stock_item=row.stock_item) if row.stock_item_id else live.filter(goods=row.goods)
    hist = [Decimal(x) for x in same.order_by("-loan_date", "-pk").values_list("quantity", flat=True)[:LIMITS["history_max"]]]
    out = []
    if len(hist) >= LIMITS["min_history"]:
        from statistics import median
        u = median(hist)
        if qty >= u * LIMITS["qty_times"] or qty * LIMITS["qty_times"] <= u:
            word = "بیشتر" if qty > u else "کمتر"
            out.append(Warn("qty_far", f"مقدار «{row.goods}» ({format_qty(qty)} {row.unit}) خیلی {word} از همیشه "
                                       f"({format_qty(u)} {row.unit}) است.", "quantity",
                            against(f"قرض «{row.goods}»", qty, "معمول همیشه", u, lambda x: f"{format_qty(x)} {row.unit}")))
    if same.filter(lender=row.lender, borrower=row.borrower, loan_date=day, quantity=qty).exists():
        out.append(Warn("duplicate", f"همین روز همین قرض ({row.goods}، {format_qty(qty)} {row.unit}) ثبت شده است.", "quantity"))
    # a pending loan is not in the stock yet; an approved one being changed already is (with its old amount)
    more = qty - row.quantity if row.status == Status.APPROVED else qty
    if more > 0:
        out += leaves_stock(user, row.lender, row.stock_item, day, more, "قرض", counted=False, field="quantity")
    return out + _some(prewarn.old_day(day, field="loan_date"))


def waste(user, w):
    from .models import StockWaste
    hist = (StockWaste.objects.filter(location=w.location, item=w.item, is_void=False).exclude(pk=w.pk)
            .order_by("-day", "-pk").values_list("qty", flat=True))
    return (_some(qty_far(w.item, w.qty, hist, what="ضایعات"))
            + leaves_stock(user, w.location, w.item, w.day, w.qty, "ضایعات") + _some(prewarn.old_day(w.day, field="day")))


def back_waste(w):
    """«پشت‌چرخی»: kilos only; nothing about where it is deducted (staff never see that)."""
    from statistics import median
    from .models_swap import BackWaste
    hist = list(BackWaste.objects.filter(location=w.location, is_void=False).exclude(pk=w.pk)
                .order_by("-day", "-pk").values_list("kg", flat=True)[:LIMITS["history_max"]])
    far = None
    if len(hist) >= LIMITS["min_history"] and w.kg >= median(hist) * LIMITS["qty_times"]:
        far = Warn("qty_far", f"پشت‌چرخی ({_num(w.kg)} کیلو) خیلی بیشتر از همیشه ({_num(median(hist))} کیلو) است.", "kg",
                   against("پشت‌چرخی", w.kg, "معمول همیشه", median(hist), lambda x: f"{_num(x)} کیلو"))
    twin = BackWaste.objects.filter(location=w.location, is_void=False, day=w.day, kg=w.kg).exclude(pk=w.pk).exists()
    return _some(far, twin and Warn("duplicate", f"همین روز {_num(w.kg)} کیلو پشت‌چرخی ثبت شده است.", "kg"),
                 prewarn.old_day(w.day, field="day"))


def counts(user, place, day, done):
    """«شمارش»: far from the computed stock (≥ 1/count_part of it and ≥ count_min), or 0 although there is stock. The
    computed figure is written only for the owner."""
    from . import stock
    if not done:
        return []
    out, loaded = [], stock.load(place, [c.item for c in done])
    for c in done:
        s = loaded.get(c.item_id)
        if s is None or s.in_swap:
            continue
        d = s.diff(s.counts.get(day, c))
        if d is None:
            continue
        typed = stock.qty_of(c).total
        before = typed - d
        if before <= 0:
            continue
        empty = typed == 0 and before > LIMITS["count_empty_max"]
        if not empty and not (abs(d) >= LIMITS["count_min"] and abs(d) * LIMITS["count_part"] >= before):
            continue
        shown = f" ({_amount(c.item, before)})" if user.is_owner else ""
        text = (f"«{c.item.name}» صفر نوشته شده، ولی باید موجودی{shown} داشته باشد." if empty else
                f"شمارش «{c.item.name}» ({_amount(c.item, typed)}) با موجودی حساب‌شده{shown} خیلی فرق دارد؛ بسته و واحد را "
                f"یک بار دیگر ببینید.")
        out.append(Warn("count_far", text, f"q-{c.item_id}", against(f"شمارش «{c.item.name}»", typed, "موجودی حساب‌شده در آن لحظه",
                                                                     before, lambda x, i=c.item: _amount(i, x))))
    return out + _some(prewarn.old_day(day, field="day"))


# ------------------------------------------------------------------ purchase and sale of goods

def purchase(p, user):
    """«ثبت خرید»: a price beyond the owner's 25 % rule (warehouse.pricing.LOCK_PERCENT, T-094 — the same rule, now said
    before saving), a quantity far from the usual, the same document twice (T-075), an old day."""
    from apps.parties import services as parties
    from . import pricing
    from .models import PurchaseLine
    e, out = p.entry, []
    for l in p.current_lines():
        if l.item is None or l.parent_id:
            continue
        if l.price_kind == PurchaseLine.PriceKind.TYPED and l.qty:
            now, ref = pricing.rial(Decimal(l.amount) / l.qty), l.reference_price
            if pricing.beyond_lock(now, ref):
                out.append(Warn("price_far", f"قیمت هر {l.item.unit_word} «{l.item.name}» ({format_amount(now)} ریال) بیش از "
                                             f"{jalali.to_fa_digits(pricing.LOCK_PERCENT)}٪ با قیمت قبلی ({format_amount(ref)} "
                                             f"ریال) فرق دارد.", "price",
                                against(f"قیمت هر {l.item.unit_word} «{l.item.name}»", now, "قیمت قبلی", ref)))
        hist = (PurchaseLine.live().filter(item=l.item, parent__isnull=True).exclude(purchase=p)
                .order_by("-purchase__entry__entry_date", "-pk").values_list("qty", flat=True))
        out.append(qty_far(l.item, l.qty, hist, what="مقدار خرید"))
    same = parties.similar_purchase_message(
        parties.similar_purchases(e.account, e.entry_date, e.amount, exclude_pk=e.pk), e.entry_date)
    return _some(*out, Warn("duplicate", same, "account") if same else None, prewarn.old_day(e.entry_date, field="purchase_date"))


def _line_qty(l):
    return Decimal(l.pieces) if l.pieces is not None else l.qty_kg


def as_invoice(change):
    """A proposed edit with the fields of an invoice (`pk` = the invoice itself: never compared with itself)."""
    from types import SimpleNamespace
    return SimpleNamespace(pk=change.invoice_id, location=change.invoice.location, amount=change.amount,
                           computed_amount=change.computed_amount)


def sale(user, inv, lines, day, *, counted=True, items=None):
    """«فروش به شعبه» (item invoice): quantity far from the usual of this branch, central's stock, a typed total far from
    the computed one, the same invoice twice, an old day. `items` = only these changed (an edit)."""
    from apps.central.models import CentralInvoice, CentralInvoiceLine
    from apps.finance.goods import central_place
    out = []
    for l in lines:
        if items is not None and l.item.pk not in items:
            continue
        old = (CentralInvoiceLine.objects.filter(superseded_at__isnull=True, invoice__is_void=False,
                                                 invoice__location=inv.location, item=l.item, unit=l.unit)
               .exclude(invoice_id=inv.pk).order_by("-invoice__invoice_date", "-pk")[:LIMITS["history_max"]])
        q = _line_qty(l)
        out.append(qty_far(l.item, q, [_line_qty(x) for x in old]))
        out += leaves_stock(user, central_place(), l.item, day, q, "فروش") if counted else []
    twin = (CentralInvoice.objects.filter(location=inv.location, is_void=False, invoice_date=day, amount=inv.amount,
                                          origin=CentralInvoice.Origin.ITEMS).exclude(pk=inv.pk).exists()) if inv.amount else False
    return _some(*out,
                 prewarn.far_from_one(inv.amount, inv.computed_amount, what="مبلغ نوشته‌شده", field="final_amount",
                                      times=LIMITS["price_times"], than="مبلغ محاسبه‌شده"),
                 twin and Warn("duplicate", f"همین روز یک فاکتور کالا با همین مبلغ ({format_amount(inv.amount)} ریال) برای این "
                                            f"شعبه ثبت شده است.", "invoice_date",
                              (("این فاکتور", rial(inv.amount)), ("فاکتور قبلی همان روز", rial(inv.amount)))),
                 prewarn.old_day(day, field="invoice_date"))


# ------------------------------------------------------------------ definitions

def similar_name(name, names, what="کالایی"):
    """The same name written a little differently, or one inside the other (words shared by chance are no warning)."""
    from difflib import SequenceMatcher
    from .quick import _norm
    n = _norm(name)
    flat = n.replace(" ", "")
    for other in names:
        o = _norm(other)
        f = o.replace(" ", "")
        if not f or not flat:
            continue
        if f == flat or SequenceMatcher(None, f, flat).ratio() >= LIMITS["name_alike"]:
            return Warn("similar", f"{what} با نام نزدیک به این از قبل هست: «{other}». اگر همان است، دوباره تعریف نکنید.", "name",
                        (("نام نوشته‌شده", name), ("نام موجود", other)))
    return None


def _size(now, before, label, field):
    if now is None or not before or Decimal(now) == Decimal(before):
        return None
    now, before, t = Decimal(now), Decimal(before), LIMITS["size_times"]
    if now >= before * t or now * t <= before:
        return Warn("size_far", f"{label} ({_num(now)}) خیلی {'بیشتر' if now > before else 'کمتر'} از قبل ({_num(before)}) است.", field,
                    against(label, now, "مقدار قبلی", before, _num))
    return None


VERSION_SIZES = (("yield_kg", "کیلوی آماده از ۱۰۰ کیلو"), ("pack_kg", "وزن هر بسته"), ("pack_pieces", "تعداد در هر بسته"),
                 ("piece_kg", "وزن یک عدد"))


def item_state(item):
    """What an edit of an item is compared with (read BEFORE the save)."""
    from django.utils import timezone
    from . import pricing
    if item is None:
        return None
    v = pricing.version_for(item, timezone.localdate())
    return {"name": item.name, "unit": item.unit, "pack_name": item.pack_name, "pack_content": item.pack_content,
            "grams": item.grams_per_unit, "skewers": item.skewers_per_kg, "price": v.purchase_price if v else None,
            **{f: getattr(v, f) if v else None for f, _ in VERSION_SIZES}, "additives_cost": v.additives_cost if v else None,
            "overhead": v.overhead if v else None}


def item(user, it, before=None, version=None):
    """An item definition. `before` = item_state (None = a new item); `version` = the new price version, if one was made."""
    from django.utils import timezone
    from . import pricing, stock
    from .models import Item
    out = []
    if before is None or before["name"] != it.name:
        names = Item.objects.exclude(pk=it.pk).order_by("sort_order", "pk").values_list("name", flat=True)
        out.append(similar_name(it.name, names))
    b = before or {}
    out += [_size(it.pack_content, b.get("pack_content"), f"اندازه‌ی بسته‌ی «{it.name}»", "pack_content"),
            _size(it.grams_per_unit, b.get("grams"), f"گرم در هر {it.unit_word} «{it.name}»", "grams_per_unit")]
    pack_moved = before is not None and b["pack_content"] is not None and b["pack_content"] != it.pack_content
    if version is not None:
        out.append(prewarn.far_from_one(version.purchase_price, b.get("price"), what=f"قیمت خرید «{it.name}»", code="price_far",
                                        field="purchase_price", times=LIMITS["price_times"], than="قیمت قبلی"))
        for f, label in VERSION_SIZES:
            out.append(_size(getattr(version, f), b.get(f), f"{label} «{it.name}»", f))
        if user.is_owner:
            for f, label in (("overhead", "سهم هزینه‌ی مرکزی"), ("additives_cost", "هزینه‌ی افزودنی‌ها")):
                out.append(prewarn.far_from_one(getattr(version, f), b.get(f), what=label, field=f,
                                                times=LIMITS["price_times"], than="مقدار قبلی"))
        for f in ("pack_kg", "pack_pieces"):
            pack_moved = pack_moved or (b.get(f) is not None and getattr(version, f) is not None and b[f] != getattr(version, f))
        if not it.is_additive:
            out.append(_below_purchase(user, it, version, timezone.localdate(), pricing))
    far = [w for w in out if w and w.code == "size_far"]
    if pack_moved and not far and stock.has_records(it):
        out.append(Warn("size_far", f"اندازه‌ی بسته‌ی «{it.name}» عوض شد و این کالا سابقه دارد؛ ثبت‌های بعدی با اندازه‌ی تازه "
                                    f"حساب می‌شود.", "pack_kg"))
    return _some(*out)


def _below_purchase(user, it, version, today, pricing):
    price, inp = pricing.priced(it, version, max(today, version.effective_date or today))
    sale_ = price.per_kg if price.per_kg is not None else price.per_piece
    if sale_ is None or not inp.purchase or sale_ >= inp.purchase:
        return None
    text = f"قیمت فروش «{it.name}»"
    if user.is_owner:
        text += f" ({format_amount(sale_)} ریال) کمتر از قیمت خریدش ({format_amount(inp.purchase)} ریال) است."
    else:
        text += " کمتر از قیمت خریدش می‌شود."
    return Warn("below_cost", text, "purchase_price", against(f"قیمت فروش «{it.name}»", sale_, "قیمت خرید", inp.purchase))


def factor(it, before):
    """«سیخ از هر کیلو» far from the one before."""
    return _some(_size(it.skewers_per_kg, before, f"سیخ از هر کیلوی «{it.name}»", f"f-{it.pk}"))


def dish_rows(rows):
    """T-094 / T-095: 1 gram, kilo typed as gram, too many pieces (dishes.odd_rows). The same item twice stays a block."""
    from . import dishes
    return [Warn("dish_row", f"ردیف {jalali.to_fa_digits(n)}: {t}؛ مقدار درست است؟", f"r-{n - 1}-qty",
                 ((f"ردیف {jalali.to_fa_digits(n)}", t),))
            for n, t in dishes.odd_rows(rows)]


def pack_rows(rows):
    """T-110 part F: an amount that is hardly right for ONE receipt (many pieces, 1 gram or kilos, many skewers of one portion)."""
    def odd(r):
        if r.item is None:
            return r.qty > 10
        return r.qty > 20 if r.item.is_piece else not 2 <= r.qty <= 500
    return [Warn("pack_row", f"ردیف {jalali.to_fa_digits(n)}: {jalali.to_fa_digits(f'{r.qty.normalize():f}')} "
                 f"{'سیخ' if r.item is None else 'عدد' if r.item.is_piece else 'گرم'} برای یک بار؛ درست است؟", "qty",
                 ((f"ردیف {jalali.to_fa_digits(n)}، {r.item.name if r.item is not None else 'سیخ'}",
                   f"{_num(r.qty)} {'سیخ' if r.item is None else 'عدد' if r.item.is_piece else 'گرم'} برای یک بار"),))
            for n, r in enumerate(rows, 1) if odd(r)]


def dish_name(code, name):
    from . import dishes
    names = [r["name"] for r in dishes.dish_list() if r["code"] != code and r["name"]]
    return _some(similar_name(name, names, what="غذایی"))


def group(g):
    from .models import ItemGroup
    return _some(similar_name(g.name, ItemGroup.objects.exclude(pk=g.pk).order_by("sort_order", "pk")
                              .values_list("name", flat=True), what="گروهی"))


# ------------------------------------------------------------------ T-110 (D-130): «فاکتور خرید شعبه»

def goods_of(inv) -> dict:
    """{item id (or the typed name): quantity} of the live rows."""
    from .bought import name_key
    out = {}
    for l in inv.lines.all():
        if l.superseded_at is None:
            k = l.item_id or name_key(l.typed_name)
            out[k] = out.get(k, Decimal(0)) + l.qty
    return out


def _twin(inv, goods):
    """Another live invoice of this branch within NEAR days with the same total, or the same goods and quantities; else a
    typed INVOICE entry of the same supplier account with the same amount. Its own money record is no twin."""
    from datetime import timedelta
    from apps.parties.models import CounterpartyEntry
    from . import bought
    span = (inv.invoice_date - timedelta(days=bought.NEAR), inv.invoice_date + timedelta(days=bought.NEAR))
    tail = "اگر ثبت کنید یعنی این فاکتور دیگری است."
    for x in (bought.joined(bought.BranchInvoice.objects.filter(location=inv.location, is_void=False, invoice_date__range=span)
                            .exclude(pk=inv.pk)).prefetch_related("lines")):
        same = "با همین مبلغ" if x.total == inv.total else "با همین کالا و مقدار" if goods_of(x) == goods else ""
        if same:
            return Warn("duplicate", f"فاکتور «{x.supplier}» ({jalali.format_date(x.invoice_date)}، {format_amount(x.total)} ریال، ثبت "
                                     f"{x.created_by.label}) {same} هست. {tail}", "invoice_date",
                        (("این فاکتور", rial(inv.total)), ("فاکتور شبیه", f"«{x.supplier}»، {rial(x.total)}، {jalali.format_date(x.invoice_date)}"),
                         ("ثبت‌کننده‌ی قبلی", x.created_by.label)))
    if inv.account_id:
        e = (CounterpartyEntry.objects.filter(account=inv.account_id, kind=CounterpartyEntry.Kind.INVOICE, is_void=False,
                                              amount=inv.total, entry_date__range=span).exclude(pk=inv.entry_id).order_by("pk").first())
        if e is not None:
            return Warn("duplicate", f"در حساب «{inv.supplier}» یک فاکتور {format_amount(e.amount)} ریالی "
                                     f"({jalali.format_date(e.entry_date)}) هست. {tail}", "invoice_date",
                        (("این فاکتور", rial(inv.total)), (f"در حساب «{inv.supplier}»", f"{rial(e.amount)}، {jalali.format_date(e.entry_date)}")))
    return None


def branch_invoice(user, inv, old=None):
    """«ثبت فاکتور خرید»: another invoice like it, goods that came from central in the same days, a quantity / price far from
    THIS branch's own ones, and the usual money warnings of the record it made. `old` = goods_of + figures before an edit:
    then only what was changed is asked."""
    from datetime import timedelta
    from apps.central.models import CentralInvoiceLine
    from apps.finance import prechecks as money
    from . import bought
    from .models import BranchInvoiceLine
    lines = [l for l in inv.current_lines()]
    goods = goods_of(inv)
    old_goods = old["goods"] if old else {}
    moved = [l for l in lines if l.item_id and old_goods.get(l.item_id) != goods[l.item_id]] if old else [l for l in lines if l.item_id]
    if old and old["prices"] != {l.item_id: (l.price, l.price_per) for l in lines}:
        moved = [l for l in lines if l.item_id]
    figures = (inv.invoice_date, inv.total, goods)
    new = old is None or figures != (old["day"], old["total"], old_goods)
    twin = _twin(inv, goods) if new else None
    out = [twin]
    if moved:
        near = (inv.invoice_date - timedelta(days=bought.NEAR), inv.invoice_date + timedelta(days=bought.NEAR))
        came = sorted(set(CentralInvoiceLine.objects.filter(
            superseded_at__isnull=True, invoice__is_void=False, invoice__location=inv.location,
            invoice__invoice_date__range=near, item__in=[l.item_id for l in moved]).values_list("item__name", flat=True)))
        if came:
            out.append(Warn("from_central", f"«{'»، «'.join(came[:3])}» در همین چند روز با فاکتور مرکزی هم آمده است؛ بار مرکزی را "
                                            f"اینجا دوباره ثبت نکنید.", "b_item"))
    before = {}
    for x in (BranchInvoiceLine.live().filter(invoice__location=inv.location, item__in=[l.item_id for l in moved])
              .exclude(invoice=inv).order_by("-invoice__invoice_date", "-id").values("item_id", "qty", "amount")):
        before.setdefault(x["item_id"], []).append(x)
    for l in moved:
        hist = before.get(l.item_id, [])
        out.append(qty_far(l.item, l.qty, [x["qty"] for x in hist], field="b_loose"))
        if hist:
            last, now = Decimal(hist[0]["amount"]) / hist[0]["qty"], Decimal(l.amount) / l.qty
            out.append(prewarn.far_from_one(round(now), round(last), what=f"قیمت هر {l.item.unit_word} «{l.item.name}»", field="b_price",
                                            code="price_far", times=LIMITS["price_times"], than="آخرین خرید همین شعبه"))
    state = bought.state_of(inv)
    if new and state == bought.PAID:
        e = inv.expense
        if paid := bought.paid_already(inv):
            out.append(Warn("duplicate", paid, "money"))
        out += [w for w in money.expense(inv.location, e.payment_source, e.expense_date, e.amount, "", e.description, exclude=e.pk)
                if w.code != "old_day" and not (w.code == "duplicate" and twin)]
    elif new and state == bought.UNPAID:
        out += [w for w in money.supplier_invoice(inv.account, inv.invoice_date, inv.total, exclude=inv.entry_id)
                if w.code == "amount_far" or (w.code == "duplicate" and not twin)]
    return _some(*out, prewarn.old_day(inv.invoice_date, field="invoice_date") if old is None or old["day"] != inv.invoice_date else None)
