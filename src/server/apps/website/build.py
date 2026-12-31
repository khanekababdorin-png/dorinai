"""The public site built from the current source and one saved content (the draft or a release).

`Site(saved)` reads the source once, puts the owner's values on it and gives: `fields` (everything editable with its value),
`left_out` (owner values without a place), `notes` (things to look at), and the files. It is the one builder for the
preview, the edit view, the export and the zip."""
import html
import json
import re
from pathlib import Path

from . import jsonld, merge, slots, source, versions
from .blocks import Blocks, gmaps_href, js_number, price_key, tel_href
from .facts import Facts
from .fields import ALL, FOOT, FORM, LOGOS, OWN_LABELS, SHARED, TAG_LABELS, Field
from .merge import LeftOut
from .places import STRIP_RE, LinksChanged, esc, is_rich, scan, to_html, to_text

SITE_URL = "https://khanekababdorin.ir/"
WORDS_RE = re.compile(r"/\*words\*/(\{.*?\})/\*end\*/", re.S)
BAND_RE = re.compile(r'(--band-photo:url\("\.\./img/)([^"]+)("\))')
_HEADS = {"title": [r"<title>([^<]*)</title>", r'<meta property="og:title" content="([^"]*)"', r'<meta name="twitter:title" content="([^"]*)"'],
          "desc": [r'<meta name="description" content="([^"]*)"', r'<meta property="og:description" content="([^"]*)"',
                   r'<meta name="twitter:description" content="([^"]*)"'],
          "image": [r'<meta property="og:image" content="([^"]*)"', r'<meta name="twitter:image" content="([^"]*)"']}
_RENDER_RE = re.compile(r'<(\w+)\b[^>]*\sdata-render="([^"]*)"[^>]*>')
_PHOTO_TAG_RE = re.compile(r'<(picture|video|section)\b[^>]*\sdata-photo="([^"]+)"[^>]*>')
_LD_RE = re.compile(r'(<script type="application/ld\+json">)(.*?)(</script>)', re.S)
_LINK_RE = re.compile(r'\shref="((?:tel:|https://)[^"]*)"')
TOP = "بالای صفحه"
VIDEO, PHOTO = "video", "photo"


class Page:
    """One source page with its places."""

    def __init__(self, name):
        self.name, self.doc = name, source.source_html(name)
        self.rendered = slots._rendered_spans(self.doc)
        self.texts = slots.text_slots(name, self.doc)
        self.images = slots.image_slots(name, self.doc)
        self.places = scan(self.doc, self.rendered)
        self.headings = [(m.start(), m.group(1), re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))).strip())
                         for m in re.finditer(r"<(h[12])\b[^>]*>(.*?)</\1>", self.doc, re.S)]

    def section(self, pos) -> str:
        name = TOP
        for start, tag, text in self.headings:
            if start <= pos:
                name = TOP if tag == "h1" else text
        return name

    def inside(self, pos) -> bool:
        return any(a <= pos < b for a, b in self.rendered)

    def tag_at(self, pos) -> tuple:
        """(start, end) of the tag around `pos`."""
        return self.doc.rfind("<", 0, pos), self.doc.index(">", pos) + 1


class Site:
    def __init__(self, saved: dict):
        self.saved = saved
        self.edits = saved.get("edits") or {}
        self.fields: dict[str, Field] = {}
        self.data, self.left_out, self.notes, self._built = {}, [], [], {}
        self.src = {name: source.source_json(name) for name in source.DATA_NAMES}
        for name in source.DATA_NAMES:
            self.data[name], left = merge.MERGERS[name](self.src[name], saved.get(name))
            self.left_out += left
        self.facts = Facts(self.src["branches"]["branches"], self.data["branches"]["branches"])
        self.pages = {p: Page(p) for p in source.pages()}
        self._menu()
        self._packs()
        self._contact()
        self._words()
        self._places()
        self._shared_photos()
        self._leftovers()

    # ------------------------------------------------------------ fields

    def _add(self, f: Field) -> Field:
        if f.group in self.pages:
            f.group_label = "صفحه‌ی " + self.data_label(f.group)
        return self.fields.setdefault(f.key, f)

    def _own(self, key, orig, group, section, label, kind="text", default=None, **kw) -> Field:
        """A value saved in `edits`. One key = one value, also when it stands in many places."""
        if key in self.fields:
            return self.fields[key]
        default = orig if default is None else default
        ov, value, inner = self.edits.get(key), default, kw.get("inner", "")
        if ov is not None:
            value = ov["value"]
            bad = kind == "photo" and not slots.valid_image_path(value) or kind == "choice" and value not in dict(kw["options"])
            if inner:
                try:
                    to_html(inner, value, lambda k: "")
                except LinksChanged:
                    bad = True
            if bad:
                self.left_out.append(LeftOut(f"{section} ← {label}", str(value), ("edits", key)))
                value = default
        return self._add(Field(key, kind, group, section, label, orig, default, value, ("edits", key), value != default, **kw))

    def _data(self, key, store, orig, value, group, section, label, kind="text", **kw) -> Field:
        return self._add(Field(key, kind, group, section, label, orig, orig, value, ("data",) + store, value != orig, **kw))

    def _photo_data(self, key, store, src, row, group, section, ratio, page):
        """The photo of a dish / pack and its description."""
        name = row["name"]
        self._data(key + ".image", store, src.get("image") or "", row.get("image") or "", group, section, "عکس", "photo",
                   alt_key=key + ".alt", ratio=ratio, page=page)
        alt = self._own(key + ".alt", src.get("imageAlt") or "", group, section, "توضیح عکس (برای گوگل و نابینایان)", optional=True,
                        help=f"خالی = {name}", page=page, limit=300)
        if alt.value:
            row["imageAlt"] = alt.value
        else:
            row.pop("imageAlt", None)

    def _menu(self):
        menu, src = self.data["menu"], {i["id"]: i for i in self.src["menu"]["items"]}
        g, dishes = "menu-data", {i["id"]: i for i in menu["items"]}
        rows = [(sec, r) for sec in menu["layout"] for r in sec["rows"] if r["item"] in dishes]
        for it in menu["items"]:
            i, s = it["id"], src[it["id"]]
            mine = [r for _, r in rows if r["item"] == i]
            name = s["name"]
            # A name or description that no place of the site shows is not offered (no field without effect).
            if it.get("image") or any(not r.get("name") for r in mine):
                self._data(f"dish.{i}.name", ("menu", i, "name"), s["name"], it["name"], g, name, "نام غذا", page="menu", limit=120)
            if any("desc" not in r for r in mine):
                self._data(f"dish.{i}.description", ("menu", i, "description"), s["description"], it["description"], g, name,
                           "توضیح زیر نام", optional=True, page="menu", limit=300)
            sv = {v["label"]: v["price_rial"] for v in s["variants"]}
            for v in it["variants"]:
                self._data(price_key(i, v["label"]), ("menu", i, "price_rial", v["label"]), sv[v["label"]], v["price_rial"], g, name,
                           f"قیمت «{v['label']}»", "price", page="menu")
            self._photo_data(f"dish.{i}", ("menu", i, "image"), s, it, g, name, "3/4", "menu")
            if it.get("image"):
                cap = self._own(f"dish.{i}.caption", s.get("caption") or "", g, name, "نوشته‌ی زیر عکس", optional=True,
                                help=f"خالی = {it['name']}", page="menu", limit=120)
                if cap.value and cap.value != it["name"]:
                    it["caption"] = cap.value
                else:
                    it.pop("caption", None)
        for sec in menu["layout"]:
            k, title = f"sec.{sec['id']}", sec["title"]
            sec["title"] = self._own(k + ".title", title, g, "عنوان بخش‌های منو", f"عنوان «{title}»", page="menu", limit=80).value
            sec["subtitle"] = self._own(k + ".subtitle", sec.get("subtitle") or "", g, "عنوان بخش‌های منو", f"زیرعنوان «{title}»",
                                        optional=True, page="menu", limit=120).value
            for r in sec["rows"]:
                if r["item"] not in dishes:
                    continue
                key, dish = f"{k.replace('sec.', 'row.')}.{r['item']}.{r['v']}", src[r["item"]]["name"]
                if r.get("name"):
                    r["name"] = self._own(key + ".name", r["name"], g, dish, f"نام در «{title}»" + self._which(sec, r), page="menu",
                                          limit=120).value
                if "desc" in r:
                    r["desc"] = self._own(key + ".desc", r["desc"], g, dish, f"توضیح در «{title}»" + self._which(sec, r),
                                          optional=True, page="menu", limit=300).value
        self._popular(menu, dishes)

    @staticmethod
    def _which(sec, row) -> str:
        return f" ({row['v']})" if sum(1 for r in sec["rows"] if r["item"] == row["item"]) > 1 else ""

    def _popular(self, menu, dishes):
        g, section = "index", "پرطرفدارها"
        options = [(i, d["name"]) for i, d in dishes.items()]
        for n, p in enumerate(menu.get("popular") or [], 1):
            k, n = f"pop.{p['item']}", "۰۱۲۳۴۵۶۷۸۹"[n % 10]
            p["key"] = p["item"]
            pick = self._own(k + ".dish", p["item"], g, section, f"غذای شماره‌ی {n}", "choice", options=options, page="index")
            p["item"] = pick.value
            dish = dishes.get(p["item"], {})
            name = self._own(k + ".name", p["name"], g, section, f"نوشته‌ی زیر عکس {n}", page="index", limit=80,
                             default=dish.get("name") if pick.changed else None)
            photo = self._own(k + ".photo", p.get("image") or "", g, section, f"عکس {n}", "photo", page="index", ratio="4/5",
                              default=p.get("image") or dish.get("image") or "", alt_key=k + ".alt",
                              help="تا وقتی عکس جدا نگذارید، همان عکس غذا در منو است.")
            alt = self._own(k + ".alt", p.get("imageAlt") or "", g, section, f"توضیح عکس {n} (برای گوگل و نابینایان)", optional=True,
                            help=f"خالی = {name.value}", page="index", limit=300)
            p["name"] = name.value
            for f, v in (("image", photo.value if photo.changed or p.get("image") else ""), ("imageAlt", alt.value)):
                if v:
                    p[f] = v
                else:
                    p.pop(f, None)

    def _packs(self):
        src, g = {p["id"]: p for p in self.src["packs"]["packs"]}, "packs-data"
        for p in self.data["packs"]["packs"]:
            i, s = p["id"], src[p["id"]]
            k, name = f"pack.{i}", s["name"]
            self._data(k + ".name", ("packs", i, "name"), s["name"], p["name"], g, name, "نام پک", page="vip", limit=120)
            self._data(k + ".price", ("packs", i, "price_rial"), s.get("price_rial"), p.get("price_rial"), g, name, "قیمت", "price", page="vip")
            self._data(k + ".contents", ("packs", i, "contents"), s["contents"], p["contents"], g, name, "محتوای پک", "lines",
                       page="vip", help="هر قلم در یک سطر")
            self._photo_data(k, ("packs", i, "image"), s, p, g, name, "1/1", "vip")
        self._data("pack.common", ("packs", None, "common"), self.src["packs"]["common"], self.data["packs"]["common"], g,
                   "همراه هر پک", "اقلام مشترک", "lines", page="vip", help="هر قلم در یک سطر")

    def _contact(self):
        src, g = {b["id"]: b for b in self.src["branches"]["branches"]}, "contact"
        for b in self.data["branches"]["branches"]:
            i, s = b["id"], src[b["id"]]
            for f, label, kind in (("name", "نام شعبه", "text"), ("address", "نشانی", "text"), ("phoneDisplay", "تلفن", "phone"),
                                   ("hours", "ساعت کار", "text")):
                self._data(f"branch.{i}.{f}", ("branches", i, f), s[f], b[f], g, s["name"], label, kind, page="branches", limit=200)
            geo = self._own(f"branch.{i}.geo", f"{js_number(s['lat'])}, {js_number(s['lng'])}", g, s["name"], "محل در گوگل‌مپ", "geo",
                            page="branches", help="در گوگل‌مپ روی محل شعبه نگه دارید؛ دو عدد بالای صفحه را این‌جا بگذارید.")
            b["lat"], b["lng"] = (float(x) for x in geo.value.split(","))
            b["neshanUrl"] = self._own(f"branch.{i}.neshanUrl", s.get("neshanUrl") or "", g, s["name"], "پیوند نشان", "url",
                                       page="branches", help="neshan", optional=True).value
        site = self.data["site"]
        site["instagram"] = self._own("site.instagram", site.get("instagram") or "", g, "اینستاگرام", "نام صفحه", page="index",
                                      limit=60).value
        site["instagramUrl"] = self._own("site.instagramUrl", site.get("instagramUrl") or "", g, "اینستاگرام", "پیوند صفحه", "url",
                                         page="index", help="instagram").value
        site["hours"] = self.facts.on_page()(site.get("hours") or "")

    def _words(self):
        js = (source.source_dir() / "assets/js/app.js").read_text(encoding="utf-8")
        fact, self.words = self.facts.on_page(), {}
        for k, text in json.loads(WORDS_RE.search(js).group(1)).items():
            key = f"word.{k}"
            section, label = SHARED.get(key, ("کلمه‌های ثابت", k))
            self.words[k] = self._own(key, text, ALL, section, label, default=fact(text), limit=300,
                                      page="reviews" if key in _FORM_KEYS else "branches").value

    def data_label(self, page) -> str:
        """The name of a page without a fixed name: a branch page carries the name of its branch."""
        return next((b["name"] for b in self.data["branches"]["branches"] if b["id"] == page), page)

    def value_of(self, key):
        return self.fields[key].value

    def _places(self):
        """Texts and photos that stand in the pages themselves."""
        first = {}
        for page in self.pages.values():
            for p in page.places:
                if p.nested:
                    self._place(page, p)                  # values used inside another text come first
        for page in self.pages.values():
            self._head(page)
            for p in page.places:
                self._place(page, p)
            self._old_texts(page, first)
            self._photos(page)

    def _place(self, page, p):
        if p.key in self.fields:
            return
        fact = self.facts.on_page(page.name)
        rich = p.inner if is_rich(p.inner) else ""
        orig = to_text(p.inner, lambda k: self.fields[k].orig if k in self.fields else "") if not p.attr else html.unescape(p.inner)
        default = to_text(p.inner, self.value_of, fact) if not p.attr else fact(orig)
        shared = SHARED.get(p.key)
        if shared:
            group, (section, label) = ALL, shared
        elif p.attr == "alt":
            group, section, label = page.name, page.section(p.start), "توضیح عکس (برای گوگل و نابینایان)"
        else:
            group, section, label = page.name, page.section(p.start), OWN_LABELS.get(p.key) or TAG_LABELS.get(p.tag, "متن")
        self._own(p.key, orig, group, section, label, default=default, inner=rich, page=page.name, optional=p.attr == "alt",
                  limit=2000 if p.tag in ("p", "mark") else 300)

    def _old_texts(self, page, footer):
        """Position keys. The footer is one text for all pages; a heading that IS a branch name belongs to the branch."""
        fact, saved = self.facts.on_page(page.name), self.saved.get("texts") or {}
        names = {b["name"]: b["id"] for b in self.src["branches"]["branches"]}
        page.old = {}
        for s in page.texts:
            ov = saved.get(s.key)
            live = ov["value"] if ov and ov.get("orig") == s.text else None
            if s.area == "footer":
                key = footer.setdefault(s.text, s.key)
                f = self.fields.get(key)
                if f is None:
                    text = self.facts.on_page()(s.text)               # the same on every page, also on a branch page
                    f = self._add(Field(key, "text", ALL, FOOT, TAG_LABELS.get(s.tag, "متن"), s.text, text, text,
                                        ("texts", []), page=page.name))
                f.store[1].append((s.key, s.text))
                if live is not None and not f.changed:
                    f.value, f.changed = live, True
            elif live is None and s.text in names:
                key = f"branch.{names[s.text]}.name"
            else:
                key = s.key
                default = fact(s.text)
                self._add(Field(key, "text", page.name, page.section(s.span[0]), TAG_LABELS.get(s.tag, "متن"), s.text, default,
                                default if live is None else live, ("texts", [(s.key, s.text)]), live is not None, page=page.name))
            page.old[s.key] = key

    def _head(self, page):
        fact = self.facts.on_page(page.name)
        for part, label, limit in (("title", "عنوان در گوگل و هنگام فرستادن پیوند", 120), ("desc", "توضیح در گوگل و هنگام فرستادن پیوند", 320)):
            m = re.search(_HEADS[part][0], page.doc)
            if m:
                orig = html.unescape(m.group(1))
                self._own(f"head.{page.name}.{part}", orig, page.name, HEAD_SECTION, label, default=fact(orig), page=page.name, limit=limit)

    def _photos(self, page):
        saved = self.saved.get("images") or {}
        marks = [(m.start(), m.group(2), m) for m in _PHOTO_TAG_RE.finditer(page.doc)]
        page.photos = {}                       # old key -> field key
        for s in page.images:
            a, b = page.tag_at(s.span[0])
            ov = saved.get(s.key)
            live = ov["value"] if ov and ov.get("orig") == s.src and slots.valid_image_path(ov["value"]) else None
            wrap = page.doc.rfind("<picture", 0, a)
            mark = next((k for start, k, _ in marks if start == wrap), "") if page.doc.find("</picture>", wrap, a) < 0 <= wrap else ""
            if live is None and mark:          # the logo of the footer = the logo of the site
                page.photos[s.key] = mark
                continue
            if live is None and s.src in ICONS:                   # an icon, not a photo; an old choice still counts
                continue
            alt = re.search(r'\sdata-edit-alt="([^"]+)"', page.doc[a:b])
            self._add(Field(s.key, "photo", page.name, page.section(a), "عکس", s.src, s.src, live or s.src,
                            ("images", [(s.key, s.src)]), live is not None, page=page.name, alt_key=alt.group(1) if alt else "",
                            ratio=ratio_of(page.doc, a), fit="contain" if mark else "cover"))
            page.photos[s.key] = s.key
        for start, key, m in marks:
            tag, section = m.group(1), page.section(start)
            body = page.doc[start:page.doc.find(f"</{tag}>", start)]
            if tag == "picture":
                src = re.search(r'<img\b[^>]*?\ssrc="([^"]+)"', body).group(1)
                self._own(key, src, ALL, LOGOS, PHOTO_LABELS.get(key, "عکس"), "photo", page=page.name, fit="contain",
                          alt_key=key + ".alt", ratio="8/3")
            elif tag == "video":
                poster = re.search(r'\sposter="([^"]+)"', m.group(0)).group(1)
                label = re.search(r'\saria-label="([^"]*)"', m.group(0))
                section = section if page.name != "index" else "کاشی‌های صفحه‌ی اصلی"
                name = VIDEO_LABELS.get(key, "ویدیو")
                self._own(key + ".poster", poster, page.name, section, f"عکس {name}", "photo", page=page.name, alt_key=key + ".alt",
                          show_key=key + ".show", ratio=ratio_of(page.doc, start),
                          help="این عکس پیش از پخش ویدیو دیده می‌شود. اگر بخواهید همیشه عکس باشد، «فقط عکس» را انتخاب کنید.")
                self._own(key + ".show", VIDEO, page.name, section, f"{name}: ویدیو یا عکس", "choice", page=page.name,
                          options=[(VIDEO, "ویدیو"), (PHOTO, "فقط عکس")])
                self._own(key + ".alt", html.unescape(label.group(1)) if label else "", page.name, section, f"توضیح عکس {name}",
                          optional=True, page=page.name, limit=300)

    def _shared_photos(self):
        css = source.source_file("assets/css/theme.css")
        m = BAND_RE.search(css.read_text(encoding="utf-8")) if css else None
        if m:
            self._own("band.photo", "assets/img/" + m.group(2), ALL, "عکس‌های مشترک", "عکس پشت عنوان صفحه‌های داخلی", "photo", page="menu",
                      ratio="5/2", help="روی گوشی و کامپیوتر فقط وسط عکس دیده می‌شود و کمی تیره است.")
        for page in self.pages.values():
            m = re.search(_HEADS["image"][0], page.doc)
            if m:
                self._own("share.photo", m.group(1).removeprefix(SITE_URL), ALL, "عکس‌های مشترک", "عکس هنگام فرستادن پیوند سایت", "photo",
                          ratio="1200/630", help="در واتساپ، تلگرام و گوگل دیده می‌شود، نه روی خود سایت.")
                break

    def _leftovers(self):
        for kind, key in slots.stale_overrides(self.saved):
            label = source.PAGE_LABELS.get(key.split(".")[0], key.split(".")[0])
            value = self.saved[kind][key]["value"]
            self.left_out.append(LeftOut(f"{'متن' if kind == 'texts' else 'عکس'} در صفحه‌ی «{label}»", value, (kind, key)))
        for key, ov in self.edits.items():
            if key not in self.fields:
                self.left_out.append(LeftOut("متن یا عکسی که جای آن در سایت برداشته شده", str(ov.get("value")), ("edits", key)))
        if self.facts.mixed_hours:
            self.notes.append("ساعت کار شعبه‌ها یکی نیست. جمله‌ی «همه‌روزه از ساعت …» در پایین صفحه‌ها و صفحه‌ی شعب خودکار عوض نشد؛ "
                              "آن را خودتان بنویسید.")

    # ------------------------------------------------------------ pages

    def page(self, name: str, edit=False) -> str:
        """The page with every value. edit=True (owner's edit view only): each place carries its field key."""
        page, doc = self.pages[name], self.pages[name].doc
        fact, blocks = self.facts.on_page(name), Blocks(self.data, self.words, edit)
        edits = []                                        # (start, end, new), never overlapping

        def put(a, b, new):
            if doc[a:b] != new:
                edits.append((a, b, new))

        for m in _RENDER_RE.finditer(doc):
            a, b = next(s for s in page.rendered if s[0] == m.start())
            body = blocks.render(m.group(2))
            if body is not None:
                end = doc.rindex(f"</{m.group(1)}>", a, b)
                put(m.end(), end, body)
        taken = []
        for p in page.places:
            if p.nested:
                continue
            f = self.fields[p.key]
            if p.attr:
                new = esc(f.value) if f.changed or f.value != f.orig else p.inner
            else:
                new = to_html(p.inner, f.value if f.changed else None, self.value_of, fact, keep_marks=edit)
                if edit and p.mark:
                    new = f'<dorin-e data-edit="{esc(p.key)}">{new}</dorin-e>'
                taken.append(p.mark or (p.start, p.end))
            put(*(p.mark or (p.start, p.end)), new)
        for s in page.texts:
            f = self.fields[page.old[s.key]]
            put(*s.span, esc(f.value) if f.value != s.text else doc[slice(*s.span)])
            if edit:
                edits.append((s.span[0] - 1, s.span[0] - 1, f' data-edit="{esc(f.key)}"'))
        self._put_photos(page, put, edits, edit)
        self._put_head(page, put)
        links = self._links()
        for m in _LINK_RE.finditer(doc):
            if not page.inside(m.start()) and not any(a <= m.start() < b for a, b in taken):
                url = html.unescape(m.group(1))
                if links.get(url, url) != url:
                    put(m.start(1), m.end(1), esc(links[url]))
        if not edit:
            for m in STRIP_RE.finditer(doc):
                if not page.inside(m.start()) and not any(a <= m.start() < b for a, b in taken + page.replaced):
                    edits.append((m.start(), m.end(), ""))
        for a, b, new in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
            doc = doc[:a] + new + doc[b:]
        return doc

    def _links(self) -> dict:
        """Old address -> new address of the phone, map and Instagram links that stand fixed in a page."""
        out, now = {}, {b["id"]: b for b in self.data["branches"]["branches"]}
        for s in self.src["branches"]["branches"]:
            b = now[s["id"]]
            out[tel_href(s["phone"])], out[gmaps_href(s)] = tel_href(b["phone"]), gmaps_href(b)
            if s.get("neshanUrl"):
                out[s["neshanUrl"]] = b.get("neshanUrl") or s["neshanUrl"]
        out[self.src["site"].get("instagramUrl")] = self.data["site"]["instagramUrl"]
        return out

    def _put_photos(self, page, put, edits, edit):
        doc, page.replaced = page.doc, []
        for s in page.images:
            if s.key not in page.photos:
                continue
            f = self.fields[page.photos[s.key]]
            put(*s.span, esc(f.value) if f.value != s.src else s.src)
            a, b = page.tag_at(s.span[0])
            if edit:
                edits.append((b - 1, b - 1, f' data-photo="{esc(f.key)}"'))
            wrap = doc.rfind("<picture", 0, a)
            if f.value != s.src and wrap >= 0 and doc.find("</picture>", wrap, a) < 0:
                self._put_source(doc, wrap, a, f.value, put)
        for m in _PHOTO_TAG_RE.finditer(doc):
            tag, key = m.group(1), m.group(2)
            if tag == "picture":
                end = doc.index("</picture>", m.end())
                img = re.compile(r'<img\b[^>]*?\ssrc="([^"]+)"[^>]*>').search(doc, m.end(), end)
                f = self.fields[key]
                if not any(s.span == img.span(1) for s in page.images):       # the header; the footer is done above
                    put(*img.span(1), esc(f.value) if f.value != f.orig else img.group(1))
                    if f.value != f.orig:
                        self._put_source(doc, m.start(), img.start(), f.value, put)
            elif tag == "video":
                poster, show, alt = (self.fields[f"{key}.{x}"] for x in ("poster", "show", "alt"))
                end = doc.index("</video>", m.end()) + len("</video>")
                mark = f' data-photo="{esc(poster.key)}"' if edit else ""
                if show.value == PHOTO:
                    cls = re.search(r'\sclass="([^"]*)"', m.group(0))
                    put(m.start(), end, f'<img{cls.group(0) if cls else ""} src="{esc(poster.value)}" alt="{esc(alt.value)}" '
                                        f'loading="lazy" decoding="async"{mark}>')
                    page.replaced.append((m.start(), end))
                    continue
                opening = m.group(0)
                if poster.value != poster.orig:
                    opening = re.sub(r'(\sposter=")[^"]*"', lambda x: x.group(1) + esc(poster.value) + '"', opening)
                if alt.changed and 'aria-label="' in opening:
                    opening = re.sub(r'(\saria-label=")[^"]*"', lambda x: x.group(1) + esc(alt.value) + '"', opening)
                put(m.start(), m.end(), re.sub(r'\sdata-photo="[^"]*"', lambda _: mark, opening))
                page.replaced.append((m.start(), m.end()))

    @staticmethod
    def _put_source(doc, a, b, path, put):
        """A <picture> shows its <source> first, so that one must carry the new photo too."""
        m = re.compile(r"<source\b[^>]*>").search(doc, a, b)
        if m:
            kind = {"jpg": "jpeg"}.get(path.rsplit(".", 1)[-1], path.rsplit(".", 1)[-1])
            put(m.start(), m.end(), f'<source srcset="{esc(path)}" type="image/{kind}">')

    def _put_head(self, page, put):
        for part in ("title", "desc"):
            f = self.fields.get(f"head.{page.name}.{part}")
            if f and f.value != f.orig:
                for rx in _HEADS[part]:
                    m = re.search(rx, page.doc)
                    if m:
                        put(*m.span(1), esc(f.value))
        share = self.fields.get("share.photo")
        if share and share.value != share.orig:
            for rx in _HEADS["image"]:
                m = re.search(rx, page.doc)
                if m:
                    put(*m.span(1), esc(SITE_URL + share.value))
        for m in _LD_RE.finditer(page.doc):
            put(*m.span(2), jsonld.rebuild(m.group(2), self))

    # ------------------------------------------------------------ files

    def generated(self) -> list[str]:
        """Every file that may differ from the source."""
        return ([f"{p}.html" for p in self.pages] + [f"data/{n}.json" for n in source.DATA_NAMES]
                + ["assets/js/app.js", "assets/css/theme.css"])

    def build(self, path: str):
        """Bytes of one generated file, or None when the source file is used unchanged."""
        if path not in self._built:
            self._built[path] = self._build(path)
        return self._built[path]

    def read(self, path: str):
        body = self.build(path)
        if body is None:
            f = source.source_file(path)
            body = f.read_bytes() if f else None
        return body

    def _build(self, path):
        if path.endswith(".html") and "/" not in path and Path(path).stem in self.pages:
            return versions.stamp_page(self.page(Path(path).stem), self.read).encode("utf-8")
        m = re.fullmatch(r"data/(site|menu|branches|packs)\.json", path)
        if m:
            data = self.data[m.group(1)]
            if m.group(1) == "menu":
                data = {**data, "popular": [{k: v for k, v in p.items() if k != "key"} for p in data.get("popular") or []]}
            return json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
        if path == "assets/js/app.js":
            js = (source.source_dir() / path).read_bytes().decode("utf-8")
            words = json.dumps(self.words, ensure_ascii=False, indent=2).replace("<", "\\u003c").replace("*/", "*\\/")
            js = WORDS_RE.sub(lambda _: f"/*words*/{words}/*end*/", js)
            return versions.stamp_data(js, [self.build(f"data/{n}.json") for n in source.DATA_NAMES]).encode("utf-8")
        band = self.fields.get("band.photo")
        if path == "assets/css/theme.css" and band and band.value != band.orig:
            css = (source.source_dir() / path).read_bytes().decode("utf-8")
            return BAND_RE.sub(lambda m: m.group(1) + band.value.removeprefix("assets/img/") + m.group(3), css).encode("utf-8")
        return None


ICONS = ("assets/img/logo-neshan.png",)              # not editable on purpose (owner)
HEAD_SECTION = "متن گوگل و اشتراک‌گذاری"
_FORM_KEYS = {k for k, (section, _) in SHARED.items() if section == FORM}
PHOTO_LABELS = {"logo.main": "نشان دُرین", "logo.name": "نام دُرین وسط بالای صفحه"}
VIDEO_LABELS = {"video.menu": "کاشی منو", "video.branches": "کاشی شعب", "video.about": "کاشی درباره ما", "video.order": "کاشی ثبت سفارش",
                "video.rice": "کاشی مواد اولیه", "video.prep": "ویدیوی درباره ما"}
# The shape of the place of a photo, from the class of the element around it (css of the site).
_RATIOS = (("raw-fig", "16/9"), ("prose-fig", "1/1"), ('class="strip"', "1/1"), ("vid-frame", "4/5"), ("hm-media", "1/1"),
           ("hm-org-art", "1/1"), ("hm-stack", "900/905"), ("hm-photo", "3/4"))


def ratio_of(doc: str, pos: int) -> str:
    near = doc[max(0, pos - 400):pos]
    return max(((near.rfind(cls), r) for cls, r in _RATIOS if cls in near), default=(0, "1/1"))[1]
