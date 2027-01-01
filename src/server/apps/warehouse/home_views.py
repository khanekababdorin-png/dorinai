"""T-099 (owner) part A — the simple warehouse: the home of each role (one job per tile, its state under the name), the
owner's «برای بررسی شما» box, «موجودی همه‌جا» (one table: items × places) and «کسری و اضافه» (the shortage / surplus of
the counts; rial value for the owner and partners only, everyone else the quantity only). Display only: every number
comes from warehouse.stock (the one engine); nothing here writes. Access: views.warehouse_view (access.can_open)."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.core import jalali
from . import access, parts, stock as svc
from .models import StockCount, StockWaste


def _ago(day, today):
    n = (today - day).days
    when = "امروز" if n == 0 else "دیروز" if n == 1 else f"{jalali.to_fa_digits(n)} روز پیش"
    return f"{jalali.format_date(day)} ({when})"


def exit_links(user):
    """T-100 pages reachable from the warehouse: «خروج کالا» and «سهم خروج‌ها», only for those who may open them."""
    from apps.finance import goods, shares
    out = []
    if user.is_owner or user.is_partner or goods.choices_for(user):
        # T-104 part 3b: the central manager — A, F, M from central only
        state = "برداشت کالای شرکا از مرکزی" if goods.is_central_recorder(user) else "برداشت کالای شرکا و O / H"
        out.append({"label": "خروج کالا", "url": reverse("exits:goods"), "state": state})
    if shares.groups_for(user):
        out.append({"label": "سهم خروج‌ها", "url": reverse("exits:shares"), "state": "سهم هر نفر از برداشت‌ها"})
    return out


def review_rows():
    """Owner: everything waiting for a decision, one row each (only those with something waiting)."""
    from . import bought, purchases, services, swap
    rows = [("خرید بیرون از ۲۵٪ — منتظر تأیید", purchases.pending_drafts().count(), reverse("warehouse:pending")),
            ("کالای بیرون از فهرست در خرید", len(purchases.unknown_lines()), reverse("warehouse:pending")),
            ("کالای بیرون از فهرست در فاکتور شعبه", len(bought.unknown_lines()), reverse("warehouse:pending")),      # T-110
            ("فاکتور خرید شعبه منتظر پول", sum(bought.waiting_counts(bought.branches()).values()), reverse("warehouse:bought_home")),
            ("خرید «ثابت» بدون قیمت شما", len(purchases.fixed_notices()), reverse("warehouse:pending")),
            ("هشدار قیمت در پایلوت", len(purchases.lock_warnings()), reverse("warehouse:pending")),
            ("فاکتور کالا با مبلغ تغییرکرده", len(services.changed_invoices()), reverse("warehouse:changed")),
            ("کالای جایگزین دور از معمول", swap.far_count(), reverse("warehouse:swaps"))]
    return [{"label": l, "n": n, "url": u} for l, n, u in rows if n]


def owner_home(request, ctx):
    from django.shortcuts import render
    from . import dishes
    rows = dishes.dish_list()
    part = sum(1 for r in rows if r["status"] == dishes.PARTIAL)
    empty = sum(1 for r in rows if r["status"] == dishes.EMPTY)
    from .models import Item
    jobs = [{"label": "موجودی همه‌جا", "url": reverse("warehouse:all_stock"), "state": "مرکزی و شعبه‌ها در یک جدول"},
            {"label": "کسری و اضافه", "url": reverse("warehouse:diffs"), "state": "آخرین شمارش هر جا"},
            {"label": "کالاها و قیمت‌ها", "url": reverse("warehouse:items"),
             "state": f"{jalali.to_fa_digits(Item.objects.filter(is_active=True).count())} کالا"},
            {"label": "آنالیز غذاها", "url": reverse("warehouse:dishes"),
             "state": f"{jalali.to_fa_digits(len(rows))} غذا · {jalali.to_fa_digits(part)} ناقص · "
                      f"{jalali.to_fa_digits(empty)} بدون آنالیز", "due": bool(part or empty)}]
    less = [{"label": "فاکتورهای خرید شعبه‌ها", "url": reverse("warehouse:bought_home")},          # T-110 (D-130)
            {"label": "مقایسهٔ شعبه‌ها", "url": reverse("warehouse:compare")},                     # T-110 part G
            {"label": "گروه‌ها", "url": reverse("warehouse:groups")},
            {"label": "کالاهای جایگزین", "url": reverse("warehouse:swaps")},
            {"label": "کیسه و ظرف هر فاکتور", "url": reverse("warehouse:packs")},                # T-110 part F
            {"label": "کباب کوبیده", "url": reverse("warehouse:dishes") + "?f=koob", "lock": True},
            {"label": "شمارش، ضایعات و موجودی هر مکان", "url": reverse("warehouse:places")},
            {"label": "تنظیمات انبار", "url": reverse("warehouse:settings")}]
    return render(request, "warehouse/hub.html", {**ctx, "review": review_rows(), "jobs": jobs, "less": less,
                                                  "exits": exit_links(request.user)})


def place_jobs(user, place):
    """The jobs of one place's home (manager, or owner / partner on that place) with their state."""
    today = timezone.localdate()
    c = place.code
    jobs = []
    if access.is_central(place) and not user.is_accountant:
        if access.can_enter(user, "sale", place):
            jobs.append({"label": "ارسال بار به شعبه", "url": reverse("office:home"), "state": "فاکتور کالا با یک لمس شعبه"})
        if access.can_enter(user, "purchase", place):
            from .models import Purchase
            last = Purchase.objects.filter(entry__is_void=False).order_by("-entry__entry_date").values_list(
                "entry__entry_date", flat=True).first()
            jobs.append({"label": "خرید کالا", "url": reverse("office:purchases"),
                         "state": f"آخرین خرید: {_ago(last, today)}" if last else "خریدی ثبت نشده"})
    if not access.is_central(place) and user.is_branch_manager:
        from apps.central import services as cs
        n = len(cs.awaiting(user, place))
        jobs.append({"label": "بار رسیده از مرکزی", "url": reverse("central:home", args=[c]),
                     "state": f"{jalali.to_fa_digits(n)} بار منتظر تحویل شما" if n else "باری منتظر نیست", "due": bool(n)})
    if not access.is_central(place) and not user.is_accountant:              # T-110 (D-130)
        from . import bought
        n = bought.waiting_counts([place]).get(place.pk, 0)
        jobs.append({"label": "فاکتور خرید کالا", "url": reverse("warehouse:bought", args=[c]), "due": bool(n),
                     "state": f"{jalali.to_fa_digits(n)} فاکتور منتظر شما" if n else "کالایی که شعبه خودش می‌خرد"})
    if access.can_open(user, "count", place):
        last = StockCount.objects.filter(location=place, is_void=False).order_by("-day").values_list("day", flat=True).first()
        jobs.append({"label": "شمارش", "url": reverse("warehouse:count", args=[c]),
                     "state": f"آخرین شمارش: {_ago(last, today)}" if last else "هنوز شمرده نشده",
                     "due": last is None or (today - last) > timedelta(days=svc.REMIND_DAYS)})
    if access.can_open(user, "waste", place):
        n = StockWaste.objects.filter(location=place, is_void=False, day=today).count()
        jobs.append({"label": "ضایعات و برگشت" if access.is_central(place) else "ضایعات و پشت‌چرخی",
                     "url": reverse("warehouse:waste", args=[c]),
                     "state": f"امروز: {jalali.to_fa_digits(n)} مورد" if n else "امروز: چیزی ثبت نشده"})
    if not access.is_central(place) and user.is_branch_manager:
        jobs.append({"label": "فایل فروش شب", "url": reverse("sales:files", args=[c]), "state": "فایل سپیدز هر شب"})
    if access.can_open(user, "stock", place):
        jobs.append({"label": "موجودی", "url": reverse("warehouse:stock", args=[c]), "state": "هر کالا با سوابقش"})
    if access.can_open(user, "diffs"):
        jobs.append({"label": "کسری و اضافه", "url": reverse("warehouse:diffs") + f"?p={c}", "state": "آخرین شمارش"})
    return jobs


# ------------------------------------------------------------------ «موجودی همه‌جا»

def _cell(s, day):
    st = s.state(day)
    if st.known:
        return {"text": svc.amount_text(st.total, s.piece), "bad": st.total < 0}
    return {"text": st.missing, "muted": True}


def all_stock(request, ctx):
    from django.shortcuts import render
    day = timezone.localdate()
    places = access.all_places()
    on = [p for p in places if parts.place_on(p)]
    items = list(svc.stock_items())
    reader = svc.Reader(items, day)
    data = {p.pk: reader.load(p) for p in on}
    out, last_group = [], None
    for it in items:
        if it.group_id != last_group:
            out.append({"group": it.group.name})
            last_group = it.group_id
        cells = []
        for p in places:
            if p.pk not in data:
                cells.append({"text": "پیش‌نمایش", "muted": True})
                continue
            cell = _cell(data[p.pk][it.pk], day)
            cell["url"] = reverse("warehouse:stock_item", args=[p.code, it.key])
            cells.append(cell)
        out.append({"item": it, "cells": cells})
    return render(request, "warehouse/all_stock.html", {**ctx, "places": [access.place_label(p) for p in places],
                                                        "rows": out, "day": day, "back": reverse("warehouse:home")})


# ------------------------------------------------------------------ «کسری و اضافه»

MONTH, LAST = "month", "last"


def diffs(request, ctx):
    """Per place: the counts of the latest count day (or of this Jalali month, summed per item). Shortage red, surplus
    green; rial value (the central-to-branch price of that day, finance.goods.unit_price) for the owner and partners
    only. An interchangeable item shows «شمرده شد» (judged on the group total, owner page «کالاهای جایگزین»)."""
    from django.shortcuts import render
    from apps.finance import goods
    u = request.user
    money = u.is_owner or u.is_partner
    mode = MONTH if request.GET.get("m") == MONTH else LAST
    today = timezone.localdate()
    places = [p for p in access.places_for(u) if parts.place_on(p)]
    only = request.GET.get("p")
    if only:
        places = [p for p in places if p.code == only] or places
    boxes = []
    for p in places:
        counts = StockCount.objects.filter(location=p, is_void=False)
        if mode == LAST:
            last = counts.order_by("-day").values_list("day", flat=True).first()
            days = [last] if last else []
        else:
            first = jalali.month_start(today)
            days = sorted(set(counts.filter(day__gte=first, day__lte=today).values_list("day", flat=True)))
        if not days:
            boxes.append({"place": access.place_label(p), "days": [], "rows": []})
            continue
        ids = set(counts.filter(day__in=days).values_list("item_id", flat=True))
        from .models import Item
        items = list(Item.objects.filter(pk__in=ids).select_related("group").order_by("group__sort_order", "sort_order", "id"))
        data = svc.load(p, items)
        prices = {d: goods.unit_prices(items, d) for d in days} if money else {}       # T-109: one read per count day
        rows, total_value, unpriced = [], 0, 0
        for it in items:
            s = data[it.pk]
            net, notes, value, priced, still, view = None, set(), 0, True, False, {}
            for d in days:
                c = s.counts.get(d)
                if c is None:
                    continue
                view = svc.diff_view(s, c)
                if "note" in view:
                    notes.add(view["note"])
                    continue
                x = s.diff(c) or 0
                still = still or view.get("open", False)          # T-110: papers of that day may still come
                net = (net or 0) + x
                if money and x:
                    price = prices[d][it.pk]
                    if price is None:
                        priced = False
                    else:
                        value += goods.value_of(x, price)
            row = {"item": it, "url": reverse("warehouse:stock_item", args=[p.code, it.key])}
            if net is None:
                row["note"] = "، ".join(sorted(notes)) or "—"
            elif net == 0:
                row["equal"] = True
            else:
                row.update({"text": svc.amount_text(abs(net), s.piece), "word": "کسری" if net < 0 else "اضافه",
                            "bad": net < 0, "open": still, "estimate": s.estimate})
                if s.estimate and len(days) == 1:          # T-110 part F: inside its usual range = no colour
                    row.update({"usual": view.get("usual", ""), "calm": view.get("css") == ""})
                if money:
                    row["value"] = abs(value) if priced else None
                    if priced:
                        total_value += value
                    else:
                        unpriced += 1
            rows.append(row)
        rows.sort(key=lambda r: (0 if r.get("bad") else 1 if r.get("word") else 2 if r.get("equal") else 3))
        boxes.append({"place": access.place_label(p), "days": days, "rows": rows,
                      "value": total_value if money else None, "unpriced": unpriced})
    return render(request, "warehouse/diffs.html", {**ctx, "boxes": boxes, "mode": mode, "money": money,
                                                    "modes": ((LAST, "آخرین شمارش"), (MONTH, "این ماه")),
                                                    "back": reverse("warehouse:home")})


def settings_page(request, ctx):
    from django.shortcuts import render
    from . import purchases, services
    from .forms import OfficialStartForm
    from .models import WarehouseSetting
    switches = [{"place": p, "label": access.place_label(p), "on": parts.place_on(p)} for p in access.all_places()]
    return render(request, "warehouse/settings.html", {
        **ctx, "switches": switches, "official": services.official_start(), "pilot": purchases.pilot_open(),
        "setting": WarehouseSetting.objects.filter(pk=1).select_related("changed_by").first(),
        "form": OfficialStartForm(), "back": reverse("warehouse:home")})
