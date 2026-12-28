"""T-100 (owner, 1405/10/06 (2026-12-27)) — goods exits: a partner takes goods instead of money. THE rules, one function
each, enforced on the server:

* who takes from where ....... `place_for(letter)`: A, F, M from CENTRAL (accounts.forms.PARTNER_OWN_LETTERS); any other
                               letter (O, H) from the branch whose exit titles have it (config, Location.exit_titles)
* who records ................ `can_record(user, letter, place)`: from central — the owner and the partners; from a
                               branch — whoever may already record that person's exits there (finance.services
                               exit_scope / can_see_exit + writing in that branch). Nobody else (blocking).
* the value .................. `unit_price(item, day)`: the central-to-branch sale price of one unit on that date (the
                               same calculation as an item invoice, warehouse.pricing). Stored with the record. No price
                               = «بدون قیمت»: stored without a value, never counted as zero.
* stock ...................... the goods leave that place's stock (warehouse.stock reads GoodsExit; a branch only while
                               its stock is on). A void / owner delete / restore moves them back on read.
* money ...................... none: no cash, card, branch ↔ central or supplier balance reads GoodsExit.
* who sees ................... `visible(user, qs)`: owner and partners every record; a branch manager only the letters
                               of its exit scope in its own branch; everyone else nothing."""
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounts.forms import PARTNER_OWN_LETTERS
from apps.branch.services import BusinessError, check_edit_day
from apps.core import audit, jalali
from apps.core.db import lock_location
from apps.core.models import Location
from .models import GoodsExit, SourceExit

NO_PRICE = "بدون قیمت"


def central_place():
    return Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True).order_by("sort_order", "id").first()


def letters():
    """Every person letter that may take goods (never «خروج مرکزی»)."""
    return [c for c, _ in SourceExit.Title.choices if c not in SourceExit.CENTRAL_EXPENSE_TITLES]


def place_for(letter):
    """The place this person takes goods from, or None (no such place configured)."""
    if letter in PARTNER_OWN_LETTERS:
        return central_place()
    if letter not in letters():
        return None
    return (Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True,
                                    exit_titles__contains=letter).order_by("sort_order", "id").first())


def can_record(user, letter, place) -> bool:
    from .services import can_see_exit
    if user is None or not user.is_authenticated or not user.is_active or place is None:
        return False
    if place_for(letter) is None or place_for(letter).pk != place.pk:
        return False
    if place.kind == Location.Kind.KITCHEN:
        return bool(user.is_owner or user.is_partner)
    return bool(can_see_exit(user, letter) and user.can_write_location(place)
                and letter in (place.exit_titles or ""))


def choices_for(user):
    """[(letter, place)] this user may record, in the order A, F, M, O, H."""
    out = []
    for c in letters():
        p = place_for(c)
        if p is not None and can_record(user, c, p):
            out.append((c, p))
    return out


def visible(user, qs):
    from .services import exit_scope
    if user is None or not user.is_authenticated or getattr(user, "is_accountant", False) \
            or getattr(user, "is_central_manager", False):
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
    from apps.warehouse import pricing
    v = pricing.version_for(item, day)
    if v is None:
        return None
    inp = pricing.inputs_for(item, v, day)
    pr = pricing.price_of(v, item.unit, purchase=inp.purchase, additives=inp.additives,
                          additives_label=pricing.ADDITIVES_MISSING)
    return pr.unit_price


def value_of(qty, price):
    from apps.warehouse import pricing
    return None if price is None else pricing.rial(Decimal(qty) * price)


def items():
    """The items that may be taken: the same list «فروش به شعبه» offers (never an additive)."""
    from apps.warehouse.pricing import sale_items
    return sale_items()


@transaction.atomic
def save(request, *, letter, item, day: date, qty, note="", client_token=None) -> GoodsExit:
    user = request.user
    place = place_for(letter)
    if not can_record(user, letter, place):
        raise BusinessError("ثبت خروج کالا برای این شخص برای شما مجاز نیست.")
    if client_token:
        old = GoodsExit.objects.filter(client_token=client_token, created_by=user).first()
        if old is not None:
            return old                               # a double submit returns the first record, never a second one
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
    if place.kind == Location.Kind.BRANCH:
        check_edit_day(user, place, day)            # the branch's own day rule (pilot: a warning outside the window)
    elif day > timezone.localdate() and not user.is_owner:
        raise BusinessError("تاریخ آینده مجاز نیست.")
    lock_location(place)
    price = unit_price(item, day)
    g = GoodsExit.objects.create(location=place, title=letter, item=item, exit_date=day, unit=item.unit, qty=qty,
                                 unit_price=price, value=value_of(qty, price), note=(note or "").strip()[:300],
                                 created_by=user, client_token=client_token or None)
    audit.log(request, "goods_exit.create", obj=g, location=place, after=g.snapshot(),
              summary=f"خروج کالا {g.get_title_display()}: {item.name} {qty.normalize():f} — "
                      f"{jalali.format_input(day)} — " + (f"{g.value:,} ریال" if g.priced else NO_PRICE))
    return g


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
    if g.location.kind == Location.Kind.BRANCH:
        check_edit_day(request.user, g.location, g.exit_date)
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
