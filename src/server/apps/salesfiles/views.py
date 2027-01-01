"""T-093c part D: the pages of the sales files. Rules: salesfiles.services (upload) and salesfiles.analysis (numbers)."""
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import branch_access, owner_required
from apps.branch.forms import VoidForm
from apps.branch.services import BusinessError
from apps.core import jalali
from apps.files.views import serve_file
from . import analysis, intake, sepidz, services
from .gaps import by_month as gap_months
from .models import Kind, SalesFile

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _files_url(loc):
    return reverse("sales:files", args=[loc.code])


def _boxed(request) -> bool:
    """Sent by static/js/app.js. Such an answer always carries the header X-Dorin-Box, so the page can tell it from a
    login page or an error page and never puts a whole page into the box (T-107c)."""
    return request.headers.get("X-Dorin-Box") == "1"


def _said_by_the_phone(request, loc):
    """T-107c: the phone could not read the chosen file (or it is over the limit), so nothing was sent: the page says so
    and tells the server for the owner's log. Returns the sentence, or "" when the post is an ordinary one."""
    code = request.POST.get("client_error", "")
    if code not in ("unreadable", "too_large"):
        return ""
    reason = str(intake.refuse(code))
    size = request.POST.get("file_size", "")
    services.log_refusal(request, location=loc, name=request.POST.get("file_name", ""), code=code, reason=reason,
                         size=int(size) if size.isascii() and size.isdigit() and len(size) < 16 else None)
    return reason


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
        chosen, said = request.FILES.getlist("files"), _said_by_the_phone(request, loc)
        if said:
            errors.append(said)
        elif not chosen:
            errors.append("فایلی انتخاب نشده است.")
        elif len(chosen) > services.MAX_FILES:
            errors.append(f"هر بار حداکثر {jalali.to_fa_digits(services.MAX_FILES)} فایل بفرستید.")
        else:
            res = services.upload(request, location=loc, files=chosen)      # T-105: the app finds the date itself
            errors = res.errors
            _upload_messages(request, res)
            new = [x.period_start for x in res.saved if x.counted and x.kind == Kind.DAY]
            if new and request.user.is_owner:                 # T-110 part D5: «دیدن تحلیل این شب», once
                request.session["sales_new_night"] = jalali.format_input(max(new))
            if not errors and not _boxed(request):
                return redirect(_files_url(loc))
        if _boxed(request):                       # T-107c: the page reloads itself; the sentences wait there
            for e in errors:
                messages.error(request, e)
            r = HttpResponse(status=204)
            r["X-Dorin-Box"] = "1"
            return r
    qs = SalesFile.objects.filter(location=loc, is_live=True).select_related("created_by")
    months = _months(qs)
    month = request.GET.get("m", "")
    if month in months:                                  # T-093f: filtered by Jalali month
        first = months[month]
        qs = qs.filter(period_start__gte=first, period_start__lt=jalali.month_start(first + timedelta(days=31)))
    else:
        month = ""
    page = Paginator(qs, 31).get_page(request.GET.get("page"))
    for s in page:
        s.label = sepidz.period_label(s.kind, s.period_start)
    return render(request, "salesfiles/files.html", {
        "may_upload": may, "errors": errors, "max_mb": settings.UPLOAD_MAX_MB, "max_files": services.MAX_FILES,
        "refusals": list(services.refusals(request.user)[:200]),
        "page": page, "missing": services.missing_nights(loc), "new_night": request.session.pop("sales_new_night", None),
        "months": [(k, sepidz.period_label(Kind.MONTH, v)) for k, v in months.items()], "month": month,
        "other_branches": [b for b in services.branches() if b.pk != loc.pk and request.user.can_view_location(b)]
        if not request.user.is_branch_manager else []})


def _months(qs):
    """T-093f: the Jalali months that have files, newest first: {"1405-10": first day}."""
    out = {}
    for d in qs.order_by("-period_start").values_list("period_start", flat=True).distinct():
        jy, jm, _ = jalali.to_jalali(d)
        out.setdefault(f"{jy:04d}-{jm:02d}", jalali.month_start(d))
    return out


def _upload_messages(request, res):
    """T-107c (owner, D-128): where every file went, said honestly; a file already there is said plainly.
    (Superseded 1405/10/10: «the manager sees only «ثبت شد»» — T-105.) Still no date question."""
    for s in res.saved:
        messages.success(request, services.placed_text(s))
    for name, old in res.duplicates:
        messages.info(request, f"«{name}»: {services.duplicate_text(old)}")


@branch_access()
def check(request):
    """T-105: the old date check page (the person chose the date) is gone — the app finds the date itself. Kept as an
    address so an old link still lands on «فایل فروش»; an upload left unconfirmed from before (never a record) is
    removed, the manager simply sends it again."""
    _need_upload(request)
    for d in services.drafts(request.user, request.location):
        services.drop_draft(d)
    return redirect(_files_url(request.location))


@branch_access()
@require_POST
def drop(request, pk):
    _need_upload(request)
    services.drop_draft(get_object_or_404(services.drafts(request.user, request.location), pk=pk))
    return redirect(_files_url(request.location))


# ------------------------------------------------------------------ T-093f: the box in «گزارش صندوق»

def can_see_box(user, loc) -> bool:
    """The box is shown to whoever may open this branch's sales files (owner, partners, the branch's own manager).
    The accountant and the central manager never see sales files (T-093c)."""
    return bool(user.is_owner or user.is_partner or (user.is_branch_manager and user.location_id == loc.pk))


def day_box(request, loc, day, *, error="", note="", other=None, **_old):
    """The context of salesfiles/_day_box.html for ONE day. A missing file never blocks anything. T-105: no date
    question and no warning for the manager — the app finds the date of an uploaded file itself."""
    from .gaps import night
    today = timezone.localdate()
    f = services.night_file(loc, day)
    return {"sfd": {
        "day": day, "file": f, "error": error, "note": note, "other": other, "max_mb": settings.UPLOAD_MAX_MB, "page_url": f"{reverse('branch:cash', args=[loc.code])}?date={jalali.format_input(day)}",
        "gap": night(loc, day) if f and services.can_upload(request.user, loc) else None,     # T-110 part B: neutral, one line
        "no_staff": services.no_staff_meal(f),        # T-094: a neutral reminder only
        "may_upload": services.can_upload(request.user, loc) and day <= today,
        "col": request.POST.get("show_col") or request.GET.get("col") or ""}}


def _cash_back(loc, day, col="", draft=None):
    url = f"{reverse('branch:cash', args=[loc.code])}?date={jalali.format_input(day)}"
    if col in ("1", "2", "3"):
        url += f"&col={col}"
    return url + "#sales-day"


def _box_reply(request, loc, day, **kw):
    """fetch → only the box (the page and every unsaved number on it stay); a plain form post → back to the same day."""
    if _boxed(request):
        r = render(request, "salesfiles/_day_box.html", day_box(request, loc, day, **kw))
        r["X-Dorin-Box"] = "1"
        return r
    if kw.get("error"):
        messages.error(request, kw["error"])
    elif kw.get("note"):
        messages.success(request, kw["note"])
    return redirect(_cash_back(loc, day, request.POST.get("show_col", "")))


def _posted_day(request, name="date"):
    try:
        return jalali.parse(request.POST.get(name, ""))
    except ValueError:
        return None


@branch_access()
@require_POST
def day_upload(request):
    """ONE file sent from the box of «گزارش صندوق». T-105 (D-121): the same upload as the page «فایل فروش» — the app
    finds the sales date itself (the open day of the page is not used as the date). T-107c (D-128): the answer says for
    which night it was saved, or that the owner confirms its date."""
    _need_upload(request)
    loc, day = request.location, _posted_day(request)
    if day is None:
        raise Http404
    services.drop_old_drafts()
    if said := _said_by_the_phone(request, loc):
        return _box_reply(request, loc, day, error=said)
    f = request.FILES.get("file")
    if f is None:
        return _box_reply(request, loc, day, error="فایلی انتخاب نشده است.")
    res = services.upload(request, location=loc, files=[f])
    if res.errors:
        return _box_reply(request, loc, day, error=res.errors[0].removeprefix(f"{f.name}: "))
    s = res.duplicates[0][1] if res.duplicates else res.saved[0]
    other = s if s is not None and s.counted and s.kind == Kind.DAY and s.period_start != day else None
    text = services.duplicate_text(s) if res.duplicates else services.placed_text(s)
    return _box_reply(request, loc, day, note=text, other=other)


@branch_access()
@require_POST
def day_decide(request, pk):
    """T-105: the old choice after the notes is gone (no question for the manager). An upload left from before is
    removed; the box comes back."""
    _need_upload(request)
    loc, day = request.location, _posted_day(request)
    if day is None:
        raise Http404
    services.drop_draft(get_object_or_404(services.drafts(request.user, loc), pk=pk))
    return _box_reply(request, loc, day)


@login_required
@require_POST
def owner_date(request, pk):
    """T-105: the owner confirms the suggested date of a file, or picks another day (one tap in «منتظر شما» or on the
    file page). Everyone else 404."""
    if not request.user.is_owner:
        raise Http404
    s = get_object_or_404(SalesFile, pk=pk)
    day = _posted_day(request)
    try:
        services.set_date(request, s, day)
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, f"تاریخ فایل فروش شعبه {s.location.name}: {jalali.format_date(day, with_weekday=True)}.")
    nxt = request.POST.get("next", "")
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else reverse("sales:detail", args=[s.location.code, s.pk]))


@login_required
@require_POST
def owner_restore(request, pk):
    if not request.user.is_owner:
        raise Http404
    s = get_object_or_404(SalesFile, pk=pk)
    try:
        services.restore(request, s)
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "فایل فروش برگردانده شد.")
    return redirect(reverse("sales:detail", args=[s.location.code, s.pk]))


def _file_or_404(request, pk):
    return get_object_or_404(SalesFile, pk=pk, location=request.location)


@branch_access()
def detail(request, pk):
    s = _file_or_404(request, pk)
    s.label = sepidz.period_label(s.kind, s.period_start)
    return render(request, "salesfiles/detail.html", {
        "s": s, "may_upload": services.can_upload(request.user, s.location) and s.is_live, "back_url": _files_url(s.location),
        "free_count": s.rows.filter(is_free=True).count(),
        "suggested": services.suggested_day(s) if request.user.is_owner else None,       # T-105: owner only
        "near_days": services.near_days(s) if request.user.is_owner else [],
        "may_restore": request.user.is_owner and not s.is_live and s.voided_at and not s.replaced_by_id})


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


def _analysis_ctx(request):
    """The period, date and branch of «تحلیل فروش» (owner and partners only; everyone else 404). Returns (report.Data, context)."""
    from . import report
    if not services.can_analyse(request.user):
        raise Http404
    every, today = list(services.branches()), timezone.localdate()
    code = request.GET.get("branch", "")
    locs = [b for b in every if b.code == code] or every
    code = code if len(locs) == 1 and locs[0].code == code else ""
    period = request.GET.get("period")
    if period not in dict(analysis.PERIODS):
        period = analysis.WEEK
    try:
        day = min(jalali.parse(request.GET.get("date", "")), today)
    except ValueError:
        day = analysis.latest_night(locs, today)
    d = report.Data(locs, period, day, today)
    first, last = d.first, d.last
    label = {analysis.DAY: jalali.format_date(first, with_weekday=True),
             analysis.WEEK: f"{jalali.format_date(first)} تا {jalali.format_date(last)}",
             analysis.MONTH: sepidz.period_label(Kind.MONTH, first)}[period]
    step = last + timedelta(days=7 if period == analysis.WEEK else 1)
    return d, {"period": period, "periods": analysis.PERIODS, "day": day, "label": label, "code": code, "all_branches": every,
               "qs": urlencode({"period": period, "date": jalali.format_input(day), "branch": code}), "here": request.path,
               "prev": first - timedelta(days=1), "next": min(step, today) if last < today else None}


@login_required
def analysis_page(request):
    """«تحلیل فروش»: the first sections; every other one is a closed row with its own address (T-110 part D)."""
    from . import report, sections_more as more
    d, ctx = _analysis_ctx(request)
    off = report.off_keys()
    return render(request, "salesfiles/analysis.html", {
        **ctx, "shown": [(k, t, fn(d)) for k, t, fn in more.ALL[:more.OPEN] if k not in off],
        "closed": [(k, t) for k, t, _ in more.ALL[more.OPEN:] if k not in off]})


@login_required
def analysis_part(request, key):
    """One section: only its part for the page's own script, else a page of its own. Off or unknown = 404."""
    from . import report, sections_more as more
    d, ctx = _analysis_ctx(request)
    fn = more.work_of(key, report.off_keys())
    if fn is None:
        raise Http404
    s = fn(d, request.GET.get("sort", ""))
    if request.headers.get("X-Part"):
        return render(request, "salesfiles/_section.html", {**ctx, "s": s})
    return render(request, "salesfiles/analysis.html", {**ctx, "shown": [(key, s.title, s)], "closed": [], "only": True})


@owner_required
def analysis_settings(request):
    """OWNER ONLY: a switch per section and the limit of a big order (toman on the page, rial stored)."""
    from . import report, sections_more as more
    off, error, raw = report.off_keys(), "", str(report.big_limit() // 10)
    if request.method == "POST":
        raw = request.POST.get("limit", "")
        on = set(request.POST.getlist("on"))
        off = {k for k, _, _ in more.ALL if k not in on}
        digits = jalali.to_ascii_digits(raw).replace(",", "").replace("٬", "").strip()
        if not digits.isdigit() or not 0 < int(digits) < 10 ** 12:
            error = "مبلغ را درست بنویسید."
        else:
            report.save_settings(request, off, int(digits) * 10)
            messages.success(request, "ذخیره شد.")
            return redirect("sales:analysis_settings")
    return render(request, "salesfiles/analysis_settings.html", {
        "rows": [(k, t, k not in off) for k, t, _ in more.ALL], "raw": raw, "error": error})


# ------------------------------------------------------------------ T-110 part B: missing invoice numbers (salesfiles.gaps)

GAP_NIGHTS, GAP_ROWS, GAP_DISHES = 14, 40, 3


@branch_access()
def gaps(request):
    """The nights with a missing invoice number: that branch's manager and the owner (nobody else). No figure of the dish
    analysis is read or shown here; the answer says only that it was saved."""
    from apps.core import prewarn
    from . import gaps as svc
    loc, u = request.location, request.user
    if not services.can_upload(u, loc):
        raise Http404
    error, error_number, error_day = "", None, None
    if request.method == "POST":
        p, day = request.POST, _posted_day(request, "day")
        error_day, error_number = day, int(p["number"]) if p.get("number", "").isascii() and p.get("number", "").isdigit() else 0
        try:
            if day is None:
                raise BusinessError("شب نامعتبر است.")
            rows = [(c, svc.parse_count(q)) for c, q in zip(p.getlist("dish"), p.getlist("qty")) if c or q.strip()] \
                if p.get("what") == "cooked" else []
            with transaction.atomic():
                done = svc.answer(request, loc, day, error_number, p.get("what", ""), rows)
                warns = [prewarn.Warn("qty_far", "تعداد این غذا زیاد است؛ درست نوشته شده؟", "qty",       # T-111: owner page
                                      tuple((f"تعداد غذای کد {jalali.to_fa_digits(c)}", f"{jalali.to_fa_digits(f'{q.normalize():f}')} عدد")
                                            for c, q in rows if q > 20))] if any(q > 20 for _, q in rows) else []
                prewarn.saved(request, done, warns, loc)
            messages.success(request, "ثبت شد.")
            return redirect(f"{reverse('sales:gaps', args=[loc.code])}?date={jalali.format_input(day)}")
        except (BusinessError, ValueError) as e:
            error = str(e)
    try:
        day = error_day or jalali.parse(request.GET.get("date", ""))
    except ValueError:
        day = None
    today = timezone.localdate()
    found = svc.nights(loc, day, day) if day else svc.nights(loc, today - timedelta(days=GAP_NIGHTS), today)
    dishes = svc.dish_choices(loc) if found else []
    names = dict(dishes)
    for n in found:
        n.may = svc.can_answer(u, loc, n.file.period_start)
        n.rows = [{"number": k, "answer": n.answers.get(k), "dishes": [{"name": names.get(d.code, d.code), "qty": analysis.fmt_qty(d.qty)}
                                                                      for d in n.answers[k].dishes.all()] if k in n.answers else []}
                  for k in n.gaps.missing[:GAP_ROWS]]
        n.more = max(0, len(n.gaps.missing) - GAP_ROWS)
    return render(request, "salesfiles/gaps.html", {
        "nights": found, "dishes": dishes, "lines": range(1, GAP_DISHES + 1), "error": error, "error_number": error_number,
        "error_day": error_day, "back": _cash_back(loc, day or today)})


@owner_required
def gaps_owner(request):
    """OWNER ONLY: counts and the trend per branch."""
    return render(request, "salesfiles/gaps_owner.html",
                  {"branches": [{"loc": b, "months": [{**m, "label": sepidz.period_label(Kind.MONTH, m["start"])}
                                                                   for m in gap_months(b)]} for b in services.branches()]})
