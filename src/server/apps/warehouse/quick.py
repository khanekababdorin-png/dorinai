"""T-095 (owner) part E — «+ تعریف جدید» in place. Wherever an item is chosen from a list in the warehouse (dish analysis,
«ثبت خرید», «فروش به شعبه», waste), a new item can be created in a small window and is chosen at once; nothing typed
is lost (no page change). Only name, group and unit are needed; the rest stays «ناقص» until the owner fills it.

Who sees it: only the roles that may ALREADY define an item — the owner (every group), and the central manager while
«دسترسی باز پایلوت» is on (goods groups only, never an additive: services.save_item(pilot=True)). Everyone else: no
button, and the address answers 404. Similar names are shown first, so an item is not defined twice."""
import re

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_http_methods

from apps.branch.services import BusinessError
from . import groups, services
from .models import Item

_FA = str.maketrans("يكۀة", "یکهه")


def can_define(user) -> bool:
    if not (getattr(user, "is_authenticated", False) and user.is_active):
        return False
    if user.is_owner:
        return True
    from .purchases import pilot_open
    return bool(user.is_central_manager and pilot_open())


def define_groups(user):
    """The groups this user may define an item in (switched-on only)."""
    gs = [g for g in groups.all_groups() if g.is_active]
    return gs if user.is_owner else [g for g in gs if not g.is_additive]


def _norm(s):
    s = (s or "").translate(_FA).replace("‌", " ")
    return re.sub(r"\s+", " ", s).strip()


def rank(q, rows, limit=8):
    """THE ONE «similar names» rule: `rows` = (name, object); starts with `q`, contains it, or shares a word — closest
    first. T-107b part 9: also for counterparties and staff."""
    n = _norm(q)
    if len(n) < 2:
        return []
    words = {w for w in n.split() if len(w) >= 2}
    scored = []
    for raw, it in rows:
        name = _norm(raw)
        if name == n:
            s = 0
        elif name.startswith(n) or n.startswith(name):
            s = 1
        elif n in name or name in n:
            s = 2
        elif words & set(name.split()):
            s = 3
        else:
            continue
        scored.append((s, len(name), it))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [it for _, _, it in scored[:limit]]


def similar(q, limit=8):
    """Items whose name looks like `q`, closest first."""
    return [{"id": it.pk, "name": it.name, "group": it.group.name if it.group_id else "", "on": it.is_active}
            for it in rank(q, ((i.name, i) for i in Item.objects.select_related("group")), limit)]


def item_json(it):
    from .dish_views import _units_for
    units, default = _units_for(it)
    return {"id": it.pk, "name": it.name, "group": it.group_id, "group_name": it.group.name, "unit": it.unit,
            "units": units, "default": default}


@login_required
@require_http_methods(["GET", "POST"])
def endpoint(request):
    if not can_define(request.user):
        raise Http404
    if request.method == "GET":
        return JsonResponse({"similar": similar(request.GET.get("q", ""))})
    code = request.POST.get("group") or ""
    if code not in {g.code for g in define_groups(request.user)}:
        return JsonResponse({"error": "گروه را انتخاب کنید."}, status=400)
    try:
        unit = request.POST.get("unit")
        it = services.save_item(request, None, name=request.POST.get("name"), unit=unit, group=code,
                                buy_unit=unit if unit in Item.BuyUnit.values else None, pilot=not request.user.is_owner)
    except BusinessError as e:
        return JsonResponse({"error": str(e)}, status=400)
    return JsonResponse({"item": item_json(it)})
