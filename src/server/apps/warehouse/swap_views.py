"""T-095 (owner) part D — the page «کالاهای جایگزین». OWNER ONLY (access.OWNER_PAGES → 404 for everyone else, also by
direct address). Rules: warehouse.swap."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.branch.services import BusinessError
from . import access, parts, pricing, stock, swap
from .models import Item
from .models_swap import SwapGroup


def _members(post, prefix):
    out = []
    for it in stock.stock_items():
        if post.get(f"{prefix}m-{it.pk}") == "1":
            raw = post.get(f"{prefix}s-{it.pk}")
            try:
                share = pricing.parse_qty(raw)
            except pricing.LineError as e:
                raise BusinessError(f"«{it.name}»: {e}")
            out.append((it, share))
    return out


def _places():
    return [p for p in access.all_places() if access.is_central(p) or parts.place_on(p)]


def page(request, ctx):
    if request.method == "POST":
        act = request.POST.get("act")
        try:
            if act in ("new", "edit"):
                group = get_object_or_404(SwapGroup, pk=request.POST.get("pk") or 0) if act == "edit" else None
                prefix = f"g{group.pk}-" if group else "n-"
                swap.save_group(request, group, name=request.POST.get(prefix + "name"),
                                members=_members(request.POST, prefix),
                                is_active=request.POST.get(prefix + "active", "1") == "1")
                messages.success(request, "گروه ذخیره شد.")
            elif act == "link":
                raw = request.POST.get("back_group") or ""
                swap.link_back_waste(request, get_object_or_404(SwapGroup, pk=raw) if raw else None)
                messages.success(request, "ذخیره شد؛ پشت‌چرخیِ همهٔ روزها با آن حساب می‌شود." if raw
                                 else "پشت‌چرخی به هیچ گروهی وصل نیست؛ ثبت می‌شود و چیزی کم نمی‌کند.")
        except BusinessError as e:
            messages.error(request, str(e))
        return redirect(reverse("warehouse:swaps"))
    items = list(stock.stock_items())
    places = _places()
    from .models_swap import SwapMember
    taken = set(SwapMember.objects.filter(active=True).values_list("item_id", flat=True))
    out, gs = [], swap.groups()
    reports = swap.reports([g for g in gs if g.is_active], places)          # T-109: each place read once
    for g in gs:
        mine = {m.item_id: m for m in g.members.all()}
        reps = []
        if g.is_active:
            for p in places:
                reps.append({"place": access.place_label(p), "r": reports[(g.pk, p.pk)]})
        out.append({"g": g, "reps": reps, "prefix": f"g{g.pk}-",
                    "rows": [{"item": i, "on": i.pk in mine, "share": mine[i.pk].share if i.pk in mine else None,
                              "taken": i.pk in taken and i.pk not in mine} for i in items]})
    return render(request, "warehouse/swaps.html", {
        **ctx, "groups": out, "new_rows": [{"item": i, "taken": i.pk in taken} for i in items],
        "linked": SwapGroup.objects.filter(takes_back_waste=True).first(), "far": swap.FAR,
        "back": reverse("warehouse:home")})
