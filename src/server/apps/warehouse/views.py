"""T-091 (owner): the «انبار» window — preview, look only. GET pages only; every number is «—»; every input and
button is switched off while its part is off (parts.PARTS); nothing is read from or written to the database except
the places (Location) and the user. Access: access.can_open (one rule), else 404.
T-092 (owner, D-108): the part «items» is ON — «کالاها و قیمت‌ها» (owner only): items, price versions, «شروع رسمی»,
the item invoices whose amount was changed. T-093b (D-112): stock, count and waste of CENTRAL are live (stock_views).
Writing rules: warehouse.services; price rule: warehouse.pricing."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import jalali
from apps.core.models import AuditLog
from . import access, parts, stock_views

SAFE = ("GET", "HEAD", "OPTIONS")
POST_PAGES = frozenset({"items", "item", "pending", "count", "waste", "waste_edit", "start"})   # every other page: GET only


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
            if request.method not in SAFE and (page not in POST_PAGES or not parts.is_on(part, place)):
                raise PermissionDenied
            if place is not None:
                kwargs["place"] = place
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


def _ctx(request, part, place=None, **extra):
    ctx = {"enter": access.can_enter(request.user, part, place), "place": place,
           "place_name": access.place_label(place) if place is not None else "",
           "central": access.is_central(place), "live": parts.is_on(part, place)}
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
    return [{"label": access.place_label(p), "url": reverse(target, args=[p.code]), "soon": not parts.is_on("stock", p)}
            for p in access.places_for(user)]


@warehouse_view("home", "stock")
def home(request):
    """Owner: its 4 tiles. Partner / accountant: choose a place. Central / branch manager: its own place's page."""
    u = request.user
    if u.is_owner:
        central = next((p for p in access.all_places() if access.is_central(p)), None)     # T-093b: central's stock here
        extra = {}
        if central is not None and parts.is_on("stock", central):
            from . import stock as svc
            extra = {"stock_place": central, "stock_rows": svc.overview(central), "remind": svc.count_reminder(central)}
        tiles = [("کالاها و قیمت‌ها", reverse("warehouse:items"), "items"), ("موجودی", reverse("warehouse:places"), "stock"),
                 ("مقایسهٔ شعبه‌ها", reverse("warehouse:compare"), "compare"), ("آنالیز غذاها", reverse("warehouse:dishes"), "dishes")]
        return render(request, "warehouse/hub.html", _ctx(request, "stock", tiles=[
            {"label": l, "url": x, "soon": not parts.is_on(p, central)} for l, x, p in tiles], **extra))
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
    if parts.is_on("stock", place):                 # T-093b (D-112): central is live, a branch stays the preview
        return stock_views.stock(request, place, _ctx(request, "stock", place, back=_back(request.user, place, "stock")))
    return render(request, "warehouse/stock.html", _ctx(request, "stock", place, items=parts.item_list(),
                                                        back=_back(request.user, place, "stock")))


@warehouse_view("stock_item", "stock")
def stock_item(request, place, key):
    if parts.is_on("stock", place):
        return stock_views.stock_item(request, place, key, _ctx(request, "stock", place,
                                                                back=reverse("warehouse:stock", args=[place.code])))
    name = parts.item_name(key)
    if name is None:
        raise Http404
    return render(request, "warehouse/stock_item.html", _ctx(request, "stock", place, item_name=name,
                                                             back=reverse("warehouse:stock", args=[place.code])))


@warehouse_view("count", "count")
def count(request, place):
    if parts.is_on("count", place):
        return stock_views.count(request, place, _ctx(request, "count", place, back=_back(request.user, place, "count")))
    return render(request, "warehouse/count.html", _ctx(request, "count", place, items=parts.item_list(),
                                                        back=_back(request.user, place, "count")))


@warehouse_view("waste", "waste")
def waste(request, place):
    if parts.is_on("waste", place):
        return stock_views.waste(request, place, _ctx(request, "waste", place, back=_back(request.user, place, "waste")))
    return render(request, "warehouse/waste.html", _ctx(request, "waste", place, items=parts.item_list(),
                                                        back=_back(request.user, place, "waste")))


@warehouse_view("waste_edit", "waste")
def waste_edit(request, place, pk):
    return stock_views.waste_edit(request, place, pk, _ctx(request, "waste", place))


@warehouse_view("start", "stock")
def start(request, place, key=None):
    """T-093b: «شروع از این موجودی» of central's stock — owner only (access.CENTRAL_OWNER_PAGES)."""
    return stock_views.start(request, place, key, _ctx(request, "stock", place))


@warehouse_view("items", "items")
def items(request):
    """Owner: every item (name right, selling price left; «—» + what is missing), «کالای تازه», «شروع رسمی», and the
    item invoices whose amount was changed."""
    from . import services
    from .forms import OfficialStartForm
    if request.method == "POST":
        f = OfficialStartForm(request.POST)
        f.is_valid()
        on = bool(f.cleaned_data.get("on"))
        if on and not f.cleaned_data.get("confirm"):
            messages.error(request, "برای روشن کردن «شروع رسمی» تیک تأیید را بزنید.")
        else:
            services.set_official_start(request, on)
            messages.success(request, "«شروع رسمی» روشن شد." if on else "«شروع رسمی» خاموش شد.")
        return redirect("warehouse:items")
    from .models import WarehouseSetting
    from . import purchases
    from .models import Item
    return render(request, "warehouse/items.html", _ctx(
        request, "items", rows=services.item_rows(), additive_rows=services.item_rows(group=Item.Group.ADDITIVE),
        pending_count=purchases.pending_count(), official=services.official_start(),
        setting=WarehouseSetting.objects.filter(pk=1).select_related("changed_by").first(),
        changed_count=len(services.changed_invoices()), form=OfficialStartForm(), back=reverse("warehouse:home")))


def _item_initial(item, version):
    from .models import ItemVersion
    init = {"name": item.name, "unit": item.unit, "is_active": item.is_active, "effective_date": timezone.localdate(),
            "buy_unit": item.buy_unit, "second_output": item.second_output_id}
    if version is not None:
        init.update({f: getattr(version, f) for f in ItemVersion.DATA_FIELDS})
    return init


def _additive_choices(day):
    """OWNER ONLY (the item page is owner only): every additive with its current price per buying unit, for the rows
    and the live sum (static/js/warehouse.js)."""
    from . import pricing
    from .models import Item
    out = []
    for a in Item.objects.filter(group=Item.Group.ADDITIVE).order_by("-is_active", "sort_order", "id"):
        out.append({"id": a.pk, "name": a.name, "unit": a.get_buy_unit_display(), "active": a.is_active,
                    "price": pricing.reference_price(a, day)})
    return out


@warehouse_view("item", "items")
def item(request, pk=None):
    """Owner: one item — name / unit / active, and the price data as a NEW version from «از تاریخ». The selling price
    is shown live (static/js/warehouse.js) and computed by warehouse.pricing on the server.
    T-093a: group (cold / additive; a new item takes the group of the list it came from), buying unit, «second output»,
    and — cold items — the owner-only additive rows (each row: additive + amount for 100 kg bought; the price of a row
    is the additive's latest purchase price, or its starting price). An additive: name, buying unit, starting price."""
    from . import pricing, services
    from .forms import ItemForm, parse_additive_rows
    from .models import Item, ItemVersion
    from django import forms as dj_forms
    obj = get_object_or_404(Item, pk=pk) if pk else None
    group = obj.group if obj else (Item.Group.ADDITIVE if request.GET.get("group") == "additive" else Item.Group.COLD)
    additive = group == Item.Group.ADDITIVE
    today = timezone.localdate()
    current = pricing.version_for(obj, today) if obj else None
    form = ItemForm(request.POST or None, item=obj, group=group,
                    initial=_item_initial(obj, current) if obj else
                    {"unit": Item.Unit.KG, "is_active": True, "effective_date": today, "buy_unit": Item.BuyUnit.KG,
                     "name": (request.GET.get("name") or "")[:100]})
    rows_post = None
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            rows_post = [] if additive else parse_additive_rows(request.POST)
        except dj_forms.ValidationError as e:
            form.add_error(None, e.messages[0])
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        data = {f: d.get(f) for f in ItemVersion.DATA_FIELDS}
        if additive:          # an additive has only a starting price per buying unit
            data = {f: (d.get(f) if f == "purchase_price" else None) for f in ItemVersion.DATA_FIELDS}
            data["price_type"] = ""
        try:
            from django.db import transaction
            with transaction.atomic():
                saved = services.save_item(request, obj, name=d["name"], unit=d.get("unit") or Item.Unit.KG,
                                           is_active=d["is_active"], group=group, buy_unit=d["buy_unit"],
                                           second_output=None if additive else d.get("second_output"))
                v = services.add_version(request, saved, effective_date=d["effective_date"], data=data,
                                         note=d.get("note", ""), additive_rows=None if additive else rows_post)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            text = f"«{saved.name}» ذخیره شد." if (v is not None or obj is None) else f"«{saved.name}»: قیمت‌ها تغییری نکرد."
            if not additive:
                p, inp = pricing.priced(saved, pricing.version_for(saved, today), today)
                if p.unit_price is None:
                    names = [m for m in p.missing if m != pricing.ADDITIVES_MISSING]
                    if inp.additives_missing:
                        names.append("قیمت افزودنی: " + "، ".join(inp.additives_missing))
                    elif pricing.ADDITIVES_MISSING in p.missing:
                        names.append(pricing.LABELS["additives_cost"])
                    text += " قیمت فروش هنوز محاسبه نمی‌شود؛ خالی است: " + "، ".join(names) + "."
            messages.success(request, text)
            return redirect("warehouse:item", pk=saved.pk)
    versions = list(ItemVersion.objects.filter(item=obj).select_related("created_by").order_by("-id")) if obj else []
    for v in versions:
        if not additive:
            v.price = pricing.price_of(v, obj.unit)
            v.rows_count = v.additive_rows.count()
    price = inp = None
    if obj and not additive:
        price, inp = pricing.priced(obj, current, today)
    if rows_post is not None:
        rows = [{"id": a.pk, "amount": x} for a, x in rows_post]
    else:
        rows = [{"id": r.additive_id, "amount": r.amount} for r in (current.additive_rows.all() if current else [])]
    log = (AuditLog.objects.filter(object_type="Item", object_id=str(obj.pk)).select_related("actor")[:20]) if obj else []
    from . import purchases
    return render(request, "warehouse/item.html", _ctx(
        request, "items", item=obj, item_name=obj.name if obj else ("افزودنی تازه" if additive else "کالای تازه"),
        form=form, current=current, price=price, inputs=inp, versions=versions, log=log, additive=additive,
        additives=[] if additive else _additive_choices(today), add_rows=rows + [{"id": None, "amount": ""}] * 2,
        buy_price=pricing.latest_purchase(obj, today) if obj else (None, None),
        yield_stat=purchases.yield_stats(obj) if obj and not additive else None,
        today_input=jalali.format_input(today),
        back=reverse("warehouse:items")))


@warehouse_view("changed", "items")
def changed(request):
    """Owner only: item invoices whose final amount differs from the computed one, with the difference."""
    from . import services
    return render(request, "warehouse/changed.html", _ctx(request, "items", rows=services.changed_invoices(),
                                                          back=reverse("warehouse:items")))


@warehouse_view("compare", "compare")
def compare(request):
    branches = [p for p in access.all_places() if not access.is_central(p)]
    return render(request, "warehouse/compare.html", _ctx(request, "compare", branches=branches,
                                                          back=reverse("warehouse:home")))


@warehouse_view("dishes", "dishes")
def dishes(request):
    return render(request, "warehouse/dishes.html", _ctx(request, "dishes", back=reverse("warehouse:home")))


@warehouse_view("item", "items")
def item_yield(request, pk):
    """Owner (T-093a): the average real yield becomes the item's yield from a date (a new version). POST only."""
    from . import pricing, purchases
    from .models import Item
    obj = get_object_or_404(Item, pk=pk, group=Item.Group.COLD)
    if request.method != "POST":
        return redirect("warehouse:item", pk=obj.pk)
    try:
        day = jalali.parse((request.POST.get("effective_date") or "").strip())
        value = pricing.parse_qty(request.POST.get("yield_kg"))
        v = purchases.use_yield(request, obj, value, day)
    except (ValueError, pricing.LineError, BusinessError) as e:
        messages.error(request, str(e) or "تاریخ یا بازده نامعتبر است.")
    else:
        messages.success(request, "بازده تازه ثبت شد." if v is not None else "بازده همین عدد بود؛ تغییری نکرد.")
    return redirect("warehouse:item", pk=obj.pk)


@warehouse_view("pending", "items")
def pending(request):
    """Owner (T-093a): what waits for the owner — purchases sent because of the 25 % lock (approve / reject), items
    that were not in the list (connect to an item, or define it), «ثابت» items bought without the owner's price."""
    from . import purchases
    from .models import Item, PurchaseDraft, PurchaseLine
    if request.method == "POST":
        act = request.POST.get("act")
        try:
            if act in ("approve", "reject"):
                d = get_object_or_404(PurchaseDraft, pk=request.POST.get("draft"))
                if act == "approve":
                    purchases.approve_draft(request, d)
                    messages.success(request, "خرید با قیمت ویژه ثبت شد؛ بدهی مرکزی به همان اندازه زیاد شد.")
                else:
                    purchases.reject_draft(request, d, request.POST.get("note", ""))
                    messages.success(request, "درخواست رد شد؛ چیزی ثبت نشد.")
            elif act == "connect":
                line = get_object_or_404(PurchaseLine, pk=request.POST.get("line"))
                item = Item.objects.filter(pk=request.POST.get("item") or 0).first()
                purchases.connect_line(request, line, item)
                messages.success(request, "ردیف به کالا وصل شد.")
            elif act == "seen":
                purchases.mark_seen(request, get_object_or_404(PurchaseLine, pk=request.POST.get("line")))
        except BusinessError as e:
            messages.error(request, str(e))
        return redirect("warehouse:pending")
    drafts = list(purchases.pending_drafts())
    for d in drafts:
        d.rows = [purchases.RowInput.from_json(r) for r in d.payload]
        planned, _err, _locks = purchases.plan(d.purchase_date, d.rows, user=request.user, purchase=d.edit_of,
                                               preview=True)
        d.planned = planned
        d.total = purchases.total_of(planned)
    return render(request, "warehouse/pending.html", _ctx(
        request, "items", drafts=drafts, unknown=purchases.unknown_lines(), notices=purchases.fixed_notices(),
        items=Item.objects.filter(is_active=True).order_by("group", "sort_order", "id"),
        back=reverse("warehouse:items")))
