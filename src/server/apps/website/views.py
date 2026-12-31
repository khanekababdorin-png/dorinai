"""Owner-only pages for the public website's content. Every view is owner_required (checked on the server), and
every change goes through apps/website/services.py, which refuses non-owners again."""
import copy
import hashlib

from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

import functools

from apps.accounts.permissions import owner_required as _owner_required
from apps.branch.services import BusinessError
from apps.core.jalali import to_fa_digits as fa
from apps.core.models import AuditLog
from apps.core.money import format_amount, parse_amount
from . import services
from .build import Site
from .models import SiteImage, SiteRelease


def owner_required(view):
    """owner_required + T-029: when the public-site source folder (settings.WEBSITE_SOURCE_DIR) is missing on the
    server, show a clear page instead of «Server Error 500» (dorin-update did not copy src/website before T-029)."""
    @functools.wraps(view)
    def wrapped(request, *args, **kwargs):
        if not services.source_ready():
            return render(request, "website/missing_source.html", {"path": services.source_dir()}, status=503)
        return view(request, *args, **kwargs)
    return _owner_required(wrapped)


def _home():
    return redirect("website:home")


@owner_required
def home(request):
    return render(request, "website/home.html", {
        "draft": services.get_draft(), "release": services.latest_release(), "changes": services.pending_changes(),
        "left_out": services.draft_site().left_out})


# ------------------------------------------------------------------ menu: names, descriptions, prices

@owner_required
def menu(request):
    current = services.draft_site().data["menu"]
    items = current["items"]
    labels = {c["id"]: c["label"] for c in current.get("categories", [])}
    errors = []
    if request.method == "POST":
        new = copy.deepcopy(current)
        for it in new["items"]:
            name = request.POST.get(f"name-{it['id']}", "").strip()
            if not name:
                errors.append(f"نام «{it['name']}» خالی است.")
            else:
                it["name"] = name[:120]
            it["description"] = request.POST.get(f"desc-{it['id']}", "").strip()[:300]
            for k, v in enumerate(it["variants"]):
                raw = request.POST.get(f"price-{it['id']}-{k}", "")
                try:
                    v["price_rial"] = parse_amount(raw, allow_zero=False)
                except ValueError as e:
                    errors.append(f"قیمت «{name or it['name']} — {v['label']}»: {e}")
        if not errors:
            try:
                _, changes = services.update_section(request, "menu", new, "منو (نام، توضیح و قیمت غذاها)")
            except BusinessError as e:
                errors.append(str(e))
            else:
                messages.success(request, f"در پیش‌نویس ذخیره شد ({fa(len(changes))} تغییر). روی سایت اثری ندارد تا منتشر کنید.")
                return redirect("website:menu")
    rows = [{"item": it, "category": labels.get(it.get("category"), ""),
             "variants": [{"k": k, "v": v, "raw": request.POST.get(f"price-{it['id']}-{k}") if errors else format_amount(v["price_rial"])}
                          for k, v in enumerate(it["variants"])]} for it in items]
    return render(request, "website/menu.html", {"rows": rows, "errors": errors})


@owner_required
def packs(request):
    current = services.draft_site().data["packs"]
    errors = []
    if request.method == "POST":
        new = copy.deepcopy(current)
        for p in new["packs"]:
            name = request.POST.get(f"name-{p['id']}", "").strip()
            if not name:
                errors.append(f"نام پک «{p['name']}» خالی است.")
            else:
                p["name"] = name[:120]
            p["contents"] = [l.strip()[:200] for l in request.POST.get(f"contents-{p['id']}", "").splitlines() if l.strip()]
            try:
                p["price_rial"] = parse_amount(request.POST.get(f"price-{p['id']}", ""), allow_zero=False)
            except ValueError as e:
                errors.append(f"قیمت پک «{name or p['name']}»: {e}")
        new["common"] = [l.strip()[:200] for l in request.POST.get("common", "").splitlines() if l.strip()]
        if not errors:
            _, changes = services.update_section(request, "packs", new, "پک‌های VIP")
            messages.success(request, f"در پیش‌نویس ذخیره شد ({fa(len(changes))} تغییر).")
            return redirect("website:packs")
    return render(request, "website/packs.html", {"packs": current, "errors": errors})


@owner_required
def info(request):
    """Site info (hours, Instagram) and branch details (address, phone, hours)."""
    data = services.draft_site().data
    errors = []
    if request.method == "POST":
        site = copy.deepcopy(data["site"])
        site["hours"] = request.POST.get("site-hours", "").strip()[:100] or site.get("hours", "")
        br = copy.deepcopy(data["branches"])
        for b in br["branches"]:
            for f in ("name", "address", "phoneDisplay", "hours"):
                val = request.POST.get(f"{f}-{b['id']}", "").strip()
                if not val:
                    errors.append(f"«{b['name']}»: همه‌ی فیلدها لازم است.")
                    break
                b[f] = val[:200]
            digits = "".join(ch for ch in b.get("phoneDisplay", "") if ch.isdigit())
            from apps.core.jalali import to_ascii_digits
            b["phone"] = to_ascii_digits(digits)
        if not errors:
            services.update_section(request, "site", site, "اطلاعات سایت")
            services.update_section(request, "branches", br, "اطلاعات شعب")
            messages.success(request, "در پیش‌نویس ذخیره شد.")
            return redirect("website:info")
    return render(request, "website/info.html", {"site": data["site"], "branches": data["branches"]["branches"],
                                                 "errors": errors})


# ------------------------------------------------------------------ page texts

def _footer_id(text):
    return "footer-" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


@owner_required
def texts(request):
    draft = services.get_draft()
    current = draft.content.get("texts") or {}
    groups, footer = [], {}
    for page in services.pages():
        items = []
        for s in services.text_slots(page):
            value = current.get(s.key, {}).get("value", s.text) if current.get(s.key, {}).get("orig") == s.text else s.text
            if s.area == "footer":
                f = footer.setdefault(_footer_id(s.text), {"id": _footer_id(s.text), "orig": s.text, "value": value, "keys": []})
                f["keys"].append(s.key)
                continue
            items.append({"slot": s, "value": value, "changed": value != s.text})
        groups.append({"page": page, "label": services.PAGE_LABELS.get(page, page), "items": items})
    if request.method == "POST":
        values = {}
        for g in groups:
            for i in g["items"]:
                if f"t-{i['slot'].key}" in request.POST:
                    values[i["slot"].key] = request.POST[f"t-{i['slot'].key}"][:2000]
        for f in footer.values():
            if f"t-{f['id']}" in request.POST:
                for key in f["keys"]:
                    values[key] = request.POST[f"t-{f['id']}"][:2000]
        try:
            n = services.set_overrides(request, "texts", values, "متن صفحات")
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, f"در پیش‌نویس ذخیره شد ({fa(n)} تغییر)." if n else "تغییری نبود.")
        return redirect("website:texts")
    return render(request, "website/texts.html", {"groups": groups, "footer": list(footer.values())})


# ------------------------------------------------------------------ images

@owner_required
def images(request):
    draft = services.get_draft()
    data = services.draft_site().data
    current = draft.content.get("images") or {}
    if request.method == "POST" and request.FILES.get("file"):
        try:
            img = services.upload_image(request, request.FILES["file"], request.POST.get("title", ""))
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, f"تصویر «{img.original_name}» به کتابخانه اضافه شد. اکنون می‌توانید آن را به هر جایگاه بدهید.")
        return redirect("website:images")
    if request.method == "POST":
        page_values, menu_new, packs_new = {}, None, None
        for key, val in request.POST.items():
            if not key.startswith("img-") or not val:
                continue
            target = key[4:]
            if val != "__source__" and not services.valid_image_path(val):
                messages.error(request, "تصویر انتخاب‌شده معتبر نیست.")
                return redirect("website:images")
            if target.startswith("item:"):
                menu_new = menu_new or copy.deepcopy(data["menu"])
                for it in menu_new["items"]:
                    if it["id"] == target[5:] and val != "__source__":
                        it["image"] = val
            elif target.startswith("pack:"):
                packs_new = packs_new or copy.deepcopy(data["packs"])
                for p in packs_new["packs"]:
                    if p["id"] == target[5:] and val != "__source__":
                        p["image"] = val
            else:
                page_values[target] = "" if val == "__source__" else val
        try:
            if menu_new is not None:
                services.update_section(request, "menu", menu_new, "تصویر غذاها")
            if packs_new is not None:
                services.update_section(request, "packs", packs_new, "تصویر پک‌ها")
            if page_values:
                services.set_overrides(request, "images", page_values, "تصاویر صفحات")
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, "تصاویر در پیش‌نویس ذخیره شد.")
        return redirect("website:images")
    library = list(SiteImage.objects.all())
    page_groups = []
    for page in services.pages():
        slots = [{"slot": s, "current": current[s.key]["value"] if current.get(s.key, {}).get("orig") == s.src else s.src}
                 for s in services.image_slots(page)]
        if slots:
            page_groups.append({"label": services.PAGE_LABELS.get(page, page), "slots": slots})
    return render(request, "website/images.html", {
        "library": library, "page_groups": page_groups,
        "items": [i for i in data["menu"]["items"]], "packs": data["packs"]["packs"]})


# ------------------------------------------------------------------ preview (draft or a release), publish, discard, history

PREVIEW_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
               "img-src 'self' data:; media-src 'self'; font-src 'self'; connect-src 'self'; frame-ancestors 'self'; "
               "form-action 'none'; base-uri 'self'")
PREVIEW_FLAG = (b"/* DORIN preview */ window.__DORIN_PREVIEW__ = true;\n"
                b"document.addEventListener('DOMContentLoaded', function () { var d = document.createElement('div');"
                b" d.textContent = '\\u067e\\u06cc\\u0634\\u200c\\u0646\\u0645\\u0627\\u06cc\\u0634 \\u2014 \\u0647\\u0646\\u0648\\u0632 \\u0645\\u0646\\u062a\\u0634\\u0631 \\u0646\\u0634\\u062f\\u0647';"
                b" d.setAttribute('style', 'position:fixed;left:12px;bottom:90px;z-index:99;background:#5A1523;color:#F7F0E1;"
                b"padding:6px 14px;border-radius:999px;font:600 14px Vazirmatn,Tahoma,sans-serif;box-shadow:0 6px 18px rgba(0,0,0,.3)');"
                b" document.body.appendChild(d); });\n")
# T-088 (owner): an always visible «بازگشت به برنامه» button on every preview page (also in the app installed on the
# phone's home screen, where there is no browser back button). It exists ONLY in this preview script, which only the
# owner's preview route serves and injects — never in the public website or in the exported files.
PREVIEW_BACK = ("document.addEventListener('DOMContentLoaded', function () {{ var a = document.createElement('a');"
                " a.href = {url}; a.textContent = '→ بازگشت به برنامه';"
                " a.setAttribute('data-dorin-back', '1'); a.setAttribute('role', 'button');"
                " a.setAttribute('style', 'position:fixed;top:calc(10px + env(safe-area-inset-top, 0px));right:12px;z-index:2147483647;"
                "display:inline-flex;align-items:center;min-height:44px;padding:0 16px;border-radius:999px;background:#F7F0E1;"
                "color:#5A1523;border:2px solid #5A1523;font:700 15px Vazirmatn,Tahoma,sans-serif;text-decoration:none;"
                "box-shadow:0 6px 18px rgba(0,0,0,.35)');"
                " a.addEventListener('click', function (e) {{ if (window.opener && !window.opener.closed) {{"
                " e.preventDefault(); try {{ window.opener.focus(); }} catch (x) {{}} window.close();"
                " setTimeout(function () {{ location.href = a.href; }}, 300); }} }});"
                " document.body.appendChild(a); }});\n")


def preview_script(back_url):
    import json
    return PREVIEW_FLAG + PREVIEW_BACK.format(url=json.dumps(back_url)).encode("utf-8")


def _serve(content, path):
    if path == "__preview__.js" or path.endswith("/__preview__.js"):     # T-088: also from a page in a sub-folder
        resp = HttpResponse(preview_script(reverse("website:home")), content_type="application/javascript; charset=utf-8")
    else:
        got = services.render_path(content, path)
        if got is None:
            raise Http404
        body, ctype = got
        if ctype.startswith("text/html"):
            # The preview flag runs before the site's own script, so forms never send anything from a preview.
            body = body.replace(b"<head>", b'<head>\n<script src="__preview__.js"></script>', 1)
        resp = HttpResponse(body, content_type=ctype)
    resp["Content-Security-Policy"] = PREVIEW_CSP
    resp["X-Robots-Tag"] = "noindex, nofollow"
    resp["X-Frame-Options"] = "SAMEORIGIN"
    return resp


@owner_required
def preview(request, path="index.html"):
    """The site built from the DRAFT. Only the owner can open it; nothing here is public."""
    return _serve(services.get_draft().content, path)


@owner_required
def release_preview(request, number, path="index.html"):
    return _serve(get_object_or_404(SiteRelease, number=number).content, path)


@owner_required
def publish(request):
    if request.method == "POST" and request.POST.get("action") == "drop":
        n = services.drop_left_out(request)
        messages.success(request, f"{fa(n)} مقدار بدون جا کنار گذاشته شد. متن آن‌ها در تاریخچه می‌ماند.")
        return redirect("website:publish")
    if request.method == "POST":
        try:
            release = services.publish(request, request.POST.get("note", ""), request.POST.get("confirm") == "yes")
        except BusinessError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, f"نسخه‌ی {fa(release.number)} ساخته شد. حالا بسته‌ی آن را دریافت و روی هاست بارگذاری کنید.")
            return redirect("website:history")
    return render(request, "website/publish.html", {"changes": services.pending_changes(),
                                                    "left_out": services.draft_site().left_out})


@owner_required
@require_POST
def discard(request):
    try:
        changes = services.discard_draft(request)
    except BusinessError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, f"پیش‌نویس لغو شد؛ {fa(len(changes))} تغییر کنار گذاشته شد. سایت منتشرشده دست نخورد.")
    return _home()


@owner_required
def history(request):
    log = AuditLog.objects.filter(action__startswith="website.").select_related("actor")[:200]
    return render(request, "website/history.html", {"releases": SiteRelease.objects.select_related("created_by"), "log": log})


@owner_required
def release_download(request, number):
    release = get_object_or_404(SiteRelease, number=number)
    left_out = Site(release.content).left_out
    if left_out and request.GET.get("ok") != "1":        # say clearly what is not in the package, then give it
        return render(request, "website/download_note.html", {"release": release, "left_out": left_out})
    return FileResponse(open(services.release_zip(release), "rb"), as_attachment=True,
                        filename=f"dorin-site-v{number}.zip", content_type="application/zip")
