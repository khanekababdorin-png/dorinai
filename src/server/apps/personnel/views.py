"""Tab «پرسنل» of every branch dashboard (T-011). branch_access scopes every page to ONE branch on the server:
another branch -> 404, central manager -> no access; writes need the branch's own manager or the owner."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.permissions import branch_access
from apps.branch.services import BusinessError
from apps.core import jalali
from apps.core.models import AuditLog
from . import services
from .forms import AttendanceForm, DeactivateForm, EmployeeForm
from .models import Employee


def _emp(request, pk):
    return get_object_or_404(Employee, pk=pk, location=request.location)


def _url(name, request, *args):
    return reverse(f"personnel:{name}", args=[request.location.code, *args])


def _apply_errors(form, err):
    for k, msg in getattr(err, "fields", {}).items():
        form.add_error(k if k in form.fields else None, msg)
    if not getattr(err, "fields", None):
        form.add_error(None, str(err))


@branch_access()
def employee_list(request):
    rows = [{"e": e, "nid": services.mask(e.national_id), "card": services.mask(e.card_number),
             "sheba": services.mask(e.sheba)}
            for e in Employee.objects.filter(location=request.location)]
    return render(request, "personnel/list.html", {"rows": rows})


@branch_access(write=True)
def employee_new(request):
    form = EmployeeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            e = services.create_employee(request, location=request.location, data=form.cleaned_data)
        except BusinessError as err:
            _apply_errors(form, err)
        else:
            messages.success(request, f"کارمند «{e.full_name}» ثبت شد.")
            return redirect(_url("detail", request, e.pk))
    return render(request, "personnel/form.html", {"form": form, "title": "ثبت کارمند جدید",
                                                   "back_url": _url("list", request)})


@branch_access(write=True)
def employee_edit(request, pk):
    e = _emp(request, pk)
    initial = {k: getattr(e, k) for k in services.FIELDS}
    form = EmployeeForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            services.update_employee(request, employee=e, data=form.cleaned_data)
        except BusinessError as err:
            _apply_errors(form, err)
        else:
            messages.success(request, "مشخصات کارمند ذخیره شد.")
            return redirect(_url("detail", request, e.pk))
    return render(request, "personnel/form.html", {"form": form, "title": f"ویرایش کارمند «{e.full_name}»",
                                                   "employee": e, "back_url": _url("detail", request, e.pk)})


@branch_access(write=True)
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
        "hint": "کارمند حذف نمی‌شود؛ سوابق، خرج‌ها و حقوق ماه‌های قبل او باقی می‌ماند و دیگر در پیشنهاد خرج‌ها نمی‌آید."})


def _month_from_query(request):
    raw = request.GET.get("month", "")
    try:
        jy, jm = (int(x) for x in jalali.to_ascii_digits(raw).split("/")[:2])
        if 1 <= jm <= 12 and 1300 < jy < 1600:
            return jy, jm
    except ValueError:
        pass
    return services.month_of(timezone.localdate())


@branch_access()
def employee_detail(request, pk):
    e = _emp(request, pk)
    jy, jm = _month_from_query(request)
    sal = services.month_salary(e, jy, jm)
    can_att = request.can_write and services.can_edit_month(request.user, request.location, jy, jm) and not sal.before_hire
    att_form = None
    if can_att:
        a = sal.attendance
        att_form = AttendanceForm(initial={"off_days": a.off_days, "leave_days": a.leave_days,
                                           "absence_days": a.absence_days, "note": a.note} if a else None)
    py, pm = services.shift_month(jy, jm, -1)
    ny, nm = services.shift_month(jy, jm, 1)
    cur = services.month_of(timezone.localdate())
    return render(request, "personnel/detail.html", {
        "e": e, "sal": sal, "att_form": att_form, "describe": services.describe(sal),
        "att_url": _url("attendance", request, e.pk, jy, jm),
        "prev_month": f"{py}/{pm:02d}", "next_month": f"{ny}/{nm:02d}" if (ny, nm) <= cur else "",
        "history": AuditLog.objects.filter(object_type="Employee", object_id=str(e.pk)).select_related("actor")})


@branch_access(write=True)
def attendance_edit(request, pk, jy, jm):
    e = _emp(request, pk)
    back = f"{_url('detail', request, e.pk)}?month={jy}/{jm:02d}"
    if request.method != "POST" or not 1 <= jm <= 12:
        return redirect(back)
    form = AttendanceForm(request.POST)
    if not form.is_valid():
        messages.error(request, "تعداد روزها را درست وارد کنید (عدد صفر یا بیشتر).")
        return redirect(back)
    d = form.cleaned_data
    try:
        services.save_attendance(request, employee=e, jy=jy, jm=jm, off_days=d["off_days"], leave_days=d["leave_days"],
                                 absence_days=d["absence_days"], note=d["note"])
    except BusinessError as err:
        messages.error(request, str(err))
    else:
        messages.success(request, f"حضور و غیاب {services.month_label(jy, jm)} ذخیره شد.")
    return redirect(back)
