"""T-108: text places with a STABLE key in the source of the site, and how a text with links / line breaks is edited.

In the source (src/website/*.html) a new editable text gets one of:
    <a href="menu.html" data-edit="nav.menu">منو</a>                 the inside of an element
    <!--e:index.hero.title-->…<!--/e-->                              a part of an element (no effect on the look)
    <input data-edit-placeholder="reviews.phone.sample" placeholder="…">   an attribute (placeholder, alt)
The same key may stand in several places and pages: it is one value, changed everywhere at once. The marks are removed
from every exported page. Old places without a mark keep their position keys (slots.py).

The owner never types HTML. A text with links is shown as plain text with the link words in [ ]: «شعبه‌ی [شهرآرا] …», a
line break of the page is a new line. Saving is refused when the number of [ ] differs, so no link can be lost."""
import html
import re
from dataclasses import dataclass

_OPEN_RE = re.compile(r'<(\w[\w-]*)\b[^>]*?\sdata-edit="([^"]+)"[^>]*>')
_MARK_RE = re.compile(r"<!--e:([\w.\-]+)-->(.*?)<!--/e-->", re.S)
_TAG_RE = re.compile(r"<\w[^>]*\sdata-[^>]*>")
_ATTR_RE = re.compile(r'\sdata-edit-(alt|placeholder)="([^"]+)"')
STRIP_RE = re.compile(r'\sdata-(?:edit|photo)(?:-[a-z]+)?="[^"]*"')
_PART_RE = re.compile(r"<br\s*/?>|<(\w+)\b[^>]*>|[^<]+", re.S)
_KEY_RE = re.compile(r'\sdata-edit="([^"]+)"')
_BRACKET_RE = re.compile(r"\[([^\[\]]*)\]")


class LinksChanged(ValueError):
    pass


@dataclass
class Place:
    key: str
    start: int           # the inner text (or the attribute value) in the source page
    end: int
    inner: str
    tag: str
    attr: str = ""       # "placeholder" / "alt" for an attribute
    mark: tuple = ()     # (start, end) of the whole <!--e:…-->…<!--/e-->
    nested: bool = False # inside another place: its value is shown there, protected


def close_of(doc: str, tag: str, pos: int):
    """(start, end) of the closing tag that belongs to an element whose opening tag ends at `pos`."""
    depth, any_tag = 1, re.compile(rf"<(/?){tag}\b[^>]*>")
    for m in any_tag.finditer(doc, pos):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return m.start(), m.end()
    raise ValueError(f"no closing tag for <{tag}>")


def scan(doc: str, skip) -> list[Place]:
    """Every marked place of a page, outside the `skip` spans (blocks that are built from the data)."""
    def hidden(p):
        return any(a <= p < b for a, b in skip)
    out = []
    for m in _OPEN_RE.finditer(doc):
        if not hidden(m.start()):
            a, _ = close_of(doc, m.group(1), m.end())
            out.append(Place(m.group(2), m.end(), a, doc[m.end():a], m.group(1)))
    for m in _MARK_RE.finditer(doc):
        if not hidden(m.start()):
            out.append(Place(m.group(1), m.start(2), m.end(2), m.group(2), "mark", mark=m.span()))
    for t in _TAG_RE.finditer(doc):
        for m in _ATTR_RE.finditer(t.group(0)):
            v = re.search(rf'\s{m.group(1)}="([^"]*)"', t.group(0))
            if v and not hidden(t.start()):
                out.append(Place(m.group(2), t.start() + v.start(1), t.start() + v.end(1), v.group(1), "", m.group(1)))
    out.sort(key=lambda p: p.start)
    end = -1
    for p in out:
        p.nested = p.start < end
        end = max(end, p.end)
    return out


# ------------------------------------------------------------------ text <-> inner HTML

def _split(inner: str):
    """[("text", raw) | ("br", raw) | ("el", open tag, inside, close tag)]"""
    parts, pos = [], 0
    while pos < len(inner):
        m = _PART_RE.match(inner, pos)
        if m is None:
            raise ValueError("unexpected markup in an editable text")
        if m.group(0).startswith("<br"):
            parts.append(("br", m.group(0)))
        elif m.group(1):
            a, b = close_of(inner, m.group(1), m.end())
            parts.append(("el", m.group(0), inner[m.end():a], inner[a:b]))
            pos = b
            continue
        else:
            parts.append(("text", m.group(0)))
        pos = m.end()
    return parts


def is_rich(inner: str) -> bool:
    return "<" in inner


def to_text(inner: str, value_of, facts=lambda t: t) -> str:
    """The inside of a place as the owner sees it. `value_of(key)`: current text of a nested place."""
    def walk(raw, top):
        s = ""
        for p in _split(raw):
            if p[0] == "text":
                s += re.sub(r"\s+", " ", facts(html.unescape(p[1])))
            elif p[0] == "br":
                s += "\n"
            else:
                k = _KEY_RE.search(p[1])
                body = value_of(k.group(1)) if k else walk(p[2], False)
                s += f"[{body}]" if top else ("" if not s or s.endswith(" ") else " ") + body
        return s
    return "\n".join(line.strip() for line in walk(inner, True).split("\n")).strip()


def esc(text) -> str:
    return html.escape(str(text if text is not None else ""), quote=True)


def to_html(inner: str, value, value_of, facts=lambda t: t, keep_marks=False) -> str:
    """The inside of a place with the owner's `value` (None = the original). Links, line breaks and styled words come
    from the source; every text is escaped. Raises LinksChanged when the [ ] do not fit."""
    def open_tag(tag):
        return tag if keep_marks else STRIP_RE.sub("", tag)

    def fact(raw):
        t = html.unescape(raw)
        new = facts(t)
        return raw if new == t else esc(new)

    def element(p, word=None):
        k = _KEY_RE.search(p[1])
        if k:
            body = esc(value_of(k.group(1)))
        elif "data-edit" in p[2]:
            body = walk(p[2])                    # styled words with their own key: protected here
        elif word and "<" not in p[2]:
            body = esc(word)
        else:
            body = walk(p[2])
        return open_tag(p[1]) + body + p[3]

    def walk(raw):
        return "".join(fact(p[1]) if p[0] == "text" else p[1] if p[0] == "br" else element(p) for p in _split(raw))

    if value is None:
        return walk(inner)
    if not is_rich(inner):
        return esc(value)
    parts = _split(inner)
    elements = [p for p in parts if p[0] == "el"]
    pieces = _BRACKET_RE.split(value) if elements else [value]
    if len(pieces) != 2 * len(elements) + 1 or (elements and re.search(r"[\[\]]", "".join(pieces[::2]))):
        raise LinksChanged
    line = "<br>" if any(p[0] == "br" for p in parts) else " "
    return "".join(element(elements[i // 2], piece.strip()) if i % 2 else
                   line.join(esc(x) for x in piece.replace("\r", "").split("\n")) for i, piece in enumerate(pieces))


def brackets(value: str) -> list[str]:
    return _BRACKET_RE.findall(value)
