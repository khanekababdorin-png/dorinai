"""T-092 (owner, D-108): THE ONE price rule of the warehouse items and of an item invoice line. Read only.

    selling price per ready kg = ((100 × purchase price + additives cost) ÷ ready kg from 100 kg + overhead share)
                                 × (1 + screw ÷ 100)
    piece item: price of one piece = selling price per ready kg × usual kg of one piece

Rounding (owner left the choice to Claude Code; reported in T-092): every price is computed exactly (Decimal) and
rounded ONCE, half up, to a whole rial — first the price per kg; the piece price is the ROUNDED per-kg price × kg of
one piece, rounded again; a pack = the rounded unit price × pack size, rounded. So every number a person sees can be
re-calculated by hand from the numbers above it.

A line of an item invoice:
    kg item    : total kg = full packs × pack kg + partial kg
                 amount   = full packs × pack amount + round(price per kg × partial kg)
    piece item : pieces   = full packs × pieces per pack + partial pieces (whole pieces)
                 amount   = full packs × pack amount + partial pieces × price of one piece
A missing field is never taken as zero: the price is None and `missing` names the empty fields («داده ثبت نشده»).

T-093a (owner) — where the purchase price and the additives cost come from (inputs_for, THE one place; the live price
on every page and the price stored on a branch invoice line both come from it):
    purchase price  «ثابت» item: always the owner's price (the version in force).
                    «روز» item (and any item without a type) and every additive: the quantity-weighted average price of
                    the LATEST purchase day on or before the day (latest_purchase_price); without any purchase, the
                    owner's starting price (the version in force). A new version of the owner never brings back an old
                    purchase price: purchases are read independently of versions.
    additives cost  the version has additive rows: Σ amount × latest price of each additive (rounded once, half up);
                    no rows: the version's typed «هزینهٔ افزودنی‌ها». A row without any price: no additives cost (the
                    owner's page names the additive; everyone else sees only «قیمت افزودنی‌ها»), never blocks.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db.models import F, Max, Q

from apps.core import jalali
from apps.core.names import OWNER
from .models import Item, ItemVersion, VersionAdditive

HUNDRED = Decimal(100)
LABELS = {
    "purchase_price": "قیمت خرید هر کیلو", "yield_kg": "کیلوی آماده از ۱۰۰ کیلو", "additives_cost": "هزینهٔ افزودنی‌ها",
    "overhead": "سهم هزینهٔ مرکزی", "screw_percent": "پیچ تنظیم", "piece_kg": "وزن معمول یک عدد",
    "pack_kg": "وزن هر بسته", "pack_pieces": "تعداد در هر بسته",
}


ADDITIVES_MISSING = "قیمت افزودنی‌ها"     # what a non-owner may ever see about a missing additive price
_KEEP = object()                          # price_of / compute_line: "use the version's own value"


class LineError(ValueError):
    """A line that cannot be priced / counted (shown to the user; nothing is saved)."""


def rial(x) -> int:
    """Exact value → whole rial, half up (the ONE rounding of the warehouse)."""
    return int(Decimal(x).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def versions_for(items, day) -> dict:
    """THE ONE rule of the version in force on `day`, for a list of items in one query (T-109): {item id: version or
    None}. The latest effective date ≤ day («از ابتدا» = before every date); on the same date the one recorded last."""
    items = [i for i in items if i is not None]
    qs = ItemVersion.objects.filter(item__in=[i.pk for i in items]).order_by()
    if day is not None:
        qs = qs.filter(Q(effective_date__isnull=True) | Q(effective_date__lte=day))
    best = {}
    for v in qs:
        rank = (v.effective_date is not None, v.effective_date or date.min, v.pk)
        if v.item_id not in best or rank > best[v.item_id][0]:
            best[v.item_id] = (rank, v)
    out = {}
    for i in items:
        out[i.pk] = v = best[i.pk][1] if i.pk in best else None
        if v is not None:
            v.item = i
    return out


def version_for(item, day):
    """One item: `versions_for` for a single item. None when the item has no version yet."""
    return None if item is None else versions_for([item], day)[item.pk]


@dataclass
class Price:
    per_kg: int | None = None           # selling price per ready kg
    per_piece: int | None = None        # piece items
    pack: int | None = None             # one full pack
    missing: list = field(default_factory=list)       # labels of the empty fields the price needs
    pack_missing: list = field(default_factory=list)
    _piece: bool = False

    @property
    def unit_price(self):
        """Price of the item's unit: one piece for a piece item, one kg otherwise."""
        return self.per_piece if self._piece else self.per_kg


def is_simple(item) -> bool:
    """T-093g: an item of a simple goods group (not cold storage, not an additive). Its price uses the SAME formula; an
    empty yield counts as 100 kg ready from 100 kg and an empty additives cost as none, so they have no effect; a piece
    item without a usual piece weight is priced per piece (its purchase price is per piece)."""
    return item is not None and item.is_goods and not item.is_cold


def per_pack(item, version) -> bool:
    """T-093g: a simple-rule version of an item bought per pack (its prices are per unit, purchases per pack)."""
    return version is not None and version.simple and item.buy_unit == Item.BuyUnit.PACK


def price_of(version, unit=None, *, purchase=_KEEP, additives=_KEEP, additives_label=None) -> Price:
    """Prices of one version (None + the missing fields when data is not enough). T-093a: `purchase` / `additives`
    replace the version's own purchase price / additives cost (inputs_for gives them; a branch invoice line gives the
    values it stored). `additives_label`: what to name a missing additives cost (default: the field label)."""
    unit = unit or (version.item.unit if version is not None else Item.Unit.KG)
    p = Price(_piece=unit == Item.Unit.PIECE)
    if version is None:
        p.missing = ["مشخصات کالا ثبت نشده"]
        p.pack_missing = list(p.missing)
        return p
    simple = version.simple          # the rule the version was made with (never the item's current group)
    vals ={f: getattr(version, f) for f in ItemVersion.PRICE_FIELDS}
    if purchase is not _KEEP:
        vals["purchase_price"] = purchase
    if additives is not _KEEP:
        vals["additives_cost"] = additives
    if simple:              # T-093g: the same formula; an empty yield / additives cost has no effect
        if vals["yield_kg"] is None:
            vals["yield_kg"] = HUNDRED
        if vals["additives_cost"] is None:
            vals["additives_cost"] = 0
    per_unit = simple and p._piece and version.piece_kg is None      # T-093g: priced per piece directly
    p.missing = [(additives_label or LABELS[f]) if f == "additives_cost" else LABELS[f]
                 for f in ItemVersion.PRICE_FIELDS if vals[f] is None]
    if p._piece and version.piece_kg is None and not per_unit:
        p.missing.append(LABELS["piece_kg"])
    if p._piece:
        p.pack_missing = [] if version.pack_pieces else [LABELS["pack_pieces"]]
    else:
        p.pack_missing = [] if version.pack_kg else [LABELS["pack_kg"]]
    if all(vals[f] is not None for f in ItemVersion.PRICE_FIELDS):
        exact = ((HUNDRED * vals["purchase_price"] + vals["additives_cost"]) / Decimal(vals["yield_kg"])
                 + vals["overhead"]) * (1 + Decimal(vals["screw_percent"]) / HUNDRED)
        if per_unit:
            p.per_piece = rial(exact)
        else:
            p.per_kg = rial(exact)
            if p._piece and version.piece_kg is not None:
                p.per_piece = rial(p.per_kg * Decimal(version.piece_kg))
    unit_price = p.unit_price
    if unit_price is not None and not p.pack_missing:
        p.pack = rial(unit_price * (Decimal(version.pack_pieces) if p._piece else Decimal(version.pack_kg)))
    return p


def parse_qty(raw, *, whole=False):
    """«۱٫۵» / «1.5» / «1/5» → Decimal; empty → None. whole=True: pieces (no fraction)."""
    s = jalali.to_ascii_digits(str(raw if raw is not None else "")).strip()
    s = s.replace("٫", ".").replace("/", ".").replace("،", ".").replace(",", ".")
    if not s:
        return None
    try:
        v = Decimal(s)
    except InvalidOperation:
        raise LineError("عدد نامعتبر است (مثلاً ۲ یا ۱٫۵).")
    if not v.is_finite() or v < 0:
        raise LineError("عدد منفی مجاز نیست.")
    if whole and v != v.to_integral_value():
        raise LineError("تعداد عدد باید عدد صحیح باشد.")
    if v != v.quantize(Decimal("0.001")):
        raise LineError("حداکثر سه رقم اعشار.")
    if v > Decimal("999999"):
        raise LineError("عدد خیلی بزرگ است.")
    return v


@dataclass
class LineCalc:
    """One computed line (what is stored on central.CentralInvoiceLine)."""
    item: Item
    version: ItemVersion | None
    unit: str
    full_packs: int
    partial: Decimal | None
    pack_size: Decimal | None
    piece_kg: Decimal | None
    qty_kg: Decimal | None
    pieces: int | None
    unit_price: int | None
    pack_amount: int | None
    amount: int | None              # computed amount of the line (None = no price)
    missing: list = field(default_factory=list)
    purchase_price: int | None = None       # T-093a: the purchase price used (stored on the line)
    additives_cost: int | None = None       # T-093a: the additives cost used (stored on the line; OWNER ONLY)

    def as_json(self):
        s = lambda x: None if x is None else str(x)     # noqa: E731
        return {"item": self.item.pk, "version": self.version.pk if self.version else None, "full_packs": self.full_packs,
                "partial": s(self.partial), "purchase": self.purchase_price, "additives": self.additives_cost}


def compute_line(item, version, full_packs, partial, *, purchase=_KEEP, additives=_KEEP) -> LineCalc:
    """Count and price one line. `full_packs` int ≥ 0, `partial` Decimal or None (kg, or pieces for a piece item).
    T-093a: `purchase` / `additives` = the values to price with (inputs_for, or what a line already stored)."""
    piece = item.unit == Item.Unit.PIECE
    if full_packs < 0:
        raise LineError("تعداد بسته منفی نمی‌شود.")
    if piece and partial is not None and partial != partial.to_integral_value():
        raise LineError(f"«{item.name}»: تعداد عدد باید عدد صحیح باشد.")
    if not full_packs and not partial:
        raise LineError(f"«{item.name}»: تعداد بسته یا مقدار بستهٔ ناقص را بنویسید.")
    pack_size = None
    if version is not None:
        pack_size = Decimal(version.pack_pieces) if (piece and version.pack_pieces) else (
            Decimal(version.pack_kg) if (not piece and version.pack_kg) else None)
    if full_packs and pack_size is None:
        raise LineError(f"«{item.name}»: {'تعداد در هر بسته' if piece else 'وزن هر بسته'} ثبت نشده است؛ مقدار را در "
                        f"«بستهٔ ناقص» بنویسید یا {OWNER} اندازهٔ بسته را ثبت کند.")
    pr = price_of(version, item.unit, purchase=purchase, additives=additives, additives_label=ADDITIVES_MISSING)
    used_purchase = (version.purchase_price if version is not None else None) if purchase is _KEEP else purchase
    used_additives = (version.additives_cost if version is not None else None) if additives is _KEEP else additives
    piece_kg = Decimal(version.piece_kg) if (version is not None and version.piece_kg is not None) else None
    part = partial or Decimal(0)
    if piece:
        pieces = int(full_packs * (pack_size or 0) + part)
        qty_kg = (Decimal(pieces) * piece_kg) if piece_kg is not None else None
        unit_price = pr.per_piece
        amount = None if unit_price is None else full_packs * (pr.pack or 0) + int(part) * unit_price
    else:
        pieces = None
        qty_kg = full_packs * (pack_size or 0) + part
        unit_price = pr.per_kg
        amount = None if unit_price is None else full_packs * (pr.pack or 0) + rial(unit_price * part)
    return LineCalc(item=item, version=version, unit=item.unit, full_packs=full_packs, partial=partial,
                    pack_size=pack_size, piece_kg=piece_kg, qty_kg=qty_kg, pieces=pieces, unit_price=unit_price,
                    pack_amount=pr.pack, amount=amount, missing=pr.missing, purchase_price=used_purchase,
                    additives_cost=used_additives)


def total_of(lines) -> int | None:
    """Σ of the lines' computed amounts; None if any line has no price (the amount is then typed by hand)."""
    if not lines or any(l.amount is None for l in lines):
        return None
    return sum(l.amount for l in lines)


def sale_items():
    """T-093g: the items «فروش به شعبه» offers: active items of every switched-on group but the additives."""
    return (Item.objects.filter(is_active=True, group__is_active=True).exclude(group=Item.Group.ADDITIVE)
            .select_related("group").order_by("group__sort_order", "sort_order", "id"))


def catalog(day, *, show_purchase=False):
    """What the sale form needs for the live total, per ACTIVE GOODS item (never an additive; T-093g: every switched-on
    group, each row carries its group code for the group buttons), priced on `day`
    with inputs_for (the same calculation the saved line uses). NEVER the screw, the yield, the additives or the
    overhead (only the owner sees those, on «کالاها و قیمت‌ها»). `show_purchase`: central manager / owner only."""
    out, items = [], list(sale_items())
    figures = priced_many(items, day)
    for it in items:
        v, pr, inp = figures[it.pk]
        row = {"id": it.pk, "name": it.name, "unit": it.unit, "piece": it.is_piece, "group": it.group_id,
               "pack": str(v.pack_pieces if it.is_piece else v.pack_kg) if v and (v.pack_pieces if it.is_piece else v.pack_kg) else "",
               "unit_price": (pr.per_piece if it.is_piece else pr.per_kg) or "", "pack_amount": pr.pack or "",
               "per_kg": pr.per_kg or ""}
        if show_purchase:
            row["purchase"] = inp.purchase if inp.purchase is not None else ""
        out.append(row)
    return out


# ------------------------------------------------------------------ T-093a: purchase price and additives cost

def _is_fixed(version):
    return version is not None and version.price_type == ItemVersion.PriceType.FIXED


def uses_owner_price(item, version) -> bool:
    """«ثابت» goods item (T-093g: every group but the additives): the purchase price is ALWAYS the owner's (never typed
    when the owner has defined it)."""
    return item is not None and item.is_goods and _is_fixed(version)


def owner_buy_price(item, version):
    """The owner's «ثابت» price per BUYING unit (what a purchase row is priced with). T-093g: a simple item bought per
    pack = the owner's price per unit × the pack size (None when the pack size is not recorded)."""
    if version is None or version.purchase_price is None:
        return None
    if per_pack(item, version):
        size = pack_size_of(item, version)
        return rial(Decimal(version.purchase_price) * size) if size else None
    return version.purchase_price


def latest_purchases(items, day, exclude_purchase=None) -> dict:
    """{item id: (price, date)} of the latest purchase day on or before `day`, for a list of items in two queries
    (T-109): the quantity-weighted average of that day's live purchase rows (rounded once, half up); (None, None)
    without any purchase. `exclude_purchase`: a purchase being edited is left out (the 25 % lock compares with the
    OTHER purchases)."""
    from .models import PurchaseLine
    ids = [i.pk for i in items if i is not None]
    out = {pk: (None, None) for pk in ids}
    if not ids or day is None:
        return out
    qs = PurchaseLine.live().filter(item_id__in=ids, purchase__entry__entry_date__lte=day).order_by()
    if exclude_purchase is not None:
        qs = qs.exclude(purchase=exclude_purchase)
    last = dict(qs.values("item_id").annotate(d=Max("purchase__entry__entry_date")).values_list("item_id", "d"))
    sums = {pk: [Decimal(0), Decimal(0)] for pk in last}
    if last:
        for line in (qs.filter(purchase__entry__entry_date__in=set(last.values()))
                     .annotate(day=F("purchase__entry__entry_date")).only("item_id", "qty", "price", "amount", "pack_content")):
            if line.day == last[line.item_id]:
                sums[line.item_id][0] += Decimal(line.qty)
                sums[line.item_id][1] += line.base_money()   # T-105: a package line = its exact amount (price is per package)
    for pk, (qty, money) in sums.items():
        if qty > 0:
            out[pk] = (rial(money / qty), last[pk])
    return out


def latest_purchase(item, day, exclude_purchase=None):
    """One item: `latest_purchases` for a single item."""
    return (None, None) if item is None else latest_purchases([item], day, exclude_purchase)[item.pk]


def latest_purchase_price(item, day, exclude_purchase=None):
    return latest_purchase(item, day, exclude_purchase)[0]


def starting_price(item, day):
    """The owner's price in force on `day` (the version's purchase price)."""
    v = version_for(item, day)
    return v.purchase_price if v is not None else None


def reference_prices(items, day, exclude_purchase=None) -> dict:
    """What a typed purchase price is compared with (25 % lock) and what a «روز» item / additive is priced with, for a
    list of items (T-109): {item id: the latest purchase day's price, else the owner's starting price}. None = no
    earlier price."""
    items = [i for i in items if i is not None]
    latest = latest_purchases(items, day, exclude_purchase)
    versions = versions_for([i for i in items if latest[i.pk][0] is None], day)
    out = {}
    for i in items:
        p, v = latest[i.pk][0], versions.get(i.pk)
        if p is None and v is not None and v.purchase_price is not None:
            p = v.purchase_price
            if per_pack(i, v):
                size = pack_size_of(i, v)        # T-093g: the owner's price is per unit
                p = rial(Decimal(p) * size) if size else None
        out[i.pk] = p
    return out


def reference_price(item, day, exclude_purchase=None):
    """One item: `reference_prices` for a single item."""
    return None if item is None else reference_prices([item], day, exclude_purchase)[item.pk]


def additives_costs(versions, day) -> list:
    """For a list of versions (T-109), in the same order: (additives cost for 100 kg bought or None, [names of the
    additives without any price]). OWNER-ONLY data: the names are shown on the owner's item page only."""
    rows = {}
    ids = [v.pk for v in versions if v is not None and v.pk]
    for r in VersionAdditive.objects.filter(version_id__in=ids).select_related("additive") if ids else ():
        rows.setdefault(r.version_id, []).append(r)
    prices = reference_prices({r.additive_id: r.additive for rs in rows.values() for r in rs}.values(), day) if rows else {}
    out = []
    for v in versions:
        mine = rows.get(v.pk, []) if v is not None and v.pk else []
        if not mine:
            out.append((v.additives_cost if v is not None else None, []))
            continue
        total, missing = Decimal(0), []
        for r in mine:
            price = prices[r.additive_id]
            if price is None:
                missing.append(r.additive.name)
            else:
                total += Decimal(r.amount) * price
        out.append((None if missing else rial(total), missing))
    return out


def additives_cost_for(version, day):
    """One version: `additives_costs` for a single version."""
    return additives_costs([version], day)[0]


def pack_size_of(item, version):
    """The pack size of the version in the item's unit (kg, or pieces), or None."""
    if version is None:
        return None
    raw = version.pack_pieces if item.is_piece else version.pack_kg
    return Decimal(raw) if raw else None


def per_unit_of_pack(item, version, pack_price):
    """T-093g: a simple item bought per pack is priced per unit = the pack's purchase price ÷ the pack size (rounded once,
    half up). None when the pack size is not recorded (the owner's starting price is used instead)."""
    size = pack_size_of(item, version)
    return rial(Decimal(pack_price) / size) if size else None


@dataclass
class Inputs:
    purchase: int | None
    additives: int | None
    additives_missing: list = field(default_factory=list)    # OWNER ONLY (additive names)
    purchase_from: str = ""                                  # "owner" / "purchase" / ""
    purchase_day: object = None


def inputs_many(pairs, day) -> list:
    """THE ONE place of the purchase price and the additives cost an item is priced with on `day`: one Inputs per
    (item, version) of `pairs`, in the same order, everything read together (T-109)."""
    pairs = list(pairs)
    latest = latest_purchases([i for i, v in pairs if not uses_owner_price(i, v)], day)
    out = []
    for (item, version), (additives, missing) in zip(pairs, additives_costs([v for _, v in pairs], day)):
        if uses_owner_price(item, version):
            purchase, src, pday = version.purchase_price, "owner", None
        else:
            purchase, pday = latest.get(item.pk, (None, None)) if item is not None else (None, None)
            src = "purchase"
            if purchase is not None and per_pack(item, version):
                purchase = per_unit_of_pack(item, version, purchase)     # T-093g: bought per pack, priced per unit
            if purchase is None:
                purchase, src, pday = (version.purchase_price if version is not None else None), "owner", None
        if purchase is None:
            src = ""
        out.append(Inputs(purchase=purchase, additives=additives, additives_missing=missing, purchase_from=src,
                          purchase_day=pday))
    return out


def inputs_for(item, version, day) -> Inputs:
    """One item: `inputs_many` for a single item."""
    return inputs_many([(item, version)], day)[0]


def priced_many(items, day) -> dict:
    """T-109: {item id: (version in force, Price, Inputs)} of a list of items on `day` — the calculation of `priced`,
    read together. For every page that shows the prices of a list."""
    items = list(items)
    versions = versions_for(items, day)
    return {i.pk: (versions[i.pk], *_priced(i, versions[i.pk], inp))
            for i, inp in zip(items, inputs_many([(i, versions[i.pk]) for i in items], day))}


def _priced(item, version, inp):
    return price_of(version, item.unit if item else None, purchase=inp.purchase, additives=inp.additives,
                    additives_label=ADDITIVES_MISSING), inp


def priced(item, version, day) -> tuple:
    """(Price, Inputs) of a cold item on `day` with inputs_for — for the owner's pages (the names of additives without
    a price are in Inputs.additives_missing; Price.missing names only «قیمت افزودنی‌ها»)."""
    return _priced(item, version, inputs_for(item, version, day))


LOCK_PERCENT = 25          # T-093a (owner): fixed rule in the code, not a setting


def beyond_lock(price, reference) -> bool:
    """True when `price` differs from `reference` by MORE than 25 % (no reference = no check)."""
    if reference is None or reference <= 0 or price is None:
        return False
    return abs(price - reference) * 100 > LOCK_PERCENT * reference
