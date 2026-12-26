"""T-094 (owner) part B — the pages of «آنالیز غذاها». OWNER ONLY: views.py wraps each one in warehouse_view with an
owner page (access.OWNER_PAGES → 404 for everyone else, also by direct address). Rules: warehouse.dishes."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.branch.services import BusinessError
from apps.core.models import AuditLog
from . import dishes as svc, pricing
from .models import Item
from .models_dishes import KoobidehSize, Unit3

BLANK_ROWS = 2
GROUPS = ((svc.EMPTY, "بدون آنالیز"), (svc.PARTIAL, "ناقص"), (svc.DONE, "آنالیز شده"),
          (svc.NO_STOCK, "از سردخانه کم نمی‌کند"))


def _items():
    return list(Item.objects.filter(group=Item.Group.COLD).order_by("-is_active", "sort_order", "id"))


def _options(with_koob=True):
    """(value, label) of the row choice: «i<item pk>» / «k<koobideh size pk>»."""
    out = [(f"i{i.pk}", i.name + ("" if i.is_active else " (غیرفعال)")) for i in _items()]
    if with_koob:
        out += [(f"k{s.pk}", f"سیخ کوبیده {s.name}") for s in KoobidehSize.objects.all()]
    return out


def _num(x):
    return "" if x is None else format(x.normalize(), "f")


def parse_rows(post, *, allow_koob=True):
    """[RowIn] from r-<n>-what («i<item pk>» / «k<size pk>»), r-<n>-unit, r-<n>-qty. A row without a choice is skipped."""
    items = {i.pk: i for i in Item.objects.exclude(group=Item.Group.ADDITIVE)}
    sizes = {s.pk: s for s in KoobidehSize.objects.all()}
    out, n = [], 0
    while f"r-{n}-what" in post:
        what = (post.get(f"r-{n}-what") or "").strip()
        raw_qty = post.get(f"r-{n}-qty")
        n += 1
        if not what:
            if (raw_qty or "").strip():
                raise BusinessError(f"ردیف {n}: کالا را انتخاب کنید.")
            continue
        try:
            qty = pricing.parse_qty(raw_qty)
        except pricing.LineError as e:
            raise BusinessError(f"ردیف {n}: {e}")
        kind, _, pk = what[:1], None, what[1:]
        if kind == "k" and allow_koob and pk.isdigit() and int(pk) in sizes:
            out.append(svc.RowIn(koob=sizes[int(pk)], unit=Unit3.SKEWER, qty=qty))
        elif kind == "i" and pk.isdigit() and int(pk) in items:
            it = items[int(pk)]
            unit = post.get(f"r-{n - 1}-unit") or (Unit3.PIECE if it.is_piece else Unit3.SKEWER)
            out.append(svc.RowIn(item=it, unit=unit, qty=qty))
        else:
            raise BusinessError(f"ردیف {n}: انتخاب نامعتبر است؛ صفحه را دوباره باز کنید.")
    return out


def _row_values(rows):
    out = []
    for r in rows:
        out.append({"what": f"k{r.koob_id}" if getattr(r, "koob_id", None) else f"i{r.item_id}",
                    "unit": r.unit, "qty": _num(r.qty)})
    return out


def _posted_rows(post):
    out, n = [], 0
    while f"r-{n}-what" in post:
        out.append({"what": post.get(f"r-{n}-what", ""), "unit": post.get(f"r-{n}-unit", ""),
                    "qty": post.get(f"r-{n}-qty", "")})
        n += 1
    return out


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
        return redirect("warehouse:dishes")
    book = svc.Book()
    rows = svc.dish_list(book)
    for r in rows:
        r["text"] = svc.describe_rows(r["rows"]) if r["rows"] else ""
    groups = [{"code": c, "label": l, "rows": [r for r in rows if r["status"] == c]} for c, l in GROUPS]
    factors = [{"item": i, "value": _num(i.skewers_per_kg)} for i in _items() if not i.is_piece]
    return render(request, "warehouse/dishes.html", {**ctx, "groups": groups, "factors": factors,
                                                     "back": reverse("warehouse:home")})


def dish(request, code, ctx):
    code = (code or "").strip()
    if not code or len(code) > 40:
        raise Http404
    names = svc.file_codes()
    book = svc.Book()
    entry = next((r for r in svc.dish_list(book) if r["code"] == code), None)
    if entry is None and request.method != "POST":
        entry = {"code": code, "name": code, "status": svc.EMPTY, "version": None, "rows": [], "later": []}
    error = None
    if request.method == "POST":
        try:
            rows = parse_rows(request.POST)
            svc.save_dish(request, code, name=names.get(code, ""), rows=rows,
                          no_stock=request.POST.get("no_stock") == "1", mode=request.POST.get("mode", svc.TODAY))
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, f"آنالیز کد {code} ذخیره شد.")
            return redirect("warehouse:dishes")
        values = _posted_rows(request.POST)
    else:
        values = _row_values(entry["rows"])
    values += [{"what": "", "unit": "", "qty": ""}] * BLANK_ROWS
    for n, v in enumerate(values):
        v["n"] = n
    first_fill = not entry or entry["status"] == svc.EMPTY
    log = AuditLog.objects.filter(action="warehouse.dish", after__code=code).select_related("actor").order_by("-id")[:10]
    return render(request, "warehouse/dish.html", {
        **ctx, "code": code, "name": (entry or {}).get("name") or names.get(code) or code, "entry": entry,
        "values": values, "options": _options(), "units": Unit3.choices,
        "modes": svc.MODES, "first_fill": first_fill, "error": error, "log": log,
        "no_stock": (request.POST.get("no_stock") == "1") if request.method == "POST" else bool(
            entry and entry["version"] and entry["version"].no_stock),
        "back": reverse("warehouse:dishes")})


def koobideh(request, ctx):
    """CONFIDENTIAL — owner only. Empty until the owner types it; until then koobideh is not deducted."""
    error, err_size = None, None
    if request.method == "POST":
        size = get_object_or_404(KoobidehSize, pk=request.POST.get("size") or 0)
        try:
            rows = parse_rows(request.POST, allow_koob=False)
            svc.save_koob(request, size, rows=rows, mode=request.POST.get("mode", svc.TODAY))
        except BusinessError as e:
            error, err_size = str(e), size.pk
        else:
            messages.success(request, f"کوبیده {size.name} ذخیره شد.")
            return redirect("warehouse:koobideh")
    sizes = svc.koob_sizes()
    for s in sizes:
        vals = _posted_rows(request.POST) if err_size == s["size"].pk else _row_values(s["rows"])
        vals += [{"what": "", "unit": "", "qty": ""}] * BLANK_ROWS
        for n, v in enumerate(vals):
            v["n"] = n
        s["values"] = vals
        s["error"] = error if err_size == s["size"].pk else None
    return render(request, "warehouse/koobideh.html", {
        **ctx, "sizes": sizes, "options": _options(with_koob=False), "units": Unit3.choices, "modes": svc.MODES,
        "back": reverse("warehouse:dishes")})
