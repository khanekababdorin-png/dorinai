"""T-108 parts C–E: the whole site at once. A new text or photo that the owner cannot edit makes these tests fail:
either give it a key in the source (docs/DEVELOPER_GUIDE.md «متن یا عکس تازه‌ی سایت») or add it here WITH a reason."""
import json
import re
from html.parser import HTMLParser

from django.core.files.base import ContentFile

from . import services
from .models import SiteImage
from .tests_t108 import SiteCase, tearDownModule as _clean

PERSIAN = re.compile(r"[\u0621-\u06cc]{2,}")
VOID = {"img", "br", "input", "meta", "link", "source", "hr", "path", "circle", "rect", "line", "ellipse", "polyline", "polygon", "use", "stop"}

# ---- the short exception list: text -> why the owner cannot edit it
TEXT_EXCEPTIONS = {
    "این بخش را خالی بگذارید": "the hidden trap for robots in the review form; no visitor sees it",
}
PHOTO_EXCEPTIONS = {
    "assets/img/logo-neshan.png": "icon of the Neshan map button (owner: not editable on purpose)",
    "assets/img/bg-boteh@2x.webp": "background pattern (owner: not editable on purpose)",
    "assets/img/icon-512.png": "icon of the site in search engines",
    "assets/img/hero-3.webp": "second photo in the search data (JSON-LD) only; on no page. The first one is the share photo",
}
BRAND = "خانه کباب دُرین"      # the registered name in the search data (og:site_name, Organization): identity, not a page text
MENU_NAME = "منوی خانه کباب دُرین (منو درین)"            # the same: the name of the menu in the search data only
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")


def tearDownModule():
    _clean()


class Walk(HTMLParser):
    """Visible texts, placeholders, descriptions and photos of a page, each with the keys around it."""

    def __init__(self, doc):
        super().__init__(convert_charrefs=True)
        self.stack, self.texts, self.photos, self.labels, self.head = [], [], [], [], []
        self.feed(doc)

    def key(self, name):
        return next((a[name] for _, a in reversed(self.stack) if a.get(name)), "")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.stack.append((tag, a))
        if a.get("placeholder"):
            self.texts.append((a["placeholder"], a.get("data-edit-placeholder", "")))
        if tag == "img":
            self.photos.append((a.get("src", ""), self.key("data-photo")))
            self.labels.append((a.get("alt") or "", a.get("data-edit-alt", "")))
        if tag == "video":
            self.photos.append((a.get("poster", ""), self.key("data-photo")))
            self.labels.append((a.get("aria-label") or "", self.key("data-photo")))
        if tag == "source" and a.get("srcset"):
            self.photos.append((a["srcset"], self.key("data-photo")))
        if tag == "section" and "page-hero" in (a.get("class") or ""):
            self.photos.append(("band", a.get("data-photo", "")))
        if tag == "meta" and a.get("content") and re.search("title|description|image", a.get("property") or a.get("name") or ""):
            self.head.append(a["content"])
        if tag in VOID:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag not in VOID:
            while self.stack and self.stack.pop()[0] != tag:
                pass

    def handle_data(self, data):
        tags = [t for t, _ in self.stack]
        if "script" in tags or "style" in tags or not data.strip():
            return
        if "title" in tags:
            self.head.append(data.strip())
        elif "head" not in tags:
            self.texts.append((data.strip(), self.key("data-edit")))


class CompletenessTests(SiteCase):
    def test_every_text_and_photo_of_every_page_is_editable(self):
        site, missing, unused = services.draft_site(), [], set(TEXT_EXCEPTIONS)
        for page in services.pages():
            w = Walk(site.page(page, edit=True))
            for text, key in w.texts:
                if not PERSIAN.search(text):
                    continue
                if text in TEXT_EXCEPTIONS:
                    unused.discard(text)
                elif key not in site.fields:
                    missing.append((page, "text", text[:80], key))
            for src, key in w.photos:
                if src not in PHOTO_EXCEPTIONS and key not in site.fields:
                    missing.append((page, "photo", src, key))
                elif src not in PHOTO_EXCEPTIONS and site.fields[key].kind != "photo":
                    missing.append((page, "not a photo field", src, key))
                elif src not in PHOTO_EXCEPTIONS and key not in ("band.photo", "share.photo") \
                        and site.fields[key].alt_key not in site.fields:
                    missing.append((page, "photo without description", src, key))
        self.assertEqual(missing, [])
        self.assertEqual(unused, set(), "an exception that is not needed any more")

    def test_a_new_text_or_photo_without_a_key_is_found(self):
        """The test above really notices: the same walk on a page with one plain sentence and one plain photo added."""
        doc = services.draft_site().page("about", edit=True)
        w = Walk(doc.replace("</main>", '<div>نوشته‌ی بی‌کلید</div><img src="assets/img/x.webp" alt=""></main>', 1))
        self.assertIn(("نوشته‌ی بی‌کلید", ""), w.texts)
        self.assertIn(("assets/img/x.webp", ""), w.photos)

    def test_photos_in_the_css_are_editable_or_listed(self):
        css = "".join(f.read_text(encoding="utf-8") for f in (services.source_dir() / "assets/css").glob("*.css"))
        used = {"assets/img/" + m for m in re.findall(r'url\("?\.\./img/([^")]+)', css) if not m.endswith(".svg")}
        band = services.draft_site().fields["band.photo"].orig
        self.assertEqual(used - set(PHOTO_EXCEPTIONS), {band})
        self.assertEqual(len(re.findall(re.escape(band.rsplit("/", 1)[-1]), css)), 1)


HOURS = "۱۳:۰۵ تا ۲۲:۰۵"


def new_value(f, n, photo):
    """A new value for a field: words that are nowhere on the site («نو» + a number)."""
    if f.kind == "photo":
        return photo()
    if f.kind == "price":
        return 90_000_000 + n * 10_000
    if f.kind == "phone":
        return f"۰۲۱۹{n:07d}".translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    if f.kind == "geo":
        return f"30.{n:04d}, 50.{n:04d}"
    if f.kind == "url":
        return f"https://www.instagram.com/no{n}" if "instagram" in f.key else f"https://nshn.ir/no{n}"
    if f.kind == "lines":
        return f"نو{n}\nنو{n}ب"
    if f.kind == "choice":
        return next(v for v, _ in f.options if v != f.value)
    if ".hours" in f.key:
        return HOURS                                  # the same for all branches, so every sentence can follow
    if f.inner:
        words = iter(range(99))
        return re.sub(r"[^\[\]\n]*[\u0621-\u06ccA-Za-z][^\[\]\n]*", lambda m: f" نو{n}و{next(words)} ", f.value)
    return f"نو{n}"


class ChangeEverythingTests(SiteCase):
    def photo(self):
        n = SiteImage.objects.count() + 1
        im = SiteImage(original_name=f"{n}.png", content_type="image/png", size=len(PNG), uploaded_by=self.owner)
        im.file.save(f"{n}.png", ContentFile(PNG), save=True)
        return im.site_path

    def change_all(self):
        """Twice: a dish that gets its first photo also gets a caption and a description."""
        fields, wanted = {}, {}
        req = type("R", (), {"user": self.owner, "META": {}, "session": {}})()
        for _ in range(2):
            new = {k: f for k, f in services.draft_site().fields.items() if k not in fields}
            values = {k: new_value(f, len(fields) + n, self.photo) for n, (k, f) in enumerate(new.items(), 1)}
            services.save_values(req, {k: str(v) for k, v in values.items()})
            fields.update(new)
            wanted.update(values)
        return fields, wanted

    def assertNew(self, text, where, allowed=()):
        words = [w for w in re.findall(r"[\u0621-\u06cc]{2,}", text.replace(HOURS, "")) if not w.startswith("نو") and w not in allowed]
        self.assertEqual(words, [], f"{where}: «{text[:120]}»")

    def test_every_field_reaches_the_export_and_no_old_value_stays(self):
        fields, wanted = self.change_all()
        now = services.draft_site()
        for k, f in now.fields.items():
            self.assertNotEqual(f.value, fields[k].value, f"{k} did not change")
        self.assertEqual((now.left_out, now.notes), ([], []))
        release = self.publish()
        out = services.release_dir(release)
        text = {p.relative_to(out).as_posix(): p.read_text(encoding="utf-8") for p in out.rglob("*") if p.suffix in (".html", ".json", ".js", ".css")}

        everything = "\n".join(text.values())
        for k, v in wanted.items():
            f = now.fields[k]
            if f.kind in ("choice", "geo", "lines", "price") or f.inner:
                continue                                                 # looked at below, in the form they have there
            self.assertIn(str(v).removeprefix("assets/img/"), everything, k)      # the css names a photo from its own folder

        for page in services.pages():
            doc = text[f"{page}.html"]
            w = Walk(doc)
            for t, _ in w.texts:
                if t not in TEXT_EXCEPTIONS:
                    self.assertNew(t, page, {"تومان"} if re.search(r"\d|[۰-۹]", t) else ())
            for t in w.head:
                self.assertNew(t, page + " head")
            for t, _ in w.labels:
                self.assertNew(t, page + " alt")
            for src, _ in w.photos:
                if src not in PHOTO_EXCEPTIONS and src != "band":
                    self.assertRegex(src, r"^assets/img/u/\d+\.png$", page)
            self.assertNotIn("<video", doc, page)                          # every video was switched to its photo
            for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', doc, re.S):
                self.look_at_jsonld(json.loads(raw), page)
        form = r'<(?:input|textarea|select|form)\b[^>]*?\sname="[^"]*"|<option value="[^"]*"|<form [^>]*>'
        self.assertEqual([re.sub(r'\s(?:data-edit[\w-]*|placeholder)="[^"]*"', "", x) for x in re.findall(form, text["reviews.html"])],
                         [re.sub(r'\s(?:data-edit[\w-]*|placeholder)="[^"]*"', "", x) for x in re.findall(form, services.source_html("reviews"))])
        menu = json.loads(text["data/menu.json"])
        for it in menu["items"]:
            for v in it["variants"]:
                self.assertGreater(v["price_rial"], 90_000_000)
                self.assertIn(format(v["price_rial"] // 10, ",").translate(str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")), text["menu.html"])
        self.assertRegex(text["assets/css/theme.css"], r'--band-photo:url\("\.\./img/u/\d+\.png"\)')
        for f in fields.values():                                          # no old photo is referred to anywhere
            if f.kind == "photo" and f.value and f.value not in ("assets/img/hero-tray-1.webp",):
                self.assertNotIn(f.value, everything, f.key)
        pages = re.sub(r"<link [^>]*>", "", "\n".join(t for n, t in text.items() if n.endswith((".html", ".json")) and n.count("/") < 2
                                                      and not n.endswith("manifest.json")))
        old = {m for m in re.findall(r"assets/(?:img|video)/[\w@./-]+", pages) if not m.startswith("assets/img/u/")}
        self.assertEqual(old - set(PHOTO_EXCEPTIONS), set())
        for m in set(re.findall(r"assets/img/u/\d+\.png", everything)):
            self.assertTrue((out / m).is_file(), m)

    def look_at_jsonld(self, node, page):
        """Every sentence of the search data is new; addresses of pages, types and fixed place names stay."""
        fixed = {"addressLocality", "addressRegion", "addressCountry", "@id", "@type", "@context", "url", "servesCuisine", "alternateName",
                 "inLanguage", "areaServed", "logo", "knowsAbout", "keywords", "founder", "slogan"}
        if isinstance(node, list):
            for x in node:
                self.look_at_jsonld(x, page)
        elif isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, (dict, list)) and k not in fixed:
                    self.look_at_jsonld(v, page)
                elif isinstance(v, str) and k not in fixed and v != MENU_NAME:
                    self.assertNew(v.replace(BRAND, ""), f"{page} JSON-LD {k}", {"تا", "تومان"} if k == "priceRange" else ())

    def test_hostile_text_in_every_text_field(self):
        """Script tags, quotes and & in every kind of text: shown as text everywhere, JSON stays JSON."""
        bad = """</script><script>alert("1")</script>'&<img src=x onerror=y>"""
        fields = services.draft_site().fields
        values = {}
        for k, f in fields.items():
            if f.kind == "lines":
                values[k] = bad + "\n" + bad
            elif f.kind == "text" and "[" not in str(f.value):
                values[k] = bad if not f.key.endswith(".hours") else '۱۲ "تا" ۲۳ <b>&'
        req = type("R", (), {"user": self.owner, "META": {}, "session": {}})()
        services.save_values(req, values)
        site = services.draft_site()
        for page in services.pages():
            doc = site.page(page)
            source = services.source_html(page)
            self.assertEqual(doc.count("<script"), source.count("<script"), page)
            self.assertNotIn("<img src=x", doc, page)
            self.assertEqual(len(Walk(doc).photos), len(Walk(source).photos), page)
            for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', doc, re.S):
                json.loads(raw)
        js = site.build("assets/js/app.js").decode("utf-8")
        self.assertNotIn("</script>", js)
        for n in ("menu", "branches", "packs", "site"):
            json.loads(site.build(f"data/{n}.json"))
        self.assertNotIn("<script>alert", self.client.get("/owner/website/publish/").content.decode())
        self.assertNotIn("<script>alert", self.client.get("/owner/website/texts/").content.decode())


class PhotoTests(SiteCase):
    photo = ChangeEverythingTests.photo

    def test_logo_changes_in_header_and_footer_with_its_webp_source(self):
        p = self.photo()
        self.save("logo.main", p)
        self.save("logo.main.alt", 'نشان "تازه"')
        for page in services.pages():
            doc = self.edited(f"{page}.html")
            self.assertNotIn("assets/img/logo.webp", doc, page)
            self.assertNotIn('"assets/img/logo.png"', doc, page)
            self.assertEqual(doc.count(f'<source srcset="{p}" type="image/png">'), 2, page)
            self.assertEqual(doc.count('alt="نشان &quot;تازه&quot;"'), 2, page)
        self.save("logo.main", revert="1")
        self.save("logo.main.alt", revert="1")
        self.assertFalse(services.has_unpublished_changes())

    def test_old_footer_logo_choice_also_changes_the_webp_source(self):
        """An image override saved before T-108 on the footer logo: it had no effect in browsers, now it has."""
        slot = next(s for s in services.image_slots("about") if s.src.endswith("logo.png"))
        d, p = services.get_draft(), self.photo()
        d.content["images"] = {slot.key: {"orig": slot.src, "value": p}}
        d.save()
        doc = self.edited("about.html")
        self.assertEqual(doc.count(f'<source srcset="{p}" type="image/png">'), 1)
        self.assertEqual(doc.count("assets/img/logo.webp"), 1)                          # the header keeps the site logo

    def test_photo_instead_of_a_video(self):
        p = self.photo()
        self.save("video.menu.poster", p)
        doc = self.edited()
        self.assertIn(f'<video poster="{p}" data-lazyvideo', doc)
        self.save("video.menu.show", "photo")
        self.save("video.menu.alt", "کباب آزمایشی")
        doc = self.edited()
        self.assertIn(f'<span class="hm-media"><img src="{p}" alt="کباب آزمایشی" loading="lazy" decoding="async"></span>', doc)
        self.assertNotIn("tile-menu", doc)
        self.assertEqual(doc.count("<video"), 4)
        self.save("video.prep.show", "photo")
        self.assertIn('<img class="media" src="assets/img/prep-poster.webp" alt="آماده‌سازی کوبیده با دست"', self.edited("about.html"))
        self.save("video.menu.show", "video")
        self.assertIn("tile-menu.webm", self.edited())

    def test_band_and_share_photo(self):
        band, share = self.photo(), self.photo()
        self.assertIsNone(services.draft_site().build("assets/css/theme.css"))
        before = self.edited("menu.html")
        self.save("band.photo", band)
        self.save("share.photo", share)
        self.assertIn(f'--band-photo:url("../img/u/{band.rsplit("/", 1)[-1]}")', self.edited("assets/css/theme.css"))
        after = self.edited("menu.html")
        rx = r"theme\.css\?v=(\w+)"
        self.assertNotEqual(re.search(rx, before).group(1), re.search(rx, after).group(1))   # a new address: seen at once
        for page in services.pages():
            doc = self.edited(f"{page}.html")
            self.assertNotIn("og-share.jpg", doc, page)
            if 'og:image"' in doc:
                self.assertEqual(doc.count(f'content="https://khanekababdorin.ir/{share}"'), 2, page)

    def test_photo_and_description_of_a_dish_everywhere(self):
        p = self.photo()
        self.save("dish.kubideh.image", p)
        self.save("dish.kubideh.alt", "سیخ آزمایشی")
        self.assertIn(f'src="{p}" alt="سیخ آزمایشی"', self.edited("menu.html"))
        item = next(i for i in json.loads(self.edited("data/menu.json"))["items"] if i["id"] == "kubideh")
        self.assertEqual((item["image"], item["imageAlt"]), (p, "سیخ آزمایشی"))

    def test_upload_straight_to_the_place(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        r = self.client.post("/owner/website/upload/", {"key": "index.img1", "file": SimpleUploadedFile("photo.png", PNG)})
        self.assertEqual(r.json(), {"ok": True, "warning": ""})
        im = SiteImage.objects.get()
        self.assertIn(f'src="{im.site_path}"', self.edited())
        for key, name, data in (("index.img1", "x.webp", PNG), ("index.img1", "x.svg", b"<svg/>"), ("nav.menu", "x.png", PNG)):
            r = self.client.post("/owner/website/upload/", {"key": key, "file": SimpleUploadedFile(name, data)})
            self.assertEqual(r.status_code, 400, (key, name))
        self.assertEqual(SiteImage.objects.count(), 1)
        self.assertEqual(self.save("index.img1", "assets/img/u/999.png", ok=False)["ok"], False)
        self.assertEqual(self.save("index.img1", "https://example.com/a.png", ok=False)["ok"], False)


class NoOldValuesInThePageTests(SiteCase):
    """Part E: what search engines read in the page source follows the owner's values."""

    def graph(self, page):
        raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', self.edited(f"{page}.html"), re.S).group(1)
        return json.loads(raw)["@graph"]

    def test_price_in_the_static_menu_offers_and_price_range(self):
        old = next(v for i in services.source_json("menu")["items"] if i["id"] == "soltani" for v in i["variants"])
        self.save("dish.soltani.price.با برنج", "99,990,000")
        doc = self.edited("menu.html")
        self.assertIn("۹٬۹۹۹٬۰۰۰", doc)
        offers = [r["offers"]["price"] for s in self.graph("menu")[0]["hasMenuSection"] for r in s["hasMenuItem"]]
        self.assertIn(99_990_000, offers)
        self.assertNotIn(old["price_rial"], offers)
        for page in ("index", "shahrara", "fatemi", "shahin"):
            for node in self.graph(page):
                if node["@type"] == "Restaurant":
                    self.assertRegex(node["priceRange"], r"^[۰-۹٬]+ تا ۹٬۹۹۹٬۰۰۰ تومان$")

    def test_branch_hours_in_the_search_data(self):
        self.save("branch.shahin.hours", "۱۲ تا ۲۴")
        self.assertEqual(self.graph("shahin")[0]["openingHours"], "Mo-Su 12:00-23:59")
        self.save("branch.shahin.hours", "فقط ناهار")                       # not readable as a time: none is better than a wrong one
        self.assertNotIn("openingHours", self.graph("shahin")[0])

    def test_preview_shows_the_same_page_as_the_export(self):
        self.save("dish.soltani.name", "سلطانی آزمایشی")
        got = self.client.get("/owner/website/preview/menu.html").content.decode()
        self.assertEqual(got.replace('\n<script src="__preview__.js"></script>', "", 1), self.edited("menu.html"))


class PublishFlowTests(SiteCase):
    """Part F: the owner always sees what is on the site, what is not, and the next step."""

    def test_save_publish_download(self):
        self.assertNotContains(self.client.get("/owner/website/menu/"), "هنوز روی سایت نیست")
        self.save("bar.call", "زنگ آزمایشی")
        for u in ("", "menu/", "info/", "texts/", "images/", "packs/"):
            r = self.client.get(f"/owner/website/{u}")
            self.assertContains(r, "۱ تغییر هنوز روی سایت نیست")
            self.assertContains(r, "/owner/website/publish/")
        page = self.client.get("/owner/website/publish/").content.decode()
        for part in ("همه‌ی صفحه‌ها ← نوار پایین گوشی", "سفارش تلفنی", "زنگ آزمایشی"):    # place, old and new text
            self.assertIn(part, page)
        r = self.client.post("/owner/website/publish/", {"confirm": "yes"}, follow=True)
        self.assertEqual(r.redirect_chain[-1][0], "/owner/website/publish/1/")
        self.assertContains(r, "/owner/website/releases/1/download/")
        for step in ("httpdocs", "Overwrite", "هیچ فایلی را پاک نکنید"):
            self.assertContains(r, step)
        self.assertNotContains(self.client.get("/owner/website/"), "در این بسته نیست")
        self.save("bar.call", "زنگ دیگر")
        self.assertContains(self.client.get("/owner/website/"), "۱ تغییر تازه در این بسته نیست")

    def test_only_the_owner_sees_the_page_after_publishing(self):
        self.save("bar.call", "زنگ آزمایشی")
        self.publish()
        for user in (self.mgr, self.other):
            self.client.force_login(user)
            self.assertIn(self.client.get("/owner/website/publish/1/").status_code, (302, 403, 404))
        self.client.logout()
        self.assertIn(self.client.get("/owner/website/edit/").status_code, (302, 403, 404))

    def test_no_text_says_that_uploading_is_not_possible(self):
        self.save("bar.call", "زنگ آزمایشی")
        for u in ("", "publish/", "history/"):
            self.assertNotContains(self.client.get(f"/owner/website/{u}"), "انجام نمی‌شود")
