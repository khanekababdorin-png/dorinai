"""
Website content: one controlled source for the public site and the owner dashboard.

Flow:  owner edits -> SiteDraft (never public) -> preview (owner only) -> «انتشار در سایت» -> SiteRelease (immutable)
       -> export_release(): a complete static site in WEBSITE_EXPORT_DIR/releases/<n>/ (+ a zip) ready to upload.

T-108: the site is always built from the CURRENT source (src/website) with the owner's values on top (merge.py,
build.Site), so an export never undoes a newer change of the site. Beside each zip lies the fingerprint of the source it
was built from; a later download rebuilds the package when the source has changed.
"""
import io
import json
import mimetypes
import re
import shutil
import zipfile
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit
from apps.core.names import named
from . import merge, source
from .build import Site
from .models import SiteDraft, SiteImage, SiteRelease
from .slots import bake_page, image_slots, library_image, stale_overrides, text_slots, valid_image_path  # noqa: F401
from .source import (DATA_NAMES, EXPORT_EXCLUDE, PAGE_LABELS, excluded as _excluded, pages, source_dir,  # noqa: F401
                     source_html, source_json, source_ready)

ALLOWED_IMAGES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
_MAGIC = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/webp": (b"RIFF",)}


def default_content() -> dict:
    """The site exactly as it is in the source (= the current public site)."""
    c = {name: source_json(name) for name in DATA_NAMES}
    c["texts"], c["images"] = {}, {}
    return c


# ------------------------------------------------------------------ draft and releases

def latest_release():
    return SiteRelease.objects.order_by("-number").first()


def published_content() -> dict:
    r = latest_release()
    return r.content if r else default_content()


def get_draft() -> SiteDraft:
    d = SiteDraft.objects.first()
    if d is None:
        d = SiteDraft.objects.create(content=published_content(), base_release=latest_release())
    return d


def draft_site() -> Site:
    """The site as it would be with the draft, on the current source."""
    return Site(get_draft().content)


def pending_changes() -> list[str]:
    """What the draft would change on the published site, in words."""
    return changes_between(published_content(), get_draft().content)


def changes_between(old: dict, new: dict) -> list[str]:
    a, b = Site(old), Site(new)
    return describe_changes({**a.data, "texts": old.get("texts"), "images": old.get("images")},
                            {**b.data, "texts": new.get("texts"), "images": new.get("images")})


def has_unpublished_changes() -> bool:
    return bool(pending_changes())


def _save_draft(request, draft, action, summary, before=None, after=None):
    draft.updated_by, draft.updated_at = request.user, timezone.now()
    draft.save()
    audit.log(request, action, obj=draft, summary=summary[:300], before=before, after=after)


def _require_owner(user):
    if not user.is_owner:
        raise BusinessError(named("مدیریت محتوای سایت فقط با مالک است."))


@transaction.atomic
def update_section(request, name: str, new_value, summary: str):
    """Replace one data section (menu / packs / branches / site) of the DRAFT."""
    _require_owner(request.user)
    if name not in DATA_NAMES:
        raise BusinessError("بخش نامعتبر است.")
    draft = SiteDraft.objects.select_for_update().get(pk=get_draft().pk)
    before = draft.content.get(name)
    changes = describe_changes({name: Site(draft.content).data[name]}, {name: new_value})
    if not changes:
        return draft, []
    new_value = merge.keep_left_out(name, new_value, before)
    draft.content[name] = new_value
    _save_draft(request, draft, "website.draft_update", f"پیش‌نویس سایت: {summary} — {len(changes)} تغییر",
                before={name: before}, after={name: new_value})
    return draft, changes


@transaction.atomic
def set_overrides(request, kind: str, values: dict, summary: str):
    """kind = "texts" | "images". values = {key: new value or "" to go back to the source}."""
    _require_owner(request.user)
    page_slots = {}
    for key in values:
        page = key.split(".")[0]
        if page not in page_slots:
            if page not in pages():
                raise BusinessError("صفحه نامعتبر است.")
            slots = text_slots(page) if kind == "texts" else image_slots(page)
            page_slots[page] = {s.key: s for s in slots}
    draft = SiteDraft.objects.select_for_update().get(pk=get_draft().pk)
    current = dict(draft.content.get(kind) or {})
    before = dict(current)
    for key, value in values.items():
        slot = page_slots[key.split(".")[0]].get(key)
        if slot is None:
            raise BusinessError("مورد انتخاب‌شده در صفحه پیدا نشد.")
        orig = slot.text if kind == "texts" else slot.src
        value = (value or "").strip()
        if not value or value == orig:
            current.pop(key, None)
        else:
            current[key] = {"orig": orig, "value": value}
    if current == before:
        return 0
    draft.content[kind] = current
    n = sum(1 for k in set(current) | set(before) if current.get(k) != before.get(k))
    _save_draft(request, draft, "website.draft_update", f"پیش‌نویس سایت: {summary} — {n} تغییر",
                before={kind: before}, after={kind: current})
    return n


@transaction.atomic
def discard_draft(request):
    """Throws away every unpublished change: the draft becomes the published version again."""
    _require_owner(request.user)
    draft = SiteDraft.objects.select_for_update().get(pk=get_draft().pk)
    pub = published_content()
    changes = changes_between(pub, draft.content)
    if draft.content == pub:
        raise BusinessError("پیش‌نویس تغییری ندارد.")
    before = draft.content
    draft.content, draft.base_release = pub, latest_release()
    _save_draft(request, draft, "website.draft_discard", f"لغو پیش‌نویس سایت ({len(changes)} تغییر کنار گذاشته شد)",
                before={"changes": changes}, after=None)
    return changes


@transaction.atomic
def publish(request, note: str, confirmed: bool):
    """Only with the owner's explicit confirmation. Creates an immutable release and builds its static export."""
    _require_owner(request.user)
    if not confirmed:
        raise BusinessError("برای انتشار، تأیید صریح لازم است.")
    draft = SiteDraft.objects.select_for_update().get(pk=get_draft().pk)
    changes = changes_between(published_content(), draft.content)
    if not changes:
        raise BusinessError("تغییری برای انتشار وجود ندارد.")
    number = (SiteRelease.objects.aggregate(m=Max("number"))["m"] or 0) + 1
    release = SiteRelease.objects.create(number=number, content=draft.content, note=note.strip()[:300],
                                         created_by=request.user)
    draft.base_release = release
    draft.save(update_fields=["base_release"])
    audit.log(request, "website.publish", obj=release,
              summary=f"انتشار نسخه‌ی {number} سایت ({len(changes)} تغییر). {note}"[:300],
              after={"number": number, "changes": changes[:200],
                     "left_out": [f"{x.where}: {x.value}" for x in Site(release.content).left_out]})
    transaction.on_commit(lambda: export_release(release))
    return release


@transaction.atomic
def drop_left_out(request) -> int:
    """The owner puts away the values that have no place on the site any more (publish page). Kept in the audit log."""
    _require_owner(request.user)
    draft = SiteDraft.objects.select_for_update().get(pk=get_draft().pk)
    left = Site(draft.content).left_out
    if left:
        draft.content = merge.without(draft.content, [x.path for x in left])
        _save_draft(request, draft, "website.draft_update",
                    f"پیش‌نویس سایت: {len(left)} مقدار بدون جا کنار گذاشته شد",
                    before={"left_out": [f"{x.where}: {x.value}" for x in left]})
    return len(left)


# ------------------------------------------------------------------ images

def check_image(f):
    import os
    ext = os.path.splitext(f.name or "")[1].lower()
    if ext not in ALLOWED_IMAGES:
        raise BusinessError("فقط تصویر jpg، png یا webp.")
    if f.size == 0 or f.size > settings.UPLOAD_MAX_MB * 1024 * 1024:
        raise BusinessError(f"حجم تصویر باید بیشتر از صفر و حداکثر {settings.UPLOAD_MAX_MB} مگابایت باشد.")
    ctype = ALLOWED_IMAGES[ext]
    head = f.read(16)
    f.seek(0)
    if not any(head.startswith(m) for m in _MAGIC[ctype]):
        raise BusinessError("محتوای فایل با تصویر هم‌خوانی ندارد.")
    return ctype


@transaction.atomic
def upload_image(request, f, title=""):
    _require_owner(request.user)
    ctype = check_image(f)
    img = SiteImage(original_name=f.name[:255], content_type=ctype, size=f.size, title=title.strip()[:200],
                    uploaded_by=request.user)
    img.file.save(f.name, f, save=False)
    img.save()
    audit.log(request, "website.image_upload", obj=img, summary=f"بارگذاری تصویر سایت «{img.original_name}»",
              after={"path": img.site_path, "title": img.title})
    return img


# ------------------------------------------------------------------ files: preview, export, download

def render_path(content, path: str):
    """(bytes, content_type) of one file of the site built from `content` (a saved content or a Site), or None."""
    path = path.lstrip("/") or "index.html"
    if ".." in Path(path).parts:
        return None
    site = content if isinstance(content, Site) else Site(content)
    body = site.build(path)
    if body is not None:
        return body, {".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8",
                      ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}[Path(path).suffix]
    img = library_image(path)
    if img is not None:
        with img.file.open("rb") as fh:
            return fh.read(), img.content_type
    f = source.source_file(path)
    if f is None:
        return None
    ctype = {".woff2": "font/woff2", ".webp": "image/webp"}.get(f.suffix) or mimetypes.guess_type(f.name)[0]
    return f.read_bytes(), ctype or "application/octet-stream"


def release_dir(release) -> Path:
    return Path(settings.WEBSITE_EXPORT_DIR) / "releases" / str(release.number)


def release_zip(release) -> Path:
    """The package of a release, built from the current source. Rebuilt when it is missing or when the source of the
    site has changed since it was made (T-108: a zip from the day of publishing undid newer site changes)."""
    out = release_dir(release)
    package, stamp = out.with_suffix(".zip"), out.with_suffix(".source")
    if not (package.exists() and stamp.exists() and stamp.read_text(encoding="ascii") == source.fingerprint()):
        export_release(release)
    return package


def export_release(release, out: Path | None = None) -> Path:
    """Write the complete static site of a release: the current source + every generated file + used library images."""
    out = Path(out) if out else release_dir(release)
    mark = source.fingerprint()
    tmp = out.with_name(out.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    shutil.copytree(source_dir(), tmp, ignore=shutil.ignore_patterns(*EXPORT_EXCLUDE))
    site = Site(release.content)
    used = set()
    for path in site.generated():
        body = site.build(path)
        (tmp / path).write_bytes(body)
        used |= set(re.findall(rb"img/(u/\d+\.(?:jpg|png|webp))", body))
    for name in sorted(p.decode() for p in used):
        img = library_image(f"assets/img/{name}")
        if img:
            (tmp / "assets" / "img" / "u").mkdir(parents=True, exist_ok=True)
            with img.file.open("rb") as fh:
                (tmp / "assets" / "img" / name).write_bytes(fh.read())
    if out.exists():
        shutil.rmtree(out)
    tmp.rename(out)
    # A zip of the same files, for upload to the host, and the fingerprint of the source it was built from.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(out).as_posix())
    out.with_suffix(".zip").write_bytes(buf.getvalue())
    out.with_suffix(".source").write_text(mark, encoding="ascii")
    return out


# ------------------------------------------------------------------ change summary (for the owner)

def _fmt_price(v):
    from apps.core.money import format_amount
    return f"{format_amount(v)} ریال" if isinstance(v, int) else str(v)


def describe_changes(old: dict, new: dict) -> list[str]:
    """Human-readable list of what differs between two content documents (Persian)."""
    out = []
    if "menu" in old or "menu" in new:
        oi = {i["id"]: i for i in (old.get("menu") or {}).get("items", [])}
        for it in (new.get("menu") or {}).get("items", []):
            o = oi.get(it["id"])
            if o is None:
                out.append(f"غذای جدید: {it['name']}")
                continue
            if o.get("name") != it.get("name"):
                out.append(f"نام غذا: «{o.get('name')}» ← «{it.get('name')}»")
            if (o.get("description") or "") != (it.get("description") or ""):
                out.append(f"توضیح «{it['name']}» تغییر کرد")
            if o.get("image") != it.get("image"):
                out.append(f"تصویر «{it['name']}» تغییر کرد")
            for k, v in enumerate(it.get("variants", [])):
                ov = (o.get("variants") or [])[k] if k < len(o.get("variants") or []) else {}
                if ov.get("price_rial") != v.get("price_rial"):
                    out.append(f"قیمت «{it['name']} — {v.get('label')}»: {_fmt_price(ov.get('price_rial'))} ← {_fmt_price(v.get('price_rial'))}")
                if ov.get("label") != v.get("label"):
                    out.append(f"عنوان قیمت «{it['name']}»: «{ov.get('label')}» ← «{v.get('label')}»")
    if "packs" in old or "packs" in new:
        op = {p["id"]: p for p in (old.get("packs") or {}).get("packs", [])}
        for p in (new.get("packs") or {}).get("packs", []):
            o = op.get(p["id"], {})
            for field, label in (("name", "نام پک"), ("contents", "محتوای پک"), ("image", "تصویر پک")):
                if o.get(field) != p.get(field):
                    out.append(f"{label} «{p['name']}» تغییر کرد")
            if o.get("price_rial") != p.get("price_rial"):
                out.append(f"قیمت پک «{p['name']}»: {_fmt_price(o.get('price_rial'))} ← {_fmt_price(p.get('price_rial'))}")
        if (old.get("packs") or {}).get("common") != (new.get("packs") or {}).get("common"):
            out.append("اقلام مشترک پک‌ها تغییر کرد")
    for name, label in (("site", "اطلاعات سایت"), ("branches", "اطلاعات شعب")):
        if (name in old or name in new) and old.get(name) != new.get(name):
            out.append(f"{label} تغییر کرد")
    for kind, label in (("texts", "متن"), ("images", "تصویر صفحه")):
        o, n = old.get(kind) or {}, new.get(kind) or {}
        for key in sorted(set(o) | set(n)):
            if o.get(key) != n.get(key):
                page = key.split(".")[0]
                out.append(f"{label} در «{PAGE_LABELS.get(page, page)}» تغییر کرد")
    return out
