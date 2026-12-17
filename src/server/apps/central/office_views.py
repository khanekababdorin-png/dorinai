"""T-012 (owner 1405/09/23): the central manager's dashboard «داشبورد مرکزی».

One tab per branch, generated from the database (active branches with a dashboard) — never hard-coded. In each tab:
«ثبت فاکتور» (date, amount, optional number/note), the invoices the central office recorded with their status and
the branch's correction reason, and the invoices the branch recorded that wait for central confirmation.
(Superseded 1405/09/26 (2026-12-17), T-055 / D-042: «NO balance or debt is shown here».) The branch's debt to central
is shown read-only (amount + status, `services.balance`); its details and actions stay with the branch and the owner.
Layout is ready for a future warehouse tab (itemised invoices); no warehouse code exists."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import central_office_required
from apps.branch.forms import VoidForm
from apps.branch.services import BusinessError, edit_window_message
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.core.money import format_amount
from . import services
from .forms import CentralInvoiceForm, RejectForm
from .models import CentralInvoice


def branches():
    return Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True).order_by("sort_order", "id")


def office_tab_items():
    """[(label, url, url-name prefix)] — one tab per branch (used by the nav for the central manager);
    T-049 (D-058): + «پرسنل مرکزی» (the central kitchen's staff, the shared personnel pages)."""
    items = [(f"شعبه {b.name}", reverse("office:branch", args=[b.code]), f"office:{b.code}") for b in branches()]
    kitchen = Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True).first()
    if kitchen is not None:
        items.append(("پرسنل مرکزی", reverse("personnel:list", args=[kitchen.code]), "personnel:"))
    return items


def _branch(code):
    return get_object_or_404(branches(), code=code)


def _url(loc):
    return reverse("office:branch", args=[loc.code])


@central_office_required
def home(request):
    first = branches().first()
    if first is None:
        return render(request, "core/not_ready.html")
    return redirect("office:branch", code=first.code)


@central_office_required
def branch(request, code):
    loc = _branch(code)
    form = CentralInvoiceForm(request.POST or None, initial={"invoice_date": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        try:
            inv = services.save_central_invoice(request, location=loc, data=form.cleaned_data)
        except BusinessError as e:
            form.add_error("invoice_date" if "روز" in str(e) or "تاریخ" in str(e) else None, str(e))
        else:
            messages.success(request, f"فاکتور {format_amount(inv.amount)} ریال برای شعبه {loc.name} ثبت شد و در "
                                      f"انتظار تأیید شعبه است.")
            return redirect(_url(loc))
    own = CentralInvoice.objects.filter(location=loc, created_side=CentralInvoice.Side.CENTRAL).select_related("created_by")[:50]
    for i in own:
        i.can_edit = services.can_modify(request.user, i)
    return render(request, "central/office_branch.html", {
        "loc": loc, "form": form, "own": own, "awaiting": services.awaiting(request.user, loc),
        # T-055 (owner; D-042 «central manager MAY see branch debt to central», PILOT D2): read-only, the ONE balance
        "balance": services.balance(loc),
        # T-050 (owner): ALL tabs incl. «پرسنل مرکزی» (it was filtered out, so the owner had no way to central staff here)
        "office_tabs": [{"label": l, "url": u, "active": u == _url(loc)} for l, u, _ in office_tab_items()],
        "window_hint": edit_window_message()})


def _invoice(code, pk):
    loc = _branch(code)
    return loc, get_object_or_404(CentralInvoice, pk=pk, location=loc)


@central_office_required
def invoice_edit(request, code, pk):
    loc, inv = _invoice(code, pk)
    if inv.created_side != CentralInvoice.Side.CENTRAL or not services.can_modify(request.user, inv):
        messages.error(request, "این فاکتور قابل اصلاح نیست (باطل‌شده، ثبت‌شده توسط شعبه، یا خارج از بازه‌ی مجاز).")
        return redirect(_url(loc))
    form = CentralInvoiceForm(request.POST or None, initial={k: getattr(inv, k) for k in services.CENTRAL_INVOICE_FIELDS})
    if request.method == "POST" and form.is_valid():
        try:
            services.save_central_invoice(request, location=loc, invoice=inv, data=form.cleaned_data)
        except BusinessError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, "فاکتور اصلاح شد و دوباره در انتظار تأیید شعبه است (نسخه‌ی قبلی در سوابق ماند).")
            return redirect(_url(loc))
    history = AuditLog.objects.filter(object_type="CentralInvoice", object_id=str(inv.pk)).select_related("actor")
    return render(request, "central/office_form.html", {
        "form": form, "title": f"اصلاح فاکتور مرکزی — شعبه {loc.name}", "back_url": _url(loc), "inv": inv,
        "history": history})


@central_office_required
def invoice_void(request, code, pk):
    loc, inv = _invoice(code, pk)
    form = VoidForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            if inv.created_side != CentralInvoice.Side.CENTRAL and not request.user.is_owner:
                raise BusinessError("فاکتوری را که شعبه ثبت کرده فقط خود شعبه باطل می‌کند.")
            services.void_invoice(request, inv, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "فاکتور باطل شد (حذف نشده و در سوابق باقی می‌ماند).")
        return redirect(_url(loc))
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "ابطال فاکتور مرکزی", "back_url": _url(loc),
        "what": f"شعبه {loc.name} — {format_amount(inv.amount)} ریال — {jalali.format_date(inv.invoice_date)}"})


@central_office_required
@require_POST
def invoice_confirm(request, code, pk):
    """Reverse direction: an invoice recorded by the BRANCH waits for central confirmation."""
    loc, inv = _invoice(code, pk)
    try:
        services.confirm_invoice(request, inv)
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "فاکتور ثبت‌شده‌ی شعبه تأیید شد.")
    return redirect(_url(loc))


@central_office_required
def invoice_reject(request, code, pk):
    loc, inv = _invoice(code, pk)
    form = RejectForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.reject_invoice(request, inv, form.cleaned_data["reason"])
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "درخواست اصلاح برای شعبه ثبت شد.")
        return redirect(_url(loc))
    return render(request, "branch/void_confirm.html", {
        "form": form, "title": "درخواست اصلاح فاکتور ثبت‌شده‌ی شعبه", "back_url": _url(loc),
        "what": f"شعبه {loc.name} — {format_amount(inv.amount)} ریال — {jalali.format_date(inv.invoice_date)}"})
