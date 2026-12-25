"""T-077 (owner, D-097): the accountant's VIEW-ONLY pages. Every number comes from the existing functions (the same
the owner sees): the branch pages themselves (cash report, cards, expenses, counterparties) are reused as they are,
and these pages only add a branch + date picker, central's debt to central counterparties
(`parties.services.central_supplier_debts`, the owner dashboard's list) and the central invoices sent to each branch
with their status. No form here writes anything (accounts.middleware.AccountantGuard refuses every POST)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.central.models import CentralInvoice
from apps.core import jalali
from apps.core.models import Location
from apps.parties.services import central_supplier_debts

SECTIONS = [("cash", "گزارش صندوق", "branch:cash"), ("cards", "کارت‌ها و موجودی", "finance:cards"),
            ("expenses", "خرج‌کرد", "branch:expense_list"), ("parties", "بدهی به طرف‌حساب‌ها", "parties:suppliers")]


def accountant_required(view):
    """The accountant (and the owner, to see what the accountant sees). Everyone else: 404."""
    @login_required
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_accountant or request.user.is_owner):
            raise Http404
        return view(request, *args, **kwargs)
    wrapper.__name__ = view.__name__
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


@accountant_required
def home(request):
    """Branch + date picker; choosing both opens that branch's page on that date."""
    day = _day(request)
    locs = branches()
    code, key = request.GET.get("branch"), request.GET.get("section")
    loc = next((b for b in locs if b.code == code), None)
    if loc is not None and key in {k for k, _, _ in SECTIONS}:
        return redirect(section_url(loc, key, day))
    return render(request, "accountant/home.html", {
        "day": day, "branches": [{"loc": b, "links": [(label, section_url(b, k, day)) for k, label, _ in SECTIONS]}
                                 for b in locs],
        "sections": SECTIONS})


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
    if loc is not None:
        qs = qs.filter(location=loc)
    return render(request, "accountant/invoices.html", {
        "day": day, "branches": locs, "loc": loc, "invoices": list(qs), "month_start": jalali.month_start(day)})
