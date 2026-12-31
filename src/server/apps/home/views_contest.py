"""T-085 (owner, D-100): the owner's «مسابقه» page — earlier months' sales, a new period, «اعلام نتیجه». Owner only
(server-side). Display data; nothing here touches a balance, card, cash or debt."""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import owner_required
from apps.branch.services import BusinessError
from apps.core import prewarn
from apps.core.models import AuditLog
from apps.core.money import parse_amount

from . import contest as C
from .models import ContestAnnouncement, ContestPeriod


def _month_choices(today, back=15, ahead=1):
    cur = C.month_of(today)
    return [(f"{m[0]}-{m[1]}", C.month_label(*m)) for m in
            reversed(C.months_between(C.shift_month(*cur, -back), C.shift_month(*cur, ahead)))]


def _parse_month(raw):
    try:
        y, m = (int(x) for x in (raw or "").split("-"))
    except ValueError:
        raise BusinessError("ماه نامعتبر است.")
    if not (1 <= m <= 12 and 1300 < y < 1600):
        raise BusinessError("ماه نامعتبر است.")
    return y, m


@owner_required
def contest_page(request):
    today = timezone.localdate()
    period = C.open_period()
    locs = C.contest_locations()
    cur = C.month_of(today)
    ctx = {"period": period, "locations": locs, "month_choices": _month_choices(today),
           "default_first": "%d-%d" % C.shift_month(*cur, -3), "default_start": "%d-%d" % cur,
           "periods": ContestPeriod.objects.select_related("created_by")[:20],
           "log": AuditLog.objects.filter(action__startswith="contest.").select_related("actor")[:40]}
    if period is not None:
        ctx["period_first"] = C.month_label(period.first_jy, period.first_jm)
        ctx["period_start"] = C.month_label(period.start_jy, period.start_jm)
        entered = C.entered_sales(period)
        base = C.months_between((period.first_jy, period.first_jm), C.shift_month(*cur, -1))
        first = C.month_bounds(*base[0])[0] if base else today
        dailies = C.load_dailies(period, locs, first, today)
        ctx["grid"] = [{"label": C.month_label(*m), "key": "%d-%d" % m, "days": C.month_days(*m),
                        "cells": [{"loc": loc, "value": entered.get((loc.pk, *m)),
                                   "app": C.base_month(*m, None, dailies[loc.pk])} for loc in locs]}
                       for m in base]
        results = []
        for m in C.finished_months(period, today):
            rows = C.ranked(C.standings_for(period, locs, *m, None, dailies, entered, final=True))
            results.append({"label": C.month_label(*m), "key": "%d-%d" % m, "rows": rows,
                            "ann": C.announcement(period, *m), "ready": C.can_announce(rows)})
        ctx["results"] = list(reversed(results))
    return render(request, "home/contest.html", ctx)


@owner_required
@require_POST
@transaction.atomic
def contest_sales(request):
    period = C.open_period()
    if period is None:
        return redirect("home:contest")
    changed, errors, warns = 0, [], []
    entered = C.entered_sales(period)
    for loc in C.contest_locations():
        for key, raw in request.POST.items():
            prefix = f"s-{loc.pk}-"
            if not key.startswith(prefix) or not raw.strip():
                continue
            try:
                jy, jm = _parse_month(key[len(prefix):])
                amount = parse_amount(raw)
                old = entered.get((loc.pk, jy, jm))
                if old != amount:
                    C.set_month_sales(request, period, loc, jy, jm, amount)
                    changed += 1
                    known = [v for (pk, *_), v in sorted(entered.items()) if pk == loc.pk]
                    warns.append(prewarn.far_from_one(amount, old or (known[-1] if known else None), field=key,
                                                      what=f"فروش {C.month_label(jy, jm)} شعبه {loc.name}"))
            except (ValueError, BusinessError) as e:
                errors.append(f"شعبه {loc.name}: {e}")
    prewarn.saved(request, period, warns)                            # T-107d (D-129): inside the transaction of this view
    for e in errors:
        messages.error(request, e)
    if changed:
        messages.success(request, f"{changed} عدد ذخیره شد (عدد قبلی در سابقه می‌ماند).")
    elif not errors:
        messages.info(request, "عددی تغییر نکرد.")
    return redirect("home:contest")


@owner_required
@require_POST
def contest_period(request):
    if request.POST.get("confirm") != "yes":
        messages.error(request, "برای شروع دوره‌ی جدید، تیک تأیید را بزنید.")
        return redirect("home:contest")
    try:
        C.start_period(request, _parse_month(request.POST.get("first")), _parse_month(request.POST.get("start")))
        messages.success(request, "دوره‌ی جدید مسابقه شروع شد؛ دوره‌ی قبلی با همه‌ی عددهایش در سابقه ماند.")
    except BusinessError as e:
        messages.error(request, str(e))
    return redirect("home:contest")


@owner_required
@require_POST
def contest_announce(request):
    period = C.open_period()
    if period is None:
        return redirect("home:contest")
    if request.POST.get("confirm") != "yes":
        messages.error(request, "برای اعلام نتیجه، تیک تأیید را بزنید.")
        return redirect("home:contest")
    try:
        ann = C.announce(request, period, *_parse_month(request.POST.get("month")))
        messages.success(request, f"نتیجه‌ی {C.month_label(ann.jy, ann.jm)} اعلام شد و برای همه نمایش داده می‌شود.")
    except BusinessError as e:
        messages.error(request, str(e))
    return redirect("home:contest")


@owner_required
@require_POST
def contest_announce_void(request, pk):
    ann = get_object_or_404(ContestAnnouncement, pk=pk)
    try:
        C.void_announcement(request, ann, request.POST.get("reason"))
        messages.success(request, "اعلام نتیجه لغو شد (در سابقه می‌ماند).")
    except BusinessError as e:
        messages.error(request, str(e))
    return redirect("home:contest")
