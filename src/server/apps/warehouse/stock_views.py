"""T-093b (owner, D-112): the LIVE warehouse pages of CENTRAL — stock, one item, count, waste, the owner's «شروع از این
موجودی» — and the owner's summary. views.py sends central here; a branch keeps the T-091 preview. Rules: warehouse.stock
(the one place); access: warehouse.access through views.warehouse_view."""
import uuid

from django import forms
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import jalali
from apps.core.fields import JalaliDateField
from apps.core.models import AuditLog
from . import pricing, stock as svc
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
        except pricing.LineError as e:
            raise BusinessError(f"«{it.name}»: {e}")
        out[it] = t
    return out


def _num(x):
    return "" if x is None else format(x.normalize(), "f")


def sheet(place, day, *, post=None, with_count=True):
    """The rows of the count / start form: every active item with its pack sizes, the computed stock and what was typed."""
    items = list(svc.cold_items())
    out = []
    for s in svc.load(place, items, day).values():
        cur = s.counts.get(day) if with_count else None
        sizes = svc.sizes_for(s, day)
        st = s.expected(day) if with_count else s.state(day)
        packs = {svc._size(x): n for x, n in cur.packs} if cur else {}
        fields = []
        for n, size in enumerate(sizes):
            typed = packs.get(size)
            fields.append({"name": f"p-{s.item.pk}-{n}", "sname": f"s-{s.item.pk}-{n}", "size": size, "plain": _num(size),
                           "value": (post.get(f"p-{s.item.pk}-{n}", "") if post is not None else
                                     "" if typed is None else typed)})
        out.append({"item": s.item, "s": s, "sizes": sizes, "fields": fields, "state": st, "count": cur,
                    "computed": _num(st.total) if st.known and not (with_count and s.in_old_records(day)) else "",
                    "partial": post.get(f"q-{s.item.pk}", "") if post is not None else _num(cur.partial if cur else None),
                    "diff": None if not cur else {"note": OPEN_TEXT} if svc.open_fields(cur) else svc.diff_view(s, cur),
                    "typed": svc.qty_of(cur) if cur else None,
                    "inside_start": with_count and s.in_old_records(day)})
    return out


# ------------------------------------------------------------------ stock

def stock(request, place, ctx):
    rows = svc.overview(place)
    return render(request, "warehouse/central_stock.html", {**ctx, "rows": rows, "remind": svc.count_reminder(place)})


def stock_item(request, place, key, ctx):
    item = get_object_or_404(Item, key=key, group=Item.Group.COLD)
    s = svc.load(place, [item])[item.pk]
    rows = svc.history(s, request.user)
    show_all = request.GET.get("all") == "1"
    return render(request, "warehouse/central_item.html", {
        **ctx, "item": item, "item_name": item.name, "s": s, "state": s.state(timezone.localdate()), "transit": s.transit,
        "rows": rows if show_all else rows[:RECENT], "more": not show_all and len(rows) > RECENT})


# ------------------------------------------------------------------ count

def count(request, place, ctx):
    day = _day(request)
    user = request.user
    enter = svc.can_write(user, place)
    error = None
    if request.method == "POST":
        rows = sheet(place, day, post=request.POST)
        try:
            _posted_day(request)
            typed = parse_typed(request.POST, rows)
            # a count the owner recorded is shown read only to the central manager: never taken from the form
            typed = {i: t for i, t in typed.items()
                     if not (r := next(x for x in rows if x["item"] == i))["count"] or svc.can_write(user, place, r["count"])}
            done = svc.save_counts(request, place, day, typed)
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, f"شمارش {jalali.format_date(day)} ثبت شد ({jalali.to_fa_digits(len(done))} کالا)."
                             if done else "چیزی تغییر نکرده بود.")
            half = [c.item.name for c in done if svc.open_fields(c)]
            if half:
                messages.warning(request, f"ناقص: {'، '.join(half)}. یک خانه خالی مانده است؛ تا پر شدن آن در موجودی حساب نمی‌شود "
                                          "(نداریم = ۰).")
            return redirect(f"{request.path}?date={jalali.format_input(day)}")
    else:
        rows = sheet(place, day)
    for r in rows:
        r["locked"] = not enter or (r["count"] is not None and not svc.can_write(user, place, r["count"]))
    return render(request, "warehouse/central_count.html", {
        **ctx, "enter": enter, "rows": rows, "day": day, "is_today": day == timezone.localdate(), "error": error,
        "any_open": any(not r["locked"] for r in rows), "days": _count_days(place, request), "remind": svc.count_reminder(place)})


def _count_days(place, request):
    """The counts, one entry per day, newest first."""
    days = {}
    for s in svc.load(place, svc.cold_items(include_inactive=True)).values():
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

    def __init__(self, *args, keep=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = svc.cold_items()
        if keep is not None:
            qs = (Item.objects.filter(pk=keep.pk) | Item.objects.filter(group=Item.Group.COLD, is_active=True)).order_by(
                "sort_order", "id")
        self.fields["item"].queryset = qs
        self.fields["item"].label_from_instance = lambda i: f"{i.name} ({i.get_unit_display()})"


def _save_waste(request, place, form, waste=None):
    d = form.cleaned_data
    try:
        return svc.save_waste(request, place, waste=waste, item=d["item"], day=d["day"], qty=d["qty"], reason=d["reason"],
                              client_token=d.get("client_token"))
    except BusinessError as e:
        form.add_error(None, str(e))
        return None


def waste(request, place, ctx):
    enter = svc.can_write(request.user, place)
    form = WasteForm(request.POST or None, initial={"day": timezone.localdate(), "client_token": uuid.uuid4().hex})
    if request.method == "POST" and form.is_valid():
        w = _save_waste(request, place, form)
        if w is not None:
            messages.success(request, f"ضایعات «{w.item.name}» {svc.amount_text(w.qty, w.item.is_piece)} ثبت شد و از موجودی کم شد.")
            return redirect(request.path)
    qs = StockWaste.objects.filter(location=place, is_void=False).select_related("item", "created_by")
    show_all = request.GET.get("all") == "1"
    rows = list(qs if show_all else qs[:RECENT + 1])
    more, rows = not show_all and len(rows) > RECENT, rows if show_all else rows[:RECENT]
    for w in rows:
        w.text = svc.amount_text(w.qty, w.unit == Item.Unit.PIECE)
        w.editable = svc.can_write(request.user, place, w)
    return render(request, "warehouse/central_waste.html", {**ctx, "enter": enter, "form": form, "rows": rows, "more": more})


def waste_edit(request, place, pk, ctx):
    w = get_object_or_404(StockWaste.objects.select_related("item", "created_by"), pk=pk, location=place, is_void=False)
    if not svc.can_write(request.user, place, w):
        raise Http404
    form = WasteForm(request.POST or None, keep=w.item, initial={"item": w.item_id, "qty": w.qty, "reason": w.reason, "day": w.day})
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
    item = get_object_or_404(Item, key=key, group=Item.Group.COLD) if key else None
    action = request.POST.get("action", "")
    day = _day(request)
    filled = request.POST if action in ("preview", "confirm", "edit") else None
    rows = [r for r in sheet(place, day, post=filled, with_count=False) if item is None or r["item"] == item]
    if item is not None and not rows:
        raise Http404                       # a deactivated item is not started any more
    undo = UndoForm(request.POST if action == "undo" else None)
    current = svc.current_start(place, item) if item else None
    starts = ([current] if svc.can_undo(current) else []) if item else svc.last_batch(place)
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
                    return redirect(request.path)
                preview = svc.start_preview(request, place, day, typed)
            elif action == "undo" and undo.is_valid():
                n = svc.undo_start(request, place, starts, reason=undo.cleaned_data["reason"], confirm=undo.cleaned_data["confirm"])
                messages.success(request, f"شروع {jalali.to_fa_digits(n)} کالا برگشت داده شد.")
                return redirect(request.path)
        except BusinessError as e:
            if action == "undo":
                undo.add_error(None, str(e))
            else:
                error = str(e)
    hidden = [(k, v) for k, v in request.POST.items() if k not in ("csrfmiddlewaretoken", "action")] if preview else []
    return render(request, "warehouse/central_start.html", {
        **ctx, "item": item, "rows": rows, "day": day, "is_today": day == timezone.localdate(),
        "error": error, "preview": preview, "hidden": hidden, "undo": undo,
        "undo_items": [s.item for s in starts], "zero": request.POST.get("zero") == "1", "note": request.POST.get("note", ""),
        "log": AuditLog.objects.filter(action__in=("stock.start", "stock.start_undo"), location=place)
        .select_related("actor").order_by("-id")[:10],
        "back": reverse("warehouse:stock_item", args=[place.code, item.key]) if item else reverse("warehouse:stock", args=[place.code])})
