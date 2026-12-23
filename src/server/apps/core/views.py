from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET

from apps.core.assets import assets_version
from apps.core.models import Location
import json


@login_required
def home(request):
    u = request.user
    if u.is_owner:
        return redirect("owner:dashboard")
    if u.is_branch_manager and u.location and u.location.branch_ops_enabled:
        return redirect("home:dashboard")       # T-084 (owner): the new home (was T-028: «گزارش صندوق», now one tap away)
    if u.is_central_manager:                                    # T-012
        return redirect("office:home")
    if u.is_accountant:                                         # T-077 (D-097): view only
        return redirect("accountant:home")
    if u.is_partner:                                            # T-084: the new home (T-059 switcher stays on top)
        first = Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True).first()
        return redirect("home:dashboard") if first else redirect("office:home")
    return render(request, "core/not_ready.html")


@require_GET
@cache_control(max_age=3600)
def manifest(request):
    data = {
        "name": "خانه کباب دُرین — سامانه مدیریت",   # T-041: «DORIN AI» removed (owner)
        "short_name": "دُرین",
        "lang": "fa", "dir": "rtl",
        "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#fbf8f2", "theme_color": "#4a0f20",
        "icons": [
            {"src": static("icons/icon-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png"},
            {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    return HttpResponse(json.dumps(data, ensure_ascii=False), content_type="application/manifest+json; charset=utf-8")


@require_GET
def service_worker(request):
    # Served from the site root so its scope covers the whole app.
    with open(__import__("pathlib").Path(__file__).resolve().parent.parent.parent / "static" / "js" / "sw.js",
              encoding="utf-8") as f:
        body = f.read().replace("__ASSETS__", assets_version())    # T-041: new static files → new worker
        resp = HttpResponse(body, content_type="application/javascript; charset=utf-8")
    resp["Cache-Control"] = "no-cache"
    return resp


@require_GET
def offline(request):
    # Rendered as anonymous: this page is cached by the service worker and must hold no user data.
    from django.contrib.auth.models import AnonymousUser
    return render(request, "core/offline.html", {"user": AnonymousUser()})


def error_403(request, exception=None):
    return render(request, "core/error.html", {"code": 403, "message": "شما به این بخش دسترسی ندارید."}, status=403)


def error_404(request, exception=None):
    return render(request, "core/error.html", {"code": 404, "message": "صفحه‌ی موردنظر پیدا نشد."}, status=404)


# ------------------------------------------------------------------ smart autocomplete (apps/core/suggest.py)

def _suggest_response(request, key, scope, location=None):
    from django.http import Http404, JsonResponse
    from . import suggest
    spec = suggest.REGISTRY.get(key)
    if spec is None or spec.scope != scope:
        raise Http404
    q = (request.GET.get("q") or "")[:100]
    return JsonResponse({"suggestions": suggest.suggest(key, q, location, user=request.user)})


def branch_suggest(request, location_code, key):
    """Suggestions for a branch form, only for a user who may write in that branch. Texts are shared by all branches
    (owner 1405/09/22) except `shared=False` keys (apps/core/suggest.py)."""
    from apps.accounts.permissions import branch_access

    @branch_access(write=True)
    def inner(req):
        return _suggest_response(req, key, "branch", req.location)
    return require_GET(inner)(request, location_code)


def owner_suggest(request, key):
    from apps.accounts.permissions import owner_required

    @owner_required
    def inner(req):
        return _suggest_response(req, key, "owner")
    return require_GET(inner)(request)
