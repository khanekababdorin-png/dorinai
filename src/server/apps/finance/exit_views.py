"""T-100 (owner): the pages «خروج کالا» and «سهم خروج‌ها». Every rule is in finance.goods / finance.shares and is
checked on the server; a page the user may not use is 404 (we do not confirm it exists)."""
import uuid
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.branch.services import BusinessError
from apps.core import jalali, once
from . import exitshare, goods, shares
from .forms import GoodsExitForm, ShareOpeningForm
from .models import GoodsExit, ShareGroup

RECENT = 60


class _Held(Exception):
    """T-104 part 3e: warnings not confirmed yet — nothing is saved, the form opens again with the window."""


def _day(request):
    raw = request.GET.get("date")
    if raw:
        try:
            return jalali.parse(raw)
        except ValueError:
            messages.error(request, "تاریخ نامعتبر بود؛ امروز نمایش داده می‌شود.")
    return timezone.localdate()


def _people(user):
    from apps.core.names import letter_name
    return [(c, f"{letter_name(c)} — از {'مرکزی' if p.kind == p.Kind.KITCHEN else 'شعبه ' + p.name}")
            for c, p in goods.choices_for(user)]


@login_required
def goods_page(request):
    """Record a goods exit (people this user may record) + the recent goods exits this user may see."""
    u = request.user
    people = _people(u)
    from apps.core.deleted import hide_deleted
    seen = hide_deleted(goods.visible(u, GoodsExit.objects.all()))       # the owner's «حذف» hides it (restorable)
    if not people and not seen.exists() and not (u.is_owner or u.is_partner):
        raise Http404
    day = _day(request)
    form = None
    prewarn_gate = None
    if people:
        form = GoodsExitForm(request.POST or None, people=people, items=goods.items(),
                             initial={"exit_date": day, "client_token": uuid.uuid4().hex,
                                      "title": people[0][0] if len(people) == 1 else None})
        if request.method == "POST" and form.is_valid():
            d = form.cleaned_data
            from apps.core import prewarn as pw
            # T-104 part 3e (D-123): warnings before saving, one window; the permission checks stay blocking first
            gate = pw.Gate(request, goods.prechecks(u, d["title"], d["item"], d["exit_date"], d["qty"])
                           if goods.can_record(u, d["title"], goods.place_for(d["title"])) else [],
                           {"t": d["title"], "i": getattr(d["item"], "pk", None), "d": d["exit_date"], "q": d["qty"]})
            try:
                if not gate.passed and once.find(GoodsExit, d["client_token"], u) is None:     # T-107a part 3
                    raise _Held
                from django.db import transaction
                with transaction.atomic():                               # finance review: save + its mark together
                    g = goods.save(request, letter=d["title"], item=d["item"], day=d["exit_date"], qty=d["qty"],
                                   note=d["note"], client_token=d["client_token"] or None)
                    if not once.is_repeat(g):
                        gate.record(request, g, g.location, texts=exitshare.real(u))
            except _Held:
                prewarn_gate = gate
            except BusinessError as e:
                if isinstance(e, once.FormUsed):
                    form.data = form.data.copy()
                    form.data["client_token"] = once.new()
                form.add_error(None, str(e))
            else:
                # T-104 (D-123): the real value only for the owner; everyone else ÷ the share
                if not goods.shows_value(u):          # T-104 part 3b: the central manager — never a value
                    shown = "از موجودی مرکزی کم شد"
                elif exitshare.real(u):
                    shown = f"{g.value:,} ریال" if g.priced else goods.NO_PRICE
                else:
                    ps = exitshare.Units().per_share(g.value, g.title) if g.priced else None
                    shown = goods.NO_PRICE if not g.priced else (f"{ps:,} ریال {exitshare.LABEL}" if ps is not None
                                                                 else "ثبت شد")
                messages.success(request, f"خروج کالا ثبت شد: {g.item.name} {g.qty_text} — " + shown
                                          + " (پول کارت و صندوق تغییری نکرد).")
                return redirect(f"{request.path}?date={jalali.format_input(g.exit_date)}")
    elif request.method == "POST":
        raise Http404
    rows = list(seen.select_related("item", "location", "created_by").order_by("-exit_date", "-id")[:RECENT])
    real, show_value = exitshare.real(u), goods.shows_value(u)
    units = None if real or not show_value else exitshare.Units()
    for g in rows:
        g.may_void = goods.can_void(u, g)
        g.value_known = g.value is not None
        if real:
            g.shown = g.value
        elif show_value:                      # T-104: never the real value / unit price in the page
            g.shown = units.per_share(g.value, g.title)
            g.value = g.unit_price = None
        else:                                 # T-104 part 3b: the central manager — who, goods, quantity, date only
            g.shown = g.value = g.unit_price = None
    return render(request, "finance/goods.html", {"form": form, "rows": rows, "day": day, "prewarn": prewarn_gate,
                                                  "per_share": show_value and not real, "show_value": show_value,
                                                  "show_price_missing": u.is_owner})


@require_POST
@login_required
def goods_void(request, pk):
    g = get_object_or_404(goods.visible(request.user, GoodsExit.objects.all()), pk=pk)
    try:
        goods.void(request, g, request.POST.get("reason", ""))
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "خروج کالا باطل شد؛ کالا به موجودی برگشت.")
    return redirect("exits:goods")


@login_required
def shares_page(request):
    """The share balance of exits, one window per group the user may see (others → 404)."""
    groups = shares.groups_for(request.user)
    if not groups:
        raise Http404
    day = _day(request)
    views = [shares.view(g, day) for g in groups]
    if request.user.is_owner:                 # T-102: owner only — exits before a mid-month start date (link to settings)
        for v in views:
            v.gap = shares.start_gap(v.group, v.opening) if v.opening else None
            # T-104 (D-123): owner only — on tap every withdrawal and goods exit of the month shown, newest first
            m_first = max(v.first, v.opening.start_date) if v.balanced else v.first
            for r in v.rows:
                r.records = shares.records(v.group, r.side, m_first, v.last)
    else:                                     # T-104: everyone else — this month ÷ the share; real figures never sent
        views = [shares.public_view(v) for v in views]
    first = views[0].first
    prev_day = first - timedelta(days=1)
    nxt = views[0].last + timedelta(days=1)
    return render(request, "finance/shares.html", {
        "views": views, "day": day, "first": first, "prev_day": prev_day,
        "next_day": nxt if nxt <= timezone.localdate() else None, "is_owner": request.user.is_owner,
        "central_goods_group": next((g for g in groups if g.location_id is None), None),
        "month_label": _month_label(first)})


def _owner_group(request, code):
    if not request.user.is_authenticated or not request.user.is_owner:
        raise Http404
    return get_object_or_404(ShareGroup, code=code)


@login_required
def share_settings(request, code):
    """OWNER ONLY: the group's weights and its opening (start date + what each side withdrew before it)."""
    group = _owner_group(request, code)
    sides = [(s, shares.side_label(s)) for s in group.sides.all()]
    op = shares.current_opening(group)
    # T-102: a group without an opening starts on the 1st of the current month (still editable)
    initial = {"start_date": op.start_date if op else jalali.month_start(timezone.localdate()),
               "note": op.note if op else ""}
    for s, _ in sides:
        initial[f"side_{s.pk}"] = op.amount_of(s) if op else None
    form = ShareOpeningForm(request.POST if request.POST.get("form") == "opening" else None, sides=sides,
                            initial=initial)
    if request.method == "POST":
        what = request.POST.get("form")
        try:
            if what == "weights":
                shares.set_weights(request, group, {s.pk: request.POST.get(f"w_{s.pk}") for s, _ in sides})
                messages.success(request, "سهم‌ها ذخیره شد.")
                return redirect("exits:share_settings", code=code)
            if what == "month_first":       # T-102: same amounts, start = the 1st of that month (new version)
                shares.start_from_month_first(request, group)
                messages.success(request, "شروع از اول ماه ذخیره شد (همان مبلغ‌ها). «برگشت شروع» آن را برمی‌گرداند.")
                return redirect("exits:share_settings", code=code)
            if what == "undo":
                shares.undo_opening(request, group)
                messages.success(request, "شروع قبلی برگشت.")
                return redirect("exits:share_settings", code=code)
            if what == "opening" and form.is_valid():
                shares.set_opening(request, group, start_date=form.cleaned_data["start_date"], amounts=form.amounts(),
                                   note=form.cleaned_data["note"])
                messages.success(request, "شروع حساب سهم ذخیره شد.")
                return redirect("exits:share_settings", code=code)
        except BusinessError as e:
            messages.error(request, str(e))
    from apps.core.models import AuditLog
    history = AuditLog.objects.filter(action__startswith="share.", summary__contains=group.name).order_by("-id")[:20]
    return render(request, "finance/share_settings.html", {"group": group, "sides": sides, "form": form, "opening": op,
                                                           "history": history, "gap": shares.start_gap(group, op) if op else None,
                                                           "preview": _preview_ctx(group, sides, _first_paint(request, op, sides))})


def _first_paint(request, op, sides):
    """The values the preview starts from: a refused POST's own values, else the saved opening, else nothing yet."""
    if request.method == "POST" and request.POST.get("form") == "opening":
        return request.POST
    if op is None:
        return None
    data = {"start_date": jalali.format_input(op.start_date)}
    for s, _ in sides:
        data[f"side_{s.pk}"] = str(op.amount_of(s))
    return data


def _preview_ctx(group, sides, data):
    """T-102: the live preview — THE SAME shares.view (through shares.preview) with the unsaved amounts. `data` = the
    form values (GET of the preview address, or the saved opening for the first paint); None = nothing to show yet.
    Never a guessed zero: an empty / invalid field is named."""
    if data is None:
        return {"missing": [], "empty": True}
    form = ShareOpeningForm(data, sides=sides)
    form.is_valid()
    missing = []
    if "start_date" in form.errors or not form.cleaned_data.get("start_date"):
        missing.append("تاریخ شروع")
    for s, label in sides:
        if f"side_{s.pk}" in form.errors or form.cleaned_data.get(f"side_{s.pk}") is None:
            missing.append(f"کل برداشت {label}")
    if missing:
        return {"missing": missing}
    v = shares.preview(group, form.cleaned_data["start_date"], form.amounts())
    return {"v": v, "missing": [], "month_label": _month_label(v.first)}


def _month_label(first):
    return f"{jalali.MONTHS[jalali.to_jalali(first)[1] - 1]} {jalali.to_fa_digits(jalali.to_jalali(first)[0])}"


@login_required
def share_preview(request, code):
    """T-102 (OWNER ONLY, 404 for others): the preview fragment for the opening form. GET, writes nothing."""
    group = _owner_group(request, code)
    sides = [(s, shares.side_label(s)) for s in group.sides.all()]
    data = {k: request.GET.get(k, "") for k in ["start_date"] + [f"side_{s.pk}" for s, _ in sides]}
    return render(request, "finance/_share_preview.html", {"group": group, "preview": _preview_ctx(group, sides, data)})
