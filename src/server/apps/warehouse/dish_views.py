"""T-094 (owner) part B — the pages of «آنالیز غذاها». OWNER ONLY: views.py wraps each one in warehouse_view with an
owner page (access.OWNER_PAGES → 404 for everyone else, also by direct address). Rules: warehouse.dishes.

T-095 (owner): one row editor for dishes and koobideh (only filled rows + «+ افزودن کالا», remove a row, the unit
follows the chosen item and can be changed, searchable choice — static/js/dish.js); dish inside dish; the list with
search and filters, koobideh-only gaps as ONE line; shown name, hide, add by hand; compact «سیخ از هر کیلوی آماده»;
every koobideh size on one page with one save.

T-099 (owner): a row = ONE searchable choice + an amount; the list holds exactly every ACTIVE warehouse item of every
group and every dish (also those without analysis yet, never the dish itself); the unit is shown beside the number
(«گرم» / «عدد»), never chosen. A unit that changes with the choice clears the amount (the server refuses an amount typed
for another unit); an implausible amount needs «بله، درست است». The koobideh page is gone: koobideh = the dishes
5 / 30 / 4 on this same page («کوبیده» filter)."""
import re

from django.contrib import messages
from django.db import transaction
from django.db.models import prefetch_related_objects
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.branch.services import BusinessError
from apps.core import prewarn
from apps.core.jalali import to_fa_digits
from apps.core.models import AuditLog
from . import dishes as svc, prechecks, pricing
from .models import Item
from .models_dishes import Dish, DishRow, KoobidehSize, Unit3

KOOB = "koob"
FILTERS = (("", "همه"), (svc.PARTIAL, "ناقص"), (svc.EMPTY, "بدون آنالیز"), (svc.DONE, "کامل"),
           (svc.NO_STOCK, "از انبار کم نمی‌کند"), (KOOB, "کوبیده"))
GROUPS = ((svc.EMPTY, "بدون آنالیز"), (svc.PARTIAL, "ناقص"), (svc.DONE, "کامل"),
          (svc.NO_STOCK, "از انبار کم نمی‌کند"))


def _items():
    """T-095 part C: every warehouse group (one item serves central and the branches), active first."""
    return list(Item.objects.select_related("group").order_by("-is_active", "group__sort_order", "sort_order", "id"))


def _units_for(item):
    """(allowed units, default unit) of an item row — T-099: exactly one («گرم» for kg, «عدد» for pieces)."""
    u = svc.unit_of(item)
    return [u], u


def _ancestors(code):
    """Codes of the dishes that contain `code` (any level) — never offered inside it (a dish never contains itself)."""
    from collections import defaultdict
    up = defaultdict(set)
    for vcode, scode in (DishRow.objects.filter(version__superseded_at__isnull=True, sub__isnull=False)
                         .values_list("version__dish__code", "sub__code")):
        up[scode].add(vcode)
    out, todo = set(), [code]
    while todo:
        for c in up.get(todo.pop(), ()):
            if c not in out:
                out.add(c)
                todo.append(c)
    return out


def _options(*, exclude_code=None, keep=(), with_dishes=True, **_old):
    """T-099: the ONE searchable choice — [{v, l, g, u: unit, w: unit word}]: «i<item>» every ACTIVE item of every group
    (an inactive one only when a row already has it: `keep`), then «c<code>» every dish of the list (table + sales files,
    also without analysis; not the dish itself, not a dish that contains it, not a hidden one unless kept)."""
    out = []
    for i in _items():
        if not i.is_active and f"i{i.pk}" not in keep:
            continue
        u = svc.unit_of(i)
        out.append({"v": f"i{i.pk}", "l": i.name + ("" if i.is_active else " (غیرفعال)"),
                    "g": i.group.name if i.group_id else "", "u": u, "w": svc.UNIT_WORD[u]})
    if with_dishes:
        skip = {exclude_code} | (_ancestors(exclude_code) if exclude_code else set())
        book = svc.Book()
        for r in svc.dish_list(book) + [x for x in svc.dish_list(book, hidden=True) if f"c{x['code']}" in keep]:
            if r["code"] in skip:
                continue
            out.append({"v": f"c{r['code']}", "l": f"{r['name']} (کد {to_fa_digits(r['code'])})",
                        "g": "کوبیده" if r["secret"] else "غذا", "u": Unit3.PORTION, "w": "عدد"})
    return out


def _num(x):
    return "" if x is None else to_fa_digits(format(x.normalize(), "f")).replace(".", "٫")


def _indices(post, prefix):
    pat = re.compile(rf"^{re.escape(prefix)}r-(\d+)-what$")
    return sorted(int(m.group(1)) for k in post.keys() if (m := pat.match(k)))


def parse_rows(post, *, prefix="", allow_koob=False, allow_dish=True, default_unit=None):
    """[RowIn] from <prefix>r-<n>-what («i<item>» / «c<dish code>»; old «d<dish id>»), -unit (the unit the amount was
    typed in, shown beside it), -qty. Row numbers may have gaps (a removed row). A row without a choice and without an
    amount is skipped. T-099: the unit is never chosen — it follows the choice; an amount typed for another unit is
    refused (never kept silently)."""
    items = {i.pk: i for i in Item.objects.all()}
    sizes = {s.pk: s for s in KoobidehSize.objects.all()}
    dishes_by_code = {d.code: d for d in Dish.objects.all()}
    names = None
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
        typed_unit = post.get(f"{prefix}r-{n}-unit") or ""
        if kind == "k" and allow_koob and pk.isdigit() and int(pk) in sizes:
            row = svc.RowIn(koob=sizes[int(pk)], unit=Unit3.SKEWER, qty=qty)
        elif kind == "d" and allow_dish and pk.isdigit() and Dish.objects.filter(pk=int(pk)).exists():
            row = svc.RowIn(sub=Dish.objects.get(pk=int(pk)), unit=Unit3.PORTION, qty=qty)
        elif kind == "c" and allow_dish and pk and len(pk) <= 40:
            if pk not in dishes_by_code:
                names = svc.file_codes() if names is None else names
                if pk not in names:
                    raise BusinessError(f"ردیف {to_fa_digits(pos)}: این غذا در فهرست نیست؛ صفحه را دوباره باز کنید.")
            row = svc.RowIn(sub=dishes_by_code.get(pk), sub_code=pk, unit=Unit3.PORTION, qty=qty)
        elif kind == "i" and pk.isdigit() and int(pk) in items:
            it = items[int(pk)]
            row = svc.RowIn(item=it, unit=svc.unit_of(it), qty=qty)
        else:
            raise BusinessError(f"ردیف {to_fa_digits(pos)}: انتخاب نامعتبر است؛ صفحه را دوباره باز کنید.")
        shown = {Unit3.PORTION: Unit3.PIECE}.get(row.unit, row.unit)
        if qty is not None and typed_unit and typed_unit not in (row.unit, shown):
            raise BusinessError(f"ردیف {to_fa_digits(pos)}: واحد عوض شد ({svc.UNIT_WORD.get(row.unit, '')})؛ "
                                f"مقدار را دوباره بنویسید.")
        out.append(row)
    return out


def _koob_dish(size_id):
    """T-099: the koobideh dish of an old «سیخ کوبیده» row (110 → 5, 150 → 30, 180 → 4)."""
    code = {"k110": "5", "k150": "30", "k180": "4"}.get(
        KoobidehSize.objects.filter(pk=size_id).values_list("code", flat=True).first())
    return code


def _row_values(rows, labels):
    """The stored rows as the editor shows them. An old «سیخ کوبیده» row = its koobideh dish with the same count (saved so
    on the next save); a row without an amount that had skewers shows what was typed («قبلاً ۲ سیخ»)."""
    out = []
    for r in rows:
        note = ""
        if getattr(r, "koob_id", None):
            code = _koob_dish(r.koob_id)
            what, unit = (f"c{code}", Unit3.PORTION) if code else (f"k{r.koob_id}", Unit3.SKEWER)
            note = "از «سیخ کوبیده» به همین غذا؛ با ذخیره همین می‌ماند."
        elif getattr(r, "sub_id", None):
            what, unit = f"c{r.sub.code}", Unit3.PORTION
        else:
            what, unit = f"i{r.item_id}", r.unit
            if unit == Unit3.SKEWER:                 # a row the T-099 migration could not convert (history)
                unit = svc.unit_of(r.item)
                note = f"قبلاً {_num(r.qty)} سیخ؛ مقدار را به {svc.UNIT_WORD[unit]} بنویسید."
                r.qty = None
        if getattr(r, "was_skewers", None) is not None and r.qty is None and not note:
            note = f"قبلاً {_num(r.was_skewers)} سیخ بود؛ «سیخ از هر کیلو» نداشت. مقدار را به گرم بنویسید."
        if not note and r.item_id and unit == Unit3.GRAM and svc.needs_grams(r.item):
            note = "نیاز به تکمیل: «گرم در هر لیتر» این کالا ثبت نشده؛ تا آن وقت از موجودی کم نمی‌شود."   # T-105
        out.append({"what": what, "label": labels.get(what, ""), "unit": unit, "word": svc.UNIT_WORD.get(unit, ""),
                    "qty": _num(r.qty), "note": note})
    return out


def _posted_rows(post, labels, prefix="", units=None):
    out = []
    for n in _indices(post, prefix):
        what = post.get(f"{prefix}r-{n}-what", "")
        unit = (units or {}).get(what) or post.get(f"{prefix}r-{n}-unit", "")
        out.append({"what": what, "label": labels.get(what, ""), "unit": unit, "word": svc.UNIT_WORD.get(unit, ""),
                    "qty": post.get(f"{prefix}r-{n}-qty", ""), "note": ""})
    return out


def _number(values, blank_unit=""):
    if not values:
        values = [{"what": "", "label": "", "unit": blank_unit, "word": "", "qty": "", "note": ""}]
    for n, v in enumerate(values):
        v["n"] = n
    return values


@transaction.atomic
def _save_factors(request) -> int:
    """«سیخ از هر کیلوی آماده» of every item of the form, all or nothing; asked before the commit (T-107d, D-129)."""
    done, warns = [], []
    for it in _items():
        key, before = f"f-{it.pk}", it.skewers_per_kg
        if it.is_piece or key not in request.POST:
            continue
        try:
            value = pricing.parse_qty(request.POST.get(key))
        except pricing.LineError as e:
            raise BusinessError(f"«{it.name}»: {e}")
        if svc.save_factor(request, it, value):
            it.refresh_from_db()
            done.append(it)
            warns += prechecks.factor(it, before)
    if done:
        prewarn.saved(request, done[0], warns)
    return len(done)


def dishes(request, ctx):
    """The list: one table for every branch, by dish code; the «سیخ از هر کیلوی آماده» of each item."""
    if request.method == "POST" and request.POST.get("action") == "factors":
        try:
            changed = _save_factors(request)
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "سیخ از هر کیلو ذخیره شد؛ حساب روزهای بعد از آخرین شمارش هم با آن درست شد."
                             if changed else "چیزی تغییر نکرده بود.")
        return redirect(reverse("warehouse:dishes") + "#wh-factors")
    if request.method == "POST" and request.POST.get("action") == "new":
        code = (request.POST.get("code") or "").strip()
        try:
            with transaction.atomic():
                d = svc.set_dish_info(request, code, by_hand_name=request.POST.get("name") or "")
                prewarn.saved(request, d, prechecks.dish_name(code, request.POST.get("name") or ""))      # T-107d
        except BusinessError as e:
            messages.error(request, str(e))
            return redirect("warehouse:dishes")
        messages.success(request, "غذا اضافه شد؛ حالا آنالیز آن را بنویسید.")
        return redirect("warehouse:dish", dish_code=code)
    book = svc.Book()
    rows = svc.dish_list(book)
    best = svc.best_names()
    prefetch_related_objects([x for r in rows for x in r["rows"]], "item", "koob", "sub")          # T-109
    for r in rows:      # T-099: a koobideh dish never shows its rows in a list (owner page, still confidential)
        r["text"] = "" if r["secret"] else (svc.describe_rows(r["rows"], best) if r["rows"] else "")
    q = (request.GET.get("q") or "").strip()
    f = request.GET.get("f") or ""
    if f not in dict(FILTERS):
        f = ""
    qn = to_fa_digits(q)
    if q:
        rows = [r for r in rows if qn in to_fa_digits(r["code"]) or q in r["code"] or q in r["name"]]
    koob_only = [] if (q or f == KOOB) else [r for r in rows if r["only_koob"]]
    if f == KOOB:
        shown = [r for r in rows if r["secret"]]
        groups = [{"code": KOOB, "label": "کوبیده (محرمانه)", "rows": shown}]
    else:
        shown = [r for r in rows if r not in koob_only and (not f or r["status"] == f)]
        groups = [{"code": c, "label": l, "rows": [r for r in shown if r["status"] == c]} for c, l in GROUPS
                  if not f or c == f]
    # T-099 (owner): «سیخ از هر کیلو» is used only to count skewers in a branch fridge (cold kg items)
    factors = [{"item": i, "value": _num(i.skewers_per_kg)} for i in _items() if not i.is_piece and i.is_active]
    main = [x for x in factors if x["item"].is_cold or x["value"]]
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
    keep = set()
    for r in entry["rows"]:
        keep.add(f"i{r.item_id}" if r.item_id else f"c{r.sub.code}" if r.sub_id else "")
    if request.method == "POST":
        keep |= {request.POST.get(f"r-{n}-what", "") for n in _indices(request.POST, "")}
    opts = _options(exclude_code=code, keep=keep)
    labels = {o["v"]: o["l"] for o in opts}
    units = {o["v"]: o["u"] for o in opts}
    error = None
    action = request.POST.get("action") if request.method == "POST" else None
    if action in ("name", "hide", "show"):
        try:
            if action == "name":
                d = svc.set_dish_info(request, code, shown_name_text=request.POST.get("shown_name") or "")
                if request.headers.get("X-Requested-With") == "fetch":
                    # T-104 part 3c: saved in place (dish.js) — the page is not reloaded, unsaved rows stay
                    from django.http import JsonResponse
                    best = None if d.shown_name else svc.best_names()
                    return JsonResponse({"ok": True, "name": svc.shown_name(code, d, best)})
                messages.success(request, "نام ذخیره شد.")
            else:
                svc.set_dish_info(request, code, hidden=action == "hide")
                messages.success(request, "این غذا از فهرست کنار رفت؛ سوابقش می‌ماند." if action == "hide"
                                 else "این غذا دوباره در فهرست است.")
        except BusinessError as e:
            if action == "name" and request.headers.get("X-Requested-With") == "fetch":
                from django.http import JsonResponse
                return JsonResponse({"ok": False, "error": str(e)}, status=400)
            messages.error(request, str(e))
        return redirect("warehouse:dish", dish_code=code)
    if request.method == "POST":
        try:
            rows = parse_rows(request.POST)
            no_stock = request.POST.get("no_stock") == "1"
            with transaction.atomic():
                v = svc.save_dish(request, code, name=names.get(code, ""), rows=rows, no_stock=no_stock,
                                  mode=request.POST.get("mode", svc.TODAY))
                prewarn.saved(request, v, [] if no_stock else prechecks.dish_rows(rows), texts=not d_secret(code))      # T-107d (D-129)
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, f"آنالیز {entry['name']} ذخیره شد.")
            return redirect(reverse("warehouse:dishes") + (f"?f={KOOB}" if d_secret(code) else ""))
        values = _posted_rows(request.POST, labels, units=units)
    else:
        values = _row_values(entry["rows"], labels)
    first_fill = entry["status"] == svc.EMPTY
    log = AuditLog.objects.filter(action="warehouse.dish", after__code=code).select_related("actor").order_by("-id")[:10]
    d = entry.get("dish")
    return render(request, "warehouse/dish.html", {
        **ctx, "code": code, "name": entry["name"], "entry": entry, "dish_obj": d,
        "values": _number(values), "options": opts, "units": Unit3.choices,
        "secret": bool(d is not None and d.secret),
        "modes": svc.MODES, "first_fill": first_fill, "error": error, "log": log,
        "no_stock": (request.POST.get("no_stock") == "1") if request.method == "POST" else bool(
            entry["version"] and entry["version"].no_stock),
        "back": reverse("warehouse:dishes")})


def d_secret(code):
    return Dish.objects.filter(code=code, secret=True).exists()


def koobideh(request, ctx):
    """T-099 (owner): koobideh = the dishes 5 / 30 / 4 on the dish page; the old address opens their list."""
    return redirect(reverse("warehouse:dishes") + f"?f={KOOB}")

