"""Tab «پرسنل» of every branch dashboard (T-011). branch_access scopes every page to ONE branch on the server:
another branch -> 404, central manager -> no access; writes need the branch's own manager or the owner.
T-049 (owner, D-058): the SAME pages serve the central kitchen's staff («پرسنل مرکزی» in the central dashboard) —
there the central manager and the owner view and write (allow_kitchen); branch managers get 404."""
from django.contrib import messages
from django.db import transaction
from django.http import FileResponse, Http404, JsonResponse
from django.views.decorators.http import require_http_methods, require_POST
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.permissions import branch_access, owner_required
from apps.branch.services import BusinessError, future_allowed as branch_future_allowed
from apps.core import jalali, once, prewarn
from apps.core.models import AuditLog
from apps.core.names import OWNER, named
from . import documents, services
from .forms import DeactivateForm, EmployeeForm, ReactivateForm, ResignForm
from apps.finance import prechecks
from .payment_views import read_full, refill, tell
from .models import AttendanceDay, Employee, EmployeeDocument, EmploymentPeriod, SalaryAdjustment


def _emp(request, pk):
    return get_object_or_404(Employee, pk=pk, location=request.location)


def _url(name, request, *args):
    return reverse(f"personnel:{name}", args=[request.location.code, *args])


def _apply_errors(form, err):
    for k, msg in getattr(err, "fields", {}).items():
        form.add_error(k if k in form.fields else None, msg)
    if not getattr(err, "fields", None):
        form.add_error(None, str(err))


def _row(e, full=False):
    """List row: identity number, card and Sheba masked (last 4 only). «اتباع» (T-011b): the document number (with
    its type) instead of the national ID, and the missing optional fields for the soft «اطلاعات ناقص» badge.
    T-024 (owner): full=True (owner only) shows every value unmasked."""
    m = (lambda v: v) if full else services.mask
    ident = m(e.doc_number if e.is_foreign else e.national_id)
    return {"e": e, "nid": ident, "card": m(e.card_number), "sheba": m(e.sheba),
            "missing": e.missing_info, "full": full}


@owner_required
def owner_list(request):
    """Owner: employees with ALL their information unmasked (T-024); details on each branch's tab.
    T-029 (owner): 4 tabs — شهرآرا، فاطمی، شاهین، مرکزی (one tab per active branch, then the central kitchen)."""
    from apps.core.models import Location
    locs = list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True)) +         list(Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True))
    tabs = [{"code": l.code, "label": l.name if l.kind == Location.Kind.BRANCH else "مرکزی", "loc": l} for l in locs]
    code = request.GET.get("loc") or (tabs[0]["code"] if tabs else "")
    current = next((t for t in tabs if t["code"] == code), tabs[0] if tabs else None)
    qs = Employee.objects.select_related("location").prefetch_related("salary_rates", "periods").order_by(
        "-is_active", "last_name")                                           # T-106: history read once per person
    rows = [_row(e, full=True) for e in qs.filter(location=current["loc"])] if current else []
    for r in rows:                                   # T-050 (D-060): «ترک کار — تسویه‌نشده» / «غیرفعال»
        r["status"], _ = services.employment_status(r["e"])
        r["status_label"] = services.Status.LABELS[r["status"]]
    for t in tabs:
        t["active"] = current is not None and t["code"] == current["code"]
        t["count"] = Employee.objects.filter(location=t["loc"], is_active=True).count()
    return render(request, "personnel/owner_list.html", {"rows": rows, "tabs": tabs, "current": current})


@branch_access(allow_kitchen=True)
def employee_list(request):
    rows = [_row(e, full=request.user.is_owner) for e in Employee.objects.filter(location=request.location)
            .prefetch_related("salary_rates", "periods")]                    # T-106: history read once per person
    # T-047 (owner): names only; T-050 (D-060): those who left but are not fully settled in their own open group,
    # only the settled / deactivated ones in the collapsed «غیرفعال‌ها» group below
    groups = {services.Status.ACTIVE: [], services.Status.LEFT_UNSETTLED: [], services.Status.INACTIVE: []}
    for r in rows:
        r["status"], fs = services.employment_status(r["e"])
        r["remaining"] = fs.remaining if fs is not None else None
        groups[r["status"]].append(r)
    return render(request, "personnel/list.html", {
        "active": groups[services.Status.ACTIVE], "left": groups[services.Status.LEFT_UNSETTLED],
        "inactive": groups[services.Status.INACTIVE], "office_tabs": _office_tabs(request)})


def _office_tabs(request):
    """T-050 (owner): the central kitchen's personnel is a tab of the central dashboard — the owner sees the same
    in-page tabs there as on the dashboard's branch pages (the central manager has them in the main menu)."""
    if not (request.user.is_owner and request.location.kind == request.location.Kind.KITCHEN):
        return []
    from apps.central.office_views import office_tab_items
    return [{"label": l, "url": u, "active": request.path.startswith(u)} for l, u, _ in office_tab_items()]


@branch_access(write=True, allow_kitchen=True)
def employee_new(request):
    form = EmployeeForm(request.POST or None)
    form.fields["monthly_salary"].help_text = services.salary_change_hint()                    # T-106 (D-124)
    if request.method == "POST" and form.is_valid() and _docs_valid(request, form):
        request._docs_written = []
        try:
            with transaction.atomic():
                e = services.create_employee(request, location=request.location, data=form.cleaned_data)
                prewarn.saved(request, e, prechecks.new_person(request.user, e), request.location)          # T-107d
                n = documents.save_uploads(request, e, request.FILES)        # T-067 (D-087)
        except BusinessError as err:
            documents.discard_written(request)                              # rolled back: no orphan files
            _apply_errors(form, err)
        except Exception:
            documents.discard_written(request)
            raise
        else:
            messages.success(request, f"کارمند «{e.full_name}» ثبت شد." + (f" {jalali.to_fa_digits(n)} مدرک بارگذاری شد." if n else ""))
            return redirect(_url("detail", request, e.pk))
    return render(request, "personnel/form.html", {"form": form, "title": "ثبت کارمند جدید",
                                                   "back_url": _url("list", request), **_docs_context()})


@branch_access(write=True)
@require_http_methods(["GET", "POST"])
def employee_quick(request):
    """T-107b part 9 (D-127): «+ تعریف جدید» in the staff payment of a card — the same right and the same one save as
    «ثبت کارمند جدید», with only the required fields; the rest stays «ناقص» until it is completed on the person's page."""
    from apps.warehouse.quick import rank
    if request.method == "GET":
        people = [e for e, _ in services.staff_payment_people(request.location)]
        return JsonResponse({"similar": [
            {"id": e.pk, "name": e.payee_label, "group": "", "on": e.is_active, "usable": True}
            for e in rank(request.GET.get("q", ""), ((e.full_name, e) for e in people))]})
    P = request.POST
    form = EmployeeForm({"first_name": P.get("first_name", ""), "last_name": P.get("name", ""),
                         "nationality": P.get("nationality", ""), "national_id": P.get("national_id", "")})
    try:
        if not form.is_valid():
            raise BusinessError(" ".join(str(e) for errs in form.errors.values() for e in errs))
        e = services.create_employee(request, location=request.location, data=form.cleaned_data)
    except BusinessError as err:
        return JsonResponse({"error": str(err)}, status=400)
    return JsonResponse({"item": {"id": e.pk, "name": e.payee_label}})


@branch_access(write=True, allow_kitchen=True)
def employee_edit(request, pk):
    e = _emp(request, pk)
    initial = {k: getattr(e, k) for k in services.FIELDS}
    cur = services.current_role(e)                       # T-058 (D-070)
    initial["role"] = cur.title if cur else ""
    form = EmployeeForm(request.POST or None, initial=initial, editing=True,
                        salary_locked=not services.can_change_salary(request.user, e))     # T-074 (D-093)
    if services.can_change_salary(request.user, e):
        form.fields["monthly_salary"].help_text = services.salary_change_hint(e)               # T-106 (D-124)
    if request.method == "POST" and form.is_valid() and _docs_valid(request, form):
        request._docs_written = []
        try:
            with transaction.atomic():
                before = initial["monthly_salary"]
                services.update_employee(request, employee=e, data=form.cleaned_data,
                                         role_from=form.cleaned_data.get("role_from"))
                e.refresh_from_db(fields=["monthly_salary"])
                prewarn.saved(request, e, prechecks.salary(request.user, e, before), request.location)      # T-107d
                n = documents.save_uploads(request, e, request.FILES)        # T-067 (D-087)
        except BusinessError as err:
            documents.discard_written(request)                              # rolled back: no orphan files
            _apply_errors(form, err)
        except Exception:
            documents.discard_written(request)
            raise
        else:
            messages.success(request, "مشخصات کارمند ذخیره شد."
                             + (f" حقوق: {e.salary_note}" if getattr(e, "salary_note", "") else "")   # T-106 (D-124)
                             + (f" {jalali.to_fa_digits(n)} مدرک بارگذاری شد." if n else ""))
            return redirect(_url("detail", request, e.pk))
    return render(request, "personnel/form.html", {"form": form, "title": f"ویرایش کارمند «{e.full_name}»",
                                                   "employee": e, "back_url": _url("detail", request, e.pk),
                                                   **_docs_context(e)})


def _docs_context(employee=None):
    """T-067 (owner, D-087): the «مدارک» block of the add / edit form (camera or gallery on a phone)."""
    have = {}
    if employee is not None:
        for d in documents.documents_of(employee):
            have.setdefault(d.kind, []).append(d)
    return {"doc_kinds": [{"value": k, "label": l, "have": have.get(k, [])} for k, l in EmployeeDocument.Kind.choices],
            "doc_accept": documents.ACCEPT_ATTR, "multipart": True}


def _docs_valid(request, form):
    """Checks every chosen document BEFORE anything is saved (type, first bytes, size)."""
    ok = True
    for k, label in EmployeeDocument.Kind.choices:
        for f in request.FILES.getlist(f"doc_{k}"):
            try:
                documents.check_document(f)
            except BusinessError as err:
                form.add_error(None, f"{label}: {err}")
                ok = False
    return ok


@branch_access(allow_kitchen=True)
def document_file(request, pk, doc):
    """T-067 (D-087): streams one document after the access check (no public URL). Voided ones: owner only."""
    e = _emp(request, pk)
    d = get_object_or_404(EmployeeDocument, pk=doc, employee=e)
    if d.is_void and not request.user.is_owner:
        raise Http404
    inline = request.GET.get("inline") == "1" and d.content_type in ("image/jpeg", "image/png", "image/webp", "application/pdf")
    try:
        fh = d.file.open("rb")
    except FileNotFoundError:
        raise Http404
    resp = FileResponse(fh, as_attachment=not inline, filename=f"{e.full_name} - {d.file_name}",
                        content_type=d.content_type)
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    if inline and d.content_type.startswith("image/"):
        resp["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'"
    return resp


@require_POST
@branch_access(write=True, allow_kitchen=True)
def document_void(request, pk, doc):
    e = _emp(request, pk)
    d = get_object_or_404(EmployeeDocument, pk=doc, employee=e)
    try:
        documents.void_document(request, d, request.POST.get("reason", ""))
    except BusinessError as err:
        messages.error(request, str(err))
    else:
        messages.success(request, f"«{d.get_kind_display()}» باطل شد (فایل پاک نمی‌شود).")
    return redirect(_url("detail", request, e.pk) + "#docs")


@branch_access(write=True, allow_kitchen=True)
def employee_deactivate(request, pk):
    e = _emp(request, pk)
    if not e.is_active:
        raise Http404
    form = DeactivateForm(request.POST or None, initial={"day": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        try:
            services.deactivate_employee(request, employee=e, day=form.cleaned_data["day"],
                                         reason=form.cleaned_data["reason"])
        except BusinessError as err:
            form.add_error(None, str(err))
        else:
            messages.success(request, f"کارمند «{e.full_name}» غیرفعال شد؛ سوابق او باقی است.")
            return redirect(_url("list", request))
    return render(request, "personnel/form.html", {
        "form": form, "title": f"غیرفعال‌سازی کارمند «{e.full_name}»", "back_url": _url("detail", request, e.pk),
        "hint": "فقط برای اصلاح اشتباه (مثلاً کارمندی که اشتباه ثبت شده). برای استعفا یا پایان همکاری «ترک کار» را بزنید. "
                "کارمند حذف نمی‌شود؛ سوابق، خرج‌ها و حقوق ماه‌های قبل او باقی می‌ماند و دیگر در پیشنهاد خرج‌ها نمی‌آید."})


@branch_access(write=True, allow_kitchen=True)
def employee_resign(request, pk):
    """«ترک کار» (T-011a): last working day (+ optional reason); the final settlement is shown on the detail page."""
    e = _emp(request, pk)
    if not e.is_active:
        raise Http404
    form = ResignForm(request.POST or None, initial={"last_day": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        try:
            fs = services.resign_employee(request, employee=e, last_day=form.cleaned_data["last_day"],
                                          reason=form.cleaned_data["reason"], last_half=form.cleaned_data["last_half"] or "pm")
        except BusinessError as err:
            form.add_error(None, str(err))
        else:
            messages.success(request, f"ترک کار «{e.full_name}» ثبت شد؛ وضعیت او «ترک کار — تسویه‌نشده» است تا "
                                      "تسویه‌ی نهایی کامل شود (تسویه در همین صفحه است).")
            y, m = services.month_of(fs.period.end_date)
            return redirect(f"{_url('detail', request, e.pk)}?month={y}/{m:02d}")
    return render(request, "personnel/form.html", {
        "form": form, "title": f"ترک کار «{e.full_name}»", "back_url": _url("detail", request, e.pk),
        "hint": "آخرین روزی که کارمند کار کرده را انتخاب کنید و بزنید تا «صبح» (نیم‌روز، مثلاً «صبح ۱۲ دی») یا تا "
                "«بعدازظهر» (روز کامل). از روز بعد دیگر کار نمی‌کند و وضعیتش «ترک کار — تسویه‌نشده» است؛ فقط بعد از "
                "تسویه‌ی کامل «غیرفعال» می‌شود. حقوق ماه آخر به نسبت روزهای "
                "کارکرد حساب می‌شود و همه‌ی مساعده‌های تسویه‌نشده از آن کم می‌شود. هیچ سندی خودکار ثبت نمی‌شود."})


@branch_access(write=True, allow_kitchen=True)
def employee_reactivate(request, pk):
    """New employment period (T-011a): earlier periods and history stay unchanged."""
    e = _emp(request, pk)
    if e.is_active:
        raise Http404
    form = ReactivateForm(request.POST or None, initial={"start_date": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        try:
            services.reactivate_employee(request, employee=e, start_date=form.cleaned_data["start_date"],
                                         reason=form.cleaned_data["reason"], start_half=form.cleaned_data["start_half"] or "am")
        except BusinessError as err:
            form.add_error(None, str(err))
        else:
            messages.success(request, f"کارمند «{e.full_name}» دوباره فعال شد (دوره‌ی کار جدید).")
            return redirect(_url("detail", request, e.pk))
    return render(request, "personnel/form.html", {
        "form": form, "title": f"فعال‌سازی دوباره‌ی «{e.full_name}»", "back_url": _url("detail", request, e.pk),
        "hint": "یک دوره‌ی کار جدید از این تاریخ شروع می‌شود. دوره‌های قبلی و سوابق آن‌ها دست نمی‌خورد."})


def _month_from_query(request):
    raw = request.GET.get("month", "")
    try:
        jy, jm = (int(x) for x in jalali.to_ascii_digits(raw).split("/")[:2])
        if 1 <= jm <= 12 and 1300 < jy < 1600:
            return jy, jm
    except ValueError:
        pass
    return services.month_of(timezone.localdate())


@branch_access(allow_kitchen=True)
def employee_detail(request, pk):
    return _detail(request, pk)


def _detail(request, pk, pay_post=None, pay_error=""):
    """The person's page. `pay_post` / `pay_error` (T-107a): the payment form open again with the typed values."""
    e = _emp(request, pk)
    from django.db.models import prefetch_related_objects
    prefetch_related_objects([e], "salary_rates", "periods")     # T-106: the salary history read ONCE for every month
    jy, jm = _month_from_query(request)
    salaries = {}                    # T-109: each month of the page is worked out once

    def salary_of(m):
        if m not in salaries:
            salaries[m] = services.month_salary(e, *m)
        return salaries[m]
    sal = salary_of((jy, jm))
    periods = list(e.periods.all())
    last_resign = next((p for p in reversed(periods) if p.end_kind == EmploymentPeriod.EndKind.RESIGN), None)
    status, final = services.employment_status(e)         # T-050 (D-060): one rule for the shown status
    if final is None and last_resign and not e.is_active:
        final = services.final_settlement(e, last_resign)
    cur = services.month_of(timezone.localdate())
    departed = services.departed_period(e)        # T-039: the same rule as the service (last period = «ترک کار»)
    # T-049: the central kitchen has no cards — its staff are paid from a configured branch's cards («پرسنل»)
    pay = _pay_context(request, e, departed, pay_post, pay_error) if (request.can_write and (e.is_active or departed)
                                                 and not e.is_central) else None
    # T-042 (D-051): last month's computed remaining (settled in the next month, by the 10th) — shown at the top
    lm = services.shift_month(*cur, -1)
    last = salary_of(lm) if e.is_active else None

    payments = services.all_payments(e)                  # T-050 (owner): all payments, newest first
    _split_partners(payments)
    # T-089 (owner): every month's off / leave / absence and how its salary was calculated, newest first (from the
    # hire month, at most 36 months) — so everything needed is on the page when the person leaves. Display only.
    months = []
    if e.hire_date:
        m, first = cur, services.month_of(e.hire_date)
        while m >= first and len(months) < 36:
            r = salary_of(m)
            if not r.out_of_period:
                months.append({"sal": r, "describe": services.describe(r),
                               "absence": [d for d in r.days if d.kind == AttendanceDay.Kind.ABSENCE],
                               "off_leave": [d for d in r.days if d.kind != AttendanceDay.Kind.ABSENCE]})
            m = services.shift_month(*m, -1)
    today = timezone.localdate()
    end = final.period.end_date if final is not None else (e.deactivated_on if not e.is_active else today)
    return render(request, "personnel/detail.html", {
        "e": e, "sal": sal, "status": status, "status_label": services.Status.LABELS[status], "payments": payments, "pay": pay, "last": last if last is not None and not last.out_of_period else None,
        "split_rows": _split_partners(sal.expenses), "periods": periods, "final": final,
        "final_month": "%d/%02d" % services.month_of(final.period.end_date) if final else "", "describe": services.describe(sal),
        "days_url": _url("days", request, e.pk, jy, jm),                      # T-051: off / leave by date
        "adj_url": _url("adjustments", request, e.pk, jy, jm),                # T-057: bonus / penalty / overtime
        "roles": list(reversed(services.role_history(e))), "role_now": services.current_role(e),   # T-058
        "cashier_ever": services.was_ever_cashier(e), "cashier_now": _cashier_now(e),       # T-074 (D-093)
        # T-056 (owner): a clear month selector (month name + year) instead of the month arrows
        "month_value": f"{jy}/{jm:02d}", "month_choices": _month_choices(e, jy, jm, cur),
        "off_leave_days": [d for d in (getattr(sal, "days", None) or []) if d.kind != AttendanceDay.Kind.ABSENCE],
        "absence_days": [d for d in (getattr(sal, "days", None) or []) if d.kind == AttendanceDay.Kind.ABSENCE],
        "docs": documents.documents_of(e, include_void=request.user.is_owner),       # T-067 (D-087)
        "history": AuditLog.objects.filter(object_type="Employee", object_id=str(e.pk)).select_related("actor"),
        "balance": services.employee_balance(e, salaries=salaries),
        "months": months,                                                               # T-089
        "salary_history": sorted(e.salary_rates.all(), key=lambda r: (r.from_month is not None, r.from_month)),  # T-106
        "salary_fix_url": (reverse("owner:salary_fix_person", args=[e.pk]) if request.user.is_owner else ""),
        "span_end": end, "span_is_today": end == today, "span_days": (end - e.hire_date).days + 1 if e.hire_date and end else None})


def _cashier_now(e):
    """T-074 (owner, D-093): the person's role today is «صندوقدار» — their window shows no «نیم‌روز» (one shift = one
    full day; the service enforces it per date, services.cashier_full_day)."""
    cur = services.current_role(e)
    return bool(cur and services.is_cashier_title(cur.title))


def _month_choices(e, jy, jm, cur):
    """T-056: [(value "YYYY/MM", «آذر ۱۴۰۵»)] newest first — from the current month back to the hire month (at most
    36 months; 13 when no hire date), always including the shown month."""
    if e.hire_date:
        hy, hm = services.month_of(e.hire_date)
        n = min(max((cur[0] * 12 + cur[1]) - (hy * 12 + hm) + 1, 1), 36)
    else:
        n = 13
    out = [(f"{y}/{m:02d}", services.month_label(y, m))
           for y, m in (services.shift_month(*cur, -k) for k in range(n))]
    value = f"{jy}/{jm:02d}"
    if value not in {v for v, _ in out}:
        out.append((value, services.month_label(jy, jm)))
        out.sort(key=lambda x: x[0], reverse=True)
    return out


def _split_partners(rows):
    """T-042: for each row of a split payment, its partner row (maybe in another salary month) — {expense pk: partner}."""
    from apps.branch.models import Expense
    tokens = {x.staff_split for x in rows if x.staff_split}
    out = {}
    if tokens:
        allx = list(Expense.objects.filter(staff_split__in=tokens))
        for x in rows:
            if x.staff_split:
                out[x.pk] = [y for y in allx if y.staff_split == x.staff_split and y.pk != x.pk]
    for x in rows:
        x.split_partners = out.get(x.pk, [])
    return out


def _pay_context(request, e, departed, post=None, error=""):
    """T-039 (D-049): the «ثبت مساعده / تسویه حقوق» form of the person's page (the paying card is chosen here)."""
    from apps.finance import cards
    today = timezone.localdate()
    return {"sources": [s for s in cards.card_sources(request.location) if s.is_active],
            "months": services.salary_month_choices(today, closed_only=True),
            "kinds": services.STAFF_KIND_CHOICES, "error": error,
            "month_default": (post or {}).get("salary_month") or "%d/%02d" % services.default_salary_month(today),
            "left": departed is not None,
            "final_label": services.month_label(*services.month_of(departed.end_date)) if departed else "",
            "form_token": (post or {}).get("client_token") or once.new(),       # T-107a part 3
            "post": post or {}, "today": today}


@branch_access(write=True, allow_kitchen=True)
def employee_pay(request, pk):
    """T-039 (owner, D-049): «مساعده» / «تسویه حقوق» from the person's page — the same service as the cards page
    («پرسنل»): ONE expense on the chosen card, linked to this person."""
    from apps.branch.models import PaymentSource
    from apps.core.money import format_amount, parse_amount
    e = _emp(request, pk)
    back = _url("detail", request, e.pk)
    if request.method != "POST":
        return redirect(back)
    if e.is_central:          # T-049: central staff are paid only from a configured branch's cards («پرسنل»)
        messages.error(request, "پرداخت پرسنل مرکزی از کارت‌های شعبه‌ی مربوط ثبت می‌شود. چیزی ذخیره نشد.")
        return redirect(back)
    p = request.POST
    try:
        try:
            day = jalali.parse(p.get("date") or "")
        except ValueError:
            raise BusinessError("تاریخ پرداخت را انتخاب کنید.")
        if not branch_future_allowed(request.user, day):         # T-040 (D-050): future = owner only
            raise BusinessError(named("ثبت با تاریخ آینده فقط برای مالک مجاز است."))
        amount = shown = None
        if p.get("kind") == "settlement_full":          # T-107a (D-126): only the figure the user SAW is saved
            amount, shown = read_full(p)
            if shown is None:
                q = services.full_settlement(e, day, services.parse_month(p.get("salary_month")))
                raise services.StaleFigure(f"مبلغ «تسویه حقوق کامل» {format_amount(q.amount)} ریال است. آن را ببینید و "
                                           "دوباره «ثبت پرداخت» را بزنید.", q)
        else:
            try:
                amount = parse_amount(p.get("amount", ""))
            except ValueError as err:
                raise BusinessError(f"مبلغ: {err}")
        src = PaymentSource.objects.filter(location=request.location, pk=p.get("source") or 0).first() \
            if (p.get("source") or "").isdigit() else None
        if src is None:
            raise BusinessError("منبع پرداخت (کارت / نقد) را انتخاب کنید.")
        with transaction.atomic():
            parts, msgs = services.record_staff_payment(
                request, location=request.location, employee=e, kind=p.get("kind", ""), source=src, day=day,
                amount=amount, salary_month=services.parse_month(p.get("salary_month")), note=p.get("note", ""),
                shown=shown, client_token=p.get("client_token"))
            gate = prewarn.saved(request, parts[0], prechecks.staff(request.user, e, parts, msgs), request.location,
                                 repeat=once.is_repeat(parts[0]))                                     # T-107d (D-129)
    except services.StaleFigure as err:            # T-107a: nothing saved; the form opens again with the new figure
        return _detail(request, pk, refill(p, err.quote), f"{err} چیزی ذخیره نشد.")
    except once.FormUsed as err:                   # T-107a part 3: used before with other figures → a fresh token
        p = p.copy()
        p["client_token"] = once.new()
        return _detail(request, pk, p, str(err))
    except BusinessError as err:                   # T-107a: nothing typed is lost
        return _detail(request, pk, p, f"{err} چیزی ذخیره نشد.")
    messages.success(request, "؛ ".join(f"{x.description}: {format_amount(x.amount)} ریال" for x in parts) +
                     f" ثبت شد — از «{src.card_label}» کم شد و در حساب حقوق آمد.")
    tell(request, msgs, gate)
    x = parts[0]
    month = (x.salary_jyear, x.salary_jmonth) if x.salary_jyear else services.month_of(x.expense_date)
    return redirect(f"{back}?month={month[0]}/{month[1]:02d}")


def _day_form_values(p):
    """(day, kind, is_half, note, override) from a POST of the off / leave date form (T-051)."""
    try:
        day = jalali.parse(p.get("day") or "")
    except ValueError:
        raise BusinessError("تاریخ را انتخاب کنید.")
    return day, p.get("kind", ""), p.get("portion") == "half", p.get("note", ""), p.get("override") == "1"


@branch_access(allow_kitchen=True)
def attendance_days(request, pk, jy, jm):
    """T-051 (owner, D-061): off / leave of ONE month, entered per DATE. The month name is shown large; the dates
    already recorded are listed with edit / delete. GET ?edit=<row> opens a row in the form. POST = save (new or edit).
    The off rule refuses a manager; the owner sees the reasons and may confirm explicitly («override»)."""
    e = _emp(request, pk)
    if not 1 <= jm <= 12:
        raise Http404
    url = _url("days", request, e.pk, jy, jm)
    edit = None
    if (request.GET.get("edit") or request.POST.get("row") or "").isdigit():
        edit = get_object_or_404(AttendanceDay, pk=request.GET.get("edit") or request.POST.get("row"), employee=e,
                                 is_void=False)
    post, conflicts = {}, []
    if request.method == "POST":
        if not request.can_write:
            raise Http404
        post = request.POST
        try:
            day, kind, half, note, override = _day_form_values(post)
            row = services.save_attendance_day(request, employee=e, day=day, kind=kind, is_half=half, note=note,
                                               override=override, row=edit)
        except services.OffRuleError as err:
            conflicts = err.reasons
            messages.error(request, "ثبت نشد: " + " ".join(err.reasons))
        except BusinessError as err:
            messages.error(request, f"{err} چیزی ذخیره نشد.")
        else:
            messages.success(request, f"{row.get_kind_display()}{' (نیم‌روز)' if row.is_half and not _cashier_now(e) else ''} "
                                      f"{jalali.format_date(row.day)} ذخیره شد."
                             + (f" (با تأیید {OWNER} برخلاف قاعده‌ی آف — ثبت شد در سوابق)" if row.rule_override else ""))
            ry, rm = services.month_of(row.day)
            return redirect(_url("days", request, e.pk, ry, rm))
    rows = services.month_days_rows(e, jy, jm)
    off, leave, _ = services.month_off_leave(e, jy, jm, rows)
    absence, _ = services.month_absence(rows)                  # T-052 (D-062)
    a = services.Attendance.objects.filter(employee=e, jyear=jy, jmonth=jm).first()
    py, pm = services.shift_month(jy, jm, -1)
    ny, nm = services.shift_month(jy, jm, 1)
    start, _end = services.month_bounds(jy, jm)
    today = timezone.localdate()
    default_day = edit.day if edit else (today if services.month_of(today) == (jy, jm) else start)
    return render(request, "personnel/attendance_days.html", {
        "e": e, "jy": jy, "jm": jm, "rows": rows, "edit": edit, "month_label": services.month_label(jy, jm), "off": off, "leave": leave,
        "absence": absence, "old_counts": a if a is not None and (a.off_days or a.leave_days or a.absence_days) else None,
        "default_day": default_day, "post": post, "conflicts": conflicts,
        "can_override": request.user.is_owner and bool(conflicts), "url": url,
        # T-074 (finance-reviewer WARN): no «نیم‌روز» choice only for a cashier month from 1405/10/01 on
        "cashier_now": _cashier_now(e) and services.month_bounds(jy, jm)[1] >= services.CASHIER_FULL_DAY_FROM,
        "prev_url": _url("days", request, e.pk, py, pm), "next_url": _url("days", request, e.pk, ny, nm),
        "back_url": f"{_url('detail', request, e.pk)}?month={jy}/{jm:02d}"})


@branch_access(write=True, allow_kitchen=True)
def attendance_day_void(request, pk, jy, jm, row):
    """T-051: «حذف» one off / leave date = void (kept and audited)."""
    e = _emp(request, pk)
    back = _url("days", request, e.pk, jy, jm)
    if request.method != "POST":
        return redirect(back)
    d = get_object_or_404(AttendanceDay, pk=row, employee=e)
    try:
        services.void_attendance_day(request, row=d)
    except BusinessError as err:
        messages.error(request, str(err))
    else:
        messages.success(request, f"{d.get_kind_display()} {jalali.format_date(d.day)} حذف شد (در سوابق می‌ماند).")
    return redirect(back)


# ------------------------------------------------------------------ T-057: پاداش / جریمه / اضافه‌کاری, job roles

def _adj_values(p):
    """(kind, day, salary_month, amount, description) from a POST of the bonus / penalty / overtime form."""
    from apps.core.money import parse_amount
    try:
        day = jalali.parse(p.get("day") or "")
    except ValueError:
        raise BusinessError("تاریخ را انتخاب کنید.")
    kind = p.get("kind", "")
    amount = None
    if kind in (SalaryAdjustment.Kind.BONUS, SalaryAdjustment.Kind.PENALTY):
        try:
            amount = parse_amount(p.get("amount", ""))
        except ValueError as err:
            raise BusinessError(f"مبلغ: {err}")
    return kind, day, services.parse_month(p.get("salary_month")), amount, p.get("description", "")


@branch_access(allow_kitchen=True)
def adjustments(request, pk, jy, jm):
    """T-057 (owner, D-068 / D-069): «پاداش»، «جریمه» and — role «صندوقدار» only — «اضافه‌کاری (نیم‌روز)» of ONE salary
    month. Listed with edit / delete (void); GET ?edit=<row> opens a row in the form. Same pattern as off / leave."""
    e = _emp(request, pk)
    if not 1 <= jm <= 12:
        raise Http404
    url = _url("adjustments", request, e.pk, jy, jm)
    edit = None
    if (request.GET.get("edit") or request.POST.get("row") or "").isdigit():
        edit = get_object_or_404(SalaryAdjustment, pk=request.GET.get("edit") or request.POST.get("row"), employee=e,
                                 is_void=False)
    post = {}
    if request.method == "POST":
        if not request.can_write:
            raise Http404
        post = request.POST
        try:
            kind, day, sm, amount, desc = _adj_values(post)
            with transaction.atomic():
                row = services.save_adjustment(request, employee=e, kind=kind, day=day, salary_month=sm, amount=amount,
                                               description=desc, row=edit)
                prewarn.saved(request, row, prechecks.adjustment(row), request.location)                    # T-107d
        except BusinessError as err:
            messages.error(request, f"{err} چیزی ذخیره نشد.")
        else:
            from apps.core.money import format_amount
            ot = services.adjustment_amount(row) if row.amount is None else None
            money = (f"{format_amount(row.amount)} ریال" if row.amount is not None else
                     f"{row.ot_label if hasattr(row, 'ot_label') else ('۱ روز' if services.overtime_halves_of(row) == 2 else '۰٫۵ روز')} — "
                     + (f"{format_amount(ot)} ریال (محاسبه‌ی سیستم)" if ot is not None
                                     else "مبلغ ناقص (حقوق ماهانه ثبت نشده)"))
            messages.success(request, f"{row.get_kind_display()} {money} — ماه حقوق {row.salary_month_label} ذخیره شد.")
            return redirect(_url("adjustments", request, e.pk, row.salary_jyear, row.salary_jmonth))
    sal = services.month_salary(e, jy, jm)
    py, pm = services.shift_month(jy, jm, -1)
    ny, nm = services.shift_month(jy, jm, 1)
    start, _end = services.month_bounds(jy, jm)
    today = timezone.localdate()
    kinds = [(k, l) for k, l in SalaryAdjustment.Kind.choices
             if k != SalaryAdjustment.Kind.OVERTIME or services.was_ever_cashier(e) or (edit and edit.kind == k)]
    for x in sal.adjustments:
        x.shown_amount = None if (sal.pay_missing or sal.out_of_period) and x.amount is None \
            else services.adjustment_amount(x, sal.daily)
    return render(request, "personnel/adjustments.html", {
        "e": e, "jy": jy, "jm": jm, "sal": sal, "rows": sal.adjustments, "edit": edit, "post": post, "url": url,
        "month_label": services.month_label(jy, jm), "kinds": kinds,
        "cashier_ever": services.was_ever_cashier(e),
        "months": services.salary_month_choices(today if (jy, jm) <= services.month_of(today) else start),
        "month_value": f"{jy}/{jm:02d}",
        "default_day": edit.day if edit else (today if services.month_of(today) == (jy, jm) else start),
        "half_pay": services.overtime_pay(2 if services.month_bounds(jy, jm)[1] >= services.CASHIER_FULL_DAY_FROM else 1,
                                      sal.daily) if not sal.pay_missing else None,   # T-074: one full day from 1405/10/01
        "prev_url": _url("adjustments", request, e.pk, py, pm), "next_url": _url("adjustments", request, e.pk, ny, nm),
        "back_url": f"{_url('detail', request, e.pk)}?month={jy}/{jm:02d}"})


@branch_access(write=True, allow_kitchen=True)
def adjustment_void(request, pk, jy, jm, row):
    """T-057: «حذف» one bonus / penalty / overtime = void (kept and audited)."""
    e = _emp(request, pk)
    back = _url("adjustments", request, e.pk, jy, jm)
    if request.method != "POST":
        return redirect(back)
    x = get_object_or_404(SalaryAdjustment, pk=row, employee=e)
    try:
        services.void_adjustment(request, row=x)
    except BusinessError as err:
        messages.error(request, str(err))
    else:
        messages.success(request, f"{x.get_kind_display()} {jalali.format_date(x.day)} حذف شد (در سوابق می‌ماند).")
    return redirect(back)


@require_POST
@owner_required
def bonus_decide(request, pk):
    """T-073 (owner, D-092): one-click «تأیید» / «رد» of a pending bonus (owner dashboard or the adjustments page)."""
    from django.utils.http import url_has_allowed_host_and_scheme
    from apps.core.money import format_amount
    x = get_object_or_404(SalaryAdjustment.objects.select_related("employee"), pk=pk)
    approve = request.POST.get("decision") == "approve"
    if request.POST.get("decision") not in ("approve", "reject"):
        messages.error(request, "تصمیم نامعتبر است.")
    else:
        try:
            services.decide_bonus(request, row=x, approve=approve)
        except BusinessError as err:
            messages.error(request, str(err))
        else:
            messages.success(request, f"پاداش {format_amount(x.amount)} ریال «{x.employee.full_name}» "
                                      + ("تأیید شد و در حقوق حساب می‌شود." if approve else "رد شد (حساب نمی‌شود)."))
    nxt = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        nxt = reverse("owner:dashboard") + "#pending-bonuses"
    return redirect(nxt)


# (Superseded 1405/09/27, T-058 / D-070: the owner's «نقش‌های شغلی» page `roles` removed.)


# ------------------------------------------------------------------ T-106 part 4 (owner, D-124): «اصلاح حقوق ماه‌های قبل»

@owner_required
def salary_fix_list(request):
    """Owner only: every person whose earlier months get another salary from the edit log than the one used now.
    Reads only; one person at a time on the next page."""
    from . import salary_fix
    rows = [{"e": e, "months": len(d), "loc": e.location} for e, d in salary_fix.waiting()]
    return render(request, "personnel/salary_fix_list.html", {"rows": rows})


@owner_required
def salary_fix_person(request, pk):
    """Owner only, ONE person: the changes from the log, the affected months now / after, the payments recorded after
    the change (shown only, ✎ to fix by hand), the choice, a PREVIEW, then the confirmation. Also the only way to
    correct a wrongly typed salary of an earlier month later on (opened from the person's «بیشتر»)."""
    from django.db.models import prefetch_related_objects
    from apps.personnel.models import SalaryReview
    from . import salary_fix
    e = get_object_or_404(Employee.objects.select_related("location"), pk=pk)
    prefetch_related_objects([e], "periods", "openings")
    changes = salary_fix.log_changes(e)
    diffs = salary_fix.open_differences(e, changes)
    rows = salary_fix.form_rows(e, changes)
    proposed = {r.key: r.amount for r in rows}
    for r in rows:
        r.orig = r.amount                     # T-107a part 4: what the row holds now — tells touched fields from untouched
    choice = SalaryReview.Choice.APPLY
    stage, error = "form", ""
    if request.method == "POST":
        choice = request.POST.get("choice") or SalaryReview.Choice.APPLY
        try:
            if choice == SalaryReview.Choice.KEEP:
                proposed = {}
            else:
                proposed = salary_fix.parse_rows(e, request.POST, changes)
            months = salary_fix.preview(e, proposed, changes)
            tok = salary_fix.token(e, proposed, choice, months, changes)
            if request.POST.get("action") == "confirm":
                if request.POST.get("token") != tok:
                    error = "از زمان پیش‌نمایش داده‌ها تغییر کرده است؛ پیش‌نمایش تازه را ببینید و دوباره تأیید کنید."
                    stage = "preview"
                else:
                    salary_fix.confirm(request, employee=e, choice=choice, proposed=proposed,
                                       preview_token=tok)
                    messages.success(request, f"اصلاح حقوق ماه‌های قبل «{e.full_name}» ثبت شد."
                                     if choice == SalaryReview.Choice.APPLY else
                                     f"ثبت شد: ماه‌های قبل «{e.full_name}» همین می‌ماند.")
                    return redirect("owner:salary_fix")
            else:
                stage = "preview"
        except salary_fix.StalePreview as err:
            error, stage = str(err), "preview"
            months = salary_fix.preview(e, proposed, changes)
            tok = salary_fix.token(e, proposed, choice, months, changes)
        except BusinessError as err:
            error, stage = str(err), "form"
        if stage == "form":
            months, tok = [], ""
        for r in rows:                        # the form shows what was typed
            if r.key in proposed:
                r.amount = proposed[r.key]
    else:
        months, tok = salary_fix.preview(e, proposed, changes), ""
    hire = e.hire_date or (min((p.start_date for p in e.periods.all()), default=None))
    add_choices = []
    if hire:
        m, cur = services.month_of(hire), services.month_of(timezone.localdate())
        while m <= cur:
            add_choices.append((f"{m[0]}/{m[1]:02d}", services.month_label(*m)))
            m = services.shift_month(*m, 1)
    return render(request, "personnel/salary_fix_person.html", {
        "e": e, "changes": changes, "diffs": diffs, "rows": rows, "months": months, "stage": stage, "token": tok,
        "current_change": salary_fix.current_change(e, proposed) if stage == "preview" else None,
        "choice": choice, "error": error, "choices": SalaryReview.Choice, "add_choices": add_choices,
        "add_month": request.POST.get("add_month", "") if request.method == "POST" else "",
        "add_amount": request.POST.get("add_amount", "") if request.method == "POST" else "",
        "person_url": reverse("personnel:detail", args=[e.location.code, e.pk])})
