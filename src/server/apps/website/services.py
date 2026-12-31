"""
Website content: one controlled source for the public site and the owner dashboard.

Flow:  owner edits -> SiteDraft (never public) -> preview (owner only) -> «انتشار در سایت» -> SiteRelease (immutable)
       -> export_release(): a complete static site in WEBSITE_EXPORT_DIR/releases/<n>/ (+ a zip) ready to upload.

T-108: the site is always built from the CURRENT source (src/website) with the owner's values on top (merge.py,
build.Site), so an export never undoes a newer change of the site. Beside each zip lies the fingerprint of the source it
was built from; a later download rebuilds the package when the source has changed.
"""
import copy
import io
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
from apps.core.jalali import to_ascii_digits
from apps.core.names import named
from . import merge, source
from .build import Site
from .fields import Field, clean, long_text, show
from .models import SiteDraft, SiteImage, SiteRelease
from .slots import image_slots, library_image, text_slots  # noqa: F401
from .source import (DATA_NAMES, EXPORT_EXCLUDE, PAGE_LABELS, excluded as _excluded, pages, source_dir,  # noqa: F401
                     source_html, source_json, source_ready)

ALLOWED_IMAGES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
_MAGIC = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/webp": (b"RIFF",)}


def default_content() -> dict:
    """The site exactly as it is in the source (= the current public site)."""
    c = {name: source_json(name) for name in DATA_NAMES}
    c["texts"], c["images"], c["edits"] = {}, {}, {}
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


def changes_between(old: dict, new: dict) -> list[dict]:
    """What differs between two saved contents, both built on the current source: {where, old, new, key, page}."""
    a, b = Site(old).fields, Site(new).fields
    return [{"key": k, "where": f.where, "page": f.page, "kind": f.kind, "old": show(f, a[k].value) if k in a else "خالی",
             "new": show(f, f.value)} for k, f in b.items() if k not in a or a[k].value != f.value]


def pending_changes() -> list[dict]:
    """What the draft would change on the published site, in words."""
    return changes_between(published_content(), get_draft().content)


def describe_changes(changes) -> list[str]:
    return [f"{c['where']}: «{c['old']}» ← «{c['new']}»" for c in changes]


def has_unpublished_changes() -> bool:
    return bool(pending_changes())


def _save_draft(request, draft, action, summary, before=None, after=None):
    draft.updated_by, draft.updated_at = request.user, timezone.now()
    draft.save()
    audit.log(request, action, obj=draft, summary=summary[:300], before=before, after=after)


def _require_owner(user):
    if not user.is_owner:
        raise BusinessError(named("مدیریت محتوای سایت فقط با مالک است."))


def _store(content: dict, site: Site, f: Field, value):
    """Write one value to where it is saved. value None = back to the original."""
    kind = f.store[0]
    if kind == "data":
        _store_data(content, site, f, f.orig if value is None else value)
        return
    rows = f.store[1] if kind in ("texts", "images") else [(f.store[1], f.orig)]
    place = content.setdefault(kind, {})
    for key, orig in rows:
        if value is None or value == f.default:
            place.pop(key, None)
        else:
            place[key] = {"orig": orig, "value": value}


def _store_data(content, site, f, value):
    _, section, row_id, name, *label = f.store
    data = content[section]
    if row_id is None:
        data[name] = value
        return
    rows = data[merge.LIST_OF[section]]
    row = next((r for r in rows if r.get("id") == row_id), None)
    if row is None:                                            # a dish the source got after this draft was saved
        row = copy.deepcopy(next(r for r in site.src[section][merge.LIST_OF[section]] if r["id"] == row_id))
        rows.append(row)
    if label:
        v = next((v for v in row["variants"] if v.get("label") == label[0]), None)
        if v is None:
            v = {"label": label[0]}
            row["variants"].append(v)
        v[name] = value
        return
    row[name] = value
    if name == "phoneDisplay":                                 # the number of the tel: link
        row["phone"] = re.sub(r"\D", "", to_ascii_digits(value))


@transaction.atomic
def save_values(request, values: dict, revert=()) -> dict:
    """The ONE way to change the draft: {field key: typed value}; `revert` = keys that go back to the original.
    Nothing is saved when one value is wrong. Returns {"changes": […], "warnings": […]}."""
    _require_owner(request.user)
    draft = SiteDraft.objects.select_for_update().get(pk=get_draft().pk)
    before = copy.deepcopy(draft.content)
    site, errors, warnings = Site(before), [], []
    content = copy.deepcopy(before)
    for key, raw in {**values, **{k: None for k in revert}}.items():
        f = site.fields.get(key)
        if f is None:
            raise BusinessError("این متن یا عکس در سایت پیدا نشد. صفحه را تازه کنید.")
        try:
            value = None if key in revert else clean(f, raw)
        except ValueError as e:
            errors.append(f"{f.where}: {e}")
            continue
        if f.kind == "photo" and value is not None and value != f.value and not library_image(value):
            errors.append(f"{f.where}: عکس انتخاب‌شده معتبر نیست.")
            continue
        if value != f.value or value is None:
            _store(content, site, f, value)
            if value is not None and long_text(f, value):
                warnings.append(long_text(f, value))
    if errors:
        raise BusinessError("\n".join(errors))
    changes = changes_between(before, content)
    if content != before:
        draft.content = content
        _save_draft(request, draft, "website.draft_update",
                    "پیش‌نویس سایت: " + ("؛ ".join(describe_changes(changes)) or "بدون تغییر دیده‌شدنی"),
                    before={c["key"]: c["old"] for c in changes}, after={c["key"]: c["new"] for c in changes})
    return {"changes": changes, "warnings": warnings}


@transaction.atomic
def discard_draft(request):
    """Throws away every unpublished change: the draft becomes the published version again."""
    _require_owner(request.user)
    draft = SiteDraft.objects.select_for_update().get(pk=get_draft().pk)
    pub = published_content()
    changes = describe_changes(changes_between(pub, draft.content))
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
    changes = describe_changes(changes_between(published_content(), draft.content))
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
    if not any(head.startswith(m) for m in _MAGIC[ctype]) or (ctype == "image/webp" and head[8:12] != b"WEBP"):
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


@transaction.atomic
def upload_photo(request, f, key=""):
    """Upload and, with a key, put it straight in its place of the draft."""
    title = ""
    if key:
        target = draft_site().fields.get(key)
        if target is None or target.kind != "photo":
            raise BusinessError("جای این عکس در سایت پیدا نشد. صفحه را تازه کنید.")
        title = target.where
    img = upload_image(request, f, title)
    if key:
        save_values(request, {key: img.site_path})
    return img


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
        if body is None:                                       # nothing of it is changed: the copy of the source stays
            continue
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
            if f.is_file():                                    # photos and videos are compressed already
                packed = f.suffix.lower() in (".webp", ".jpg", ".jpeg", ".png", ".mp4", ".webm", ".woff2")
                z.write(f, f.relative_to(out).as_posix(), zipfile.ZIP_STORED if packed else zipfile.ZIP_DEFLATED)
    out.with_suffix(".zip").write_bytes(buf.getvalue())
    out.with_suffix(".source").write_text(mark, encoding="ascii")
    return out
