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
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db.models import F, Q

from apps.core import jalali
from .models import Item, ItemVersion

HUNDRED = Decimal(100)
LABELS = {
    "purchase_price": "قیمت خرید هر کیلو", "yield_kg": "کیلوی آماده از ۱۰۰ کیلو", "additives_cost": "هزینهٔ افزودنی‌ها",
    "overhead": "سهم هزینهٔ مرکزی", "screw_percent": "پیچ تنظیم", "piece_kg": "وزن معمول یک عدد",
    "pack_kg": "وزن هر بسته", "pack_pieces": "تعداد در هر بسته",
}


class LineError(ValueError):
    """A line that cannot be priced / counted (shown to the user; nothing is saved)."""


def rial(x) -> int:
    """Exact value → whole rial, half up (the ONE rounding of the warehouse)."""
    return int(Decimal(x).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def version_for(item, day):
    """The version in force on `day`: the latest effective date ≤ day («از ابتدا» = before every date); on the same
    date the one recorded last. None when the item has no version yet."""
    qs = ItemVersion.objects.filter(item=item)
    if day is not None:
        qs = qs.filter(Q(effective_date__isnull=True) | Q(effective_date__lte=day))
    return qs.order_by(F("effective_date").desc(nulls_last=True), "-id").first()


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


def price_of(version, unit=None) -> Price:
    """Prices of one version (None + the missing fields when data is not enough)."""
    unit = unit or (version.item.unit if version is not None else Item.Unit.KG)
    p = Price(_piece=unit == Item.Unit.PIECE)
    if version is None:
        p.missing = ["مشخصات کالا ثبت نشده"]
        p.pack_missing = list(p.missing)
        return p
    p.missing = [LABELS[f] for f in ItemVersion.PRICE_FIELDS if getattr(version, f) is None]
    if p._piece and version.piece_kg is None:
        p.missing.append(LABELS["piece_kg"])
    if p._piece:
        p.pack_missing = [] if version.pack_pieces else [LABELS["pack_pieces"]]
    else:
        p.pack_missing = [] if version.pack_kg else [LABELS["pack_kg"]]
    if all(getattr(version, f) is not None for f in ItemVersion.PRICE_FIELDS):
        exact = ((HUNDRED * version.purchase_price + version.additives_cost) / Decimal(version.yield_kg)
                 + version.overhead) * (1 + Decimal(version.screw_percent) / HUNDRED)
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

    def as_json(self):
        s = lambda x: None if x is None else str(x)     # noqa: E731
        return {"item": self.item.pk, "version": self.version.pk if self.version else None, "full_packs": self.full_packs,
                "partial": s(self.partial)}


def compute_line(item, version, full_packs, partial) -> LineCalc:
    """Count and price one line. `full_packs` int ≥ 0, `partial` Decimal or None (kg, or pieces for a piece item)."""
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
                        f"«بستهٔ ناقص» بنویسید یا مالک اندازهٔ بسته را ثبت کند.")
    pr = price_of(version, item.unit)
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
                    pack_amount=pr.pack, amount=amount, missing=pr.missing)


def total_of(lines) -> int | None:
    """Σ of the lines' computed amounts; None if any line has no price (the amount is then typed by hand)."""
    if not lines or any(l.amount is None for l in lines):
        return None
    return sum(l.amount for l in lines)


def catalog(day, *, show_purchase=False):
    """What the sale form needs for the live total, per ACTIVE item, priced on `day`. NEVER the screw, the yield, the
    additives or the overhead (only the owner sees those, on «کالاها و قیمت‌ها»). `show_purchase`: central manager /
    owner only."""
    out = []
    for it in Item.objects.filter(is_active=True).order_by("sort_order", "id"):
        v = version_for(it, day)
        pr = price_of(v, it.unit)
        row = {"id": it.pk, "name": it.name, "unit": it.unit, "piece": it.is_piece,
               "pack": str(v.pack_pieces if it.is_piece else v.pack_kg) if v and (v.pack_pieces if it.is_piece else v.pack_kg) else "",
               "unit_price": (pr.per_piece if it.is_piece else pr.per_kg) or "", "pack_amount": pr.pack or "",
               "per_kg": pr.per_kg or ""}
        if show_purchase:
            row["purchase"] = v.purchase_price if v and v.purchase_price is not None else ""
        out.append(row)
    return out
