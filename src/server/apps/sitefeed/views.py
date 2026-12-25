"""T-081 (owner, D-098): OWNER ONLY (owner_required: managers / partners 403, central manager 404; the accountant is
closed by AccountantGuard). The dashboard loads `panel` AFTER it opens, so a slow or missing website never slows it."""
import logging

from django.shortcuts import render
from django.views.decorators.cache import never_cache

from apps.accounts.permissions import owner_required
from . import services
from .models import SiteComment

LIST_LIMIT = 200
logger = logging.getLogger(__name__)


def _period(request):
    p = request.GET.get("period") or "1m"
    return p if p in services.PERIODS else "1m"


def _context(request):
    services.refresh()                                    # at most once every 10 minutes; never raises
    st = services.state()
    period = _period(request)
    try:
        chart, chart_failed = services.chart(st.stats, period), False
    except Exception:                                     # T-088: a bad statistics copy never hides the comments button
        logger.exception("site feed chart failed")
        chart, chart_failed = None, True
    return {"configured": services.configured(), "st": st, "period": period, "periods": services.PERIODS,
            "chart": chart, "chart_failed": chart_failed, "new_count": services.unseen_count(),
            "stored": SiteComment.objects.count(), "latest": list(SiteComment.objects.all()[:5])}


@owner_required
@never_cache
def panel(request):
    """The dashboard's site section (an HTML fragment, fetched by app.js after the page opened)."""
    return render(request, "sitefeed/_panel.html", _context(request))


@owner_required
@never_cache
def page(request):
    """The same section as a normal page (period links work without JavaScript). T-092b (owner): «آمار بازدید سایت» in
    the owner's «بیشتر» menu; here the charts stand above the comments (the dashboard panel keeps its order)."""
    return render(request, "sitefeed/page.html", {**_context(request), "full_page": True})


@owner_required
@never_cache
def comments(request):
    """Every stored comment, newest first; the new ones are marked, then counted as seen (opened by the owner)."""
    services.refresh()
    items = list(SiteComment.objects.all()[:LIST_LIMIT])
    for c in items:
        c.is_new = c.seen_at is None
    services.mark_seen([c.pk for c in items if c.is_new])
    return render(request, "sitefeed/comments.html", {"items": items, "st": services.state(),
                                                      "configured": services.configured(),
                                                      "total": SiteComment.objects.count(), "limit": LIST_LIMIT})
