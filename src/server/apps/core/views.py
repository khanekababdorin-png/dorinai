from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET
import json


@login_required
def home(request):
    u = request.user
    if u.is_owner:
        return redirect("owner:dashboard")
    if u.is_branch_manager and u.location and u.location.branch_ops_enabled:
        return redirect("branch:dashboard", location_code=u.location.code)
    return render(request, "core/not_ready.html")


@require_GET
@cache_control(max_age=3600)
def manifest(request):
    data = {
        "name": "خانه کباب دُرین — DORIN AI",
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
        resp = HttpResponse(f.read(), content_type="application/javascript; charset=utf-8")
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
