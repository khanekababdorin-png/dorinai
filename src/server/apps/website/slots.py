"""Text and photo places keyed by POSITION in the page (index.1, about.4, index.img2 …) — the first editing version.

Saved drafts and releases hold these keys together with the original text, so the way they are counted never changes
(apps/website/testdata/old_numbering.json, tests_t108). New places get a stable key in the source instead (places.py)."""
import html
import re
from dataclasses import dataclass

from . import source
from .models import SiteImage
from .source import source_html

# Pure-text headings/paragraphs inside <main> and the footer are editable; markup inside them is left alone.
_TEXT_RE = re.compile(r"<(h1|h2|h3|p)(\s[^>]*)?>([^<]+)</\1>", re.S)
_IMG_RE = re.compile(r'<img\b[^>]*?\ssrc="([^"]+)"[^>]*>', re.S)
_ALT_RE = re.compile(r'\salt="([^"]*)"')


def library_image(site_path: str):
    m = re.fullmatch(r"assets/img/u/(\d+)\.(jpg|png|webp)", site_path or "")
    return SiteImage.objects.filter(pk=int(m.group(1))).first() if m else None


def valid_image_path(path: str) -> bool:
    """A path the site may use: an existing source image or an uploaded library image."""
    if library_image(path):
        return True
    return source.is_source_image(path)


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
