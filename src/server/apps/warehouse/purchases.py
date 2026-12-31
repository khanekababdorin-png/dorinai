"""T-093a (owner) — «ثبت خرید»: central purchases by item. THE writing rules of a goods purchase.

* ONE purchase = exactly ONE supplier invoice entry (parties.CounterpartyEntry, kind invoice, on the supplier's CENTRAL
  account), created / corrected / voided through parties.services.save_entry / void_entry in the SAME transaction as
  the rows. That entry stays the only record of the debt; its amount = Σ of the rows. There is NO payment here: the
  purchase form has no payment field and never creates a payment (payments stay exactly as before: Fatemi's expense
  form with the central counterparty, POS rows of the cash report).
* Prices (warehouse.pricing, one place): «ثابت» cold item → the owner's price (not editable); «روز» item / additive /
  any item without a type → typed on each purchase. An item that is not in the list → name + quantity + price typed.
* 25 % lock (fixed rule; T-094: under the owner switch «دسترسی باز پایلوت» the central side is warned and saves): a typed «روز» / additive price more than 25 % away from the last purchase day
  (or the owner's starting price) is refused for the central side — correct it or send it to the owner
  (PurchaseDraft, not in any debt until the owner approves). The owner may save a real special price (marked). No
  earlier price = no check. An edited purchase is left out of its own comparison.
* Ready packs: ready kg = raw kg × the owner's yield ÷ 100; full packs + one partial pack with its real weight (piece
  items: pieces from the usual piece weight). The central side may correct the count: both numbers are kept. No yield /
  piece weight = the count is typed (or left empty); never blocks.
* «Second output» (owner's link between two items): part of the raw kg goes to the other item — one raw price, the
  money stays on the parent row; each product has its own yield and packs.
* Goods and debt always together: create / edit / void / the owner's full delete and restore (owner.delete) change the
  entry and its rows in one transaction; no other path may change only the amount of such an entry (parties.services
  .save_entry / void_entry, the ✎ editor, the T-075 pages and the full delete of a counterparty refuse or lead here).
* Additives: names may appear in this form (Central buys them) but never in the entry's description (branch managers
  can read central supplier entries), never in a log.
"""
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.money import format_amount
from apps.core.names import named, named_now
from . import pricing
from .models import Item, ItemVersion, Purchase, PurchaseDraft, PurchaseLine

Q3 = Decimal("0.001")
HUNDRED = Decimal(100)


class PriceLocked(BusinessError):
    """At least one typed price is beyond the 25 % lock (central side): nothing is saved."""

    def __init__(self, messages):
        self.lock_messages = list(messages)
        super().__init__(" ".join(self.lock_messages))


@dataclass
class RowInput:
    item_id: int | None = None
    name: str = ""                   # an item that is not in the list
    qty: Decimal | None = None
    price: int | None = None         # typed price per buying unit (ignored for a «ثابت» item with the owner's price)
    second: Decimal | None = None    # raw kg to the «second output» item (parent item only)
    real_full: int | None = None     # corrected count (None + None = the computed count)
    real_partial: Decimal | None = None
    second_real_full: int | None = None
    second_real_partial: Decimal | None = None
    # T-105 (D-122): a packaged item — packages + loose units; the content of THIS line (prefilled, changeable)
    packs: int | None = None
    loose: Decimal | None = None
    content: Decimal | None = None

    def as_json(self):
        s = lambda x: None if x is None else str(x)     # noqa: E731
        return {"item": self.item_id, "name": self.name, "qty": s(self.qty), "price": self.price,
                "second": s(self.second), "real_full": self.real_full, "real_partial": s(self.real_partial),
                "second_real_full": self.second_real_full, "second_real_partial": s(self.second_real_partial),
                "packs": self.packs, "loose": s(self.loose), "content": s(self.content)}

    @classmethod
    def from_json(cls, d):
        dec = lambda x: None if x in (None, "") else Decimal(x)     # noqa: E731
        return cls(item_id=d.get("item"), name=d.get("name") or "", qty=dec(d.get("qty")), price=d.get("price"),
                   second=dec(d.get("second")), real_full=d.get("real_full"), real_partial=dec(d.get("real_partial")),
                   second_real_full=d.get("second_real_full"), second_real_partial=dec(d.get("second_real_partial")),
                   packs=d.get("packs"), loose=dec(d.get("loose")), content=dec(d.get("content")))

    @property
    def by_package(self):
        """Packages were typed (with a content): qty = packs × content + loose, price = per package."""
        return self.content is not None and self.content > 0 and (self.packs is not None or self.loose is not None)


@dataclass
class Count_:
    """The ready count of one product (cold items only)."""
    output_qty: Decimal | None = None
    yield_kg: Decimal | None = None
    ready_kg: Decimal | None = None
    pack_size: Decimal | None = None
    piece_kg: Decimal | None = None
    piece: bool = False
    calc_full: int | None = None
    calc_partial: Decimal | None = None
    real_full: int | None = None
    real_partial: Decimal | None = None
    missing: str = ""                 # why nothing was computed («بازده ثبت نشده» …)


@dataclass
class RowPlan:
    n: int
    item: Item | None
    name: str
    version: ItemVersion | None
    qty: Decimal
    price: int | None
    amount: int | None
    price_kind: str
    owner_price_missing: bool = False
    special: bool = False
    reference: int | None = None
    lock: str = ""
    warn: str = ""                     # T-094 pilot: beyond the lock, saved with this warning (owner sees it)
    count: Count_ | None = None
    child: "RowPlan | None" = None
    second_item: Item | None = None
    pack_name: str = ""                # T-105: a package line (name, content, packages, loose)
    pack_content: Decimal | None = None
    packs: int | None = None
    loose: Decimal | None = None
    unit_price: Decimal | None = None  # exact price per item unit (amount ÷ qty): compared, averaged — never money


def _dec_show(x):
    return jalali.to_fa_digits(format(Decimal(x).normalize(), "f")).replace(".", "٫")


def unit_label(item):
    return item.get_buy_unit_display() if item is not None else "واحد"


# ------------------------------------------------------------------ counting

def count_output(item, version, output_qty, real_full=None, real_partial=None) -> Count_:
    """Ready kg and packs of one cold product from `output_qty` raw (buying units). Never raises for missing owner
    data: the count is then None and `missing` says why (the central side types the count, or leaves it empty)."""
    c = Count_(output_qty=output_qty, piece=item.is_piece)
    if version is not None:
        c.yield_kg = version.yield_kg
        c.piece_kg = version.piece_kg
        c.pack_size = Decimal(version.pack_pieces) if (item.is_piece and version.pack_pieces) else (
            Decimal(version.pack_kg) if (not item.is_piece and version.pack_kg) else None)
    if c.yield_kg is None:
        c.missing = "بازده ثبت نشده"
    elif item.is_piece and c.piece_kg is None:
        c.missing = "وزن معمول یک عدد ثبت نشده"
    elif output_qty is not None:
        c.ready_kg = (Decimal(output_qty) * Decimal(c.yield_kg) / HUNDRED).quantize(Q3)
        if item.is_piece:
            _split(c, int((c.ready_kg / Decimal(c.piece_kg)).to_integral_value(rounding=ROUND_FLOOR)))
        else:
            _split(c, c.ready_kg)
    return _apply_real(item, c, real_full, real_partial)


def _split(c, total):
    """Full packs + one partial pack of `total` (kg, or whole pieces) — the same split for every group."""
    if c.piece:
        total = int(total)
        if c.pack_size:
            c.calc_full = total // int(c.pack_size)
            c.calc_partial = Decimal(total - c.calc_full * int(c.pack_size))
        else:
            c.calc_full, c.calc_partial = 0, Decimal(total)
    else:
        if c.pack_size:
            c.calc_full = int((total / c.pack_size).to_integral_value(rounding=ROUND_FLOOR))
            c.calc_partial = (total - c.calc_full * c.pack_size).quantize(Q3)
        else:
            c.calc_full, c.calc_partial = 0, Decimal(total).quantize(Q3)
    if c.calc_partial is not None and c.calc_partial == 0:
        c.calc_partial = None


def count_simple(item, version, qty, real_full=None, real_partial=None) -> Count_:
    """T-093g: what one purchase row of a SIMPLE goods item adds to the stock (no yield, no processing): the quantity
    itself when it is bought in the unit it is counted in; a pack bought = the pack size; otherwise nothing is computed
    (`missing`) and the central side types the real count, as for a cold item without a yield."""
    c = Count_(piece=item.is_piece, pack_size=pricing.pack_size_of(item, version))
    total = None
    if item.buy_unit == item.unit:
        total = Decimal(qty)
    elif item.buy_unit == Item.BuyUnit.PACK and c.pack_size:
        total = Decimal(qty) * c.pack_size
    else:
        c.missing = "واحد خرید با واحد شمارش یکی نیست" if item.buy_unit != Item.BuyUnit.PACK else "اندازهٔ بسته ثبت نشده"
    if total is not None and item.is_piece and total != total.to_integral_value():
        c.missing, total = "تعداد عدد صحیح نیست", None
    if total is not None:
        _split(c, total)
    return _apply_real(item, c, real_full, real_partial)


def count_package(item, content, packs, loose) -> Count_:
    """T-105 (D-122): a package line adds its packages AS BOUGHT (size = this line's content) + the loose units: one
    stock, packages of different sizes kept apart (warehouse.stock)."""
    c = Count_(piece=item.is_piece, pack_size=Decimal(content))
    c.calc_full = int(packs or 0)
    c.calc_partial = Decimal(loose) if loose else None
    if item.is_piece and c.calc_partial is not None and c.calc_partial != c.calc_partial.to_integral_value():
        raise BusinessError(f"«{item.name}»: تعداد تکی باید عدد صحیح باشد.")
    if item.is_piece and Decimal(content) != Decimal(content).to_integral_value():
        raise BusinessError(f"«{item.name}»: محتوای هر {item.pack_name or 'بسته'} باید عدد صحیح باشد.")
    c.real_full, c.real_partial = c.calc_full, c.calc_partial
    return c


def package_amount(packs, loose, content, pack_price) -> int:
    """T-105: the EXACT line total = packages × price of one package + loose × (price ÷ content), rounded ONCE (half up).
    This integer is what the supplier debt adds; nothing is rounded again later."""
    exact = Decimal(packs or 0) * pack_price + Decimal(loose or 0) * Decimal(pack_price) / Decimal(content)
    return pricing.rial(exact)


def _apply_real(item, c, real_full, real_partial):
    if real_full is None and real_partial is None:
        c.real_full, c.real_partial = c.calc_full, c.calc_partial
    else:
        if item.is_piece and real_partial is not None and real_partial != real_partial.to_integral_value():
            raise BusinessError(f"«{item.name}»: تعداد عدد باید عدد صحیح باشد.")
        if real_full and not c.pack_size:
            raise BusinessError(f"«{item.name}»: اندازهٔ بسته ثبت نشده؛ مقدار را در «ناقص» بنویسید.")
        c.real_full, c.real_partial = int(real_full or 0), (real_partial or None)
    return c


def count_text(c: Count_) -> str:
    """«۳ بسته + ۲٫۴ کیلو» (or pieces); «—» when nothing is known."""
    if c is None:
        return ""
    full, part = c.real_full, c.real_partial
    if full is None and part is None:
        return "—"
    bits = []
    if full:
        bits.append(f"{jalali.to_fa_digits(full)} بسته")
    if part:
        bits.append(f"{_dec_show(part)} {'عدد' if c.piece else 'کیلو'}")
    return " + ".join(bits) or "۰"


def real_ready_kg(line) -> Decimal | None:
    """Ready kg from the REAL count of a stored line (for the average real yield)."""
    if line.real_full_packs is None and line.real_partial is None:
        return None
    full, part = line.real_full_packs or 0, Decimal(line.real_partial or 0)
    if full and not line.pack_size:
        return None
    if line.item.is_piece:
        if not line.piece_kg:
            return None
        return (Decimal(full) * Decimal(line.pack_size or 0) + part) * Decimal(line.piece_kg)
    return Decimal(full) * Decimal(line.pack_size or 0) + part


# ------------------------------------------------------------------ planning (one calculation: preview AND save)

def _old_special(purchase):
    """item id → price of rows of the purchase being edited that the owner approved beyond the lock."""
    if purchase is None:
        return {}
    return {l.item_id: l.price for l in purchase.current_lines() if l.special_price and l.item_id and l.parent_id is None}


def plan(day, inputs, *, user, purchase=None, preview=False):
    """Price, count and check every row. Returns (rows, errors, locks). Never writes. `preview`: a row that is still
    incomplete gives a message instead of stopping (the live page).
    The live page (preview_json) and the save use THIS function, so the page shows exactly what is stored."""
    rows, errors, locks = [], [], []
    seen = set()
    old_special = _old_special(purchase)
    kept_items = {l.item_id for l in purchase.current_lines()} if purchase is not None else set()
    for n, ri in enumerate(inputs, start=1):
        label = f"ردیف {jalali.to_fa_digits(n)}"
        item = None
        if ri.item_id:
            item = Item.objects.filter(pk=ri.item_id).select_related("second_output").first()
            if item is None or (not item.is_active and item.pk not in kept_items):
                errors.append(f"{label}: کالا را از فهرست انتخاب کنید.")
                continue
            if item.pk in seen:
                errors.append(f"«{item.name}» دو بار آمده است؛ هر کالا یک ردیف.")
                continue
            seen.add(item.pk)
        elif not (ri.name or "").strip():
            errors.append(f"{label}: کالا را انتخاب کنید یا نام کالای تازه را بنویسید.")
            continue
        name = item.name if item else ri.name.strip()[:100]
        # T-105 (D-122): a packaged item typed in packages (+ loose units) with this line's content; an empty content
        # never blocks — the quantity is then typed in the item's unit (the normal path below)
        # decided by the ROW's own data (finance review): an edited package line stays a package line even when the
        # item's usual package was cleared later — never qty × package price
        pkg = item is not None and not item.is_cold and item.buy_unit == item.unit and ri.by_package
        qty = ri.qty
        if pkg:
            if (ri.packs or 0) < 0 or (ri.loose is not None and ri.loose < 0):
                errors.append(f"«{name}»: تعداد بسته و تکی نمی‌تواند منفی باشد.")
                continue
            qty = (Decimal(ri.packs or 0) * Decimal(ri.content) + Decimal(ri.loose or 0)).quantize(Q3)
        if qty is None or qty <= 0:
            errors.append(f"«{name}»: مقدار خرید را بنویسید.")
            continue
        version = pricing.version_for(item, day) if item is not None else None
        price, kind, owner_missing, reference, lock = ri.price, PurchaseLine.PriceKind.TYPED, False, None, ""
        unit_price = None
        if item is not None and pricing.uses_owner_price(item, version):
            if pricing.owner_buy_price(item, version) is not None:
                price, kind = pricing.owner_buy_price(item, version), PurchaseLine.PriceKind.FIXED
                if pkg:                       # the owner's price is per unit: one package = price × content
                    price = pricing.rial(Decimal(price) * Decimal(ri.content))
            else:
                owner_missing = True          # «ثابت» but the owner has not defined the price: typed + notice
        elif item is not None:
            reference = pricing.reference_price(item, day, exclude_purchase=purchase)
            # T-105: the 25 % lock compares the price PER UNIT (a carton of 1000 is no price jump against one of 500)
            compare = price
            if pkg and price is not None and price > 0:
                compare = Decimal(package_amount(ri.packs, ri.loose, ri.content, price)) / qty
            if price is not None and pricing.beyond_lock(compare, reference) and old_special.get(item.pk) != price:
                lock = (f"«{name}»: قیمت هر {item.unit_word} {format_amount(pricing.rial(compare))} ریال بیش از ۲۵٪ با "
                        f"قیمت قبلی ({format_amount(reference)} ریال) فرق دارد.")
        valid = price is not None and price > 0
        if not valid and not preview:
            what = (item.pack_name or "بسته") if pkg else unit_label(item)
            errors.append(f"«{name}»: قیمت هر {what} را بنویسید.")
        if valid:
            amount = package_amount(ri.packs, ri.loose, ri.content, price) if pkg else pricing.rial(Decimal(qty) * price)
            if pkg and kind == PurchaseLine.PriceKind.FIXED:     # the owner's price per unit × qty, rounded ONCE
                amount = pricing.rial(Decimal(pricing.owner_buy_price(item, version)) * qty)
            unit_price = Decimal(amount) / qty if pkg else Decimal(price)
        row = RowPlan(n=n, item=item, name=name, version=version, qty=qty, price=price if valid else None,
                      amount=amount if valid else None, price_kind=kind,
                      owner_price_missing=owner_missing, reference=reference, unit_price=unit_price)
        if pkg:
            row.pack_name, row.pack_content = item.pack_name or "بسته", Decimal(ri.content)
            row.packs, row.loose = int(ri.packs or 0), (Decimal(ri.loose) if ri.loose else None)
        rows.append(row)
        if lock:
            if getattr(user, "is_owner", False):
                row.special = True            # the owner records a real special price (marked)
            elif pilot_open():
                # T-094 (owner, «دسترسی باز پایلوت»): warn, save normally, list it for the owner — never waits
                row.warn = lock + named_now(" ثبت می‌شود و مالک آن را در «در انتظار شما» می‌بیند.")
            else:
                row.lock = lock
                locks.append(lock)
        # T-093g: the counting rule follows the price version of the purchase day (a simple-rule version = no yield),
        # so editing an old purchase after a group move counts its rows exactly as before
        simple_rule = item is not None and (version.simple if version is not None else pricing.is_simple(item))
        if item is not None and item.is_goods and not simple_rule and (item.is_cold or version is not None):
            try:
                second_qty = ri.second if (item.second_output_id and ri.second) else None
                if second_qty is not None and second_qty > ri.qty:
                    raise BusinessError(f"«{item.second_output.name}» بیشتر از کل خرید «{name}» است.")
                own = ri.qty - (second_qty or 0)
                row.count = count_output(item, version, own, ri.real_full, ri.real_partial)
                if second_qty:
                    sec = item.second_output
                    sv = pricing.version_for(sec, day)
                    row.second_item = sec
                    row.child = RowPlan(n=n, item=sec, name=sec.name, version=sv, qty=second_qty, price=row.price,
                                        amount=0, price_kind=kind, owner_price_missing=owner_missing,
                                        count=count_output(sec, sv, second_qty, ri.second_real_full,
                                                           ri.second_real_partial))
            except BusinessError as e:
                errors.append(str(e))
        elif item is not None:          # T-093g: a simple-rule version; T-095 part C: an additive is stocked too
            try:
                row.count = (count_package(item, ri.content, ri.packs, ri.loose) if pkg else
                             count_simple(item, version, qty, ri.real_full, ri.real_partial))
            except BusinessError as e:
                errors.append(str(e))
    if not rows and not errors:
        errors.append("حداقل یک ردیف کالا با مقدار و قیمت بنویسید.")
    return rows, errors, locks


def total_of(rows):
    if not rows or any(r.amount is None for r in rows):
        return None
    return sum(r.amount for r in rows)


def description_of(rows) -> str:
    """The entry's شرح: goods item names only (T-093g: every group but the additives) — an additive or a new name is
    only counted (branch managers may read central supplier entries; no additive name may reach them)."""
    names = [r.name for r in rows if r.item is not None and r.item.is_goods]
    others = len(rows) - len(names)
    text = "خرید کالا: " + ("، ".join(names) if names else "")
    if others:
        text += ("، " if names else "") + f"{jalali.to_fa_digits(others)} قلم دیگر"
    return text[:300]


# ------------------------------------------------------------------ access

def can_write(user, purchase=None) -> bool:
    """The same writers as a central purchase invoice (parties.services.can_write_central_purchase): the owner (any
    purchase, any day); the central side (central manager, a partner on the central pages) — its own, in the window."""
    from apps.parties.services import can_write_central_purchase
    return can_write_central_purchase(user, purchase.entry if purchase is not None else None)


def is_goods(entry) -> bool:
    return entry is not None and entry.pk is not None and Purchase.objects.filter(entry_id=entry.pk).exists()


# ------------------------------------------------------------------ writing

def _write_lines(request, purchase, rows):
    now = timezone.now()
    PurchaseLine.objects.filter(purchase=purchase, superseded_at__isnull=True).update(
        superseded_at=now, superseded_by=request.user)
    order = 0
    for r in rows:
        parent = _create_line(request, purchase, r, None, order)
        order += 1
        if r.child is not None:
            _create_line(request, purchase, r.child, parent, order)
            order += 1


def _create_line(request, purchase, r, parent, order):
    c = r.count or Count_()
    return PurchaseLine.objects.create(
        purchase=purchase, item=r.item, typed_name="" if r.item else r.name, parent=parent, version=r.version,
        buy_unit=r.item.buy_unit if r.item else Item.BuyUnit.KG, qty=r.qty, price=r.price, amount=r.amount or 0,
        price_kind=r.price_kind, owner_price_missing=r.owner_price_missing, special_price=r.special,
        lock_warned=bool(r.warn),
        reference_price=r.reference, output_qty=c.output_qty, yield_kg=c.yield_kg, ready_kg=c.ready_kg,
        pack_size=c.pack_size, piece_kg=c.piece_kg, calc_full_packs=c.calc_full, calc_partial=c.calc_partial,
        real_full_packs=c.real_full, real_partial=c.real_partial, sort_order=order, created_by=request.user,
        pack_name=r.pack_name, pack_content=r.pack_content, packs=r.packs, loose=r.loose)


def _lines_snapshot(purchase):
    return [l.snapshot() for l in purchase.current_lines()] if purchase is not None else None


@transaction.atomic
def save_purchase(request, *, account, purchase=None, day, rows, external_ref="", client_token=None,
                  draft=None) -> Purchase:
    """Create or correct a goods purchase: the rows + ONE supplier invoice entry (save_entry) in one transaction.
    Raises BusinessError (PriceLocked for the 25 % lock). `draft`: the owner approves a PurchaseDraft."""
    from apps.parties import services as parties
    from apps.parties.models import CounterpartyEntry
    user = request.user
    if purchase is not None:
        purchase = Purchase.objects.select_for_update().select_related("entry__account").get(pk=purchase.pk)
        if purchase.entry.is_void:
            raise BusinessError("این خرید باطل شده است.")
        account = purchase.entry.account          # another supplier = void and record again
    if account is None or not account.is_central:
        raise BusinessError("تأمین‌کننده را از فهرست تأمین‌کنندگان مرکزی انتخاب کنید.")
    if not can_write(user, purchase):
        raise BusinessError(named("این خرید را فقط مالک یا مدیر مرکزی (خرید خودش، در بازهٔ مجاز) ثبت یا اصلاح می‌کند."))
    if day is None:
        raise BusinessError("تاریخ خرید را انتخاب کنید.")
    if purchase is None and client_token:
        done = CounterpartyEntry.objects.filter(client_token=client_token).first()
        if done is not None:
            if done.created_by_id != user.pk or not is_goods(done):
                raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
            return done.goods                     # double click / resubmit: recorded once
    planned, errors, locks = plan(day, rows, user=user, purchase=purchase)
    if errors:
        raise BusinessError(" ".join(errors))
    if locks:
        raise PriceLocked(locks)
    total = total_of(planned)
    if not total or total <= 0:
        raise BusinessError("جمع خرید باید بیشتر از صفر باشد.")
    before = _lines_snapshot(purchase)
    entry = parties.save_entry(request, acc=account, entry=purchase.entry if purchase else None,
                               kind=CounterpartyEntry.Kind.INVOICE, entry_date=day, amount=total,
                               description=description_of(planned), external_ref=external_ref or "",
                               client_token=client_token if purchase is None else None, goods=True)
    if purchase is None:
        purchase = Purchase.objects.create(entry=entry, created_by=user)
        action = "warehouse.purchase.create"
    else:
        action = "warehouse.purchase.update"
    _write_lines(request, purchase, planned)
    if action == "warehouse.purchase.update":
        close_stale_drafts(request, purchase, keep=draft)       # T-101 (D-119)
    from apps.finance.goods import fill_unpriced
    fill_unpriced(request)            # T-101 (D-119): a purchase price can make an exit's price valid for its day
    specials = sum(1 for r in planned if r.special)
    audit.log(request, action, obj=purchase, before={"lines": before} if before is not None else None,
              after={"entry": entry.pk, "amount": total, "lines": _lines_snapshot(purchase)},
              summary=f"{'خرید کالا' if before is None else 'اصلاح خرید کالا'} {format_amount(total)} ریال — "
                      f"{account.counterparty.name} — {jalali.format_date(day)}"
                      + (f" — {jalali.to_fa_digits(specials)} قیمت ویژهٔ تأییدشدهٔ مالک" if specials else "")
                      + (" (تأیید درخواست مدیر مرکزی)" if draft is not None else ""))
    return purchase


@transaction.atomic
def void_purchase(request, purchase, reason):
    """Void the purchase = void its ONE entry (the rows have no state of their own and leave every reading with it)."""
    from apps.parties import services as parties
    purchase = Purchase.objects.select_for_update().select_related("entry__account").get(pk=purchase.pk)
    if not can_write(request.user, purchase):
        raise BusinessError(named("این خرید قابل ابطال نیست (ثبت مالک، یا خارج از بازهٔ مجاز)."))
    parties.void_entry(request, purchase.entry, reason, goods=True)
    close_stale_drafts(request, purchase)                      # T-101 (D-119)
    return purchase


# ------------------------------------------------------------------ sent to the owner (25 % lock)

@transaction.atomic
def send_to_owner(request, *, account, day, rows, external_ref="", message="", edit_of=None, client_token=None):
    """The central side sends a purchase whose price is beyond the lock to the owner. NOT in any debt or stock."""
    user = request.user
    if user.is_owner:
        raise BusinessError(named("مالک خودش قیمت ویژه را ثبت می‌کند."))
    if edit_of is not None:
        account = edit_of.entry.account
    if not can_write(user, edit_of) or account is None or not account.is_central:
        raise BusinessError(named("فرستادن برای مالک فقط برای خرید مرکزی ممکن است."))
    if client_token:
        done = PurchaseDraft.objects.filter(client_token=client_token).first()
        if done is not None:
            if done.created_by_id != user.pk:
                raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
            return done
    planned, errors, locks = plan(day, rows, user=user, purchase=edit_of)
    if errors:
        raise BusinessError(" ".join(errors))
    if not locks:
        raise BusinessError("قیمت‌ها در محدودهٔ مجاز است؛ خرید را مستقیم ثبت کنید.")
    d = PurchaseDraft.objects.create(account=account, purchase_date=day, payload=[r.as_json() for r in rows],
                                     external_ref=(external_ref or "")[:60], message=(message or "").strip()[:300],
                                     edit_of=edit_of, created_by=user, client_token=client_token or None)
    audit.log(request, "warehouse.purchase.sent_to_owner", obj=d, after=d.snapshot(),
              summary=f"خرید {account.counterparty.name} ({jalali.format_date(day)}) با قیمت بیرون از ۲۵٪ برای "
                      f"تأیید مالک فرستاده شد (در بدهی حساب نمی‌شود)")
    return d


def _require_owner(user):
    if not getattr(user, "is_owner", False):
        raise PermissionDenied


STALE_NOTE = "خرید بعد از این درخواست اصلاح یا باطل شد؛ درخواست بسته شد."


def close_stale_drafts(request, purchase, keep=None) -> int:
    """T-101 (owner, D-119): an open request to EDIT `purchase` was made from an older state of it — after the purchase
    is edited or voided on any path, it is closed (never approved over the newer purchase: stock and debt). Audited."""
    n = 0
    for d in (PurchaseDraft.objects.select_for_update().filter(edit_of=purchase, status=PurchaseDraft.Status.PENDING)
              .exclude(pk=getattr(keep, "pk", None))):
        before = d.snapshot()
        d.status, d.decision_note = PurchaseDraft.Status.REJECTED, STALE_NOTE
        d.decided_by, d.decided_at = request.user, timezone.now()
        d.save(update_fields=["status", "decision_note", "decided_by", "decided_at"])
        audit.log(request, "warehouse.purchase.draft_closed", obj=d, before=before, after=d.snapshot(),
                  summary=STALE_NOTE)
        n += 1
    return n


def draft_is_stale(draft) -> bool:
    """An old open request (made before T-101) whose purchase was edited or voided after it was sent."""
    if draft.edit_of is None:
        return False
    from apps.core.models import AuditLog
    if draft.edit_of.entry.is_void:
        return True
    return AuditLog.objects.filter(object_type="Purchase", object_id=str(draft.edit_of_id),
                                   action="warehouse.purchase.update", created_at__gt=draft.created_at).exists()


@transaction.atomic
def approve_draft(request, draft):
    """Owner: record the purchase as sent (through save_purchase; the owner's save marks the special prices).
    T-101: None = the request was made from an older state of the purchase and is closed instead (nothing recorded)."""
    _require_owner(request.user)
    draft = PurchaseDraft.objects.select_for_update().get(pk=draft.pk)
    if draft.status != PurchaseDraft.Status.PENDING:
        raise BusinessError("این درخواست قبلاً بررسی شده است.")
    if draft_is_stale(draft):          # T-101: never overwrite a newer purchase silently — close it, one short line
        close_stale_drafts(request, draft.edit_of)
        return None
    p = save_purchase(request, account=draft.account, purchase=draft.edit_of, day=draft.purchase_date,
                      rows=[RowInput.from_json(r) for r in draft.payload], external_ref=draft.external_ref,
                      draft=draft)
    before = draft.snapshot()
    draft.status, draft.purchase = PurchaseDraft.Status.APPROVED, p
    draft.decided_by, draft.decided_at = request.user, timezone.now()
    draft.save(update_fields=["status", "purchase", "decided_by", "decided_at"])
    audit.log(request, "warehouse.purchase.draft_approved", obj=draft, before=before, after=draft.snapshot(),
              summary=f"قیمت ویژهٔ خرید {draft.account.counterparty.name} ({jalali.format_date(draft.purchase_date)}) "
                      f"تأیید و ثبت شد")
    return p


@transaction.atomic
def reject_draft(request, draft, note=""):
    _require_owner(request.user)
    draft = PurchaseDraft.objects.select_for_update().get(pk=draft.pk)
    if draft.status != PurchaseDraft.Status.PENDING:
        raise BusinessError("این درخواست قبلاً بررسی شده است.")
    before = draft.snapshot()
    draft.status, draft.decision_note = PurchaseDraft.Status.REJECTED, (note or "").strip()[:300]
    draft.decided_by, draft.decided_at = request.user, timezone.now()
    draft.save(update_fields=["status", "decision_note", "decided_by", "decided_at"])
    audit.log(request, "warehouse.purchase.draft_rejected", obj=draft, before=before, after=draft.snapshot(),
              summary=f"درخواست قیمت ویژهٔ خرید {draft.account.counterparty.name} رد شد؛ چیزی ثبت نشد")
    return draft


# ------------------------------------------------------------------ owner: waiting items

def unknown_lines():
    return (PurchaseLine.live().filter(item__isnull=True).select_related("purchase__entry__account__counterparty")
            .order_by("-purchase__entry__entry_date", "-id"))


def pilot_open() -> bool:
    """T-094: «دسترسی باز پایلوت» (owner switch, warehouse.WarehouseSetting; migration 0009 writes it ON). A missing row
    = off (never open by accident)."""
    from .models import WarehouseSetting
    return bool(WarehouseSetting.objects.filter(pk=1).values_list("pilot_open", flat=True).first())


def lock_warnings():
    """T-094: purchases the central side saved beyond the 25 % lock under the pilot switch, not seen by the owner yet."""
    return (PurchaseLine.live().filter(lock_warned=True, lock_seen_at__isnull=True, parent__isnull=True)
            .select_related("item", "purchase__entry__account__counterparty", "created_by")
            .order_by("-purchase__entry__entry_date", "-id"))


def mark_lock_seen(request, line):
    _require_owner(request.user)
    if PurchaseLine.objects.filter(pk=line.pk, lock_warned=True, lock_seen_at__isnull=True).update(lock_seen_at=timezone.now()):
        audit.log(request, "warehouse.purchase.lock_seen", obj=line.purchase, after={"line": line.pk},
                  summary="مالک خرید بیش از ۲۵٪ (دسترسی باز پایلوت) را دید")


def fixed_notices():
    return (PurchaseLine.live().filter(owner_price_missing=True, notice_seen_at__isnull=True, parent__isnull=True)
            .select_related("item", "purchase__entry__account__counterparty")
            .order_by("-purchase__entry__entry_date", "-id"))


def pending_drafts():
    return (PurchaseDraft.objects.filter(status=PurchaseDraft.Status.PENDING)
            .select_related("account__counterparty", "created_by", "edit_of__entry"))


def pending_count() -> int:
    from . import bought
    return bought.unknown_lines().count() + unknown_lines().count() + fixed_notices().count() + pending_drafts().count() + lock_warnings().count()


@transaction.atomic
def connect_line(request, line, item):
    """Owner: an item that was not in the list is connected to an item (existing or just defined). The debt does not
    change (the price and amount stay as recorded); the row now counts for that item (stock, latest price)."""
    _require_owner(request.user)
    line = PurchaseLine.objects.select_for_update().get(pk=line.pk)
    if line.item_id is not None or line.superseded_at is not None or line.purchase.entry.is_void:
        raise BusinessError("این ردیف دیگر در انتظار نیست.")
    if item is None:
        raise BusinessError("کالا را انتخاب کنید.")
    if item.buy_unit != line.buy_unit:
        raise BusinessError(f"واحد خرید «{item.name}» ({item.get_buy_unit_display()}) با واحد این ردیف یکی نیست؛ "
                            f"وصل نمی‌شود (قیمت هر واحد عوض می‌شد).")
    before = line.snapshot()
    day = line.purchase.entry.entry_date
    if not pricing.uses_owner_price(item, pricing.version_for(item, day)):
        ref = pricing.reference_price(item, day, exclude_purchase=line.purchase)
        line.reference_price = ref
        line.special_price = pricing.beyond_lock(line.price, ref)     # the owner connects = the owner approves
    line.item = item
    line.resolved_by, line.resolved_at = request.user, timezone.now()
    line.save(update_fields=["item", "resolved_by", "resolved_at", "reference_price", "special_price"])
    audit.log(request, "warehouse.purchase.line_connected", obj=line.purchase, before={"line": before},
              after={"line": line.snapshot()},
              summary=f"ردیف کالای تازهٔ خرید {jalali.format_date(line.purchase.entry.entry_date)} به یک کالای فهرست وصل شد")
    return line


@transaction.atomic
def mark_seen(request, line):
    _require_owner(request.user)
    if PurchaseLine.objects.filter(pk=line.pk, notice_seen_at__isnull=True).update(notice_seen_at=timezone.now()):
        audit.log(request, "warehouse.purchase.notice_seen", obj=line.purchase, after={"line": line.pk},
                  summary="مالک قیمت تایپ‌شدهٔ یک کالای «ثابت» را دید")


# ------------------------------------------------------------------ owner: average real yield

def yield_stats(item, limit=30):
    """OWNER ONLY. The average real yield of `item` from the central side's CORRECTED counts (rows where the count
    was corrected, or typed because nothing was computed): Σ real ready kg ÷ Σ raw kg × 100 over the latest `limit`
    such rows. None when there is none."""
    if item is None or not item.is_cold:
        return None
    lines = (PurchaseLine.live().filter(item=item, output_qty__gt=0)
             .filter(Q(real_full_packs__isnull=False) | Q(real_partial__isnull=False))
             .select_related("item").order_by("-purchase__entry__entry_date", "-id"))
    used, raw, ready = 0, Decimal(0), Decimal(0)
    for l in lines:
        if not (l.is_corrected or l.calc_full_packs is None and l.calc_partial is None):
            continue
        r = real_ready_kg(l)
        if r is None:
            continue
        used += 1
        raw += Decimal(l.output_qty)
        ready += r
        if used >= limit:
            break
    if not used or raw <= 0:
        return None
    return {"avg": (ready / raw * HUNDRED).quantize(Decimal("0.01")), "n": used}


@transaction.atomic
def use_yield(request, item, yield_kg, day):
    """Owner: the average real yield becomes the yield from `day` (a NEW version; everything else stays)."""
    from . import services
    _require_owner(request.user)
    if yield_kg is None or yield_kg <= 0:
        raise BusinessError("بازده نامعتبر است.")
    cur = pricing.version_for(item, day)
    data = {f: (getattr(cur, f) if cur is not None else None) for f in ItemVersion.DATA_FIELDS}
    data["price_type"] = data["price_type"] or ""
    data["yield_kg"] = Decimal(yield_kg).quantize(Q3)
    return services.add_version(request, item, effective_date=day, data=data,
                                note="بازده از میانگین واقعی خریدها", additive_rows=None)


# ------------------------------------------------------------------ the form's data

def form_catalog(day):
    """Active items for «ثبت خرید»: cold items and additives, the most bought (last 60 days) first. What the central
    side may see: name, group, buying unit, whether the price is the owner's (and that price), the «second output»
    name. NEVER the yield, the additive rows or their sum."""
    since = day - timezone.timedelta(days=60) if day else None
    freq = dict(PurchaseLine.live().filter(item__isnull=False, parent__isnull=True,
                                           purchase__entry__entry_date__gte=since)
                .values("item").annotate(n=Count("id")).values_list("item", "n")) if since else {}
    items = list(Item.objects.filter(is_active=True, group__is_active=True).select_related("second_output", "group"))
    items.sort(key=lambda i: (-freq.get(i.pk, 0), 0 if i.is_cold else 1, i.sort_order, i.pk))
    out = []
    versions, latest = pricing.versions_for(items, day), pricing.latest_purchases(items, day)
    for it in items:
        v = versions[it.pk]
        fixed = pricing.uses_owner_price(it, v)
        own = pricing.owner_buy_price(it, v) if fixed else None
        last, last_day = latest[it.pk]     # T-099: prefilled on the form (the central side's own prices)
        out.append({"id": it.pk, "name": it.name, "group": it.group_id, "unit": it.get_buy_unit_display(),
                    # T-105: a packaged item — package name + usual content (prefilled, changeable for one line)
                    "pack": it.pack_name if it.packaged else "",
                    "content": format(it.pack_content.normalize(), "f") if (it.packaged and it.pack_content) else "",
                    "base": it.unit_word,
                    "stock": it.is_goods, "fixed": fixed, "owner_price": own if own is not None else "",
                    "second": it.second_output.name if it.second_output_id else "", "frequent": bool(freq.get(it.pk)),
                    "last": last if last is not None else "", "last_day": jalali.format_date(last_day) if last_day else ""})
    return out


def preview_json(day, rows, *, user, purchase=None):
    """The live page: the SAME plan() as the save, as plain data (no yield, no additive data)."""
    planned, errors, locks = plan(day, rows, user=user, purchase=purchase, preview=True)
    out = []
    for r in planned:
        d = {"n": r.n, "amount": r.amount, "price": r.price if r.price_kind == PurchaseLine.PriceKind.FIXED else None,
             "fixed": r.price_kind == PurchaseLine.PriceKind.FIXED, "owner_missing": r.owner_price_missing,
             "lock": r.lock or r.warn, "special": r.special, "count": None,
             # T-105: a package line — the live total in the item's unit and the price per unit (shown, never money)
             "qty": _dec_show(r.qty) if r.pack_content else None,
             "unit_price": pricing.rial(r.unit_price) if (r.pack_content and r.unit_price is not None) else None}
        for key, c in (("count", r.count), ("second", r.child.count if r.child else None)):
            if c is not None:
                d[key] = {"text": count_text(Count_(real_full=c.calc_full, real_partial=c.calc_partial, piece=c.piece)),
                          "full": c.calc_full, "partial": None if c.calc_partial is None else str(c.calc_partial),
                          "piece": c.piece, "missing": c.missing, "has_pack": bool(c.pack_size),
                          "simple": bool(r.item is not None and not r.item.is_cold)}
        out.append(d)
    total = total_of([r for r in planned if r.amount is not None]) if planned else None
    return {"rows": out, "total": total, "errors": errors, "locks": locks}
