"""Owner dashboard: sales and expenses of the three branches on one page. Nothing else (by decision)."""
from datetime import timedelta

from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone

from apps.accounts.permissions import owner_required
from apps.branch import services
from apps.core import jalali
from apps.core.audit import ACTION_LABELS
from apps.core.models import AuditLog, Location


@owner_required
def dashboard(request):
    today = timezone.localdate()
    day = today
    raw = request.GET.get("date")
    if raw:
        try:
            day = jalali.parse(raw)
        except ValueError:
            pass
    branches = []
    for loc in Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True):
        s = services.day_summary(loc, day) if loc.branch_ops_enabled else None
        branches.append({"location": loc, "summary": s})

    def total(attr):
        vals = [getattr(b["summary"], attr) for b in branches if b["summary"] and getattr(b["summary"], attr) is not None]
        return {"value": sum(vals) if vals else None, "count": len(vals), "of": len(branches)}

    return render(request, "owner/dashboard.html", {
        "day": day, "is_today": day == today, "prev_day": day - timedelta(days=1),
        "next_day": day + timedelta(days=1), "branches": branches,
        "total_sales": total("sales"), "total_expenses": total("expenses"),
        "updated_at": timezone.localtime()})


@owner_required
def audit_log(request):
    qs = AuditLog.objects.select_related("actor", "location")
    action = request.GET.get("action", "")
    if action in ACTION_LABELS:
        qs = qs.filter(action=action)
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    return render(request, "owner/audit_log.html", {"page": page, "action": action, "actions": ACTION_LABELS})
