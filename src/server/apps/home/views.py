"""T-084 (owner): the new home page. Display and navigation only — no form posts here; every button goes to an
existing page / action that keeps its own server-side checks."""
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render

from apps.core import jalali
from . import services


def render_home(request):
    """Shared by `dashboard` (partner, branch managers) and owner:dashboard (owner, owner_required)."""
    day = None
    raw = request.GET.get("date")
    if raw:                                   # an explicit day (e.g. from a link) wins over the 15:00 rule
        try:
            day = jalali.parse(raw)
        except ValueError:
            day = None
    ctx = services.build(request.user, day=day)
    from apps.warehouse.access import sees_warehouse
    ctx["warehouse"] = sees_warehouse(request.user)          # T-091: the «انبار» window
    from apps.finance.shares import groups_for
    ctx["shares_link"] = bool(groups_for(request.user))      # T-100: «سهم خروج‌ها» (finance.shares decides who sees)
    if ctx["warehouse"] and (request.user.is_owner or request.user.is_partner):      # T-093b: central's last count
        from apps.warehouse import access, parts, stock
        central = next((p for p in access.all_places() if parts.is_on("stock", p)), None)
        ctx["stock_remind"] = stock.count_reminder(central) if central else None
    return render(request, "home/home.html", ctx)


@login_required
def dashboard(request):
    """Partner and branch managers. The owner has owner:dashboard (same page); everyone else: 404 (the central
    manager and the accountant keep their own pages)."""
    u = request.user
    if u.is_owner:
        from django.shortcuts import redirect
        return redirect("owner:dashboard")
    if not services.sees_home(u):
        raise Http404
    return render_home(request)


@login_required
def flag_seen(request, pk):
    """T-087 (owner, D-102): «دیدم» on an item of «خرج‌های نیاز به بررسی» — owner and partners only (POST). Hides the
    item for this user; never changes the expense or any figure. A branch the user may not see → 404."""
    from django.shortcuts import get_object_or_404, redirect
    from apps.branch.models import Expense, ExpenseFlagSeen
    from apps.core.nexturl import safe_next
    u = request.user
    if request.method != "POST" or not (u.is_owner or u.is_partner):
        raise Http404
    e = get_object_or_404(Expense, pk=pk, location__in=services.home_locations(u))
    ExpenseFlagSeen.objects.get_or_create(user=u, expense=e)
    return redirect(safe_next(request) or ("owner:dashboard" if u.is_owner else "home:dashboard"))
