"""T-077 (owner, D-097): the accountant's VIEW-ONLY pages. Every number comes from the existing functions (the same
the owner sees): the branch pages themselves (cash report, cards, expenses, counterparties) are reused as they are,
and these pages only add a branch + date picker, central's debt to central counterparties
(`parties.services.central_supplier_debts`, the owner dashboard's list) and the central invoices sent to each branch
with their status. T-110 part C (D-130): the dashboard, «بررسی شد» (checks.py) and «سؤال دارم» (questions.py): they write
only their own records, never a checked one."""
from datetime import timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.branch.models import CashClosing
from apps.branch.services import BusinessError
from apps.central.models import CentralInvoice
from apps.core import jalali
from apps.core.models import Location
from apps.core.nexturl import safe_next
from apps.parties.services import central_supplier_debts
from . import checks, questions

SECTIONS = [("cash", "گزارش صندوق", "branch:cash"), ("cards", "کارت‌ها و موجودی", "finance:cards"),
            ("expenses", "خرج‌کرد", "branch:expense_list"), ("parties", "بدهی به طرف‌حساب‌ها", "parties:suppliers")]


def accountant_required(view):
    """The accountant (and the owner, to see what the accountant sees). Everyone else: 404."""
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_accountant or request.user.is_owner):
            raise Http404
        return view(request, *args, **kwargs)
    return wrapper


def branches():
    return list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))


def _day(request):
    raw = request.GET.get("date")
    if raw:
        try:
            return jalali.parse(raw)
        except ValueError:
            messages.error(request, "تاریخ نامعتبر بود؛ امروز نمایش داده می‌شود.")
    return timezone.localdate()


def section_url(loc, key, day=None):
    name = next(n for k, _, n in SECTIONS if k == key)
    url = reverse(name, args=[loc.code])
    return f"{url}?date={jalali.format_input(day)}" if day and key != "parties" else url


def _back(request, default):
    return safe_next(request) or default


@accountant_required
def home(request):
    """T-110 part C3: the dashboard — live counts; each number = the list its tap opens."""
    from apps.warehouse import bought
    today, locs = timezone.localdate(), branches()
    start = checks.start_day()
    last = request.session.get("acct_branch")
    enter = sorted((b for b in locs if bought.can_enter(request.user, b)), key=lambda b: b.code != last)
    money, open_q = bought.waiting_counts(locs), questions.open_ones()
    tiles, todo, changed = [], [], []
    y = today - timedelta(days=1)
    have = set(CashClosing.objects.filter(location__in=locs, business_date=y, is_void=False).values_list("location_id", flat=True))
    done = set(checks.live(kind="cash", day=y).values_list("location_id", flat=True))
    for b in locs:
        rows = checks.days(b, today)
        changed += [r for r in rows if r.is_changed]
        tiles.append({"loc": b, "days": sum(1 for r in rows if r.waits), "money": money.get(b.pk, 0), "upto": bought.setting(b).complete_upto,
                      "questions": sum(1 for q in open_q if q.location_id == b.pk)})
        if b.pk not in done:
            todo.append({"label": f"گزارش صندوق دیروز {b.name}: " + ("آماده‌ی بررسی" if b.pk in have else "هنوز ثبت نشده"),
                         "url": section_url(b, "cash", y)})
    todo += [{"label": f"{r.loc.name}، {jalali.format_date(r.day)}: بعد از بررسی تغییر کرد",
              "url": section_url(r.loc, next(k for k, s in r.marks.items() if s == "changed"), r.day)} for r in changed]
    todo += [{"label": f"جواب رسید: {q.title}", "url": reverse("msgs:detail", args=[q.message_id])} for q in open_q
             if q.state == questions.ANSWERED]
    if today.weekday() == 5:                       # Saturday: the start of the week
        todo += [{"label": f"مقایسه‌ی مانده‌ی تأمین‌کننده‌ها با صورت‌حسابشان: {b.name}", "url": section_url(b, "parties")} for b in locs]
    return render(request, "accountant/home.html", {
        "start": start, "today": today, "enter": enter, "tiles": tiles, "todo": todo,
        "central": {"waiting": _waiting_invoices(locs).count(), "open": checks.central_open().filter(location__in=locs).count()}})


def _waiting_invoices(locs):
    from apps.core.deleted import hide_deleted
    S = CentralInvoice.Status
    return (hide_deleted(CentralInvoice.objects).filter(location__in=locs, is_void=False, status__in=(S.PENDING, S.NEEDS_CORRECTION))
            .select_related("location"))


@accountant_required
def browse(request):
    """Branch + date picker; choosing both opens that branch's page on that date (T-077)."""
    day = _day(request)
    locs = branches()
    code, key = request.GET.get("branch"), request.GET.get("section")
    loc = next((b for b in locs if b.code == code), None)
    if loc is not None and key in {k for k, _, _ in SECTIONS}:
        return redirect(section_url(loc, key, day))
    return render(request, "accountant/browse.html", {
        "day": day, "branches": [{"loc": b, "links": [(label, section_url(b, k, day)) for k, label, _ in SECTIONS]}
                                 for b in locs],
        "sections": SECTIONS})


def _loc(code):
    loc = next((b for b in branches() if b.code == code), None)
    if loc is None:
        raise Http404
    return loc


@accountant_required
def days(request, code):
    """The days of one branch that wait for checking = the number of its tile."""
    loc, show_all = _loc(code), request.GET.get("all") == "1"
    rows = [r for r in checks.days(loc) if show_all or r.waits or r.is_changed]
    labels = {"cash": "گزارش صندوق", "cards": "کارت‌ها", "expenses": "خرج‌کرد"}
    for r in rows:
        r.links = [{"label": labels[k], "state": s, "url": section_url(loc, k, r.day)} for k, s in r.marks.items()]
    return render(request, "accountant/days.html", {"loc": loc, "rows": rows, "show_all": show_all, "start": checks.start_day(),
                                                    "back": reverse("accountant:home")})


@accountant_required
def mark(request, code):
    """«بررسی شد» / «برداشتن علامت» of one branch, day and section (checks refuses anybody but the accountant)."""
    loc = _loc(code)
    if request.method != "POST":
        return redirect("accountant:days", code=code)
    kind = request.POST.get("kind", "")
    try:
        day = jalali.parse(request.POST.get("date", ""))
    except ValueError:
        raise Http404
    if kind not in checks.DAY_KINDS:
        raise Http404
    try:
        if request.POST.get("act") == "undo":
            c = checks.live(location=loc, day=day, kind=kind).first()
            if c is not None:
                checks.unmark(request, c)
        else:
            checks.mark(request, loc, kind, day=day)
    except BusinessError as e:
        messages.error(request, str(e))
    return redirect(_back(request, section_url(loc, kind, day)))


@accountant_required
def mark_invoice(request, pk):
    inv = get_object_or_404(CentralInvoice.objects.select_related("location"), pk=pk, location__in=branches())
    if request.method == "POST":
        try:
            if request.POST.get("act") == "undo":
                c = checks.live(invoice=inv).first()
                if c is not None:
                    checks.unmark(request, c)
            elif inv.is_void:
                raise BusinessError("این فاکتور باطل شده است.")
            else:
                checks.mark(request, inv.location, "invoice", inv=inv)
        except BusinessError as e:
            messages.error(request, str(e))
    return redirect(_back(request, reverse("accountant:invoices")))


@accountant_required
def start(request):
    if request.method == "POST":
        try:
            checks.set_start(request, jalali.parse(request.POST.get("date", "")))
        except (BusinessError, ValueError) as e:
            messages.error(request, str(e) or "تاریخ نامعتبر است.")
    return redirect("accountant:home")


@accountant_required
def ask(request):
    """«سؤال دارم»: one sentence about one record (accountant only; the owner has the messages)."""
    if not request.user.is_accountant:
        raise Http404
    data = request.POST if request.method == "POST" else request.GET
    on, ref, back = data.get("on", ""), data.get("ref", ""), _back(request, reverse("accountant:home"))
    about, error = questions.resolve(on, ref), ""
    if request.method == "POST":
        try:
            questions.ask(request, on, ref, request.POST.get("text", ""))
            messages.success(request, "سؤال فرستاده شد.")
            return redirect(back)
        except BusinessError as e:
            error = str(e)
    from apps.files.messaging import person_label
    return render(request, "accountant/ask.html", {"about": about, "on": on, "ref": ref, "back": back, "error": error,
                                                   "text": request.POST.get("text", ""),
                                                   "to": [person_label(u) for u in questions.receivers(about)]})


@login_required
def question_list(request):
    if not checks.sees_marks(request.user):
        raise Http404
    shown, code = request.GET.get("s", "open"), request.GET.get("branch", "")
    qs = questions.visible(request.user).filter(closed_at__isnull=shown != "closed")
    if code:
        qs = qs.filter(location__code=code)
    rows = questions.with_state(qs[:300])
    return render(request, "accountant/questions.html", {"rows": rows, "shown": shown, "code": code,
                                                         "tabs": [("open", "باز"), ("closed", "بسته‌شده")]})


@login_required
def question_close(request, pk):
    q = get_object_or_404(questions.visible(request.user), pk=pk)
    if request.method == "POST":
        questions.close(request, q)
        messages.success(request, "سؤال بسته شد.")
    return redirect("msgs:detail", pk=q.message_id)


@accountant_required
def central_debts(request):
    day = _day(request)
    return render(request, "accountant/central_debts.html", {"day": day, "supplier_debts": central_supplier_debts(day)})


@accountant_required
def invoices(request):
    """Central invoices of the chosen branch (or all), from the 1st of the chosen Jalali month to the chosen day,
    with their status (pending / needs correction / confirmed / void). Read only."""
    day = _day(request)
    locs = branches()
    code = request.GET.get("branch") or ""
    loc = next((b for b in locs if b.code == code), None)
    from apps.core.deleted import hide_deleted      # T-092: an owner-deleted item invoice leaves every list
    qs = hide_deleted(CentralInvoice.objects).filter(location__in=locs, invoice_date__gte=jalali.month_start(day),
                                       invoice_date__lte=day).select_related("location").order_by("-invoice_date", "-id")
    show = request.GET.get("show", "")
    if show == "wait":                       # T-110 part C3: the lists behind the dashboard's central tile (every date)
        qs = _waiting_invoices(locs).order_by("-invoice_date", "-id")
    elif show == "open":
        qs = checks.central_open().filter(location__in=locs).order_by("-invoice_date", "-id")
    if loc is not None:
        qs = qs.filter(location=loc)
    qs = list(qs)
    marks = {c.invoice_id: c for c in checks.live(invoice__in=[i.pk for i in qs])}
    for i in qs:
        i.mark = checks.invoice_mark(i, marks.get(i.pk))
    return render(request, "accountant/invoices.html", {
        "show": show, "shows": [("", "ماه انتخابی"), ("wait", "در انتظار تأیید"), ("open", "بررسی‌نشده")],
        "day": day, "branches": locs, "loc": loc, "invoices": list(qs), "month_start": jalali.month_start(day)})
