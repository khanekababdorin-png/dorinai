"""T-100 (owner, 1405/10/06 (2026-12-27)) — goods exits: a partner takes goods instead of money. THE rules, one function
each, enforced on the server:

* who takes from where ....... `place_for(letter)`: A, F, M from CENTRAL (accounts.forms.PARTNER_OWN_LETTERS); any other
                               letter (O, H) from the branch whose exit titles have it (config, Location.exit_titles)
* who records ................ `can_record(user, letter, place)`: from central — the owner, the partners and (T-104
                               part 3b, owner, D-123, replaces that part of D-117) the central manager, only A / F / M,
                               day = THE central edit window (central.services.can_edit_invoice_day), no future day;
                               from a branch — whoever may already record that person's exits there (finance.services
                               exit_scope / can_see_exit + writing in that branch). Nobody else (blocking).
* central manager sees ....... the live goods exits of central (who, goods, quantity, date) — never a value, a cash
                               exit, «سهم خروج‌ها», the home exits window or a total per person (`shows_value`); voids
                               only their own records (the owner any).
* the value .................. `unit_price(item, day)`: the central-to-branch sale price of one unit on that date (the
                               same calculation as an item invoice, warehouse.pricing). Stored with the record. No price
                               = «بدون قیمت»: stored without a value, never counted as zero.
* stock ...................... the goods leave that place's stock (warehouse.stock reads GoodsExit; a branch only while
                               its stock is on). A void / owner delete / restore moves them back on read.
* money ...................... none: no cash, card, branch ↔ central or supplier balance reads GoodsExit.
* who sees ................... `visible(user, qs)`: owner and partners every record; a branch manager only the letters
                               of its exit scope in its own branch; the central manager the central records (no
                               value); everyone else nothing. T-104 part 1 (D-123): the value only for the owner,
                               everyone else ÷ the share (finance.exitshare)."""
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounts.forms import PARTNER_OWN_LETTERS
from apps.branch.services import BusinessError, check_edit_day
from apps.core import audit, jalali, once
from apps.core.db import lock_location
from apps.core.models import Location
from .models import GoodsExit, SourceExit

NO_PRICE = "بدون قیمت"


def central_place():
    return Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True).order_by("sort_order", "id").first()


def letters():
    """Every person letter that may take goods (never «خروج مرکزی»)."""
    return [c for c, _ in SourceExit.Title.choices if c not in SourceExit.CENTRAL_EXPENSE_TITLES]


def places() -> dict:
    """T-109: {letter: the place this person takes goods from, or None (no such place configured)}, in two queries."""
    central, out = central_place(), {}
    branches = list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True)
                    .order_by("sort_order", "id"))
    for c in letters():
        out[c] = central if c in PARTNER_OWN_LETTERS else next((b for b in branches if c in (b.exit_titles or "")), None)
    return out


def place_for(letter):
    """The place this person takes goods from, or None: `places` for one letter."""
    return places().get(letter)


def can_record(user, letter, place) -> bool:
    return place is not None and _can_record(user, letter, place, place_for(letter))


def _can_record(user, letter, place, home) -> bool:
    """`home` = the letter's own place (place_for)."""
    from .services import can_see_exit
    if user is None or not user.is_authenticated or not user.is_active or place is None:
        return False
    if home is None or home.pk != place.pk:
        return False
    if place.kind == Location.Kind.KITCHEN:
        # T-104 part 3b (owner, D-123, replaces that part of D-117): the central manager too — only A, F, M (place_for
        # gives central only to them), only from central; never O / H, never from a branch
        return bool(user.is_owner or user.is_partner or is_central_recorder(user))
    return bool(can_see_exit(user, letter) and user.can_write_location(place)
                and letter in (place.exit_titles or ""))


def is_central_recorder(user) -> bool:
    """T-104 part 3b: the central manager (not the owner, not a partner) — records A / F / M goods from central."""
    return bool(getattr(user, "is_central_manager", False) and not user.is_owner and not user.is_partner)


def shows_value(user) -> bool:
    """T-104 part 3b: the central manager sees who, which goods, quantity and date — never a value or a per-person sum."""
    return not is_central_recorder(user)


def choices_for(user):
    """[(letter, place)] this user may record, in the order A, F, M, O, H."""
    return [(c, p) for c, p in places().items() if p is not None and _can_record(user, c, p, p)]


def visible(user, qs):
    from .services import exit_scope
    if user is None or not user.is_authenticated or getattr(user, "is_accountant", False):
        return qs.none()
    if is_central_recorder(user):                    # T-104 part 3b: the live goods exits of the central kitchen only
        return qs.filter(location__kind=Location.Kind.KITCHEN, title__in=list(PARTNER_OWN_LETTERS))
    if getattr(user, "is_central_manager", False):
        return qs.none()
    scope = exit_scope(user)
    if scope is None and (user.is_owner or user.is_partner):
        return qs
    if not getattr(user, "is_branch_manager", False) or not user.location_id:
        return qs.none()
    qs = qs.filter(location=user.location_id)
    return qs if scope is None else qs.filter(title__in=scope)


def unit_price(item, day):
    """The central-to-branch sale price of ONE unit of `item` (kg or piece) on `day`, or None (= «بدون قیمت»)."""
    return unit_prices([item], day)[item.pk]


def unit_prices(items, day) -> dict:
    """T-109: {item id: unit price or None} of a list of items on one day, read together."""
    from apps.warehouse import pricing
    return {pk: (None if v is None else pr.unit_price) for pk, (v, pr, _inp) in pricing.priced_many(items, day).items()}


def value_of(qty, price):
    from apps.warehouse import pricing
    return None if price is None else pricing.rial(Decimal(qty) * price)


def items():
    """The items that may be taken: the same list «فروش به شعبه» offers (never an additive)."""
    from apps.warehouse.pricing import sale_items
    return sale_items()


def _check_day(user, place, day):
    """The day rule of the place: a branch — its own rule (check_edit_day); central — the central manager by THE central
    edit window (central.services.can_edit_invoice_day, T-104 part 3b), no future day; everyone else no future day
    (the owner any day)."""
    if place.kind == Location.Kind.BRANCH:
        check_edit_day(user, place, day)            # the branch's own day rule (pilot: a warning outside the window)
    elif is_central_recorder(user):
        from apps.central.services import _check_day as central_day
        if day > timezone.localdate():
            raise BusinessError("تاریخ آینده مجاز نیست.")
        central_day(user, place, day)
    elif day > timezone.localdate() and not user.is_owner:
        raise BusinessError("تاریخ آینده مجاز نیست.")


@transaction.atomic
def save(request, *, letter, item, day: date, qty, note="", client_token=None) -> GoodsExit:
    user = request.user
    place = place_for(letter)
    if not can_record(user, letter, place):
        raise BusinessError("ثبت خروج کالا برای این شخص برای شما مجاز نیست.")
    if item is None or not items().filter(pk=item.pk).exists():
        raise BusinessError("کالا را از فهرست انتخاب کنید.")
    try:
        qty = Decimal(qty)
    except Exception:
        raise BusinessError("مقدار را درست بنویسید.")
    if qty <= 0:
        raise BusinessError("مقدار باید بیشتر از صفر باشد.")
    if day is None:
        raise BusinessError("تاریخ را انتخاب کنید.")
    _check_day(user, place, day)
    lock_location(place)
    # T-107a part 3 (D-126): AFTER the lock — of two simultaneous submits the second one finds the first record (was: a
    # unique error, page 500)
    old = once.first_record(GoodsExit, client_token, user, lambda x: (
        x.title == letter and x.item_id == item.pk and x.exit_date == day and x.qty == qty
        and x.note == (note or "").strip()[:300]))
    if old is not None:
        return old
    price = unit_price(item, day)
    g = GoodsExit.objects.create(location=place, title=letter, item=item, exit_date=day, unit=item.unit, qty=qty,
                                 unit_price=price, value=value_of(qty, price), note=(note or "").strip()[:300],
                                 created_by=user, client_token=once.clean(client_token))
    audit.log(request, "goods_exit.create", obj=g, location=place, after=g.snapshot(),
              summary=f"خروج کالا {g.get_title_display()}: {item.name} {qty.normalize():f} — "
                      f"{jalali.format_input(day)} — " + (f"{g.value:,} ریال" if g.priced else NO_PRICE))
    return g


def prechecks(user, letter, item, day, qty) -> list:
    """T-104 part 3e (owner, D-123): the warnings before saving a goods exit (core.prewarn: warn only, never block).
    * the stock of that place would become negative (the warehouse engine's own figure; unknown stock = no warning);
    * the quantity is far above the usual of the same item and place (≥ LIMITS["qty_times"] × the median of at least
      LIMITS["min_history"] recent goods exits);
    * an unusually old day."""
    from apps.core import prewarn
    from apps.core.prewarn import Warn
    from apps.warehouse import stock
    out = []
    place = place_for(letter)
    try:
        qty = Decimal(qty)
    except Exception:
        return out
    if place is None or item is None or qty <= 0:
        return out
    try:
        s = stock.load(place, [item]).get(item.pk)
        total = s.state(day).total if s is not None else None
    except Exception:                                # a place without stock: nothing to compare with
        total = None
    if total is not None and total - qty < 0:
        out.append(Warn("stock_negative", f"با این خروج موجودی «{item.name}» منفی می‌شود "
                                          f"(موجودی {stock.amount_text(total, piece=item.unit == 'piece')}).", "qty"))
    hist = [g for g in GoodsExit.objects.filter(location=place, item=item, is_void=False)
            .order_by("-exit_date", "-id").values_list("qty", flat=True)[:prewarn.LIMITS["history_max"]]]
    if len(hist) >= prewarn.LIMITS["min_history"]:
        from statistics import median
        u = median(hist)
        if u > 0 and qty >= u * prewarn.LIMITS["qty_times"]:
            out.append(Warn("qty_far", f"این مقدار ({stock.amount_text(qty, piece=item.unit == 'piece')}) خیلی بیشتر از "
                                       f"همیشه ({stock.amount_text(u, piece=item.unit == 'piece')}) است؛ شاید بسته "
                                       "به‌جای واحد نوشته شده.", "qty"))
    out.append(prewarn.old_day(day, field="exit_date"))
    return [w for w in out if w]


def fill_unpriced(request, items=None) -> int:
    """T-101 (owner, D-119): a live goods exit saved «بدون قیمت» takes its value as soon as a price is valid for its
    day (same unit_price as on saving). A value once set is FIXED on purpose: a later price change never changes it.
    Called after every write that can make a price valid (a price version, a goods purchase). Audited. Returns how many
    exits got a value."""
    qs = GoodsExit.objects.filter(is_void=False, value__isnull=True).select_related("item", "location")
    if items is not None:
        qs = qs.filter(item_id__in=[getattr(i, "pk", i) for i in items])
    n = 0
    for g in qs:
        price = unit_price(g.item, g.exit_date)
        if price is None:
            continue
        before = g.snapshot()
        g.unit_price, g.value = price, value_of(g.qty, price)
        g.save(update_fields=["unit_price", "value"])
        audit.log(request, "goods_exit.priced", obj=g, location=g.location, before=before, after=g.snapshot(),
                  summary=f"خروج کالا {g.get_title_display()}: {g.item.name} — {jalali.format_input(g.exit_date)} — "
                          f"قیمت آن روز ثبت شد: {g.value:,} ریال")
        n += 1
    return n


def can_void(user, g) -> bool:
    """Its writer (still allowed to record that person) or the owner; never a voided record."""
    if g.is_void or not can_record(user, g.title, g.location):
        return False
    return bool(user.is_owner or g.created_by_id == user.pk)


@transaction.atomic
def void(request, g, reason):
    g = GoodsExit.objects.select_for_update().get(pk=g.pk)
    if not can_void(request.user, g):
        raise BusinessError("ابطال این خروج کالا برای شما مجاز نیست.")
    reason = (reason or "").strip()
    if not reason:
        raise BusinessError("دلیل ابطال را بنویسید.")
    if g.location.kind == Location.Kind.BRANCH or is_central_recorder(request.user):
        _check_day(request.user, g.location, g.exit_date)
    before = g.snapshot()
    g.is_void, g.voided_by, g.voided_at, g.void_reason = True, request.user, timezone.now(), reason[:300]
    g.save(update_fields=["is_void", "voided_by", "voided_at", "void_reason"])
    audit.log(request, "goods_exit.void", obj=g, location=g.location, before=before, after=g.snapshot(),
              summary=f"ابطال خروج کالا {g.get_title_display()}: {g.item.name}. دلیل: {reason}")


def live(qs=None):
    return (qs if qs is not None else GoodsExit.objects.all()).filter(is_void=False)


def priced_sum(qs) -> int:
    return live(qs).filter(value__isnull=False).aggregate(s=Sum("value"))["s"] or 0


def unpriced_count(qs) -> int:
    return live(qs).filter(value__isnull=True).count()
