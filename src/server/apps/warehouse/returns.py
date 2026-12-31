"""T-107b parts 6, 7, 8 (owner, D-127) — READ ONLY: the unit price (فی) of a goods return, the rows of a purchase / return
inside a counterparty's history, and the purchase prices of the suppliers side by side. Everything comes from the
recorded purchase / invoice rows; nothing here writes or changes a stored figure.

Unit of a price: the price of ONE kg / liter / piece. A piece item that is BOUGHT by weight is returned by weight."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from . import pricing
from .models import Item, PurchaseLine


def sees_unit_price(user) -> bool:
    """THE rule of central.services.line_rows: only the owner and the central side see a price per kg / piece."""
    return bool(user.is_owner or user.acts_central)


def by_count(item) -> bool:
    """A return to the supplier of this item is counted (pieces), not weighed."""
    return item.is_piece and item.buy_unit != Item.BuyUnit.KG


def total(qty, unit_price):
    """THE ONE total of a return: weight (or count) × unit price, rounded once to a whole rial; None when one is missing."""
    if qty is None or unit_price is None:
        return None
    return pricing.rial(Decimal(qty) * unit_price)


def line_price(line):
    """The price of one kg / liter / piece in one purchase row, or None (a row of another unit than the item is returned in)."""
    if line.pack_content:
        return pricing.rial(Decimal(line.amount) / Decimal(line.qty)) if line.qty else None
    if line.buy_unit == Item.BuyUnit.PACK:
        return pricing.rial(Decimal(line.price) / Decimal(line.pack_size)) if line.pack_size else None
    if line.item.is_piece and (line.buy_unit != Item.BuyUnit.KG) != by_count(line.item):
        return None
    return line.price


@dataclass
class Found:
    price: int
    day: date
    supplier: str
    own: bool            # from the supplier the goods go back to


def _lines(item, day):
    """Live purchase rows of the item on or before `day`, newest first. A second-output row has no price of its own."""
    return (PurchaseLine.live().filter(item=item, parent__isnull=True, price__gt=0, purchase__entry__entry_date__lte=day)
            .select_related("item", "purchase__entry__account__counterparty")
            .order_by("-purchase__entry__entry_date", "-purchase__entry_id", "-id"))


def supplier_price(item, account, day):
    """Part 7: the last not-voided purchase of `item` from `account` on or before `day`; none = the last purchase of the
    item from anyone; none = None (typed by hand, never zero)."""
    if item is None or day is None:
        return None
    for qs, own in ((_lines(item, day).filter(purchase__entry__account=account) if account else None, True),
                    (_lines(item, day), False)):
        for line in (qs[:20] if qs is not None else ()):
            p = line_price(line)
            if p:
                e = line.purchase.entry
                return Found(p, e.entry_date, e.account.counterparty.name, own or (account is not None and e.account_id == account.pk))
    return None


def branch_price(item, location, day):
    """Part 7: the price of the item on this branch's last CONFIRMED invoice on or before `day` (an invoice given without
    charge is not a price); None without any."""
    from apps.central.models import CentralInvoiceLine
    if item is None or day is None:
        return None
    return (CentralInvoiceLine.live().filter(item=item, unit=item.unit, invoice__location=location, invoice__no_charge=False,
                                             invoice__invoice_date__lte=day, unit_price__gt=0)
            .order_by("-invoice__invoice_date", "-invoice_id", "-id").values_list("unit_price", flat=True).first())


# ------------------------------------------------------------------ part 6: the rows inside the history

def history_rows(entries, user) -> dict:
    """{entry pk: [{name, qty, unit, price, amount}]} of goods purchases and returns, read from the stored rows. {} for a
    user who may not see unit prices: nothing of it reaches their page."""
    if not sees_unit_price(user):
        return {}
    out = {}
    invoices = [e.pk for e in entries if e.kind == "invoice"]
    for l in (PurchaseLine.objects.filter(purchase__entry__in=invoices, superseded_at__isnull=True)
              .select_related("item", "purchase").order_by("sort_order", "id")):
        unit = (l.pack_name or "بسته") if l.pack_content else dict(Item.BuyUnit.choices).get(l.buy_unit, l.buy_unit)
        extra = f"{pricing.jalali.to_fa_digits(format(l.loose.normalize(), 'f'))} تکی" if l.pack_content and l.loose else ""
        out.setdefault(l.purchase.entry_id, []).append(
            {"name": l.name, "qty": l.packs if l.pack_content else l.qty, "unit": unit, "extra": extra,
             "price": None if l.parent_id else l.price, "amount": None if l.parent_id else l.amount,
             "part": bool(l.parent_id)})
    for e in entries:
        if e.kind == "supplier_return" and (e.stock_item_id or e.weight_kg is not None):
            weighed = e.weight_kg is not None
            out[e.pk] = [{"name": e.stock_item.name if e.stock_item_id else "بدون کالا", "extra": "", "part": False,
                          "qty": e.weight_kg if weighed else e.stock_qty,
                          "unit": "کیلو" if weighed else e.stock_item.unit_word, "price": e.unit_price, "amount": e.amount}]
    return out


# ------------------------------------------------------------------ part 8: suppliers side by side

def compared_items():
    """Items bought at least once, the chicken items first (by name; order only)."""
    ids = PurchaseLine.live().filter(item__isnull=False, parent__isnull=True).values("item_id")
    items = list(Item.objects.filter(pk__in=ids).order_by("group__sort_order", "sort_order", "id"))
    return sorted(items, key=lambda i: not any(w in i.name for w in ("مرغ", "جوجه")))


def compare(item, day):
    """[{supplier, price, day, diff}] — the LAST price of every supplier who sold the item, cheapest first; `diff` = how
    much more than the cheapest."""
    last = {}
    for line in _lines(item, day):
        acc = line.purchase.entry.account_id
        if acc not in last:
            p = line_price(line)
            if p:
                e = line.purchase.entry
                last[acc] = {"supplier": e.account.counterparty.name, "price": p, "day": e.entry_date}
    rows = sorted(last.values(), key=lambda r: (r["price"], r["supplier"]))
    for r in rows:
        r["diff"] = r["price"] - rows[0]["price"]
    return rows
