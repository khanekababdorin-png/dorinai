"""T-094 (owner) part B — the pages of «آنالیز غذاها». OWNER ONLY: views.py wraps each one in warehouse_view with an
owner page (access.OWNER_PAGES → 404 for everyone else, also by direct address). Rules: warehouse.dishes.

T-095 (owner): one row editor for dishes and koobideh (only filled rows + «+ افزودن کالا», remove a row, the unit
follows the chosen item and can be changed, searchable choice — static/js/dish.js); dish inside dish; the list with
search and filters, koobideh-only gaps as ONE line; shown name, hide, add by hand; compact «سیخ از هر کیلوی آماده»;
every koobideh size on one page with one save."""
import re

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.branch.services import BusinessError
from apps.core.jalali import to_fa_digits
from apps.core.models import AuditLog
from . import dishes as svc, pricing
from .models import Item
from .models_dishes import Dish, DishRow, KoobidehRow, KoobidehSize, Unit3

FILTERS = (("", "همه"), (svc.PARTIAL, "ناقص"), (svc.EMPTY, "بدون آنالیز"), (svc.DONE, "کامل"),
           (svc.NO_STOCK, "از سردخانه کم نمی‌کند"))
GROUPS = ((svc.EMPTY, "بدون آنالیز"), (svc.PARTIAL, "ناقص"), (svc.DONE, "کامل"),
          (svc.NO_STOCK, "از سردخانه کم نمی‌کند"))


def _items():
    """T-095 part C: every warehouse group (one item serves central and the branches), active first."""
    return list(Item.objects.select_related("group").order_by("-is_active", "group__sort_order", "sort_order", "id"))


def _units_for(item):
    """(allowed units, default unit) of an item row: a piece item = «عدد»; a kg item = «سیخ» (when it has a «سیخ از هر
    کیلو») or «گرم آماده»."""
    if item.is_piece:
        return [Unit3.PIECE], Unit3.PIECE
    return [Unit3.SKEWER, Unit3.GRAM], (Unit3.SKEWER if item.skewers_per_kg else Unit3.GRAM)


def _options(*, with_koob=True, with_dishes=True, exclude_code=None, default_unit=None):
    """The searchable choice: [{v, l, g, u: allowed units, d: default unit}] — «i<item>» / «k<size>» / «d<dish>»."""
    out = []
    for i in _items():
        units, d = _units_for(i)
        if default_unit and default_unit in units:
            d = default_unit
        out.append({"v": f"i{i.pk}", "l": i.name + ("" if i.is_active else " (غیرفعال)"),
                    "g": i.group.name if i.group_id else "", "u": units, "d": d})
    if with_koob:
        out += [{"v": f"k{s.pk}", "l": f"سیخ کوبیده {s.name}", "g": "کوبیده", "u": [Unit3.SKEWER], "d": Unit3.SKEWER}
                for s in KoobidehSize.objects.all()]
    if with_dishes:
        best = svc.best_names()
        for d in Dish.objects.filter(hidden=False).order_by("id"):
            if d.code == exclude_code or not d.versions.filter(superseded_at__isnull=True).exists():
                continue
            out.append({"v": f"d{d.pk}", "l": f"{svc.shown_name(d.code, d, best)} (کد {to_fa_digits(d.code)})",
                        "g": "غذا", "u": [Unit3.PORTION], "d": Unit3.PORTION})
    return out


def _num(x):
    return "" if x is None else to_fa_digits(format(x.normalize(), "f")).replace(".", "٫")


def _indices(post, prefix):
    pat = re.compile(rf"^{re.escape(prefix)}r-(\d+)-what$")
    return sorted(int(m.group(1)) for k in post.keys() if (m := pat.match(k)))


def parse_rows(post, *, prefix="", allow_koob=True, allow_dish=True, default_unit=None):
    """[RowIn] from <prefix>r-<n>-what («i<item>» / «k<size>» / «d<dish>»), -unit, -qty. Row numbers may have gaps (a
    removed row). A row without a choice and without an amount is skipped."""
    items = {i.pk: i for i in Item.objects.all()}
    sizes = {s.pk: s for s in KoobidehSize.objects.all()}
    out = []
    for pos, n in enumerate(_indices(post, prefix), start=1):
        what = (post.get(f"{prefix}r-{n}-what") or "").strip()
        raw_qty = post.get(f"{prefix}r-{n}-qty")
        if not what:
            if (raw_qty or "").strip():
                raise BusinessError(f"ردیف {to_fa_digits(pos)}: کالا را انتخاب کنید.")
            continue
        try:
            qty = pricing.parse_qty(raw_qty)
        except pricing.LineError as e:
            raise BusinessError(f"ردیف {to_fa_digits(pos)}: {e}")
        kind, pk = what[:1], what[1:]
        unit = post.get(f"{prefix}r-{n}-unit") or ""
        if kind == "k" and allow_koob and pk.isdigit() and int(pk) in sizes:
            out.append(svc.RowIn(koob=sizes[int(pk)], unit=Unit3.SKEWER, qty=qty))
        elif kind == "d" and allow_dish and pk.isdigit() and Dish.objects.filter(pk=int(pk)).exists():
            out.append(svc.RowIn(sub=Dish.objects.get(pk=int(pk)), unit=Unit3.PORTION, qty=qty))
        elif kind == "i" and pk.isdigit() and int(pk) in items:
            it = items[int(pk)]
            allowed, default = _units_for(it)
            if default_unit in allowed:
                default = default_unit
            out.append(svc.RowIn(item=it, unit=unit if unit in allowed else default, qty=qty))
        else:
            raise BusinessError(f"ردیف {to_fa_digits(pos)}: انتخاب نامعتبر است؛ صفحه را دوباره باز کنید.")
    return out


def _row_values(rows, labels):
    out = []
    for r in rows:
        what = (f"k{r.koob_id}" if getattr(r, "koob_id", None) else
                f"d{r.sub_id}" if getattr(r, "sub_id", None) else f"i{r.item_id}")
        out.append({"what": what, "label": labels.get(what, ""), "unit": r.unit, "qty": _num(r.qty)})
    return out


def _posted_rows(post, labels, prefix=""):
    return [{"what": post.get(f"{prefix}r-{n}-what", ""), "label": labels.get(post.get(f"{prefix}r-{n}-what", ""), ""),
             "unit": post.get(f"{prefix}r-{n}-unit", ""), "qty": post.get(f"{prefix}r-{n}-qty", "")}
            for n in _indices(post, prefix)]


def _number(values, blank_unit=""):
    if not values:
        values = [{"what": "", "label": "", "unit": blank_unit, "qty": ""}]
    for n, v in enumerate(values):
        v["n"] = n
    return values


def _skewer_items():
    """Items used by a skewer row (a live dish or koobideh row) or that already have a «سیخ از هر کیلو»."""
    used = set(DishRow.objects.filter(version__superseded_at__isnull=True, unit=Unit3.SKEWER, item__isnull=False)
               .values_list("item_id", flat=True))
    used |= set(KoobidehRow.objects.filter(version__superseded_at__isnull=True, unit=Unit3.SKEWER)
                .values_list("item_id", flat=True))
    return used


def dishes(request, ctx):
    """The list: one table for every branch, by dish code; the «سیخ از هر کیلوی آماده» of each item."""
    if request.method == "POST" and request.POST.get("action") == "factors":
        changed = 0
        try:
            for it in _items():
                if it.is_piece:
                    continue
                key = f"f-{it.pk}"
                if key not in request.POST:
                    continue
                try:
                    value = pricing.parse_qty(request.POST.get(key))
                except pricing.LineError as e:
                    raise BusinessError(f"«{it.name}»: {e}")
                changed += svc.save_factor(request, it, value)
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "سیخ از هر کیلو ذخیره شد؛ حساب روزهای بعد از آخرین شمارش هم با آن درست شد."
                             if changed else "چیزی تغییر نکرده بود.")
        return redirect(reverse("warehouse:dishes") + "#wh-factors")
    if request.method == "POST" and request.POST.get("action") == "new":
        code = (request.POST.get("code") or "").strip()
        try:
            svc.set_dish_info(request, code, by_hand_name=request.POST.get("name") or "")
        except BusinessError as e:
            messages.error(request, str(e))
            return redirect("warehouse:dishes")
        messages.success(request, "غذا اضافه شد؛ حالا آنالیز آن را بنویسید.")
        return redirect("warehouse:dish", dish_code=code)
    book = svc.Book()
    rows = svc.dish_list(book)
    for r in rows:
        r["text"] = svc.describe_rows(r["rows"]) if r["rows"] else ""
    q = (request.GET.get("q") or "").strip()
    f = request.GET.get("f") or ""
    if f not in dict(FILTERS):
        f = ""
    qn = to_fa_digits(q)
    if q:
        rows = [r for r in rows if qn in to_fa_digits(r["code"]) or q in r["code"] or q in r["name"]]
    koob_only = [] if q else [r for r in rows if r["only_koob"]]
    shown = [r for r in rows if r not in koob_only and (not f or r["status"] == f)]
    groups = [{"code": c, "label": l, "rows": [r for r in shown if r["status"] == c]} for c, l in GROUPS
              if not f or c == f]
    used = _skewer_items()
    factors = [{"item": i, "value": _num(i.skewers_per_kg)} for i in _items() if not i.is_piece and i.is_active]
    main = [x for x in factors if x["item"].pk in used or x["value"]]
    hidden = svc.dish_list(book, hidden=True)
    return render(request, "warehouse/dishes.html", {
        **ctx, "groups": groups, "koob_only": len(koob_only) if (not f or f == svc.PARTIAL) else 0,
        "factors": main, "factors_rest": [x for x in factors if x not in main], "filters": FILTERS, "f": f, "q": q,
        "hidden": hidden, "count": len(shown), "back": reverse("warehouse:home")})


def dish(request, code, ctx):
    code = (code or "").strip()
    if not code or len(code) > 40:
        raise Http404
    if request.method == "GET" and request.GET.get("code"):          # «غذای تازه» by code (old form)
        return redirect("warehouse:dish", dish_code=request.GET["code"].strip()[:40])
    names = svc.file_codes()
    book = svc.Book()
    entry = next((r for r in svc.dish_list(book) + svc.dish_list(book, hidden=True) if r["code"] == code), None)
    if entry is None:
        entry = {"code": code, "name": svc.shown_name(code), "status": svc.EMPTY, "version": None, "rows": [],
                 "later": [], "dish": None}
    opts = _options(exclude_code=code)
    labels = {o["v"]: o["l"] for o in opts}
    error = None
    action = request.POST.get("action") if request.method == "POST" else None
    if action in ("name", "hide", "show"):
        try:
            if action == "name":
                svc.set_dish_info(request, code, shown_name_text=request.POST.get("shown_name") or "")
                messages.success(request, "نام ذخیره شد.")
            else:
                svc.set_dish_info(request, code, hidden=action == "hide")
                messages.success(request, "این غذا از فهرست کنار رفت؛ سوابقش می‌ماند." if action == "hide"
                                 else "این غذا دوباره در فهرست است.")
        except BusinessError as e:
            messages.error(request, str(e))
        return redirect("warehouse:dish", dish_code=code)
    if request.method == "POST":
        try:
            rows = parse_rows(request.POST)
            svc.save_dish(request, code, name=names.get(code, ""), rows=rows,
                          no_stock=request.POST.get("no_stock") == "1", mode=request.POST.get("mode", svc.TODAY))
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, f"آنالیز کد {to_fa_digits(code)} ذخیره شد.")
            return redirect("warehouse:dishes")
        values = _posted_rows(request.POST, labels)
    else:
        values = _row_values(entry["rows"], labels)
    first_fill = entry["status"] == svc.EMPTY
    log = AuditLog.objects.filter(action="warehouse.dish", after__code=code).select_related("actor").order_by("-id")[:10]
    d = entry.get("dish")
    return render(request, "warehouse/dish.html", {
        **ctx, "code": code, "name": entry["name"], "entry": entry, "dish_obj": d,
        "values": _number(values), "options": opts, "units": Unit3.choices,
        "modes": svc.MODES, "first_fill": first_fill, "error": error, "log": log,
        "no_stock": (request.POST.get("no_stock") == "1") if request.method == "POST" else bool(
            entry["version"] and entry["version"].no_stock),
        "back": reverse("warehouse:dishes")})


def koobideh(request, ctx):
    """CONFIDENTIAL — owner only. Every size on one page, one save. Empty until the owner types it; until then koobideh is
    not deducted. Grams are the default unit of every row."""
    opts = _options(with_koob=False, with_dishes=False, default_unit=Unit3.GRAM)
    labels = {o["v"]: o["l"] for o in opts}
    sizes = svc.koob_sizes()
    error = None
    if request.method == "POST":
        try:
            per = {s["size"]: parse_rows(request.POST, prefix=f"s{s['size'].pk}-", allow_koob=False, allow_dish=False,
                                     default_unit=Unit3.GRAM)
                   for s in sizes}
            n = svc.save_koob_all(request, per, mode=request.POST.get("mode", svc.TODAY))
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, "کوبیده ذخیره شد." if n else "چیزی تغییر نکرده بود.")
            return redirect("warehouse:koobideh")
    for s in sizes:
        p = f"s{s['size'].pk}-"
        vals = _posted_rows(request.POST, labels, p) if error else _row_values(s["rows"], labels)
        s["values"] = _number(vals, Unit3.GRAM)
        s["prefix"] = p
    return render(request, "warehouse/koobideh.html", {
        **ctx, "sizes": sizes, "options": opts, "units": Unit3.choices,
        "modes": svc.MODES, "any_filled": any(s["rows"] for s in sizes), "error": error,
        "back": reverse("warehouse:dishes")})
