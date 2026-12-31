"""
Website content: one controlled source for the public site and the owner dashboard.

Flow:  owner edits -> SiteDraft (never public) -> preview (owner only) -> «انتشار در سایت» -> SiteRelease (immutable)
       -> export_release(): a complete static site in WEBSITE_EXPORT_DIR/releases/<n>/ (+ a zip) ready to upload.

The public site reads its data/*.json (prices, foods, packs, branches, site info) — they are written from the release.
Page texts and page images are BAKED into the HTML at export time (good for search engines, works without JS).
A text/image override only applies while the source page still has the original text/src it was made for; if the
source page changes, the override is reported as «قدیمی» instead of being put in the wrong place.
"""
import html
import fnmatch
import io
import json
import mimetypes
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.branch.services import BusinessError
from apps.core import audit
from apps.core.names import named
from . import versions
from .models import SiteDraft, SiteImage, SiteRelease

DATA_NAMES = ("site", "menu", "branches", "packs")
PAGE_LABELS = {"index": "صفحه اصلی", "menu": "منو", "vip": "پک‌های VIP", "branches": "شعب", "order": "ثبت سفارش",
               "rice": "مواد اولیه", "about": "درباره ما", "reviews": "ثبت نظرات", "404": "صفحه‌ی پیدا نشد"}
# Pure-text headings/paragraphs inside <main> and the footer are editable; markup inside them is left alone.
_TEXT_RE = re.compile(r"<(h1|h2|h3|p)(\s[^>]*)?>([^<]+)</\1>", re.S)
_IMG_RE = re.compile(r'<img\b[^>]*?\ssrc="([^"]+)"[^>]*>', re.S)
_ALT_RE = re.compile(r'\salt="([^"]*)"')
# Files that belong to the live host and must never be replaced by a release package: the reviews form (submit.php),
# the review inbox (inbox.php), the visit counter (track.php) and the host configuration (.htaccess). The messages
# they store live outside the site folder on the host (dorin-messages/) and are never part of a package either.
HOST_ONLY_PATTERNS = ("*.php", ".htaccess", ".user.ini", "dorin-messages")
# Owner (follow-up after T-049): working files of the website sessions — screenshots (.shots/), the session
# instructions (CLAUDE.md) and earlier upload packages (upload-ready/) — are never exported, zipped or served.
# T-081 (owner, D-098): + «host-only» — host PHP (site-feed.php) and its contract live ONLY in src/website/host-only/
# and that folder is never exported, zipped or served by the preview (the owner uploads site-feed.php by hand).
DEV_ONLY_PATTERNS = (".shots", "CLAUDE.md", "upload-ready", "host-only")
EXPORT_EXCLUDE = HOST_ONLY_PATTERNS + DEV_ONLY_PATTERNS


def _excluded(rel: Path) -> bool:
    """True when any part of the path (a folder or the file) matches EXPORT_EXCLUDE."""
    return any(fnmatch.fnmatch(part, p) for part in rel.parts for p in EXPORT_EXCLUDE)
ALLOWED_IMAGES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
_MAGIC = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/webp": (b"RIFF",)}


# ------------------------------------------------------------------ source

def source_dir() -> Path:
    return Path(settings.WEBSITE_SOURCE_DIR)


def source_ready() -> bool:
    """T-029: the source folder with its data/*.json exists (on the server it is copied by dorin-update)."""
    d = source_dir()
    return all((d / "data" / f"{name}.json").is_file() for name in DATA_NAMES)


def pages():
    """Source pages that have editable content (those with a <main>)."""
    out = []
    for p in sorted(source_dir().glob("*.html")):
        if "<main" in p.read_text(encoding="utf-8"):
            out.append(p.stem)
    order = list(PAGE_LABELS)
    return sorted(out, key=lambda s: order.index(s) if s in order else 99)


def source_html(page: str) -> str:
    return (source_dir() / f"{page}.html").read_text(encoding="utf-8")


def source_json(name: str):
    return json.loads((source_dir() / "data" / f"{name}.json").read_text(encoding="utf-8"))


def _rendered_spans(doc: str):
    """Spans of elements filled by the site's JavaScript from data/*.json (data-render="…"). Text inside them is
    replaced at run time, so it is managed through the data sections (menu, branches…), not as page text."""
    spans = []
    for m in re.finditer(r'<(\w+)\b[^>]*\sdata-render="[^"]*"[^>]*>', doc):
        tag, depth, pos = m.group(1), 1, m.end()
        opener, closer = re.compile(rf"<{tag}\b"), f"</{tag}>"
        while depth and pos < len(doc):
            nxt_close = doc.find(closer, pos)
            if nxt_close < 0:
                pos = len(doc)
                break
            nxt_open = opener.search(doc, pos, nxt_close)
            if nxt_open:
                depth, pos = depth + 1, nxt_open.end()
            else:
                depth, pos = depth - 1, nxt_close + len(closer)
        spans.append((m.start(), pos))
    return spans


def _editable_regions(doc: str):
    """(start, end) spans of <main>…</main> and <footer…>…</footer>, minus JavaScript-rendered parts."""
    spans = []
    for tag in ("main", "footer"):
        m1 = re.search(rf"<{tag}\b[^>]*>", doc)
        m2 = doc.find(f"</{tag}>", m1.end()) if m1 else -1
        if m1 and m2 > 0:
            spans.append((m1.end(), m2))
    rendered = sorted(_rendered_spans(doc))
    out = []
    for a, b in spans:
        cur = a
        for ra, rb in rendered:
            if rb <= cur or ra >= b:
                continue
            if ra > cur:
                out.append((cur, ra))
            cur = max(cur, rb)
        if cur < b:
            out.append((cur, b))
    return out


@dataclass
class TextSlot:
    key: str
    tag: str
    text: str
    span: tuple          # (start, end) of the inner text in the source page
    area: str = "main"   # "main" or "footer" (the footer is the same on every page)


@dataclass
class ImageSlot:
    key: str
    src: str
    alt: str
    span: tuple          # (start, end) of the src value


def text_slots(page: str, doc: str | None = None):
    doc = doc if doc is not None else source_html(page)
    out, n = [], 0
    foot = doc.find("<footer")
    for a, b in _editable_regions(doc):
        for m in _TEXT_RE.finditer(doc, a, b):
            if not m.group(3).strip():
                continue
            n += 1
            area = "footer" if 0 <= foot < m.start() else "main"
            out.append(TextSlot(f"{page}.{n}", m.group(1), html.unescape(m.group(3).strip()), (m.start(3), m.end(3)), area))
    return out


def image_slots(page: str, doc: str | None = None):
    doc = doc if doc is not None else source_html(page)
    out, n = [], 0
    for a, b in _editable_regions(doc):
        for m in _IMG_RE.finditer(doc, a, b):
            if not m.group(1).startswith("assets/img/"):
                continue
            n += 1
            alt = _ALT_RE.search(m.group(0))
            out.append(ImageSlot(f"{page}.img{n}", m.group(1), html.unescape(alt.group(1)) if alt else "",
                                 (m.start(1), m.end(1))))
    return out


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


def has_unpublished_changes() -> bool:
    return get_draft().content != published_content()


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
    if before == new_value:
        return draft, []
    changes = describe_changes({name: before}, {name: new_value})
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
    if draft.content == pub:
        raise BusinessError("پیش‌نویس تغییری ندارد.")
    changes = describe_changes(pub, draft.content)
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
    pub = published_content()
    if draft.content == pub:
        raise BusinessError("تغییری برای انتشار وجود ندارد.")
    stale = stale_overrides(draft.content)
    if stale:
        raise BusinessError(f"{len(stale)} متن یا تصویر به صفحه‌ای اشاره می‌کند که تغییر کرده است. ابتدا آن‌ها را اصلاح کنید.")
    changes = describe_changes(pub, draft.content)
    number = (SiteRelease.objects.aggregate(m=Max("number"))["m"] or 0) + 1
    release = SiteRelease.objects.create(number=number, content=draft.content, note=note.strip()[:300],
                                         created_by=request.user)
    draft.base_release = release
    draft.save(update_fields=["base_release"])
    audit.log(request, "website.publish", obj=release,
              summary=f"انتشار نسخه‌ی {number} سایت ({len(changes)} تغییر). {note}"[:300],
              after={"number": number, "changes": changes[:200]})
    transaction.on_commit(lambda: export_release(release))
    return release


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


def library_image(site_path: str):
    m = re.fullmatch(r"assets/img/u/(\d+)\.(jpg|png|webp)", site_path or "")
    return SiteImage.objects.filter(pk=int(m.group(1))).first() if m else None


def valid_image_path(path: str) -> bool:
    """A path the site may use: an existing source image or an uploaded library image."""
    if library_image(path):
        return True
    p = (source_dir() / path).resolve()
    return path.startswith("assets/img/") and p.is_file() and source_dir().resolve() in p.parents


# ------------------------------------------------------------------ rendering (preview and export use the same code)

def stale_overrides(content: dict):
    """Overrides whose original text/src is no longer in the source page."""
    out = []
    for kind, get in (("texts", text_slots), ("images", image_slots)):
        cache = {}
        for key, ov in (content.get(kind) or {}).items():
            page = key.split(".")[0]
            if page not in cache:
                try:
                    cache[page] = {s.key: s for s in get(page)}
                except FileNotFoundError:
                    cache[page] = {}
            slot = cache[page].get(key)
            orig = (slot.text if kind == "texts" else slot.src) if slot else None
            if orig != ov.get("orig"):
                out.append((kind, key))
    return out


def bake_page(page: str, content: dict, doc: str | None = None) -> str:
    """The source page with the content's text and image overrides applied (escaped; never raw HTML)."""
    doc = doc if doc is not None else source_html(page)
    edits = []
    texts, images = content.get("texts") or {}, content.get("images") or {}
    for s in text_slots(page, doc):
        ov = texts.get(s.key)
        if ov and ov.get("orig") == s.text:
            edits.append((s.span, html.escape(ov["value"], quote=False)))
    for s in image_slots(page, doc):
        ov = images.get(s.key)
        if ov and ov.get("orig") == s.src and valid_image_path(ov["value"]):
            edits.append((s.span, html.escape(ov["value"])))
    for (a, b), new in sorted(edits, key=lambda e: e[0][0], reverse=True):
        doc = doc[:a] + new + doc[b:]
    return doc


def _data_bytes(content: dict, name: str) -> bytes:
    return json.dumps(content[name], ensure_ascii=False, indent=1).encode("utf-8")


def build_file(content: dict, path: str):
    """Bytes of one GENERATED file of the site built from `content` (pages, data JSON, app.js), or None when the
    source file is used unchanged. The one builder for the preview, the export and the zip."""
    if path.endswith(".html") and "/" not in path and Path(path).stem in pages():
        doc = bake_page(Path(path).stem, content)
        return versions.stamp_page(doc, lambda p: _built_or_source(content, p)).encode("utf-8")
    m = re.fullmatch(r"data/(site|menu|branches|packs)\.json", path)
    if m:
        return _data_bytes(content, m.group(1))
    if path == "assets/js/app.js":
        js = (source_dir() / path).read_bytes().decode("utf-8")
        return versions.stamp_data(js, [_data_bytes(content, n) for n in DATA_NAMES]).encode("utf-8")
    return None


def _built_or_source(content: dict, path: str):
    body = build_file(content, path)
    if body is None:
        f = source_dir() / path
        body = f.read_bytes() if f.is_file() else None
    return body


def render_path(content: dict, path: str):
    """(bytes, content_type) of one file of the site built from `content`, or None. Used by the preview."""
    path = path.lstrip("/") or "index.html"
    if ".." in Path(path).parts:
        return None
    body = build_file(content, path)
    if body is not None:
        return body, {".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8",
                      ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}[Path(path).suffix]
    img = library_image(path)
    if img is not None:
        with img.file.open("rb") as fh:
            return fh.read(), img.content_type
    f = (source_dir() / path).resolve()
    if source_dir().resolve() not in f.parents or not f.is_file():
        return None
    if _excluded(f.relative_to(source_dir().resolve())):
        return None
    ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
    if f.suffix == ".woff2":
        ctype = "font/woff2"
    elif f.suffix == ".webp":
        ctype = "image/webp"
    return f.read_bytes(), ctype


def release_dir(release) -> Path:
    return Path(settings.WEBSITE_EXPORT_DIR) / "releases" / str(release.number)


def export_release(release, out: Path | None = None) -> Path:
    """Write the complete static site of a release (source files + baked pages + data JSON + used library images)."""
    out = Path(out) if out else release_dir(release)
    tmp = out.with_name(out.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    shutil.copytree(source_dir(), tmp, ignore=shutil.ignore_patterns(*EXPORT_EXCLUDE))
    content = release.content
    generated = [f"{page}.html" for page in pages()] + [f"data/{n}.json" for n in DATA_NAMES] + ["assets/js/app.js"]
    for path in generated:
        (tmp / path).write_bytes(build_file(content, path))
    used = set(re.findall(r"assets/img/u/\d+\.(?:jpg|png|webp)", json.dumps(content, ensure_ascii=False)))
    if used:
        (tmp / "assets" / "img" / "u").mkdir(parents=True, exist_ok=True)
    for p in used:
        img = library_image(p)
        if img:
            with img.file.open("rb") as fh:
                (tmp / p).write_bytes(fh.read())
    if out.exists():
        shutil.rmtree(out)
    tmp.rename(out)
    # A zip of the same files, for upload to the host.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(out).as_posix())
    out.with_suffix(".zip").write_bytes(buf.getvalue())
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
