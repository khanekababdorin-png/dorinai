"""T-091 (owner): the «انبار» window — preview, look only. GET pages only; every number is «—»; every input and
button is switched off while its part is off (parts.PARTS); nothing is read from or written to the database except
the places (Location) and the user. Access: access.can_open (one rule), else 404."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse

from . import access, parts

SAFE = ("GET", "HEAD", "OPTIONS")


def warehouse_view(page, part):
    """Resolves the place (if any), applies the ONE access rule (404), and refuses every change request while the
    part is off (403). A later stage that switches its part on adds its own POST handling to its own view."""
    def decorator(view):
        @login_required
        @wraps(view)
        def wrapper(request, *args, code=None, **kwargs):
            place = None
            if code is not None:
                place = next((p for p in access.places_for(request.user) if p.code == code), None)
                if place is None:
                    raise Http404
            if not access.can_open(request.user, page, place):
                raise Http404
            if request.method not in SAFE and not parts.is_on(part):
                raise PermissionDenied
            if place is not None:
                kwargs["place"] = place
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


def _ctx(request, part, place=None, **extra):
    ctx = {"enter": access.can_enter(request.user, part, place), "place": place,
           "place_name": access.place_label(place) if place is not None else "",
           "central": access.is_central(place)}
    ctx.update(extra)
    return ctx


def _place_tiles(user, place):
    """The tiles of one place's page, in the same order everywhere."""
    c = place.code
    tiles = [("موجودی سردخانه" if access.is_central(place) else "موجودی", reverse("warehouse:stock", args=[c]), "stock"),
             ("شمارش هفتگی", reverse("warehouse:count", args=[c]), "count"),
             ("ضایعات", reverse("warehouse:waste", args=[c]), "waste")]
    return [{"label": l, "url": u} for l, u, page in tiles if access.can_open(user, page, place)]


def _places(user, target):
    return [{"label": access.place_label(p), "url": reverse(target, args=[p.code])} for p in access.places_for(user)]


@warehouse_view("home", "stock")
def home(request):
    """Owner: its 4 tiles. Partner / accountant: choose a place. Central / branch manager: its own place's page."""
    u = request.user
    if u.is_owner:
        tiles = [("کالاها و قیمت‌ها", reverse("warehouse:items")), ("موجودی", reverse("warehouse:places")),
                 ("مقایسهٔ شعبه‌ها", reverse("warehouse:compare")), ("آنالیز غذاها", reverse("warehouse:dishes"))]
        return render(request, "warehouse/hub.html", _ctx(request, "stock", tiles=[{"label": l, "url": x} for l, x in tiles]))
    if u.is_partner or u.is_accountant:
        return places(request)
    return _place_page(request, access.places_for(u)[0])


@warehouse_view("places", "stock")
def places(request):
    target = "warehouse:place" if request.user.is_partner else "warehouse:stock"
    return render(request, "warehouse/places.html", _ctx(request, "stock", places=_places(request.user, target),
                                                         back=reverse("warehouse:home") if request.user.is_owner else None))


def _place_page(request, place):
    u = request.user
    shortcuts = []
    if access.is_central(place) and not u.is_accountant:
        # later: the EXISTING central purchase page and branch invoice page (they do not change in T-091)
        shortcuts = [{"label": "خرید کالا", "url": reverse("office:purchases"),
                      "enter": access.can_enter(u, "purchase", place)},
                     {"label": "فروش به شعبه", "url": reverse("office:home"), "enter": access.can_enter(u, "sale", place)}]
    back = reverse("warehouse:home") if (u.is_partner or u.is_owner) else None
    return render(request, "warehouse/place.html", _ctx(request, "stock", place, tiles=_place_tiles(u, place),
                                                        shortcuts=shortcuts, back=back))


@warehouse_view("place", "stock")
def place(request, place):
    return _place_page(request, place)


def _back(user, place, page):
    """Where «بازگشت» leads: owner / accountant stock → the place chooser; partner → the place's page; a manager →
    its warehouse home (= its place's page)."""
    if page == "stock" and (user.is_owner or user.is_accountant):
        return reverse("warehouse:places")
    if user.is_partner or user.is_owner:
        return reverse("warehouse:place", args=[place.code])
    return reverse("warehouse:home")


@warehouse_view("stock", "stock")
def stock(request, place):
    return render(request, "warehouse/stock.html", _ctx(request, "stock", place, items=parts.item_list(),
                                                        back=_back(request.user, place, "stock")))


@warehouse_view("stock_item", "stock")
def stock_item(request, place, key):
    if key not in parts.ITEM_NAMES:
        raise Http404
    return render(request, "warehouse/stock_item.html", _ctx(request, "stock", place, item_name=parts.ITEM_NAMES[key],
                                                             back=reverse("warehouse:stock", args=[place.code])))


@warehouse_view("count", "count")
def count(request, place):
    return render(request, "warehouse/count.html", _ctx(request, "count", place, items=parts.item_list(),
                                                        back=_back(request.user, place, "count")))


@warehouse_view("waste", "waste")
def waste(request, place):
    return render(request, "warehouse/waste.html", _ctx(request, "waste", place, items=parts.item_list(),
                                                        back=_back(request.user, place, "waste")))


@warehouse_view("items", "items")
def items(request):
    return render(request, "warehouse/items.html", _ctx(request, "items", items=parts.item_list(),
                                                        back=reverse("warehouse:home")))


@warehouse_view("item", "items")
def item(request, key):
    if key not in parts.ITEM_NAMES:
        raise Http404
    return render(request, "warehouse/item.html", _ctx(request, "items", item_name=parts.ITEM_NAMES[key],
                                                       back=reverse("warehouse:items")))


@warehouse_view("compare", "compare")
def compare(request):
    branches = [p for p in access.all_places() if not access.is_central(p)]
    return render(request, "warehouse/compare.html", _ctx(request, "compare", branches=branches,
                                                          back=reverse("warehouse:home")))


@warehouse_view("dishes", "dishes")
def dishes(request):
    return render(request, "warehouse/dishes.html", _ctx(request, "dishes", back=reverse("warehouse:home")))
