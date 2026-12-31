"""Owner-only pages for the public website's content. Every view is owner_required (checked on the server), and
every change goes through apps/website/services.py, which refuses non-owners again."""
import functools
import json
from pathlib import Path

from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.permissions import owner_required as _owner_required
from apps.branch.services import BusinessError
from apps.core.jalali import to_fa_digits as fa
from apps.core.models import AuditLog
from apps.core.money import format_amount
from . import services
from .build import HEAD_SECTION, Site
from .fields import ALL, GROUP_LABELS, show
from .models import SiteImage, SiteRelease
from .source import PAGE_LABELS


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
    site = services.draft_site()
    return render(request, "website/home.html", {
        "draft": services.get_draft(), "release": services.latest_release(), "changes": services.pending_changes(),
        "left_out": site.left_out, "notes": site.notes})


# ------------------------------------------------------------------ forms: menu, packs, branches (many values, one save)

# The photo box shows a chosen photo before it is sent (blob:); everything else as on every page of the app.
EDITOR_CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; font-src 'self'; "
              "connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'self'; "
              "form-action 'self'")


def _editor_page(request, template, ctx, status=200):
    resp = render(request, template, {**ctx, "pending": len(services.pending_changes())}, status=status)
    resp["Content-Security-Policy"] = EDITOR_CSP
    return resp


def _rows(f, posted=None):
    """A field with the text of its input."""
    if posted is not None and f.key in posted:
        raw = posted[f.key]
    elif f.kind == "price":
        raw = format_amount(f.value) if isinstance(f.value, int) else ""
    else:
        raw = "\n".join(f.value) if f.kind == "lines" else f.value
    return {"f": f, "raw": raw, "help": _help(f), "long": f.kind == "lines" or len(str(raw)) > 60}


def _help(f):
    return {"url": "نشانی کامل، با https://"}.get(f.kind, f.help)


def _form_page(request, template, name, wanted, build):
    """GET: the form. POST: every posted field of the form is checked and saved together, or nothing is."""
    site, posted, error = services.draft_site(), None, ""
    fields = [f for f in site.fields.values() if wanted(f)]
    if request.method == "POST":
        posted = {f.key: request.POST[f.key][:4000] for f in fields if f.kind != "photo" and f.key in request.POST}
        try:
            result = services.save_values(request, posted)
        except BusinessError as e:
            error = str(e)
        else:
            n = len(result["changes"])
            messages.success(request, f"{fa(n)} تغییر ذخیره شد." if n else "تغییری نبود.")
            for w in dict.fromkeys(result["warnings"]):
                messages.warning(request, w)
            return redirect(f"website:{name}")
    rows = {f.key: _rows(f, posted) for f in fields}
    return _editor_page(request, template, {**build(site, rows), "error": error})


def _sections(rows):
    out = {}
    for r in rows:
        out.setdefault(r["f"].section, []).append(r)
    return [{"title": t, "rows": x} for t, x in out.items()]


@owner_required
def menu(request):
    """Name and prices of each dish are in sight; its other texts and its photo open on tap."""
    def build(site, rows):
        labels = {c["id"]: c["label"] for c in site.data["menu"].get("categories", [])}
        by_dish = {}
        for r in rows.values():
            p = r["f"].key.split(".")
            if p[0] in ("dish", "row"):
                by_dish.setdefault(p[1] if p[0] == "dish" else p[2], []).append(r)
        dishes = []
        for it in site.data["menu"]["items"]:
            mine = by_dish[it["id"]]
            dishes.append({"name": it["name"], "category": labels.get(it.get("category"), ""),
                           "prices": [r for r in mine if r["f"].kind == "price"],
                           "photo": next(r["f"] for r in mine if r["f"].kind == "photo"),
                           "texts": [r for r in mine if r["f"].kind == "text"],
                           "changed": any(r["f"].changed for r in mine)})
        return {"dishes": dishes, "titles": [r for r in rows.values() if r["f"].key.startswith("sec.")]}
    return _form_page(request, "website/menu.html", "menu", lambda f: f.group == "menu-data", build)


@owner_required
def packs(request):
    return _form_page(request, "website/fields.html", "packs", lambda f: f.group == "packs-data",
                      lambda site, rows: {"title": "پک‌های VIP", "sections": _sections(rows.values()), "see": "vip"})


@owner_required
def info(request):
    """Name, address, phone, hours and map of each branch, and Instagram: ONE place, changed everywhere on the site."""
    return _form_page(request, "website/fields.html", "info", lambda f: f.group == "contact",
                      lambda site, rows: {"title": "شعبه‌ها و تماس", "sections": _sections(rows.values()), "see": "branches",
                                          "intro": "هرچه این‌جا عوض شود، در همه‌ی صفحه‌ها، پایین سایت، فرم نظرات و گوگل عوض می‌شود."})


# ------------------------------------------------------------------ lists: texts and photos by page, with search

def _by_page(site, wanted):
    groups = []
    for f in site.fields.values():
        if f.group in ("packs-data", "menu-data", "contact") and f.kind != "photo":
            continue
        if wanted(f) and f.group not in [g["id"] for g in groups]:
            groups.append({"id": f.group, "label": GROUP_LABELS.get(f.group) or PAGE_LABELS.get(f.group)
                           or site.data_label(f.group), "sections": {}})
        if wanted(f):
            next(g for g in groups if g["id"] == f.group)["sections"].setdefault(f.section, []).append(f)
    order = {g: n for n, g in enumerate(["index", ALL, "menu-data", "packs-data", *PAGE_LABELS])}
    for g in groups:
        head = g["sections"].pop(HEAD_SECTION, None)
        g["sections"] = [{"title": t, "fields": x, "closed": False} for t, x in g["sections"].items()]
        if head:
            g["sections"].append({"title": HEAD_SECTION, "fields": head, "closed": True})
    return sorted(groups, key=lambda g: order.get(g["id"], 99))


@owner_required
def texts(request):
    site = services.draft_site()
    photo_texts = {f.alt_key for f in site.fields.values() if f.alt_key} | {f.show_key for f in site.fields.values() if f.show_key}
    return _editor_page(request, "website/texts.html", {
        "groups": _by_page(site, lambda f: f.kind != "photo" and f.key not in photo_texts)})


@owner_required
def images(request):
    site = services.draft_site()
    groups = _by_page(site, lambda f: f.kind == "photo")
    return _editor_page(request, "website/images.html", {"groups": groups, "library": SiteImage.objects.all()})


# ------------------------------------------------------------------ the edit box: one field (JSON)

def _json(view):
    """Owner only, answers JSON; a refused value is {"ok": false, "error": …}."""
    @functools.wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            return JsonResponse({"ok": True, **view(request, *args, **kwargs)})
        except BusinessError as e:
            return JsonResponse({"ok": False, "error": str(e)}, status=400)
    return owner_required(wrapped)


def _thing(f):
    """Fields that belong together in the box: a dish with its menu rows, a pack, a branch, a photo with its description."""
    p = f.key.split(".")
    return f"dish.{p[2]}" if p[0] == "row" else f.related


@_json
def field(request):
    site = services.draft_site()
    f = site.fields.get(request.GET.get("key", ""))
    if f is None:
        raise BusinessError("این متن یا عکس در سایت پیدا نشد. صفحه را تازه کنید.")
    near = [x for x in site.fields.values() if x.key != f.key and (
        (_thing(f) and _thing(x) == _thing(f)) or x.key in (f.alt_key, f.show_key) or f.key in (x.alt_key, x.show_key)
        or (f.section == HEAD_SECTION and x.section == HEAD_SECTION and x.group == f.group))]
    out = {"key": f.key, "kind": f.kind, "label": f.label, "where": f.where, "changed": f.changed, "help": _help(f),
           "value": _rows(f)["raw"], "original": show(f, f.default), "options": f.options, "ratio": f.ratio or "4/3", "fit": f.fit,
           "base": len(str(f.default)) if f.kind == "text" else 0, "everywhere": f.group in (ALL, "contact") and f.kind != "photo",
           "rows": 3 if f.inner or f.kind == "lines" or len(str(f.default)) > 60 else 1,
           "related": [{"key": x.key, "label": x.label, "shown": x.shown[:80]} for x in near]}
    if f.inner and "[" in str(f.default):
        out["help"] = "کلمه‌های داخل [ ] پیوند هستند. می‌توانید نوشته‌ی آن‌ها را عوض کنید، ولی خود [ ] را پاک نکنید."
    elif f.inner:
        out["help"] = "هر سطر، روی سایت هم یک سطر جدا است."
    if f.kind == "photo":
        out["jpeg"] = f.key == "share.photo"                   # WhatsApp and Telegram show a jpeg everywhere
        out["url"] = reverse("website:preview_path", args=[f.value]) if f.value else ""
        out["library"] = [{"path": im.site_path, "title": im.title or im.original_name,
                           "url": reverse("website:preview_path", args=[im.site_path])} for im in SiteImage.objects.all()[:60]]
    return {"field": out}


@require_POST
@_json
def save(request):
    key = request.POST.get("key", "")
    if request.POST.get("revert") == "1":
        result = services.save_values(request, {}, revert=[key])
    else:
        result = services.save_values(request, {key: request.POST.get("value", "")[:4000]})
    return {"warning": " ".join(dict.fromkeys(result["warnings"]))}


@require_POST
@_json
def upload(request):
    """A photo straight to its place; without a key it only goes to the library."""
    if not request.FILES.get("file"):
        raise BusinessError("عکسی انتخاب نشده است.")
    services.upload_photo(request, request.FILES["file"], request.POST.get("key", ""))
    return {"warning": ""}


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


PREVIEW_EDIT = ("document.addEventListener('DOMContentLoaded', function () {{ var a = document.createElement('a');"
                " a.textContent = '✎ ویرایش همین صفحه'; a.href = {base} + (location.pathname.split('/').pop() || 'index.html');"
                " a.setAttribute('style', 'position:fixed;top:calc(10px + env(safe-area-inset-top, 0px));left:12px;z-index:2147483647;"
                "display:inline-flex;align-items:center;min-height:44px;padding:0 16px;border-radius:999px;background:#4a0f20;"
                "color:#f7f0e1;border:2px solid #d8b16f;font:700 16px Vazirmatn,Tahoma,sans-serif;text-decoration:none');"
                " document.body.appendChild(a); }});\n")
EDITOR_DIR = Path(__file__).parent / "editor"
EDITOR_FILES = {"edit.js": "text/javascript; charset=utf-8", "edit.css": "text/css; charset=utf-8"}


def preview_script(back_url, edit_url=""):
    out = PREVIEW_FLAG + PREVIEW_BACK.format(url=json.dumps(back_url)).encode("utf-8")
    return out + (PREVIEW_EDIT.format(base=json.dumps(edit_url)).encode("utf-8") if edit_url else b"")


def _secure(resp, csp=PREVIEW_CSP):
    resp["Content-Security-Policy"] = csp
    resp["X-Robots-Tag"] = "noindex, nofollow"
    resp["X-Frame-Options"] = "SAMEORIGIN"
    return resp


def _serve(content, path, edit_url=""):
    if path == "__preview__.js" or path.endswith("/__preview__.js"):     # T-088: also from a page in a sub-folder
        return _secure(HttpResponse(preview_script(reverse("website:home"), edit_url),
                                    content_type="application/javascript; charset=utf-8"))
    got = services.render_path(content, path)
    if got is None:
        raise Http404
    body, ctype = got
    if ctype.startswith("text/html"):
        # The preview flag runs before the site's own script, so forms never send anything from a preview.
        body = body.replace(b"<head>", b'<head>\n<script src="__preview__.js"></script>', 1)
    return _secure(HttpResponse(body, content_type=ctype))


@owner_required
def preview(request, path="index.html"):
    """The site built from the DRAFT. Only the owner can open it; nothing here is public."""
    return _serve(services.get_draft().content, path, reverse("website:edit"))


@owner_required
def edit(request, path="index.html"):
    """T-108 «ویرایش روی خود سایت»: the draft with the key of its field on every text and photo, and the edit box.
    The blocks app.js would fill are already filled by the server (same markup), so the keys stay on them."""
    site = services.draft_site()
    if path == "__edit_flag__.js":
        return _secure(HttpResponse("window.__DORIN_PREVIEW__ = true; window.__DORIN_STATIC__ = true;",
                                    content_type="text/javascript; charset=utf-8"))
    stem = path.removesuffix(".html")
    if not path.endswith(".html") or stem not in site.pages:
        return _serve(site, path)
    pages = [[p, PAGE_LABELS.get(p) or site.data_label(p)] for p in site.pages]
    head = render_to_string("website/_editor_head.html", {"page": stem, "pages": json.dumps(pages, ensure_ascii=False)}, request)
    body = site.page(stem, edit=True).replace("<head>", '<head>\n<script src="__edit_flag__.js"></script>\n' + head, 1)
    return _secure(HttpResponse(body), PREVIEW_CSP.replace("img-src 'self' data:", "img-src 'self' data: blob:"))


@owner_required
def editor_file(request, name):
    """The edit script / style: only for the owner, never a public static file and never in the exported site."""
    if name not in EDITOR_FILES:
        raise Http404
    return HttpResponse((EDITOR_DIR / name).read_bytes(), content_type=EDITOR_FILES[name])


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
            return redirect("website:published", release.number)
    site = services.draft_site()
    return render(request, "website/publish.html", {"changes": services.pending_changes(), "left_out": site.left_out,
                                                    "notes": site.notes})


@owner_required
def published(request, number):
    """What is left to do after publishing: one big download button and the short guide."""
    release = get_object_or_404(SiteRelease, number=number)
    return render(request, "website/published.html", {"release": release, "left_out": Site(release.content).left_out})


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
