"""T-093c part D: the pages of the sales files. Rules: salesfiles.services (upload) and salesfiles.analysis (numbers)."""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import branch_access
from apps.branch.forms import VoidForm
from apps.branch.services import BusinessError
from apps.core import jalali
from apps.files.views import serve_file
from . import analysis, sepidz, services
from .models import Kind, SalesFile

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _files_url(loc):
    return reverse("sales:files", args=[loc.code])


def _need_upload(request):
    if not services.can_upload(request.user, request.location):
        raise Http404


@branch_access()
def files(request):
    """«فایل فروش»: choose files; the missing nights; the saved files of THIS branch."""
    loc, may = request.location, services.can_upload(request.user, request.location)
    errors = []
    if request.method == "POST":
        _need_upload(request)
        services.drop_old_drafts()
        chosen = request.FILES.getlist("files")
        if not chosen:
            errors.append("فایلی انتخاب نشده است.")
        elif len(chosen) > services.MAX_FILES:
            errors.append(f"هر بار حداکثر {jalali.to_fa_digits(services.MAX_FILES)} فایل بفرستید.")
        else:
            for f in chosen:
                try:
                    services.add_draft(request, location=loc, f=f)
                except BusinessError as e:
                    errors.append(f"{f.name}: {e}")
            if services.drafts(request.user, loc).exists():
                for e in errors:
                    messages.error(request, e)
                return redirect("sales:check", location_code=loc.code)
    page = Paginator(SalesFile.objects.filter(location=loc, is_live=True), 31).get_page(request.GET.get("page"))
    for s in page:
        s.label = sepidz.period_label(s.kind, s.period_start)
    return render(request, "salesfiles/files.html", {
        "may_upload": may, "errors": errors, "page": page, "missing": services.missing_nights(loc),
        "waiting": services.drafts(request.user, loc).count() if may else 0})


@branch_access()
def check(request):
    """The short check of every read file and its date: suggested from the file name, confirmed by the person."""
    _need_upload(request)
    loc = request.location
    waiting = list(services.drafts(request.user, loc))
    error = ""
    if request.method == "POST":
        choices = []
        try:
            for d in waiting:
                if f"kind-{d.pk}" not in request.POST:             # not on the page the person confirmed: stays waiting
                    continue
                raw = request.POST.get(f"day-{d.pk}", "").strip()
                try:
                    day = jalali.parse(raw) if raw else None
                except ValueError as e:
                    raise BusinessError(f"{d.original_name}: {e}") from e
                kind = request.POST[f"kind-{d.pk}"]
                choices.append((d.pk, kind, day))
                old = services.existing_for(loc, kind, day)
                if old and str(old.pk) != request.POST.get(f"seen-{d.pk}", ""):      # a replacement is never a surprise
                    raise BusinessError(f"برای «{sepidz.period_label(old.kind, old.period_start)}» قبلاً فایل ثبت شده است. "
                                        "اگر تاریخ درست است دوباره «ثبت» را بزنید تا جایگزین شود.")
            saved = services.confirm(request, location=loc, choices=choices)
        except BusinessError as e:
            error = str(e)
        else:
            messages.success(request, f"{jalali.to_fa_digits(len(saved))} فایل فروش ثبت شد.")
            return redirect(_files_url(loc))
    if not waiting:
        return redirect(_files_url(loc))
    all_branches = services.branches()
    for d in waiting:
        kind, start = sepidz.guess_period(d.original_name)
        named = sepidz.branch_in_name(d.original_name, all_branches)
        d.other_branch = named if named and named.pk != loc.pk else None
        d.kind_value = request.POST.get(f"kind-{d.pk}") or kind or Kind.DAY
        d.day_value = request.POST.get(f"day-{d.pk}") or (jalali.format_input(start) if start else "")
        try:
            shown = jalali.parse(d.day_value) if d.day_value else None
        except ValueError:
            shown = None
        d.old = services.existing_for(loc, d.kind_value, shown)
        d.old_label = sepidz.period_label(d.old.kind, d.old.period_start) if d.old else ""
        d.loses = services.loses_invoices(d.old, d.layout)
        same, d.twin = services.same_file(d, d.old)
        d.same_label = sepidz.period_label(same.kind, same.period_start) if same else ""
    return render(request, "salesfiles/check.html", {"waiting": waiting, "error": error, "kinds": Kind.choices,
                                                     "back_url": _files_url(loc)})


@branch_access()
@require_POST
def drop(request, pk):
    _need_upload(request)
    services.drop_draft(get_object_or_404(services.drafts(request.user, request.location), pk=pk))
    return redirect("sales:check", location_code=request.location.code)


def _file_or_404(request, pk):
    return get_object_or_404(SalesFile, pk=pk, location=request.location)


@branch_access()
def detail(request, pk):
    s = _file_or_404(request, pk)
    s.label = sepidz.period_label(s.kind, s.period_start)
    return render(request, "salesfiles/detail.html", {
        "s": s, "may_upload": services.can_upload(request.user, s.location) and s.is_live, "back_url": _files_url(s.location),
        "free_count": s.rows.filter(is_free=True).count()})


@branch_access()
def download(request, pk):
    s = _file_or_404(request, pk)
    s.content_type = XLSX_TYPE
    return serve_file(request, s)


@branch_access()
def void(request, pk):
    _need_upload(request)
    s = _file_or_404(request, pk)
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.void(request, s, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "فایل فروش باطل شد.")
        return redirect(_files_url(s.location))
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال فایل فروش", "what": sepidz.period_label(s.kind, s.period_start),
        "back_url": reverse("sales:detail", args=[s.location.code, s.pk])})


@login_required
def analysis_page(request):
    """«تحلیل فروش»: owner and partners only; everyone else 404."""
    if not services.can_analyse(request.user):
        raise Http404
    locs, today = services.branches(), timezone.localdate()
    period = request.GET.get("period")
    if period not in dict(analysis.PERIODS):
        period = analysis.DAY
    try:
        day = min(jalali.parse(request.GET.get("date", "")), today)
    except ValueError:
        day = analysis.latest_night(locs, today)
    data = analysis.build(locs, period, day, today)
    first, last = data["first"], data["last"]
    label = {analysis.DAY: jalali.format_date(first, with_weekday=True),
             analysis.WEEK: f"{jalali.format_date(first)} تا {jalali.format_date(last)}",
             analysis.MONTH: sepidz.period_label(Kind.MONTH, first)}[period]
    return render(request, "salesfiles/analysis.html", {
        **data, "period": period, "periods": analysis.PERIODS, "day": day, "label": label,
        "prev": first - timedelta(days=1), "next": last + timedelta(days=1) if last < today else None})
