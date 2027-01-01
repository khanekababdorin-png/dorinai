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
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import jalali, prewarn
from apps.core.models import AuditLog
from apps.core.names import named
from . import access, parts, prechecks, stock_views

SAFE = ("GET", "HEAD", "OPTIONS")
POST_PAGES = frozenset({"items", "item", "pending", "count", "waste", "waste_edit", "start", "groups", "group",
                        "switches", "dishes", "dish", "koobideh", "cm_items", "swaps", "complete", "packs"})   # every other page: GET only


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


def _places(user, target):
    return [{"label": access.place_label(p), "url": reverse(target, args=[p.code]), "soon": not parts.is_on("stock", p)}
            for p in access.places_for(user)]


@warehouse_view("home", "stock")
def home(request):
    """Owner: its 4 tiles. Partner / accountant: choose a place. Central / branch manager: its own place's page."""
    u = request.user
    if u.is_owner:                    # T-099 (owner): review box, four jobs, «کمتر لازم»
        from . import home_views
        return home_views.owner_home(request, _ctx(request, "stock"))
    if u.is_partner or u.is_accountant:
        return places(request)
    return _place_page(request, access.places_for(u)[0])


@warehouse_view("switches", "items")
def switches(request):
    """T-094 (owner only, access.OWNER_PAGES): «روشن بودن انبار هر مکان» — POST only, one place at a time."""
    if request.method != "POST":
        return redirect("warehouse:home")
    place = next((p for p in access.all_places() if p.code == request.POST.get("place")), None)
    if place is None:
        raise Http404
    on = request.POST.get("on") == "1"
    parts.set_place_on(request, place, on)
    messages.success(request, f"انبار {access.place_label(place)} {'روشن' if on else 'خاموش'} شد"
                     + ("؛ سوابق دست نخورد." if not on else "."))
    return redirect("warehouse:settings")


@warehouse_view("cm_items", "purchase")
def cm_items(request):
    """T-094 (pilot, «دسترسی باز پایلوت»): the central manager sets the pack size and the purchase price of «ثابت»
    items and adds an item — from today, logged, the owner sees it. Never yield, additives, overhead share, screw or a
    selling price (access: «cm_items», 404 when the switch is off)."""
    from . import services
    from .forms import CmItemForm, QtyField
    from .models import Item, ItemVersion
    from apps.core.fields import AmountField
    from django import forms as dj_forms
    today = timezone.localdate()
    form = CmItemForm(request.POST if request.POST.get("act") == "new" else None)
    if request.method == "POST":
        act = request.POST.get("act")
        try:
            if act == "row":
                item = get_object_or_404(Item.objects.exclude(group=Item.Group.ADDITIVE), pk=request.POST.get("item") or 0)
                pack = QtyField(whole=item.is_piece).clean(request.POST.get("pack"))
                price = AmountField(required=False).clean(request.POST.get("price")) if request.POST.get("price") else None
                old = prechecks.item_state(item)
                with transaction.atomic():
                    v = services.pilot_version(request, item, pack=pack, purchase_price=price)
                    if v:                                                                    # T-107d (D-129)
                        prewarn.saved(request, item, prechecks.item(request.user, item, old, v))
                messages.success(request, f"«{item.name}» از امروز ذخیره شد." if v else f"«{item.name}»: تغییری نبود.")
                return redirect("warehouse:cm_items")
            if act == "new" and form.is_valid():
                d = form.cleaned_data
                with transaction.atomic():
                    it = services.save_item(request, None, name=d["name"], unit=d["unit"], group=d["group"],
                                            buy_unit=d["buy_unit"], pilot=True)
                    v = services.pilot_version(request, it, pack=d.get("pack"), purchase_price=d.get("price"),
                                               price_type=d["price_type"], new=True)
                    prewarn.saved(request, it, prechecks.item(request.user, it, None, v))              # T-107d
                messages.success(request, named(f"کالای تازه «{it.name}» ثبت شد؛ مالک آن را می‌بیند."))
                return redirect("warehouse:cm_items")
        except (BusinessError, dj_forms.ValidationError) as e:
            text = " ".join(e.messages) if isinstance(e, dj_forms.ValidationError) else str(e)
            if act == "new":
                form.add_error(None, text)
            else:
                messages.error(request, text)
    from . import pricing, stock
    rows, items = [], list(stock.stock_items())
    versions = pricing.versions_for(items, today)
    for it in items:
        v = versions[it.pk]
        rows.append({"item": it, "fixed": bool(v and v.price_type == ItemVersion.PriceType.FIXED),
                     "price": v.purchase_price if v else None,
                     "pack": (v.pack_pieces if it.is_piece else v.pack_kg) if v else None})
    return render(request, "warehouse/cm_items.html", _ctx(request, "purchase", rows=rows, form=form,
                                                           back=reverse("warehouse:home")))


@warehouse_view("places", "stock")
def places(request):
    target = "warehouse:place" if request.user.is_partner else "warehouse:stock"
    from . import home_views          # T-099: the partner's extra pages (all places in one table, diffs, T-100 exits)
    extra = []
    if access.can_open(request.user, "all") and not request.user.is_owner:
        extra.append({"label": "موجودی همه‌جا", "url": reverse("warehouse:all_stock"), "state": "همه‌جا در یک جدول"})
    if access.can_open(request.user, "diffs") and not request.user.is_owner:
        extra.append({"label": "کسری و اضافه", "url": reverse("warehouse:diffs"), "state": "آخرین شمارش هر جا"})
    return render(request, "warehouse/places.html", _ctx(request, "stock", places=_places(request.user, target),
                                                         extra=extra + home_views.exit_links(request.user),
                                                         back=reverse("warehouse:home") if request.user.is_owner else None))


def _place_page(request, place):
    u = request.user
    shortcuts = []
    if access.is_central(place) and not u.is_accountant:
        # later: the EXISTING central purchase page and branch invoice page (they do not change in T-091)
        shortcuts = [{"label": "خرید کالا", "url": reverse("office:purchases"),
                      "enter": access.can_enter(u, "purchase", place)},
                     {"label": "فروش به شعبه", "url": reverse("office:home"), "enter": access.can_enter(u, "sale", place)}]
        if access.can_open(u, "cm_items"):         # T-094 pilot
            shortcuts.append({"label": "کالا و قیمت خرید", "url": reverse("warehouse:cm_items"), "enter": True})
    back = reverse("warehouse:home") if (u.is_partner or u.is_owner) else None
    from . import home_views                   # T-099: one job per tile, its state under the name
    note = None
    if access.is_central(place) and access.can_enter(u, "sale", place):
        note = _late_load_note()
    return render(request, "warehouse/place.html", _ctx(request, "stock", place, jobs=home_views.place_jobs(u, place),
                                                        shortcuts=[s for s in shortcuts if s["label"] == "کالا و قیمت خرید"],
                                                        exits=home_views.exit_links(u), note=note, back=back))


def _late_load_note():
    """T-099: the first «احتمالاً باری ثبت نشده» line of any branch (warehouse.hints), with its prefilled form."""
    from . import hints, stock
    reader = stock.Reader(stock.stock_items())            # T-109: each place is read once for all the hints
    for loc in access.all_places():
        if access.is_central(loc):
            continue
        try:
            rows = hints.for_branch(loc, reader)
        except BusinessError:
            continue
        if rows:
            return {"branch": loc, "row": rows[0], "url": reverse("office:branch", args=[loc.code])}
    return None


@warehouse_view("all", "stock")
def all_stock(request):
    from . import home_views
    return home_views.all_stock(request, _ctx(request, "stock"))


@warehouse_view("diffs", "stock")
def diffs(request):
    from . import home_views
    return home_views.diffs(request, _ctx(request, "stock"))


@warehouse_view("settings", "items")
def settings_page(request):
    from . import home_views
    return home_views.settings_page(request, _ctx(request, "items"))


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
    if request.method == "POST" and request.POST.get("pilot") in ("0", "1"):      # T-094: «دسترسی باز پایلوت»
        on = request.POST["pilot"] == "1"
        services.set_pilot_open(request, on)
        messages.success(request, f"«دسترسی باز پایلوت» {'روشن' if on else 'خاموش'} شد.")
        return redirect("warehouse:settings" if request.POST.get("back") == "settings" else "warehouse:items")
    if request.method == "POST":
        f = OfficialStartForm(request.POST)
        f.is_valid()
        on = bool(f.cleaned_data.get("on"))
        if on and not f.cleaned_data.get("confirm"):
            messages.error(request, "برای روشن کردن «شروع رسمی» تیک تأیید را بزنید.")
        else:
            services.set_official_start(request, on)
            messages.success(request, "«شروع رسمی» روشن شد." if on else "«شروع رسمی» خاموش شد.")
        return redirect("warehouse:settings" if request.POST.get("back") == "settings" else "warehouse:items")
    from .models import WarehouseSetting
    from . import groups, purchases
    # T-093g: the groups first, as large buttons; tapping one shows only its items (remembered between pages)
    usable = [g for g in groups.all_groups() if g.is_active or g.items.exists()]
    g, usable = groups.choose(request, usable)
    response = render(request, "warehouse/items.html", _ctx(
        request, "items", gbar=groups.bar(request, usable, g), group=g,
        rows=services.item_rows(group=g) if g is not None else [],
        pending_count=purchases.pending_count(), official=services.official_start(), pilot=purchases.pilot_open(),
        setting=WarehouseSetting.objects.filter(pk=1).select_related("changed_by").first(),
        changed_count=len(services.changed_invoices()), form=OfficialStartForm(), back=reverse("warehouse:home"),
        need_count=len(services.need_list())))          # T-105: «نیاز به تکمیل» (owner only page)
    return groups.remember(response, g, request)


@warehouse_view("complete", "items")
def complete(request):
    """T-105 (owner, D-122): «نیاز به تکمیل» — every goods item that still misses something, one after the other: unit
    (until its first record), package name, content, grams per liter / piece and purchase price; ONE save, nothing typed
    is lost on an error (the page comes back with the typed values and the message)."""
    from decimal import Decimal, InvalidOperation
    from apps.core.money import parse_amount
    from . import pricing, services
    from .models import Item
    from .stock import with_records
    today = timezone.localdate()
    pending = services.need_list(today)
    error, typed = "", {}
    if request.method == "POST":
        rows = []
        try:
            for pk in request.POST.getlist("item"):
                if not pk.isdigit():
                    continue
                it = Item.objects.filter(pk=int(pk)).select_related("group").first()
                if it is None:
                    continue
                g = lambda k: (request.POST.get(f"{k}-{pk}") or "").strip()    # noqa: E731
                typed[it.pk] = {k: g(k) for k in ("unit", "pack", "content", "grams", "price", "done")}
                try:
                    content = pricing.parse_qty(g("content"))
                    grams = pricing.parse_qty(g("grams"))
                    price = parse_amount(g("price"), allow_zero=False) if g("price") else None
                except (pricing.LineError, ValueError, InvalidOperation) as e:
                    raise BusinessError(f"«{it.name}»: {e}") from e
                rows.append(services.FillRow(item=it, unit=g("unit"), pack_name=g("pack"),
                                             pack_content=Decimal(content) if content is not None else None,
                                             grams=Decimal(grams) if grams is not None else None, price=price,
                                             done=g("done") == "1"))
            before = {r.item.pk: prechecks.item_state(r.item) for r in rows}
            with transaction.atomic():
                n = services.quick_fill(request, rows)
                warns = []
                for r in rows:                                                               # T-107d (D-129)
                    it = Item.objects.select_related("group").get(pk=r.item.pk)
                    v = pricing.version_for(it, today) if r.price is not None else None
                    warns += prechecks.item(request.user, it, before[it.pk], v)
                if rows:
                    prewarn.saved(request, rows[0].item, warns, texts=not any(r.item.is_additive for r in rows))
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, f"{jalali.to_fa_digits(n)} کالا ذخیره شد." if n else "چیزی تغییر نکرد.")
            return redirect("warehouse:complete")
    out, locked = [], with_records([it.pk for it, _ in pending])
    for it, what in pending:
        t = typed.get(it.pk, {})
        out.append({"item": it, "what": what, "locked": it.pk in locked,
                    "unit": t.get("unit", it.unit), "pack": t.get("pack", it.pack_name),
                    "content": t.get("content", _q(it.pack_content)), "grams": t.get("grams", _q(it.grams_per_unit)),
                    "price": t.get("price", ""), "done": t.get("done") == "1", "show_grams": it.unit != Item.Unit.KG})
    return render(request, "warehouse/complete.html", _ctx(
        request, "items", rows=out, error=error, units=Item.Unit.choices, back=reverse("warehouse:items")))


def _q(x):
    return "" if x is None else format(x.normalize(), "f")


@warehouse_view("groups", "items")
def groups_page(request):
    """T-093g — «گروه‌ها» (owner only): every group with its item count, order, state, count method and rhythm; a new
    group. Nobody else opens it (access.OWNER_PAGES, 404)."""
    from . import groups
    from .forms import GroupForm
    from .models import ItemGroup
    form = GroupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            with transaction.atomic():
                g = groups.save_group(request, None, name=d["name"], count_method=d["count_method"],
                                      count_rhythm=d["count_rhythm"])
                prewarn.saved(request, g, prechecks.group(g))                                # T-107d (D-129)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, f"گروه «{g.name}» ساخته شد.")
            return redirect("warehouse:groups")
    from django.db.models import Count, Q
    rows = ItemGroup.objects.annotate(n=Count("items", filter=Q(items__is_active=True))).order_by("sort_order", "id")
    return render(request, "warehouse/groups.html", _ctx(request, "items", rows=rows, form=form,
                                                         back=reverse("warehouse:home")))


@warehouse_view("group", "items")
def group_page(request, pk):
    """T-093g — one group (owner only): rename, order, switch off / on, count method and rhythm; delete when empty."""
    from . import groups
    from .forms import GroupForm
    from .models import ItemGroup
    g = get_object_or_404(ItemGroup, pk=pk)
    if request.method == "POST" and request.POST.get("action") == "delete":
        try:
            name = g.name
            groups.delete_group(request, g)
        except BusinessError as e:
            messages.error(request, str(e))
            return redirect("warehouse:group", pk=g.pk)
        messages.success(request, f"گروه خالی «{name}» حذف شد.")
        return redirect("warehouse:groups")
    form = GroupForm(request.POST or None, group=g)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            old_name = g.name
            with transaction.atomic():
                g = groups.save_group(request, g, name=d["name"], sort_order=d.get("sort_order"), is_active=d["is_active"],
                                      count_method=d["count_method"], count_rhythm=d["count_rhythm"])
                prewarn.saved(request, g, prechecks.group(g) if g.name != old_name else [])  # T-107d (D-129)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, f"گروه «{d['name']}» ذخیره شد.")
            return redirect("warehouse:groups")
    from .models import Item, StockCount
    counted = StockCount.objects.filter(item__group=g).exists()
    log = AuditLog.objects.filter(object_type="ItemGroup", object_id=str(g.pk)).select_related("actor").order_by("-id")[:20]
    return render(request, "warehouse/group.html", _ctx(
        request, "items", g=g, form=form, n_items=Item.objects.filter(group=g).count(), counted=counted, log=log,
        back=reverse("warehouse:groups")))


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
    from . import groups as wg, pricing, services
    from .forms import ItemForm, parse_additive_rows
    from .models import Item, ItemGroup, ItemVersion
    from django import forms as dj_forms
    obj = get_object_or_404(Item.objects.select_related("group"), pk=pk) if pk else None
    if obj is not None and request.method == "POST" and request.POST.get("form") == "package":     # T-105
        from decimal import Decimal
        try:
            content = pricing.parse_qty(request.POST.get("pack_content"))
            grams = pricing.parse_qty(request.POST.get("grams_per_unit"))
            old = prechecks.item_state(obj)
            with transaction.atomic():
                kept = services.save_package(request, obj, pack_name=request.POST.get("pack_name", ""),
                                             pack_content=Decimal(content) if content is not None else None,
                                             grams_per_unit=Decimal(grams) if grams is not None else (
                                                 obj.grams_per_unit if "grams_per_unit" not in request.POST else None),
                                             done=request.POST.get("done") == "1")
                prewarn.saved(request, kept, prechecks.item(request.user, kept, old))         # T-107d (D-129)
        except (BusinessError, pricing.LineError) as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "بستهٔ خرید ذخیره شد.")
        return redirect("warehouse:item", pk=obj.pk)
    asked = request.GET.get("group") or ""
    start_group = obj.group_id if obj else (
        asked if ItemGroup.objects.filter(code=asked, is_active=True).exists() else Item.Group.COLD)
    today = timezone.localdate()
    current = pricing.version_for(obj, today) if obj else None
    init = _item_initial(obj, current) if obj else {
        "unit": Item.Unit.KG, "is_active": True, "effective_date": today, "buy_unit": Item.BuyUnit.KG,
        "name": (request.GET.get("name") or "")[:100]}
    init["group"] = start_group
    form = ItemForm(request.POST or None, item=obj, group=start_group, initial=init)
    # T-093g: the group chosen on the form decides which fields count (cold / additive / a simple group)
    chosen = (request.POST.get("group") or start_group) if request.method == "POST" else (
        form.data.get("group") or start_group)
    kind = form.kind_of(chosen)
    additive = kind == Item.Group.ADDITIVE
    rows_post = None
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            rows_post = parse_additive_rows(request.POST) if kind == Item.Group.COLD else []
        except dj_forms.ValidationError as e:
            form.add_error(None, e.messages[0])
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        data = {f: d.get(f) for f in ItemVersion.DATA_FIELDS}
        if additive:          # an additive has only a starting price per buying unit
            data = {f: (d.get(f) if f == "purchase_price" else None) for f in ItemVersion.DATA_FIELDS}
            data["price_type"] = ""
        elif kind == "goods":  # T-093g: a simple group — no yield, no additives, no usual piece weight
            for f in ("yield_kg", "additives_cost", "piece_kg"):
                data[f] = None
        old = prechecks.item_state(obj)
        try:
            with transaction.atomic():
                g = chosen
                if chosen == ItemForm.NEW_GROUP:          # created together with the item (undone if the item fails)
                    g = wg.save_group(request, None, name=d["new_group"])
                saved = services.save_item(request, obj, name=d["name"], unit=d.get("unit") or Item.Unit.KG,
                                           is_active=d["is_active"], group=g, buy_unit=d["buy_unit"],
                                           second_output=d.get("second_output") if kind == Item.Group.COLD else None)
                v = services.add_version(request, saved, effective_date=d["effective_date"], data=data,
                                         note=d.get("note", ""), additive_rows=None if additive else rows_post)
                prewarn.saved(request, saved, prechecks.item(request.user, saved, old, v),    # T-107d (D-129)
                              texts=not saved.is_additive)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            text = f"«{saved.name}» ذخیره شد." if (v is not None or obj is None) else f"«{saved.name}»: قیمت‌ها تغییری نکرد."
            if obj is not None and obj.group_id != saved.group_id:
                text = f"«{saved.name}» به گروه «{saved.group.name}» رفت؛ سوابق، موجودی و فاکتورهای قبلی همان‌طور ماند. " + text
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
    versions = list(ItemVersion.objects.filter(item=obj).select_related("created_by", "item__group").order_by("-id")) if obj else []
    for v in versions:
        if not obj.is_additive:
            v.price = pricing.price_of(v, obj.unit)
            v.rows_count = v.additive_rows.count()
    price = inp = None
    if obj and not obj.is_additive:
        price, inp = pricing.priced(obj, current, today)
    if rows_post is not None:
        rows = [{"id": a.pk, "amount": x} for a, x in rows_post]
    else:
        rows = [{"id": r.additive_id, "amount": r.amount} for r in (current.additive_rows.all() if current else [])]
    log = (AuditLog.objects.filter(object_type="Item", object_id=str(obj.pk)).select_related("actor")[:20]) if obj else []
    from . import purchases
    kinds = [{"code": g.code, "kind": form.kind_of(g.code), "unit": g.fixed_unit or ""} for g in form.group_list]
    chosen_group = next((g for g in form.group_list if g.code == chosen), None)
    return render(request, "warehouse/item.html", _ctx(
        request, "items", item=obj, item_name=obj.name if obj else ("افزودنی تازه" if additive else "کالای تازه"),
        form=form, current=current, price=price, inputs=inp, versions=versions, log=log, additive=additive,
        kind=kind, group_kinds=kinds, fixed_unit=(chosen_group.fixed_unit if chosen_group and not additive else ""),
        additives=_additive_choices(today), add_rows=rows + [{"id": None, "amount": ""}] * 2,
        buy_price=pricing.latest_purchase(obj, today) if obj else (None, None),
        yield_stat=purchases.yield_stats(obj) if obj and obj.is_cold else None,
        today_input=jalali.format_input(today),
        back=reverse("warehouse:items") + (f"?g={obj.group_id}" if obj else "")))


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


@warehouse_view("packs", "dishes")
def packs(request):
    """T-110 part F (owner only): «کیسه و ظرف هر فاکتور»."""
    from . import pack_views
    return pack_views.packs(request, _ctx(request, "dishes"))


@warehouse_view("dishes", "dishes")
def dishes(request):
    """T-094 (owner only): «آنالیز غذاها» — warehouse.dish_views / warehouse.dishes."""
    from . import dish_views
    return dish_views.dishes(request, _ctx(request, "dishes"))


@warehouse_view("dish", "dishes")
def dish(request, dish_code=None):
    from . import dish_views
    return dish_views.dish(request, dish_code if dish_code is not None else request.GET.get("code", ""),
                           _ctx(request, "dishes"))


@warehouse_view("koobideh", "dishes")
def koobideh(request):
    """T-094 (owner only, confidential)."""
    from . import dish_views
    return dish_views.koobideh(request, _ctx(request, "dishes"))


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
        old = prechecks.item_state(obj)
        with transaction.atomic():
            v = purchases.use_yield(request, obj, value, day)
            if v is not None:
                prewarn.saved(request, obj, prechecks.item(request.user, obj, old, v))        # T-107d (D-129)
    except (ValueError, pricing.LineError, BusinessError) as e:
        messages.error(request, str(e) or "تاریخ یا بازده نامعتبر است.")
    else:
        messages.success(request, "بازده تازه ثبت شد." if v is not None else "بازده همین عدد بود؛ تغییری نکرد.")
    return redirect("warehouse:item", pk=obj.pk)


@warehouse_view("pending", "items")
def pending(request):
    """Owner (T-093a): what waits for the owner — purchases sent because of the 25 % lock (approve / reject), items
    that were not in the list (connect to an item, or define it), «ثابت» items bought without the owner's price."""
    from . import bought, purchases
    from .models import BranchInvoiceLine, Item, PurchaseDraft, PurchaseLine
    if request.method == "POST":
        act = request.POST.get("act")
        try:
            if act in ("approve", "reject"):
                d = get_object_or_404(PurchaseDraft, pk=request.POST.get("draft"))
                if act == "approve":
                    if purchases.approve_draft(request, d) is None:          # T-101: made from an older purchase
                        messages.warning(request, purchases.STALE_NOTE)
                    else:
                        messages.success(request, "خرید با قیمت ویژه ثبت شد؛ بدهی مرکزی به همان اندازه زیاد شد.")
                else:
                    purchases.reject_draft(request, d, request.POST.get("note", ""))
                    messages.success(request, "درخواست رد شد؛ چیزی ثبت نشد.")
            elif act == "connect":
                line = get_object_or_404(PurchaseLine, pk=request.POST.get("line"))
                item = Item.objects.filter(pk=request.POST.get("item") or 0).first()
                purchases.connect_line(request, line, item)
                messages.success(request, "ردیف به کالا وصل شد.")
            elif act == "connect_branch":                  # T-110 (D-130): a row of a branch goods invoice
                bought.connect_line(request, get_object_or_404(BranchInvoiceLine, pk=request.POST.get("line")),
                                    Item.objects.filter(pk=request.POST.get("item") or 0).first())
                messages.success(request, "ردیف به کالا وصل شد؛ از تاریخ همان فاکتور در موجودی شعبه حساب می‌شود.")
            elif act == "seen":
                purchases.mark_seen(request, get_object_or_404(PurchaseLine, pk=request.POST.get("line")))
            elif act == "lock_seen":                  # T-094 pilot
                purchases.mark_lock_seen(request, get_object_or_404(PurchaseLine, pk=request.POST.get("line")))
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
        request, "items", drafts=drafts, unknown=purchases.unknown_lines(), branch_unknown=bought.unknown_lines(), notices=purchases.fixed_notices(),
        lock_warnings=purchases.lock_warnings(),
        cm_changes=AuditLog.objects.filter(action__in=("warehouse.item.create", "warehouse.item.version"),
                                           actor__role="central_manager").select_related("actor").order_by("-id")[:30],
        items=Item.objects.filter(is_active=True).order_by("group", "sort_order", "id"),
        back=reverse("warehouse:items")))


@warehouse_view("swaps", "items")
def swaps(request):
    """T-095 (owner only) part D: «کالاهای جایگزین» — warehouse.swap_views / warehouse.swap."""
    from . import swap_views
    return swap_views.page(request, _ctx(request, "items"))
