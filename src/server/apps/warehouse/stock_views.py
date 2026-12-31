"""T-093b (owner, D-112): the LIVE warehouse pages of CENTRAL — stock, one item, count, waste, the owner's «شروع از این
موجودی» — and the owner's summary. views.py sends central here; a branch keeps the T-091 preview. Rules: warehouse.stock
(the one place); access: warehouse.access through views.warehouse_view.
T-094 (owner): the SAME pages for every switched-on branch (one template, one engine, D-023)."""
import uuid

from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import jalali, prewarn
from apps.core.fields import JalaliDateField
from apps.core.models import AuditLog
from . import groups, prechecks, pricing, stock as svc
from .forms import QtyField
from .models import Item, StockWaste

OPEN_TEXT = "ناقص؛ خانه‌ی خالی را پر کنید (نداریم = ۰)"      # the same words in static/js/stock.js
RECENT = 20          # rows of a history before «همه‌ی روزها»


def _day(request):
    """The day shown (GET); a form's own day is read strictly by `_posted_day` when it is saved."""
    raw = request.POST.get("day") if request.method == "POST" else request.GET.get("date")
    if raw:
        try:
            return jalali.parse(raw)
        except ValueError:
            messages.error(request, "تاریخ نامعتبر بود؛ امروز نمایش داده می‌شود.")
    return timezone.localdate()


def _posted_day(request):
    """The day of a form that is being saved: never replaced by today when it is missing or wrong."""
    try:
        return jalali.parse(request.POST.get("day") or "")
    except ValueError:
        raise BusinessError("تاریخ نامعتبر است؛ دوباره انتخاب کنید. چیزی ثبت نشد.")


def parse_typed(post, sheet):
    """{item: Typed} of the count / start form. Fields: p-<item>-<n> + s-<item>-<n> (its pack size), q-<item>. The raw
    numbers as typed; an empty field stays None. Raises BusinessError with the item's name."""
    out = {}
    for r in sheet:
        it, t = r["item"], svc.Typed()
        try:
            for n, size in enumerate(r["sizes"]):
                v = pricing.parse_qty(post.get(f"p-{it.pk}-{n}"), whole=True)
                if v is not None and post.get(f"s-{it.pk}-{n}") != str(size):
                    raise BusinessError(f"«{it.name}»: اندازه‌ی بسته عوض شده است؛ صفحه را دوباره باز کنید.")
                t.packs.append((size, int(v) if v is not None else None))
            t.partial = pricing.parse_qty(post.get(f"q-{it.pk}"))
            if r.get("extras"):                     # T-094: bain-marie kg + skewers in the fridge (raw, as typed)
                t.extras, t.factor = True, r["factor"]
                t.bain = pricing.parse_qty(post.get(f"b-{it.pk}"))
                if r["factor"] is not None:
                    t.skewers = pricing.parse_qty(post.get(f"k-{it.pk}"))
        except pricing.LineError as e:
            raise BusinessError(f"«{it.name}»: {e}")
        out[it] = t
    return out


def _num(x):
    return "" if x is None else format(x.normalize(), "f")


def sheet(place, day, *, post=None, with_count=True, group=None):
    """The rows of the count / start form: every active item with its pack sizes, the computed stock and what was typed.
    T-093g: `group` = the items of that group only (a count belongs to one group)."""
    items = list(svc.stock_items(group))
    out = []
    for s in svc.load(place, items, day).values():
        cur = s.counts.get(day) if with_count else None
        sizes = svc.sizes_for(s, day, s.current_size)          # loaded for the same day
        st = s.expected(day) if with_count else s.state(day)
        packs = {svc._size(x): n for x, n in cur.packs} if cur else {}
        fields = []
        for n, size in enumerate(sizes):
            typed = packs.get(size)
            fields.append({"name": f"p-{s.item.pk}-{n}", "sname": f"s-{s.item.pk}-{n}", "size": size, "plain": _num(size),
                           "value": (post.get(f"p-{s.item.pk}-{n}", "") if post is not None else
                                     "" if typed is None else typed)})
        extras = svc.asks_extras(place, s.item)
        factor = None
        if extras:      # the factor a typed count was made with; otherwise the item's present factor
            factor = cur.skewer_factor if (cur is not None and cur.extras and cur.skewer_factor) else s.item.skewers_per_kg

        def typed(name, value):
            return post.get(name, "") if post is not None else _num(value)
        out.append({"item": s.item, "s": s, "sizes": sizes, "fields": fields, "state": st, "count": cur,
                    "extras": extras, "factor": factor, "factor_size": (1 / factor) if factor else None,
                    "bain": typed(f"b-{s.item.pk}", cur.bain_kg if cur is not None and cur.extras else None),
                    "skewers": typed(f"k-{s.item.pk}", cur.skewers if cur is not None and cur.extras else None),
                    "computed": _num(st.total) if st.known and not (with_count and s.in_old_records(day)) else "",
                    "partial": post.get(f"q-{s.item.pk}", "") if post is not None else _num(cur.partial if cur else None),
                    "diff": None if not cur else {"note": OPEN_TEXT} if svc.open_fields(cur) else svc.diff_view(s, cur),
                    "typed": svc.qty_of(cur) if cur else None,
                    "inside_start": with_count and s.in_old_records(day)})
    return out


# ------------------------------------------------------------------ stock

def _view_groups():
    """Groups shown on a page that only LOOKS (stock): switched-on goods groups + a switched-off one that still has
    items (its old records stay visible)."""
    from .models import ItemGroup
    return [g for g in ItemGroup.objects.order_by("sort_order", "id")          # T-095 part C: + the additives
            if (g.is_active or g.items.exists()) and (not g.is_additive or g.items.exists())]


def _pick(request, ctx, usable):
    """The chosen group (T-093g) + the group buttons in the context. None = the person has to choose first."""
    chosen, usable = groups.choose(request, usable)
    ctx["gbar"] = groups.bar(request, usable, chosen)
    ctx["group"] = chosen
    return chosen


def _done(request, response, group):
    return groups.remember(response, group, request)


def stock(request, place, ctx):
    ctx = dict(ctx)
    g = _pick(request, ctx, _view_groups())
    rows = svc.overview(place, group=g) if g is not None else []
    remind = groups.reminder(place, g) if g is not None else None
    sales = None
    if not svc.access.is_central(place) and g is not None:      # T-094: how far the night files are counted
        from . import use
        sales = use.notes(place, rows, request.user)
    return _done(request, render(request, "warehouse/central_stock.html",
                                 {**ctx, "rows": rows, "remind": remind, "sales": sales}), g)


def stock_item(request, place, key, ctx):
    item = get_object_or_404(Item, key=key)
    s = svc.load(place, [item])[item.pk]
    rows = svc.history(s, request.user)
    show_all = request.GET.get("all") == "1"
    return render(request, "warehouse/central_item.html", {
        **ctx, "item": item, "item_name": item.name, "s": s, "state": s.state(timezone.localdate()), "transit": s.transit,
        "rows": rows if show_all else rows[:RECENT], "more": not show_all and len(rows) > RECENT})


# ------------------------------------------------------------------ count

def count(request, place, ctx):
    ctx = dict(ctx)
    g = _pick(request, ctx, groups.stock_groups())
    if g is None:                       # T-093g: choose the group first (a count belongs to one group)
        return render(request, "warehouse/central_count.html", {**ctx, "rows": [], "days": {"rows": []}})
    day = _day(request)
    user = request.user
    enter = svc.can_write(user, place)
    error = None
    if request.method == "POST":            # the form posts to ?g=<its group>: only that group's items are read
        rows = sheet(place, day, post=request.POST, group=g)
        try:
            _posted_day(request)
            typed = parse_typed(request.POST, rows)
            # a count the owner recorded is shown read only to the central manager: never taken from the form
            typed = {i: t for i, t in typed.items()
                     if not (r := next(x for x in rows if x["item"] == i))["count"] or svc.can_write(user, place, r["count"])}
            with transaction.atomic():
                done = svc.save_counts(request, place, day, typed)
                if done:                                                                     # T-107d (D-129)
                    prewarn.saved(request, done[0], prechecks.counts(user, place, day, done), place)
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, f"شمارش {jalali.format_date(day)} ثبت شد ({jalali.to_fa_digits(len(done))} کالا)."
                             if done else "چیزی تغییر نکرده بود.")
            half = [c.item.name for c in done if svc.open_fields(c)]
            if half:
                messages.warning(request, f"ناقص: {'، '.join(half)}. یک خانه خالی مانده است؛ تا پر شدن آن در موجودی حساب نمی‌شود "
                                          "(نداریم = ۰).")
            return redirect(f"{request.path}?date={jalali.format_input(day)}&g={g.code}")
    else:
        rows = sheet(place, day, group=g)
    for r in rows:
        r["locked"] = not enter or (r["count"] is not None and not svc.can_write(user, place, r["count"]))
    return _done(request, render(request, "warehouse/central_count.html", {
        **ctx, "enter": enter, "rows": rows, "day": day, "is_today": day == timezone.localdate(), "error": error,
        "any_open": any(not r["locked"] for r in rows), "days": _count_days(place, request, g),
        "remind": groups.reminder(place, g)}), g)


def _count_days(place, request, group=None):
    """The counts of one group, one entry per day, newest first."""
    days = {}
    for s in svc.load(place, svc.stock_items(group, include_inactive=True)).values():
        for c in s.counts.values():
            days.setdefault(c.day, []).append({"count": c, "item": s.item, "qty": svc.qty_of(c), "open": svc.open_fields(c),
                                               "diff": svc.diff_view(s, c)})
    out = [{"day": d, "rows": r, "short": sum(1 for x in r if x["diff"].get("word") == "کسری"),
            "over": sum(1 for x in r if x["diff"].get("word") == "اضافه")} for d, r in sorted(days.items(), reverse=True)]
    show_all = request.GET.get("all") == "1"
    return {"rows": out if show_all else out[:5], "more": not show_all and len(out) > 5}


# ------------------------------------------------------------------ waste

class WasteForm(forms.Form):
    item = forms.ModelChoiceField(label="کالا", queryset=None, empty_label="انتخاب کنید")
    qty = QtyField(label="مقدار (کیلو، یا عدد برای کالای عددی)", required=True)
    reason = forms.CharField(label="علت", max_length=300, widget=forms.TextInput(attrs={"autocomplete": "off"}))
    day = JalaliDateField(label="تاریخ")
    client_token = forms.CharField(widget=forms.HiddenInput, max_length=64, required=False)

    def __init__(self, data=None, *args, keep=None, group=None, **kwargs):
        if data is not None:              # T-099 (owner): the reason and the day with one tap (chips), typed = wins
            data = data.copy()
            if not (data.get("reason") or "").strip() and data.get("reason_pick"):
                data["reason"] = data["reason_pick"]
            pick = data.get("day_pick")
            if pick in ("today", "yesterday"):
                data["day"] = jalali.format_input(timezone.localdate() - timezone.timedelta(days=1 if pick == "yesterday" else 0))
        super().__init__(data, *args, **kwargs)
        qs = svc.stock_items(group)                    # T-093g: the items of the chosen group
        if keep is not None:
            qs = (Item.objects.filter(pk=keep.pk) | qs).order_by("sort_order", "id")
        self.fields["item"].queryset = qs
        self.fields["item"].label_from_instance = lambda i: f"{i.name} ({i.get_unit_display()})"
        if group is not None:                          # T-095 part E: «+ تعریف جدید» opens on this group
            self.fields["item"].widget.attrs.update({"data-quick": "1", "data-quick-group": getattr(group, "code", group)})


def _save_waste(request, place, form, waste=None):
    d = form.cleaned_data
    try:
        key = lambda w: {"qty": (w.item_id, w.qty), "day": w.day}                             # noqa: E731
        old = key(waste) if waste is not None else None
        repeat = waste is None and bool(d.get("client_token")) and StockWaste.objects.filter(
            client_token=d["client_token"]).exists()
        with transaction.atomic():                                                           # T-107d (D-129)
            w = svc.save_waste(request, place, waste=waste, item=d["item"], day=d["day"], qty=d["qty"], reason=d["reason"],
                               client_token=d.get("client_token"))
            warns = prechecks.waste(request.user, w)
            prewarn.saved(request, w, prewarn.changed(old, key(w), warns) if old else warns, place, repeat=repeat)
        return w
    except BusinessError as e:
        form.add_error(None, str(e))
        return None


REASONS = ("خراب شد", "افتاد", "برگشت مشتری", "تاریخ گذشت", "سوخت")      # T-099: one tap (typed text still allowed)


class BackWasteForm(forms.Form):
    """T-095 part D: a branch's «پشت‌چرخی» — only kg, on the day it is thrown away."""
    day = JalaliDateField(label="تاریخ")
    kg = QtyField(label="کیلو", required=True)
    client_token = forms.CharField(widget=forms.HiddenInput, required=False)


def back_waste(request, place, ctx):
    """T-095 (owner) part D: «پشت‌چرخی» of a branch. The manager enters kg only; nothing about where it is deducted."""
    from . import swap
    from .models_swap import BackWaste
    enter = svc.can_write(request.user, place)
    form = BackWasteForm(request.POST if request.method == "POST" and request.POST.get("act") == "back" else None,
                         initial={"day": timezone.localdate(), "client_token": uuid.uuid4().hex})
    if request.method == "POST" and enter:
        act = request.POST.get("act")
        try:
            if act == "back" and form.is_valid():
                token = form.cleaned_data.get("client_token") or None
                repeat = bool(token) and BackWaste.objects.filter(client_token=token).exists()
                with transaction.atomic():                                                   # T-107d (D-129)
                    w = swap.save_back_waste(request, place, day=form.cleaned_data["day"], kg=form.cleaned_data["kg"],
                                             client_token=token)
                    prewarn.saved(request, w, prechecks.back_waste(w), place, repeat=repeat)
                messages.success(request, "پشت‌چرخی ثبت شد.")
                return redirect(f"{request.path}?kind=back")
            if act in ("void", "restore"):
                w = get_object_or_404(BackWaste, pk=request.POST.get("pk") or 0, location=place)
                if act == "void":
                    swap.void_back_waste(request, w, request.POST.get("reason"))
                else:
                    swap.restore_back_waste(request, w)
                messages.success(request, "انجام شد.")
                return redirect(f"{request.path}?kind=back")
        except BusinessError as e:
            form.add_error(None, str(e))
    qs = BackWaste.objects.filter(location=place).select_related("created_by")
    if not request.user.is_owner:
        qs = qs.filter(is_void=False)
    rows = list(qs[:RECENT * 2])
    for w in rows:
        w.text = svc.amount_text(w.kg, False)
        w.can_void = not w.is_void and (request.user.is_owner or w.created_by_id == request.user.pk) and enter
    return render(request, "warehouse/central_waste.html", {**ctx, "enter": enter, "kind": "back", "back_form": form,
                                                           "back_rows": rows, "rows": [], "has_back": True})


def waste(request, place, ctx):
    ctx = dict(ctx)
    has_back = not svc.access.is_central(place)          # T-095 part D: «پشت‌چرخی» at a branch
    if has_back and (request.POST.get("kind") if request.method == "POST" else request.GET.get("kind")) == "back":
        return back_waste(request, place, ctx)
    ctx["has_back"] = has_back
    g = _pick(request, ctx, groups.stock_groups())
    if g is None:                       # T-093g: choose the group first
        return render(request, "warehouse/central_waste.html", {**ctx, "enter": False, "rows": [], "more": False})
    enter = svc.can_write(request.user, place)
    # T-094 (owner) part E: at Central ONE choice — «ضایعات جزئی» (stock only) or «برگشت به تأمین‌کننده» (stock AND the
    # supplier's account: the T-088 / T-093b «مرجوعی بار», the same form and save as «خرید مرکزی»)
    can_return = enter and svc.access.is_central(place) and (request.user.is_owner or request.user.is_central_manager)
    kind = (request.POST.get("kind") if request.method == "POST" else request.GET.get("kind")) or "waste"
    kind = kind if can_return and kind == "return" else "waste"
    ret_form = None
    if can_return and kind == "return" and request.method != "POST":
        return redirect("office:purchase_return")          # T-099 (owner): «برگشت به تأمین‌کننده» = ONE page
    if can_return and kind == "return":
        from apps.central.office_views import _return_form, _return_save
        from apps.parties import services as parties
        ret_form = _return_form(request, parties, request.POST if request.method == "POST" else None)
        ret_form.fields["stock_item"].queryset = svc.stock_items(g)
        ret_form.fields["stock_item"].required = True
        ret_form.fields["weight_kg"].required = True
        if request.method == "POST" and ret_form.is_valid():
            e = _return_save(request, ret_form)
            if e is not None:
                messages.success(request, f"برگشت «{e.stock_item.name}» به «{e.account.counterparty.name}» ثبت شد: از موجودی "
                                          f"و از بدهی مرکزی به او کم شد (پرداخت نیست).")
                return redirect(f"{request.path}?g={g.code}")
    form = WasteForm(request.POST if request.method == "POST" and kind == "waste" else None, group=g,
                     initial={"day": timezone.localdate(), "client_token": uuid.uuid4().hex})
    if request.method == "POST" and kind == "waste" and form.is_valid():
        w = _save_waste(request, place, form)
        if w is not None:
            messages.success(request, waste_message(place, w))
            return redirect(f"{request.path}?g={g.code}")
    qs = StockWaste.objects.filter(location=place, is_void=False, item__group=g).select_related("item", "created_by")
    show_all = request.GET.get("all") == "1"
    rows = list(qs if show_all else qs[:RECENT + 1])
    more, rows = not show_all and len(rows) > RECENT, rows if show_all else rows[:RECENT]
    for w in rows:
        w.text = svc.amount_text(w.qty, w.unit == Item.Unit.PIECE)
        w.editable = svc.can_write(request.user, place, w)
    return _done(request, render(request, "warehouse/central_waste.html",
                                 {**ctx, "enter": enter, "form": form, "rows": rows, "more": more,
                                  "can_return": can_return, "kind": kind, "ret_form": ret_form, "reasons": REASONS,
                                  "picked": form["item"].value() if form.is_bound else "",
                                  "reason_pick": request.POST.get("reason_pick", "") if request.method == "POST" else "",
                                  "day_pick": request.POST.get("day_pick", "today") if request.method == "POST" else "today"}), g)


def waste_message(place, w):
    """T-099 (owner): the message after saving a waste — «از موجودی کم شد» only when it really lowers the stock; a waste
    of a counted day (or before it) is already inside that count (a count = the stock at the end of its day)."""
    text = f"ضایعات «{w.item.name}» {svc.amount_text(w.qty, w.item.is_piece)} ثبت شد"
    c = svc.inside_count(place, w.item, w.day)
    if c is not None:
        return (f"{text}. شمارش {jalali.format_date(c.day)} آن را از قبل در بر دارد (موجودی پایان همان روز)، پس "
                f"موجودی دوباره کم نشد.")
    return f"{text} و از موجودی کم شد."


def waste_edit(request, place, pk, ctx):
    w = get_object_or_404(StockWaste.objects.select_related("item", "created_by"), pk=pk, location=place, is_void=False)
    if not svc.can_write(request.user, place, w):
        raise Http404
    form = WasteForm(request.POST or None, keep=w.item, group=w.item.group,
                     initial={"item": w.item_id, "qty": w.qty, "reason": w.reason, "day": w.day})
    if request.method == "POST" and form.is_valid() and _save_waste(request, place, form, w) is not None:
        messages.success(request, "ضایعات اصلاح شد؛ موجودی هم با آن درست شد.")
        return redirect("warehouse:waste", code=place.code)
    return render(request, "warehouse/central_waste_edit.html", {
        **ctx, "form": form, "w": w, "log": _log(request, "StockWaste", w.pk), "back": reverse("warehouse:waste", args=[place.code])})


def _log(request, model, pk):
    """The edit log of a record: the owner only (hidden from everyone else)."""
    if not request.user.is_owner:
        return None
    return AuditLog.objects.filter(object_type=model, object_id=str(pk)).select_related("actor").order_by("-id")


# ------------------------------------------------------------------ owner: «شروع از این موجودی»

def start(request, place, key, ctx):
    """One item (`key`) or the whole place: the day, the stock at its end, old and new stock, confirm; undo."""
    from apps.owner.restart_views import UndoForm
    ctx = dict(ctx)
    item = get_object_or_404(Item, key=key) if key else None
    g = item.group if item is not None else _pick(request, ctx, groups.stock_groups())
    if g is None:                       # T-093g: the whole place = the whole of ONE group
        return render(request, "warehouse/central_start.html", {**ctx, "rows": [], "choose": True,
                                                                "back": reverse("warehouse:stock", args=[place.code])})
    action = request.POST.get("action", "")
    day = _day(request)
    filled = request.POST if action in ("preview", "confirm", "edit") else None
    rows = [r for r in sheet(place, day, post=filled, with_count=False, group=g) if item is None or r["item"] == item]
    if item is not None and not rows:
        raise Http404                       # a deactivated item is not started any more
    undo = UndoForm(request.POST if action == "undo" else None)
    current = svc.current_start(place, item) if item else None
    starts = ([current] if svc.can_undo(current) else []) if item else svc.last_batch(place, g)
    error, preview = None, None
    if request.method == "POST":
        try:
            if action in ("preview", "confirm"):
                _posted_day(request)
                typed = parse_typed(request.POST, rows)
                if request.POST.get("zero") == "1":
                    typed = {i: svc.Typed([(s, n or 0) for s, n in t.packs], t.partial or svc.ZERO) for i, t in typed.items()}
                if action == "confirm":
                    done = svc.start_from(request, place, day, typed, note=request.POST.get("note", ""))
                    messages.success(request, f"{jalali.to_fa_digits(len(done))} کالا از این موجودی شروع شد؛ سوابق قبلی دست نخورد "
                                              "و قابل برگشت است.")
                    return redirect(request.get_full_path())
                preview = svc.start_preview(request, place, day, typed)
            elif action == "undo" and undo.is_valid():
                n = svc.undo_start(request, place, starts, reason=undo.cleaned_data["reason"], confirm=undo.cleaned_data["confirm"])
                messages.success(request, f"شروع {jalali.to_fa_digits(n)} کالا برگشت داده شد.")
                return redirect(request.get_full_path())
        except BusinessError as e:
            if action == "undo":
                undo.add_error(None, str(e))
            else:
                error = str(e)
    hidden = [(k, v) for k, v in request.POST.items() if k not in ("csrfmiddlewaretoken", "action")] if preview else []
    return _done(request, render(request, "warehouse/central_start.html", {
        **ctx, "item": item, "rows": rows, "day": day, "is_today": day == timezone.localdate(),
        "error": error, "preview": preview, "hidden": hidden, "undo": undo,
        "undo_items": [s.item for s in starts], "zero": request.POST.get("zero") == "1", "note": request.POST.get("note", ""),
        "log": AuditLog.objects.filter(action__in=("stock.start", "stock.start_undo"), location=place)
        .select_related("actor").order_by("-id")[:10],
        "back": reverse("warehouse:stock_item", args=[place.code, item.key]) if item else reverse("warehouse:stock", args=[place.code])}),
        g if item is None else None)
