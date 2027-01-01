"""T-093b (owner, D-112) — the stock of CENTRAL. THE one place that reads it and THE writing rules of counts, waste and
«شروع از این موجودی». Stock is never stored and no movement is copied: every page reads the live records.

    stock at the end of a day = the base + purchases − goods sent to branches − goods returned to a supplier − waste
                                of the days after the base

* Base (exactly like a card's «موجودی واقعی», T-089 / D-105): the latest live count of the item, or the owner's «شروع از
  این موجودی» — whichever is later. A count / start is the stock at the END of its day; that day's own records are inside
  it. No base yet = «داده ثبت نشده», never zero and never a negative number.
* A count with a field left empty is stored as typed, but it is «ناقص»: the empty field is never read as zero, so the
  count is not a base and has no difference until the field is filled («۰» when there is none). The stock goes on from
  the last complete count.
* «کسری / اضافه» of a count = the typed stock − the stock computed for the same day WITHOUT that count (from the base
  before it). It is measured once: the next days continue from the count. The first count has none.
* Late or corrected entries change every following figure on read; a typed count never changes.
* Read from: PurchaseLine.live() (ready packs, the corrected count; the «second output» row counts for its own item), the
  current lines of every not-void item invoice of a branch — a pending or sent-back one has left central too («در راه») —,
  «مرجوعی بار» with an item (parties.CounterpartyEntry.stock_item), StockWaste, and (T-100) the goods a partner took
  (finance.GoodsExit: A, F, M from central; O / H from their own branch — no money, no debt). Voiding / deleting /
  restoring a purchase, an invoice or a return therefore moves goods and debt together.
* Packs of different sizes of one item are kept apart; one partial pool per item. When the partial goods do not cover
  what left, packs are opened (sizes no longer in use first), so packs are never negative and the total never changes.
* A purchase without a ready count, or a return whose pieces are not known, makes the item «ناقص» until the next count:
  no number is shown and no shortage is measured (missing is never zero).
* Cold-storage items only (never an additive). NOTHING here creates, changes or reads money.

T-094 (owner) — the same engine for a BRANCH (switched on by the owner per place, parts.place_on):

    branch stock = the base + item invoices CONFIRMED by the branch − goods returned to central (with an item) − waste
                   − sales use (warehouse.use: the night files after the base, through «آنالیز غذاها»)

* A pending / sent-back invoice is «در راه»: shown, NOT in the branch's stock (it left central already). An amount-only
  invoice has no lines and changes no stock.
* A return to central with an item (central.CentralReturn.stock_item): the branch's stock down, central's stock up.
* Sales use only for nights AFTER the base: a night file of the count day or earlier never lowers that stock; it only
  takes part in the expected stock of the count it belongs to. A month file never counts (warehouse.use: night files only).
* A missing night, or an analysis that is not complete for an item, never invents a number: the stock goes on with the
  nights there are («تا روز ... حساب شده») and the difference of a count over such days is «ناقص», never a shortage.
* A count may also have kg in the bain-marie and skewers in the fridge (a branch's cold kg item): total = packs + partial
  + bain-marie kg + skewers ÷ the «سیخ از هر کیلو» stored with the count. T-099 (owner): an empty bain-marie / skewer
  box = «نداریم» (0), never «ناقص».
* T-099 (owner): a count is the stock at the END of its day, so a waste dated on a counted day (or before it) is inside
  that count and never lowers the stock again (`inside_count` tells the page so; the rule itself is unchanged).
"""
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone
from django.utils.functional import cached_property

from apps.branch.services import BusinessError
from apps.core import audit, jalali
from apps.core.db import lock_location
from apps.core.names import named
from . import access, parts, pricing
from .models import Item, PurchaseLine, StockCount, StockStart, StockWaste
from .purchases import _dec_show

Q3 = Decimal("0.001")
ZERO = Decimal(0)
REMIND_DAYS = 7              # owner: a neutral reminder when the last count is older than this
CONFIRM_UNDO = "برگشت"
NOT_RECORDED, INCOMPLETE = "داده ثبت نشده", "ناقص"


def _size(x):
    return Decimal(x).quantize(Q3)


# ------------------------------------------------------------------ an amount: packs per size + partial

@dataclass
class Qty:
    packs: dict = field(default_factory=dict)          # pack size → number of full packs
    loose: Decimal = ZERO                              # partial packs, in the item's unit
    piece: bool = False

    @property
    def total(self):
        return sum((s * n for s, n in self.packs.items()), ZERO) + self.loose

    def add(self, packs, loose, sign=1):
        for s, n in packs.items():
            self.packs[s] = self.packs.get(s, 0) + sign * n
        self.loose += sign * loose

    def settled(self, current=None):
        """Same total; no negative number of packs (what is missing is taken from the partial goods, then packs are
        opened: sizes no longer in use first). Only a total below zero stays negative."""
        packs = {s: n for s, n in self.packs.items() if n}
        loose = self.loose
        for s, n in list(packs.items()):
            if n < 0:
                loose += s * n
                del packs[s]
        for s in sorted(packs, key=lambda s: (s == current, s)):
            if loose >= 0:
                break
            opened = min(packs[s], int((-loose / s).to_integral_value(rounding=ROUND_CEILING)))
            packs[s] -= opened
            loose += s * opened
        return Qty({s: n for s, n in packs.items() if n}, loose, self.piece)

    @property
    def unit(self):
        return unit_word(self.piece)

    @property
    def total_text(self):
        return amount_text(self.total, self.piece)

    @property
    def packs_text(self):
        """«۳ بسته + ۲٫۴ کیلو»; the size is written only when there is more than one."""
        bits = []
        for s in sorted(self.packs, reverse=True):
            n = self.packs[s]
            if n:
                bits.append(f"{jalali.to_fa_digits(n)} بسته" + (f"ٔ {_dec_show(s)} {unit_word(self.piece).replace('کیلو', 'کیلوی')}ی"
                                               if len(self.packs) > 1 else ""))
        if self.loose:
            bits.append(amount_text(self.loose, self.piece))
        return " + ".join(bits)


class LiterFlag(int):
    """T-105: the `piece` flag of a LITER item — false like kg (decimals allowed, same rules), but written «لیتر»."""


LITER = LiterFlag(0)


def unit_flag(item):
    """The `piece` flag of an item for amounts: True (عدد), False (کیلو) or LITER (لیتر, false like kg)."""
    return LITER if item.unit == Item.Unit.LITER else item.is_piece


def unit_word(piece):
    return "عدد" if piece else ("لیتر" if isinstance(piece, LiterFlag) else "کیلو")


def amount_text(x, piece=False, sign=""):
    """«۵۸٫۲ کیلو»; the minus stands left of the number, like every amount of the app (isolated left-to-right)."""
    x = Decimal(x)
    sign = sign or ("−" if x < 0 else "")
    n = _dec_show(abs(x)) if x else "۰"
    return f"\u2066{sign}{n}\u2069 {unit_word(piece)}" if sign else f"{n} {unit_word(piece)}"


def extra_kg(rec) -> Decimal:
    """T-094: kg in the bain-marie + skewers in the fridge ÷ the factor stored with the count (empty fields add nothing
    and are reported by `open_fields`)."""
    if not getattr(rec, "extras", False):
        return ZERO
    out = Decimal(rec.bain_kg or 0)
    if rec.skewers and rec.skewer_factor:
        out += Decimal(rec.skewers) / Decimal(rec.skewer_factor)
    return out.quantize(Q3)


def qty_of(rec) -> Qty:
    """The amount of a stored count / start. A field left empty adds nothing and is reported by `open_fields`."""
    return Qty({_size(s): int(n) for s, n in rec.packs if n is not None}, Decimal(rec.partial or 0) + extra_kg(rec),
               rec.unit == Item.Unit.PIECE)


def open_fields(rec) -> bool:
    """A count with a field left empty: stored as typed, never read as zero — not a base and without a difference.
    T-099 (owner): an EMPTY bain-marie or fridge-skewer box means «نداریم» (nothing there), so it no longer makes the
    count «ناقص» (T-094 did); the pack and partial fields keep the old rule (the page fills them for a touched item)."""
    return rec.partial is None or any(n is None for _s, n in rec.packs)


# ------------------------------------------------------------------ reading

@dataclass
class Move:
    kind: str                    # purchase / sale / return / waste
    day: object
    sign: int
    packs: dict
    loose: Decimal
    pk: object                   # id of the record (purchase, invoice, return entry, waste); T-094 sales use: None
    known: bool = True
    transit: bool = False
    counted: bool = True         # T-094: False = shown only (an invoice a branch has not confirmed: «در راه»)
    soft: bool = False           # T-094: sales use of a day whose analysis is not complete for this item
    obj: object = None           # the record itself and its other place: only on the history page (`_attach`)
    place: object = None

    def qty(self, piece):
        return Qty(dict(self.packs), self.loose, piece)


@dataclass
class State:
    """The stock of one item at the end of a day."""
    qty: Qty | None = None
    base_day: object = None
    gaps: list = field(default_factory=list)          # moves without a known amount since the base
    half: bool = False                                # no base yet, only a count with an empty field
    missing_nights: list = field(default_factory=list)   # T-094: branch nights after the base without a night file
    soft: bool = False                                # T-094: an analysis of a sold dish is not complete for the item
    upto: object = None                               # T-094: sales use is counted up to the end of this day

    @property
    def known(self):
        return self.qty is not None and not self.gaps

    @property
    def missing(self):
        return "" if self.known else (INCOMPLETE if self.qty is not None or self.half else NOT_RECORDED)

    @property
    def total(self):
        return self.qty.total if self.known else None


@dataclass
class ItemStock:
    item: Item
    start: StockStart | None
    counts: dict                                        # day → StockCount (live)
    moves: list
    current_size: Decimal | None = None
    nights: set | None = None                           # T-094: a branch — the days that have a live night file
    final: object = None                                # T-110: bought.Final of a branch («هنوز نهایی نیست»)
    estimate: bool = False                              # T-110 part F: bags / containers, «تخمینی»
    in_swap: bool = False                               # T-095: in an interchangeable group (judged on the group total)

    @property
    def branch(self):
        return self.nights is not None

    @property
    def piece(self):
        return unit_flag(self.item)          # T-105: LITER for a liter item (false like kg, written «لیتر»)

    def _base(self, day, include_day):
        """(day, record) of the latest count / start whose end-of-day stock is the base of `day`."""
        limit = day if include_day else day - timedelta(days=1)
        first = self.start.day if self.start else None
        days = [d for d, c in self.counts.items() if d <= limit and (first is None or d > first) and not open_fields(c)]
        if days:
            d = max(days)
            return d, self.counts[d]
        if first is not None and first <= day:
            # a start on `day` itself is the stock at the end of that day (it wins over that day's count)
            return first, self.start
        return None

    def state(self, day, include_day=True, today=None) -> State:
        base = self._base(day, include_day)
        if base is None:
            return State(half=any(d < day or include_day and d == day for d in self.counts))
        base_day, rec = base
        q, gaps, soft = qty_of(rec), [], False
        for m in self.moves:
            if base_day < m.day <= day and m.counted:
                if m.known:
                    q.add(m.packs, m.loose, m.sign)
                    soft = soft or m.soft
                else:
                    gaps.append(m)
        st = State(q.settled(self.current_size), base_day, gaps, soft=soft)
        if self.branch:
            st.missing_nights, st.upto = self.night_gaps(base_day, day, today)
        return st

    def night_gaps(self, base_day, day, today=None):
        """T-094: ([missing nights], the last day up to which every night is counted) between the base and `day`. Tonight
        is not missing yet (its file comes after closing) — unless `day` is a count's day before today."""
        from .use import sales_start
        START = sales_start()
        today = today or timezone.localdate()
        last = day if day < today else day - timedelta(days=1)
        missing, upto, d = [], base_day, base_day + timedelta(days=1)
        while d <= last:
            if d in self.nights or d < START:         # nights before the sales files began are never «missing»
                if not missing:
                    upto = d
            else:
                missing.append(d)
            d += timedelta(days=1)
        if not missing and day >= today and day in self.nights:
            upto = day
        return missing, upto

    def expected(self, day) -> State:
        """The computed stock beside a count of `day`: without that day's own count."""
        return self.state(day, include_day=False)

    def in_old_records(self, day) -> bool:
        return self.start is not None and day <= self.start.day

    def diff(self, count):
        """Typed − computed (negative = shortage); None for the first count, an incomplete stock, or a count that is
        inside the owner's start. T-094: a branch count over a missing night (also its own day) or a sold dish whose
        analysis is not complete for the item has no difference («ناقص», never a shortage)."""
        if self.in_old_records(count.day) or open_fields(count):
            return None
        s = self.expected(count.day)
        if not s.known or self.sales_open(s, count.day):
            return None
        return qty_of(count).total - s.total

    def sales_open(self, s, day):
        """T-094: the sales use up to the end of `day` is not complete (a night without its file, or a soft analysis)."""
        if not self.branch or s.base_day is None:
            return False
        from .use import sales_start
        START = sales_start()
        return s.soft or any(d not in self.nights and d >= START for d in _days(s.base_day + timedelta(days=1), day))

    def latest_count(self, day=None):
        days = [d for d in self.counts if day is None or d <= day]
        return self.counts[max(days)] if days else None

    @property
    def transit(self):
        """Goods on their way: every live invoice line the branch has not confirmed yet (already subtracted)."""
        rows = [m for m in self.moves if m.transit]
        q = Qty(piece=self.piece)
        for m in rows:
            q.add(m.packs, m.loose)
        return {"qty": q, "rows": rows} if rows else None


def _d(x):
    return Decimal(x) if x is not None else ZERO


def _days(first, last):
    d = first
    while d <= last:
        yield d
        d += timedelta(days=1)


# T-109: the moves are read as plain values (no joined records): the amounts are all a page of the CURRENT stock needs.
# The records themselves are read only by `history` (`_attach`), by their id — the figures are the same rows there.

def _purchase_moves(ids):
    for item_id, day, pk, full, partial, size in PurchaseLine.live().filter(item_id__in=ids).values_list(
            "item_id", "purchase__entry__entry_date", "purchase_id", "real_full_packs", "real_partial", "pack_size"):
        known = (full is not None or partial is not None) and not (full and not size)
        yield item_id, Move("purchase", day, +1, {_size(size): full} if known and full else {},
                            _d(partial) if known else ZERO, pk, known)


def _bought_moves(place, ids):
    """T-110 (D-130): goods the BRANCH bought itself (warehouse.bought): the live rows, on the invoice date."""
    from .models import BranchInvoiceLine
    for item_id, day, pk, packs, size, loose, unit, item_unit in (
            BranchInvoiceLine.live().filter(invoice__location=place, item_id__in=ids).values_list(
                "item_id", "invoice__invoice_date", "invoice_id", "packs", "pack_content", "loose", "unit", "item__unit")):
        known = unit == item_unit
        yield item_id, Move("bought", day, +1, {_size(size): packs} if known and packs else {},
                            _d(loose) if known else ZERO, pk, known)


CHARCOAL_NAMES = ("زغال", "ذغال")
CHARCOAL_KEY = "charcoal"          # T-104 part 3d: the fixed key (migration warehouse/0017); a rename keeps the link


def charcoal_item_ids(ids=None):
    """T-105 (owner, D-122): the warehouse item «زغال» (kg). Its branch use is NOT a second record: it is read live from
    «مصرف ذغال» of the cash report (branch.CharcoalUsage, T-068). T-104 part 3d (owner, D-123): found by its FIXED key
    «charcoal», never by its name — at most ONE item, so a rename never breaks the link and nothing is counted twice.
    Only while no item has the key yet (a database before warehouse/0017) the old name rule is used."""
    keyed = Item.objects.filter(key=CHARCOAL_KEY, unit=Item.Unit.KG)
    qs = keyed if keyed.exists() else \
        Item.objects.filter(unit=Item.Unit.KG, name__in=CHARCOAL_NAMES).order_by("pk")[:1]
    pks = list(qs.values_list("pk", flat=True))
    if ids is not None:
        keep = set(ids)
        pks = [p for p in pks if p in keep]
    return pks


def _charcoal_moves(place, ids):
    """T-105: «مصرف ذغال» of a branch day (جمع کل, else ناهار + شام) leaves the branch's «زغال» — the SAME record as the
    cash report (read only, nothing copied). A day without a figure moves nothing."""
    from apps.branch.models import CashClosing, CharcoalUsage
    item_ids = charcoal_item_ids(ids)
    if not item_ids:
        return
    # a day whose cash reports were all deleted (soft) does not lower the stock (finance review)
    days = CashClosing.objects.filter(location=place).values_list("business_date", "is_void")
    gone = {d for d, _v in days} - {d for d, v in days if not v}
    for item_id in item_ids:
        for c in CharcoalUsage.objects.filter(location=place).exclude(business_date__in=gone):
            total = c.total_kg if c.total_kg is not None else (
                (c.lunch_kg or 0) + (c.dinner_kg or 0) if (c.lunch_kg is not None or c.dinner_kg is not None) else None)
            if total:
                yield item_id, Move("charcoal", c.business_date, -1, {}, _d(total), c.pk, True)


def _sale_moves(ids, branch=None):
    """Item invoice lines. Central (branch=None): every current line of a not-void invoice leaves central. A branch
    (T-094): its own lines come in — a confirmed invoice counts, a pending / sent-back one is only «در راه»."""
    from apps.central.models import CentralInvoice, CentralInvoiceLine
    qs = CentralInvoiceLine.objects.filter(superseded_at__isnull=True, invoice__is_void=False, item_id__in=ids)
    if branch is not None:
        qs = qs.filter(invoice__location=branch)
    for item_id, day, pk, status, unit, item_unit, full, size, partial in qs.values_list(
            "item_id", "invoice__invoice_date", "invoice_id", "invoice__status", "unit", "item__unit", "full_packs",
            "pack_size", "partial"):
        known = unit == item_unit and not (full and not size)
        pending = status != CentralInvoice.Status.CONFIRMED
        yield item_id, Move("sale" if branch is None else "in", day, -1 if branch is None else +1,
                            {_size(size): full} if known and full else {}, _d(partial) if known else ZERO, pk, known,
                            transit=pending, counted=branch is None or not pending)


def _back_moves(ids, branch=None):
    """T-094: «برگشت کالا به مرکزی» with an item — out of the branch, back into central (every branch)."""
    from apps.central.models import CentralReturn
    qs = CentralReturn.objects.filter(is_void=False, stock_item_id__in=ids)
    if branch is not None:
        qs = qs.filter(location=branch)
    for item_id, day, pk, qty in qs.values_list("stock_item_id", "return_date", "pk", "stock_qty"):
        yield item_id, Move("back", day, -1 if branch is not None else +1, {}, _d(qty), pk, qty is not None)


def _return_moves(ids):
    from apps.parties.models import CounterpartyEntry
    for item_id, day, pk, qty in (CounterpartyEntry.objects.filter(
            kind=CounterpartyEntry.Kind.SUPPLIER_RETURN, is_void=False, account__location__isnull=True,
            stock_item_id__in=ids).values_list("stock_item_id", "entry_date", "pk", "stock_qty")):
        yield item_id, Move("return", day, -1, {}, _d(qty), pk, qty is not None)


def _waste_moves(place, ids):
    for item_id, day, pk, qty, unit, item_unit in (
            StockWaste.objects.filter(location=place, is_void=False, item_id__in=ids)
            .values_list("item_id", "day", "pk", "qty", "unit", "item__unit")):
        yield item_id, Move("waste", day, -1, {}, qty, pk, unit == item_unit)


def _goods_moves(place, ids):
    """T-100 (owner): goods a partner took from this place (finance.GoodsExit, live only) — out of its stock. Central:
    A, F, M; a branch: its own person (O / H), only while that branch's stock is on (load refuses otherwise)."""
    from apps.finance.models import GoodsExit
    for item_id, day, pk, qty, unit, item_unit in (
            GoodsExit.objects.filter(location=place, is_void=False, item_id__in=ids)
            .values_list("item_id", "exit_date", "pk", "qty", "unit", "item__unit")):
        yield item_id, Move("goods", day, -1, {}, qty, pk, unit == item_unit)


def _loan_moves(place, ids):
    """T-101 (owner, D-119): «قرض کالا» with a warehouse item, read live (never copied): an APPROVED loan leaves the
    lender and enters the borrower on its date; an APPROVED return goes back the other way on its date. Pending,
    rejected or cancelled = no movement; an approved edit changes the loan itself, so the movement follows on read.
    Quantity only — no money, no debt."""
    from django.db.models import Q as Q_
    from apps.loans.models import GoodsLoan, GoodsLoanReturn, Status as LS
    for item_id, day, pk, qty, lender in (
            GoodsLoan.objects.filter(status=LS.APPROVED, stock_item_id__in=ids).filter(Q_(lender=place) | Q_(borrower=place))
            .values_list("stock_item_id", "loan_date", "pk", "quantity", "lender_id")):
        out = lender == place.pk
        yield item_id, Move("loan_out" if out else "loan_in", day, -1 if out else +1, {}, _d(qty), pk, True)
    for item_id, day, pk, qty, lender in (
            GoodsLoanReturn.objects.filter(status=LS.APPROVED, loan__stock_item_id__in=ids)
            .filter(Q_(loan__lender=place) | Q_(loan__borrower=place))
            .values_list("loan__stock_item_id", "return_date", "pk", "quantity", "loan__lender_id")):
        back_in = lender == place.pk
        yield item_id, Move("loan_back_in" if back_in else "loan_back_out", day, +1 if back_in else -1, {}, _d(qty), pk,
                            True)


def _attach(moves):
    """T-109: the records behind the moves of ONE item (history page): `obj` and `place` (the other place of the move),
    one query per kind of record."""
    from apps.branch.models import CharcoalUsage
    from apps.central.models import CentralInvoice, CentralReturn
    from apps.finance.models import GoodsExit
    from apps.loans.models import GoodsLoan, GoodsLoanReturn
    from apps.parties.models import CounterpartyEntry
    from .models import BranchInvoice, Purchase
    own = lambda o: o.location                              # noqa: E731
    lender, borrower = (lambda o: getattr(o, "loan", o).lender), (lambda o: getattr(o, "loan", o).borrower)
    invoice, loan = (CentralInvoice, ("location", "created_by")), (GoodsLoan, ("lender", "borrower", "created_by"))
    loan_back = (GoodsLoanReturn, ("loan__lender", "loan__borrower", "created_by"))
    sources = {
        "purchase": (Purchase, ("entry__account__counterparty", "created_by"), None), "sale": (*invoice, own),
        "in": (*invoice, own), "back": (CentralReturn, ("location", "created_by"), own),
        "return": (CounterpartyEntry, ("account__counterparty", "created_by"), None),
        "bought": (BranchInvoice, ("location", "account__counterparty", "created_by"), None),
        "waste": (StockWaste, ("location", "item", "created_by"), None),
        "goods": (GoodsExit, ("location", "item", "created_by"), own),
        "charcoal": (CharcoalUsage, ("location", "created_by"), None),
        "loan_out": (*loan, borrower), "loan_in": (*loan, lender),
        "loan_back_in": (*loan_back, borrower), "loan_back_out": (*loan_back, lender)}
    for kind in {m.kind for m in moves if m.pk is not None}:
        model, joins, place_of = sources[kind]
        mine = [m for m in moves if m.kind == kind]
        records = model.objects.select_related(*joins).in_bulk({m.pk for m in mine})
        for m in mine:
            m.obj = records[m.pk]
            m.place = place_of(m.obj) if place_of else None


def current_sizes(items, day) -> dict:
    """{item id: the pack size in use on `day`, or None} for a list of items (T-109: the versions in one query)."""
    items = list(items)
    versions = pricing.versions_for([i for i in items if not (i.packaged and i.pack_content)], day)
    out = {}
    for i in items:
        if i.pk not in versions:                     # T-105: the usual buying package (other sizes come from stock)
            out[i.pk] = _size(i.pack_content)
            continue
        v = versions[i.pk]
        raw = None if v is None else (v.pack_pieces if i.is_piece else v.pack_kg)
        out[i.pk] = _size(raw) if raw else None
    return out


def current_size(item, day):
    """One item: `current_sizes` for a single item."""
    return current_sizes([item], day)[item.pk]


class Reader:
    """T-109: the stock of the same items at several places, for ONE page: every place is loaded once, and what does not
    depend on the place (pack sizes, dish analyses, shares of the interchangeable groups) is read once for all of them.
    Built fresh by the page and thrown away with it — nothing is kept between requests."""

    def __init__(self, items, day=None):
        self.items, self.day = list(items), day or timezone.localdate()
        self._places = {}

    @cached_property
    def sizes(self):
        return current_sizes(self.items, self.day)

    @cached_property
    def shares(self):
        from .swap import shares
        return shares()

    @cached_property
    def book(self):
        from .dishes import Book
        return Book()

    @cached_property
    def packs(self):
        from .packs import Rules                         # T-110 part F
        return Rules()

    def load(self, place) -> dict:
        """{item pk: ItemStock} of `place` (read once)."""
        if place.pk not in self._places:
            self._places[place.pk] = _load(place, self)
        return self._places[place.pk]


def load(place, items, day=None) -> dict:
    """{item pk: ItemStock} of one place (a page with several places builds ONE Reader)."""
    return Reader(items, day).load(place)


def _load(place, reader) -> dict:
    """Everything read from the live records (one query per table). Central: since T-093b; a branch: T-094 (only while the
    owner's switch of that branch is on)."""
    items, day = reader.items, reader.day
    ids = [i.pk for i in items]
    central = access.is_central(place)
    if not central and not parts.place_on(place):
        raise BusinessError("انبار این شعبه هنوز روشن نشده است.")
    moves, counts = defaultdict(list), defaultdict(dict)
    if central:
        sources = (_purchase_moves(ids), _sale_moves(ids), _return_moves(ids), _back_moves(ids), _waste_moves(place, ids),
                   _goods_moves(place, ids), _loan_moves(place, ids))
    else:
        sources = (_sale_moves(ids, place), _back_moves(ids, place), _waste_moves(place, ids), _goods_moves(place, ids),
                   _loan_moves(place, ids), _charcoal_moves(place, ids), _bought_moves(place, ids))
    for source in sources:
        for item_id, m in source:
            moves[item_id].append(m)
    for c in (StockCount.objects.filter(location=place, item_id__in=ids, is_void=False)
              .select_related("item", "created_by", "updated_by")):      # the pages show who counted
        counts[c.item_id][c.day] = c
    starts = {s.item_id: s for s in StockStart.objects.filter(location=place, item_id__in=ids,
                                                              superseded_at__isnull=True).select_related("created_by")}
    nights = None
    if not central:
        from . import use
        firsts = [d for i in ids for d in [*counts[i], *([starts[i].day] if i in starts else [])]]
        nights = use.night_days(place)
        if firsts:
            for item_id, m in use.moves(place, min(firsts) + timedelta(days=1), max(day, timezone.localdate()), ids,
                                         book=reader.book, shares=reader.shares, packs=reader.packs):
                moves[item_id].append(m)
    from .bought import final_of
    final = None if central else final_of(place)
    # judged on the group total only when the group's shares are complete (finance review); else per item as before
    return {i.pk: ItemStock(i, starts.get(i.pk), counts[i.pk], moves[i.pk], reader.sizes[i.pk], nights,
                            in_swap=i.pk in reader.shares, final=final,
                            estimate=not central and i.pk in reader.packs.item_ids) for i in items}


def stock_items(group=None, include_inactive=False):
    """T-093g: the stocked items; `group` (a group or a code) = only that group. T-095 part C (owner): the additives
    are stocked and counted too (central and branches). Entry forms (include_inactive=False) offer only active items of
    switched-on groups."""
    qs = Item.objects.select_related("group")
    if group is not None:
        qs = qs.filter(group=group)
    if not include_inactive:
        qs = qs.filter(is_active=True, group__is_active=True)
    return qs.order_by("-is_active", "group__sort_order", "sort_order", "id")


def overview(place, day=None, group=None):
    """Every item with its stock on `day`, the goods on their way and the latest count with its shortage / surplus.
    A deactivated item stays in the list while it still has stock. T-093g: `group` = only that group."""
    day = day or timezone.localdate()
    out = []
    data = load(place, stock_items(group, include_inactive=True), day)
    for s in data.values():
        st, last = s.state(day), s.latest_count(day)
        if not s.item.is_active and not st.total and not s.transit:
            continue
        out.append({"s": s, "item": s.item, "state": st, "transit": s.transit, "count": last,
                    "diff": diff_view(s, last) if last and not s.in_old_records(last.day) else None})
    return out


def diff_view(s, count):
    """What the pages show of a count's difference: {"text", "css"} or a short reason instead of a number."""
    d = s.diff(count)
    if d is not None and s.in_swap:
        # T-095 (owner): an interchangeable item is judged on its group TOTAL (owner page), never per item; the pages
        # say only that it was counted (staff never see the group)
        return {"note": "شمرده شد"}
    if d is None:
        if s.in_old_records(count.day):
            return {"note": "پیش از شروع"}
        first = s.expected(count.day).qty is None and not open_fields(count)
        return {"note": "شمارش اول" if first else INCOMPLETE}
    if d == 0:
        return {"text": "درست", "css": "is-good", "zero": True}
    out = {"text": amount_text(abs(d), s.piece), "word": "کسری" if d < 0 else "اضافه",
           "css": "is-bad" if d < 0 else "is-good", "open": bool(s.final and s.final.open(count.day))}
    if s.estimate:
        out.update(estimate=True, **_usual(s, count, d))
    return out


USUAL_COUNTS = 4


def _usual(s, count, d) -> dict:
    """T-110 part F: with at least 4 counts, the range of the earlier differences of an estimated item; only a difference
    outside it keeps its colour."""
    days = sorted(x for x in s.counts if x <= count.day)
    past = [x for x in (s.diff(s.counts[day]) for day in days[:-1]) if x is not None] if len(days) >= USUAL_COUNTS else []
    if len(past) < 2:
        return {}
    low, high = min(past), max(past)
    said = lambda v: "برابر" if not v else f"{amount_text(abs(v), s.piece)} {'کسری' if v < 0 else 'اضافه'}"      # noqa: E731
    return {"usual": said(low) if low == high else f"{said(low)} تا {said(high)}", **({"css": ""} if low <= d <= high else {"outside": True})}


def count_reminder(place, today=None, group=None):
    """T-093g: the reminder follows the rhythm of the group (warehouse.groups.reminder); default «سردخانه»."""
    from . import groups
    from .models import ItemGroup
    group = group or ItemGroup.objects.get(code=Item.Group.COLD)
    return groups.reminder(place, group, today)


KIND_TEXT = {"purchase": ("خرید", "tl--pay"), "sale": ("فروش به شعبه", "tl--inv"), "return": ("مرجوعی به تأمین‌کننده", "tl--ret"),
             "waste": ("ضایعات", "tl--inv"), "in": ("از مرکزی", "tl--pay"), "back": ("برگشت به مرکزی", "tl--ret"),
             "use": ("مصرف فروش", "tl--inv"),       # T-094: a branch's moves (on central's page «back» = from a branch)
             "bought": ("فاکتور خرید شعبه", "tl--pay"),      # T-110: warehouse.BranchInvoice
             "charcoal": ("مصرف ذغال (گزارش صندوق)", "tl--inv"),     # T-105: branch.CharcoalUsage, read live
             "goods": ("برداشت کالا (خروج شریک)", "tl--inv"),      # T-100: finance.GoodsExit
             # T-101 (D-119): «قرض کالا» with an item (loans.GoodsLoan / GoodsLoanReturn, approved only)
             "loan_out": ("قرض داده شد", "tl--inv"), "loan_in": ("قرض گرفته شد", "tl--pay"),
             "loan_back_in": ("برگشت قرض", "tl--pay"), "loan_back_out": ("پس دادن قرض", "tl--ret")}


def history(s: ItemStock, user):
    """One timeline of one item, newest first: counts, the owner's start, and every record that moved it. A record that
    is inside the owner's start stays visible, marked «پیش از شروع»."""
    rows = []
    _attach(s.moves)
    # T-100 (finance review): the person and the writer of a goods exit only for those who may see that person's exits
    # (finance.goods.visible); everyone else (accountant, central manager, a manager without that letter) gets a neutral
    # «برداشت کالا» with the amount only
    from apps.finance import goods as goods_rules
    from apps.finance.models import GoodsExit
    taken = [m.pk for m in s.moves if m.kind == "goods"]
    seen = set(goods_rules.visible(user, GoodsExit.objects.filter(pk__in=taken)).values_list("pk", flat=True)) if taken else ()
    for c in s.counts.values():
        rows.append({"day": c.day, "order": 2, "kind": "count", "css": "tl--off", "what": "شمارش", "obj": c,
                     "qty": qty_of(c), "open": open_fields(c), "diff": diff_view(s, c), "by": c.created_by})
    if s.start:
        rows.append({"day": s.start.day, "order": 3, "kind": "start", "css": "tl--open", "what": "شروع از این موجودی",
                     "obj": None, "qty": qty_of(s.start), "note": s.start.note, "by": s.start.created_by})
    for m in s.moves:
        if m.kind == "use" and not m.loose:
            continue                 # only marks the night «ناقص» (nothing deducted): no row of its own
        what, css = KIND_TEXT[m.kind]
        if m.kind == "back" and not s.branch:
            what = "برگشت از شعبه"
        note = getattr(m.obj, "reason", "") if m.kind == "waste" else m.obj.supplier if m.kind == "bought" else ""
        by = getattr(m.obj, "created_by", None)
        if m.kind == "goods":
            if m.pk in seen:
                from apps.core.names import letter_name
                note = letter_name(m.obj.title)
            else:
                what, by = "برداشت کالا", None
        if m.kind == "use":
            # T-094: one row a night, the total only (never which dish used how much — owner, «آنالیز غذاها»)
            note = "آنالیز بعضی غذاها برای این کالا کامل نیست" if m.soft else ""
        rows.append({"day": m.day, "order": 1, "kind": m.kind, "css": "tl--wait" if m.transit else css, "what": what,
                     "sign": "+" if m.sign > 0 else "−", "obj": m.obj, "qty": m.qty(s.piece) if m.known else None,
                     "transit": m.transit, "place": m.place, "by": by,
                     "url": record_url(m, user) if m.obj is not None else "", "note": note})
    for r in rows:
        r["text"] = "" if r["qty"] is None else amount_text(r["qty"].total, s.piece, r.get("sign", ""))
        r["old"] = r["kind"] != "start" and s.in_old_records(r["day"])
        # the owner's delete works on the supplier entry of a purchase (goods and debt together)
        r["del"] = r["obj"].entry if r["kind"] == "purchase" else (r["obj"] if r["kind"] in ("count", "waste", "goods")
                                                                   else None)
    rows.sort(key=lambda r: (r["day"], r["order"], r["obj"].pk if r["obj"] is not None else 0), reverse=True)
    return rows


def record_url(m, user):
    """The page where the record of a move is corrected (owner and central manager only)."""
    from django.urls import reverse
    if m.kind == "in":              # T-094: the invoice on the branch's own page (owner, that branch's manager)
        return reverse("central:invoice_detail", args=[m.place.code, m.obj.pk]) if (
            user.is_owner or user.manages_branch(m.place)) else ""
    if m.kind in ("back", "goods"):
        return ""
    if m.kind == "bought":           # T-110: whoever opens this stock page may open the branch's invoices
        from . import bought
        return bought.url_of(m.obj) if m.obj.location_id in {b.pk for b in bought.branches_for(user)} else ""
    if m.kind == "charcoal":         # T-105: corrected where it was typed — «گزارش صندوق» of that day
        return f"{reverse('branch:cash', args=[m.obj.location.code])}?date={jalali.format_input(m.obj.business_date)}" if (
            user.is_owner or user.manages_branch(m.obj.location)) else ""
    if m.kind.startswith("loan"):      # T-101: the loan's own page (whoever may see that place)
        from apps.loans import services as loans
        loan = m.obj if m.kind in ("loan_out", "loan_in") else m.obj.loan
        here = loan.lender if m.kind in ("loan_out", "loan_back_in") else loan.borrower
        return reverse("loans:detail", args=[here.code, loan.pk]) if loans.can_view(user, here) else ""
    if m.kind == "waste" and not access.is_central(m.obj.location):
        return reverse("warehouse:waste_edit", args=[m.obj.location.code, m.obj.pk]) if can_write(user, m.obj.location, m.obj) else ""
    if not (user.is_owner or user.is_central_manager):
        return ""
    if m.kind == "purchase":
        return reverse("office:goods_edit", args=[m.obj.pk]) if _may_edit_entry(user, m.obj.entry) else ""
    if m.kind == "return":
        return reverse("office:purchase_edit", args=[m.obj.pk]) if _may_edit_entry(user, m.obj) else ""
    if m.kind == "sale":
        return (reverse("central:invoice_detail", args=[m.place.code, m.obj.pk]) if user.is_owner
                else reverse("office:branch", args=[m.place.code]))
    return reverse("warehouse:waste_edit", args=[m.obj.location.code, m.obj.pk]) if can_write(user, m.obj.location, m.obj) else ""


def _may_edit_entry(user, entry):
    from apps.parties.services import can_write_central_purchase
    return can_write_central_purchase(user, entry)


# ------------------------------------------------------------------ writing: who

def can_write(user, place, rec=None) -> bool:
    """THE writers of a place's counts and waste: the owner (every record, any day); the place's own manager (central
    manager at Central; T-094: the branch manager at its own switched-on branch) — new records and those the owner did
    not record, in the same edit window as its other records. Partner / accountant: view only."""
    if not access.can_enter(user, "count", place):
        return False
    if not user.is_owner and not (user.is_central_manager if access.is_central(place) else
                                  (user.is_branch_manager and user.location_id == place.pk)):
        return False
    if rec is None or user.is_owner:
        return True
    from apps.central.services import can_edit_invoice_day
    return not rec.is_void and not rec.created_by.is_owner and can_edit_invoice_day(
        user, None if access.is_central(place) else place, rec.day)


def _check_write(user, place, day, rec=None):
    from apps.central.services import _check_day
    if not can_write(user, place, rec):
        raise BusinessError(named("این مورد را فقط مالک یا مدیر همین مکان (ثبت خودش، در بازه‌ی مجاز) ثبت یا اصلاح می‌کند."))
    if day is None:
        raise BusinessError("تاریخ را انتخاب کنید.")
    _check_day(user, None if access.is_central(place) else place, day)


def _require_owner(user):
    if not getattr(user, "is_owner", False):
        raise PermissionDenied


def _check_item(item):
    if item is None:                               # T-095 part C: every group, the additives included
        raise BusinessError("کالا را از فهرست کالاهای انبار انتخاب کنید.")


# ------------------------------------------------------------------ writing: counts

@dataclass
class Typed:
    """What was typed for one item. None = the field was left empty. T-094: `extras` = a branch's cold kg item, also
    counted in the bain-marie (kg) and — when the item has a «سیخ از هر کیلو» (`factor`) — as skewers in the fridge."""
    packs: list = field(default_factory=list)          # [(size, full | None)]
    partial: Decimal | None = None
    extras: bool = False
    bain: Decimal | None = None
    skewers: Decimal | None = None
    factor: Decimal | None = None

    @property
    def empty(self):
        return (self.partial is None and all(n is None for _s, n in self.packs)
                and self.bain is None and self.skewers is None)

    @property
    def has_empty(self):
        return self.partial is None or any(n is None for _s, n in self.packs)     # T-099: bain / skewers empty = none

    def stored(self):
        return [[str(_size(s)), n] for s, n in self.packs]

    def extra_fields(self):
        """The T-094 fields as stored on a count / start."""
        if not self.extras:
            return {"extras": False, "bain_kg": None, "skewers": None, "skewer_factor": None}
        return {"extras": True, "bain_kg": self.bain, "skewers": self.skewers if self.factor is not None else None,
                "skewer_factor": self.factor}


def inside_count(place, item, day):
    """T-099: the live complete count of `item` at `place` on `day` or later that already holds a record of `day`
    (a count is the stock at the end of its day), or None."""
    for c in (StockCount.objects.filter(location=place, item=item, is_void=False, day__gte=day).order_by("day")):
        if not open_fields(c):
            return c
    return None


def asks_extras(place, item) -> bool:
    """T-094: a branch's cold-storage kg item is also counted in the bain-marie and (with a factor) in the fridge."""
    return not access.is_central(place) and item.is_cold and not item.is_piece


def _check_typed(item, t):
    if item.is_piece and t.partial is not None and t.partial != t.partial.to_integral_value():
        raise BusinessError(f"«{item.name}»: تعداد عدد باید عدد صحیح باشد.")
    if t.extras and t.factor is None and t.skewers is not None:
        raise BusinessError(f"«{item.name}»: «سیخ از هر کیلو» برای این کالا تعریف نشده؛ صفحه را دوباره باز کنید.")
    if item.group.single_total and any(n is not None for _s, n in t.packs):
        raise BusinessError(f"«{item.name}»: این گروه «{item.group.get_count_method_display()}» شمرده می‌شود؛ "
                            f"صفحه را دوباره باز کنید.")


def method_of(item):
    """T-093g: the count method an amount of this item is typed with now (its group's method)."""
    return item.group.count_method


_READ = object()


def sizes_for(s: ItemStock, day, size=_READ):
    """The pack sizes a count of `day` asks for: the one in use, then every other size that is still in stock or was
    already typed that day. `size` = the one in use on `day`, when the page has read it (current_sizes)."""
    if s.item.group.single_total:              # T-093g: «فقط تعداد» / «فقط وزن» — one number, no packs
        return []
    now = size if size is not _READ else current_size(s.item, day)
    known = set()
    st = s.expected(day)
    if st.qty is not None:
        known |= set(st.qty.packs)
    if day in s.counts:
        known |= {_size(x) for x, _n in s.counts[day].packs}
    known.discard(now)
    return ([now] if now else []) + sorted(known, reverse=True)


@transaction.atomic
def save_counts(request, place, day, typed: dict) -> list:
    """The count of `day`: {item: Typed}. An item left completely empty is not counted (nothing is saved, never zero). A
    second count of the same item and day corrects the first (its old numbers stay in the owner's log). Creates no money
    record. Returns the changed counts."""
    _check_write(request.user, place, day)
    lock_location(place)
    done = []
    for item, t in typed.items():
        _check_item(item)
        if t.empty:
            continue
        _check_typed(item, t)
        cur = StockCount.objects.select_for_update().filter(location=place, item=item, day=day, is_void=False).first()
        packs, extra = t.stored(), t.extra_fields()
        if cur is not None:
            # a size the page asks for only since a later record (nothing typed in it) does not touch the saved count
            old = {s: n for s, n in cur.packs}
            same_extra = (not extra["extras"] and not cur.extras) or (
                cur.extras and extra["extras"] and (cur.bain_kg, cur.skewers) == (extra["bain_kg"], extra["skewers"]))
            if {s: n for s, n in packs if n is not None or s in old} == old and cur.partial == t.partial and same_extra:
                continue
        if cur is None:
            cur = StockCount.objects.create(location=place, item=item, day=day, unit=item.unit, packs=packs,
                                            partial=t.partial, method=method_of(item), created_by=request.user, **extra)
            before, action, word = None, "stock.count.create", "شمارش"
        else:
            if not can_write(request.user, place, cur):
                raise BusinessError(named(f"شمارش «{item.name}» این روز را مالک ثبت کرده است؛ فقط خودش اصلاح می‌کند."))
            before, action, word = cur.snapshot(), "stock.count.update", "اصلاح شمارش"
            cur.packs, cur.partial, cur.unit, cur.method = packs, t.partial, item.unit, method_of(item)
            if cur.extras and extra["extras"] and cur.skewer_factor is not None and extra["skewer_factor"] is not None:
                extra["skewer_factor"] = cur.skewer_factor      # the factor a typed count was made with never changes
            for k, v in extra.items():
                setattr(cur, k, v)
            cur.updated_by, cur.updated_at = request.user, timezone.now()
            cur.save()
        audit.log(request, action, obj=cur, location=place, before=before, after=cur.snapshot(),
                  summary=f"{word} «{item.name}» — {jalali.format_date(day)}: {qty_of(cur).total_text}")
        done.append(cur)
    if not done and all(t.empty for t in typed.values()):
        raise BusinessError("حداقل یک کالا را بشمارید؛ خانه‌ی خالی یعنی شمرده نشده.")
    return done


# ------------------------------------------------------------------ writing: waste

@transaction.atomic
def save_waste(request, place, *, waste=None, item, day, qty, reason, client_token=None) -> StockWaste:
    """«ثبت ضایعات»: item, amount in its unit, reason. Lowers the stock only."""
    user = request.user
    if waste is not None:
        waste = StockWaste.objects.select_for_update().get(pk=waste.pk, location=place)
        if waste.is_void:
            raise BusinessError("این مورد حذف شده است.")
        _check_write(user, place, waste.day, waste)
    _check_write(user, place, day, waste)
    _check_item(item)
    if qty is None or qty <= 0:
        raise BusinessError("مقدار ضایعات را بنویسید.")
    if item.is_piece and qty != qty.to_integral_value():
        raise BusinessError(f"«{item.name}»: تعداد عدد باید عدد صحیح باشد.")
    reason = (reason or "").strip()[:300]
    if not reason:
        raise BusinessError("علت ضایعات را بنویسید.")
    if waste is None and client_token:
        old = StockWaste.objects.filter(client_token=client_token).first()
        if old is not None:                      # double click / resubmit: recorded once
            if old.created_by_id != user.pk or old.location_id != place.pk:
                raise BusinessError("فرم نامعتبر است؛ صفحه را دوباره باز کنید.")
            return old
    data = {"item": item, "day": day, "unit": item.unit, "qty": qty, "reason": reason}
    if waste is None:
        waste = StockWaste.objects.create(location=place, created_by=user, client_token=client_token or None, **data)
        before, action, word = None, "stock.waste.create", "ضایعات"
    else:
        before, action, word = waste.snapshot(), "stock.waste.update", "اصلاح ضایعات"
        for k, v in data.items():
            setattr(waste, k, v)
        if waste.snapshot() == before:
            return waste
        waste.updated_by, waste.updated_at = user, timezone.now()
        waste.save()
    audit.log(request, action, obj=waste, location=place, before=before, after=waste.snapshot(),
              summary=f"{word} «{item.name}» {amount_text(qty, item.is_piece)} — {jalali.format_date(day)} — {reason}")
    return waste


# ------------------------------------------------------------------ «مرجوعی بار» with an item

def return_qty(item, weight_kg, day):
    """The kg handed back in the item's unit: kg as typed; a piece item = whole pieces from its usual piece weight (None
    when that weight is not recorded: the stock is then «ناقص» until the next count, the debt works as always)."""
    if not item.is_piece:
        return Decimal(weight_kg).quantize(Q3)
    v = pricing.version_for(item, day)
    if v is None or not v.piece_kg:
        return None
    pieces = (Decimal(weight_kg) / Decimal(v.piece_kg)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return pieces or None                        # less than half a piece: not a known zero


# ------------------------------------------------------------------ owner: «شروع از این موجودی»

class _Rollback(Exception):
    pass


def current_start(place, item):
    return StockStart.objects.filter(location=place, item=item, superseded_at__isnull=True).first()


def can_undo(start) -> bool:
    """Like T-089: only the last start, once (an undo is not undone)."""
    return start is not None and not start.is_undo


def _write_start(request, place, item, *, day, packs, partial, note, batch="", is_undo=False, unit=None, method=None,
                 extra=None):
    now = timezone.now()
    old = StockStart.objects.select_for_update().filter(location=place, item=item, superseded_at__isnull=True).first()
    if old is not None:
        old.superseded_at, old.superseded_by = now, request.user
        old.save(update_fields=["superseded_at", "superseded_by"])
    return StockStart.objects.create(location=place, item=item, day=day, unit=unit or item.unit, packs=packs, partial=partial,
                                     method=method or method_of(item), **(extra or {}),
                                     note=(note or "").strip()[:300], batch=batch, previous=old, is_undo=is_undo,
                                     created_by=request.user), old


def _check_start(request, place, day, typed):
    from apps.branch.services import check_future_day
    _require_owner(request.user)
    if not parts.is_on("stock", place):
        raise BusinessError("این بخش هنوز روشن نشده است.")
    if day is None:
        raise BusinessError("روز را انتخاب کنید.")
    check_future_day(request.user, day)
    rows = {i: t for i, t in typed.items() if not t.empty}
    if not rows:
        raise BusinessError("موجودی حداقل یک کالا را بنویسید (صفر هم مجاز است).")
    for i, t in rows.items():
        _check_item(i)
        _check_typed(i, t)
        if t.has_empty:
            raise BusinessError(f"«{i.name}»: یک خانه خالی است؛ اگر چیزی نیست ۰ بنویسید.")
    return rows


def start_preview(request, place, day, typed) -> list:
    """[{item, old, new}] — today's stock before and after, read from the one calculation; nothing is kept (T-089)."""
    rows = _check_start(request, place, day, typed)
    today = timezone.localdate()
    old = {pk: s.state(today) for pk, s in load(place, rows).items()}
    new = {}
    try:
        with transaction.atomic():
            for item, t in rows.items():
                _write_start(request, place, item, day=day, packs=t.stored(), partial=t.partial, note="",
                             extra=t.extra_fields())
            new = {pk: s.state(today) for pk, s in load(place, rows).items()}
            raise _Rollback
    except _Rollback:
        pass
    return [{"item": i, "old": old[i.pk], "new": new[i.pk],
             "typed": Qty({_size(s): n for s, n in t.packs if n is not None}, (t.partial or ZERO) + _typed_extra(t),
                          i.is_piece)}
            for i, t in rows.items()]


def _typed_extra(t):
    out = Decimal(t.bain or 0) if t.extras else ZERO
    if t.extras and t.skewers and t.factor:
        out += Decimal(t.skewers) / Decimal(t.factor)
    return out.quantize(Q3)


@transaction.atomic
def start_from(request, place, day, typed, note="") -> list:
    """Owner: the stock at the END of `day` becomes the start of each given item — one item, or the whole place at once
    (one `batch`, undone together). Nothing is deleted; no money changes."""
    rows = _check_start(request, place, day, typed)
    lock_location(place)
    batch, out = uuid.uuid4().hex, []
    for item, t in rows.items():
        new, old = _write_start(request, place, item, day=day, packs=t.stored(), partial=t.partial, note=note, batch=batch,
                                extra=t.extra_fields())
        audit.log(request, "stock.start", obj=new, location=place, before=old.snapshot() if old else None,
                  after=new.snapshot(), summary=f"شروع از این موجودی «{item.name}» از پایان {jalali.format_date(day)}: "
                                                f"{qty_of(new).total_text}")
        out.append(new)
    return out


@transaction.atomic
def undo_start(request, place, starts, *, reason, confirm) -> int:
    """Owner: takes the given current starts back; the start before each one counts again (none = as if never started)."""
    from apps.owner.restart import _norm
    _require_owner(request.user)
    if _norm(confirm) != _norm(CONFIRM_UNDO):
        raise BusinessError(f"برای تأیید، عبارت «{CONFIRM_UNDO}» را دقیقاً بنویسید.")
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل برگشت را بنویسید.")
    lock_location(place)
    n = 0
    for st in StockStart.objects.select_for_update().filter(pk__in=[s.pk for s in starts], location=place,
                                                            superseded_at__isnull=True, is_undo=False):
        prev, new = st.previous, None
        if prev is not None:
            new, _old = _write_start(request, place, st.item, day=prev.day, packs=prev.packs, partial=prev.partial,
                                     unit=prev.unit, method=prev.method, note=f"برگشت: {reason}", is_undo=True,
                                     extra={"extras": prev.extras, "bain_kg": prev.bain_kg, "skewers": prev.skewers,
                                            "skewer_factor": prev.skewer_factor})
        else:
            st.superseded_at, st.superseded_by = timezone.now(), request.user
            st.save(update_fields=["superseded_at", "superseded_by"])
        audit.log(request, "stock.start_undo", obj=st, location=place, before=st.snapshot(),
                  after=new.snapshot() if new else None, summary=f"برگشت شروع از این موجودی «{st.item.name}». دلیل: {reason}")
        n += 1
    if not n:
        raise BusinessError("شروعی برای برگشت نیست.")
    return n


def last_batch(place, group=None):
    """The current starts of the owner's last start of several items at once, or []. T-093g: of one group."""
    qs = StockStart.objects.filter(location=place, superseded_at__isnull=True, is_undo=False).exclude(batch="")
    if group is not None:
        qs = qs.filter(item__group=group)
    last = qs.order_by("-id").first()
    if last is None:
        return []
    return list(StockStart.objects.filter(batch=last.batch, superseded_at__isnull=True).select_related("item"))


# ------------------------------------------------------------------ owner's full delete (apps.owner.delete)

def describe(obj) -> dict:
    """What the delete / restore pages show for a count or a waste record (no money)."""
    if isinstance(obj, StockCount):
        return {"kind": "شمارش", "day": obj.day, "amount_text": qty_of(obj).total_text, "text": obj.item.name}
    return {"kind": "ضایعات", "day": obj.day, "amount_text": amount_text(obj.qty, obj.unit == Item.Unit.PIECE),
            "text": f"{obj.item.name} — {obj.reason}"}


def check_restore(obj):
    if isinstance(obj, StockCount) and StockCount.objects.filter(
            location_id=obj.location_id, item_id=obj.item_id, day=obj.day, is_void=False).exclude(pk=obj.pk).exists():
        raise BusinessError(f"برای «{obj.item.name}» در {jalali.format_date(obj.day)} شمارش دیگری ثبت شده است؛ اول آن را حذف کنید.")


def has_records(item) -> bool:
    """`with_records` for one item."""
    return item.pk in with_records([item.pk])


def with_records(item_ids) -> set:
    """T-109: the ids of these items that have records (one query per table, whatever their number). The item was already bought, returned, counted, started or wasted: its unit (kg / piece) no longer changes
    (warehouse.services.save_item), so old amounts are never read in another unit. T-105 (owner, D-122): also after
    its first SALE to a branch (item invoice line) or its first row in «آنالیز غذاها»."""
    from apps.central.models import CentralInvoiceLine, CentralReturn
    from apps.parties.models import CounterpartyEntry
    from apps.finance.models import GoodsExit          # T-100
    from .models_bought import BranchInvoiceLine
    from .models_dishes import DishRow, KoobidehRow
    from .models_packs import PackRow                  # its amounts are read in the item's unit, as in DishRow
    left, found = set(item_ids), set()
    for model, field in ((PurchaseLine, "item"), (CounterpartyEntry, "stock_item"), (CentralReturn, "stock_item"),
                         (StockCount, "item"), (StockStart, "item"), (StockWaste, "item"), (GoodsExit, "item"),
                         (CentralInvoiceLine, "item"), (DishRow, "item"), (KoobidehRow, "item"),
                         (BranchInvoiceLine, "item"), (PackRow, "item")):                     # T-110
        if left:
            hit = set(model.objects.filter(**{f"{field}__in": left}).order_by().values_list(field, flat=True).distinct())
            found |= hit
            left -= hit
    return found
