"""T-091 (owner): THE ONE access rule of the warehouse window (enforced on the server by views.warehouse_view).

Who sees the window: owner, partner, central manager, the managers of the live branches, accountant.
  * owner: everything; ONLY the owner opens «کالاها و قیمت‌ها», «مقایسه‌ی شعبه‌ها», «آنالیز غذاها».
  * central manager: Central only (موجودی سردخانه, شمارش هفتگی, ضایعات, the two central shortcuts).
  * branch manager: its own branch only (موجودی, شمارش هفتگی, ضایعات); another branch → 404.
  * partner: the central and branch managers' pages of every place, VIEW ONLY.
  * accountant: the stock pages only (موجودی + item history), VIEW ONLY.
T-093b (D-112): stock, count and waste are LIVE for Central (branches stay the preview). There the owner and the central
manager record (warehouse.stock.can_write); partner and accountant look only; «شروع از این موجودی» is owner only.
T-094 (owner): stock, count and waste are live per place (owner switch, parts.place_on). A switched-on branch: the owner
and that branch's manager record; «شروع از این موجودی» stays owner only (every switched-on place). «آنالیز غذاها» and
its koobideh section: owner only, also by direct address.
Everything not allowed → 404 (we do not confirm that the page exists)."""
from apps.core.models import Location

from . import parts

OWNER_PAGES = frozenset({"items", "item", "changed", "compare", "dishes", "dish", "koobideh", "pending", "groups",
                         "group", "switches", "swaps", "settings", "packs",           # T-110 part F: packs
                         "complete"})    # T-093g: groups; T-094: dishes, koobideh, place switches; T-105: «نیاز به تکمیل»;
#                                                            T-095: interchangeable items (owner only)
PLACE_PAGES = frozenset({"place", "stock", "stock_item", "count", "waste"})
CENTRAL_OWNER_PAGES = frozenset({"start"})        # «شروع از این موجودی» (owner; T-094: every switched-on place)
CENTRAL_WRITE_PAGES = frozenset({"waste_edit"})   # correct one waste record (owner; the place's own manager)
ACCOUNTANT_PLACE_PAGES = frozenset({"stock", "stock_item"})
OWNER_PARTS = frozenset({"items", "compare", "dishes"})
CENTRAL_PARTS = frozenset({"purchase", "sale"})


def all_places():
    """Central (the active kitchen) first, then every live branch — the same order on every page."""
    kitchen = list(Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True)[:1])
    branches = list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))
    return kitchen + branches


def places_for(user):
    """The places whose warehouse pages this user may open."""
    if not (user.is_authenticated and user.is_active):
        return []
    if user.is_owner or user.is_partner or user.is_accountant:
        return all_places()
    if user.is_central_manager:
        return [p for p in all_places() if p.kind == Location.Kind.KITCHEN]
    if user.is_branch_manager and user.location_id and user.location.branch_ops_enabled and user.location.is_active:
        return [user.location]
    return []


def sees_warehouse(user):
    """The «انبار» window on the home page and the menu entry."""
    return bool(places_for(user))


def can_open(user, page, place=None):
    if not (user.is_authenticated and user.is_active):
        return False
    if page in OWNER_PAGES:
        return user.is_owner
    if page == "home":
        return sees_warehouse(user)
    if page == "cm_items":                      # T-094 pilot: «کالا و قیمت خرید» (owner, central manager; pilot switch)
        from .purchases import pilot_open
        return (user.is_owner or user.is_central_manager) and pilot_open()
    if page == "places":                        # the place chooser (owner, partner, accountant)
        return user.is_owner or user.is_partner or user.is_accountant
    if page == "all":                           # T-099: the stock of every place in one table (owner, partner)
        return user.is_owner or user.is_partner
    if page == "diffs":                         # T-099: «کسری و اضافه» — the managers, owner, partner (own places);
        return sees_warehouse(user) and not user.is_accountant      # not the accountant (AccountantGuard list unchanged)
    if page in CENTRAL_OWNER_PAGES:
        return user.is_owner and place is not None and parts.place_on(place)
    if page in CENTRAL_WRITE_PAGES:
        return (place is not None and not (user.is_partner or user.is_accountant)
                and place.pk in {p.pk for p in places_for(user)})
    if page not in PLACE_PAGES or place is None or place.pk not in {p.pk for p in places_for(user)}:
        return False
    if user.is_accountant:
        return page in ACCOUNTANT_PLACE_PAGES
    return True


def can_enter(user, part, place=None):
    """May this user record in this part? Never while the part is off (T-091: all off). Partner and accountant:
    view only (owner, T-091). Owner-only parts: the owner. Place parts: the owner, or the place's own manager."""
    if not parts.is_on(part, place) or user.is_partner or user.is_accountant:
        return False
    if part in OWNER_PARTS:
        return user.is_owner
    if part in CENTRAL_PARTS:            # T-092: the two central shortcuts belong to Central only (partner: view only, T-091)
        return is_central(place) and (user.is_owner or user.is_central_manager)
    if user.is_owner:
        return True
    return place is not None and place.pk in {p.pk for p in places_for(user)}


def place_label(place):
    return "مرکزی" if place.kind == Location.Kind.KITCHEN else f"شعبه {place.name}"


def is_central(place):
    return place is not None and place.kind == Location.Kind.KITCHEN
