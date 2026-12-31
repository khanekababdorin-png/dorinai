"""T-108: website changes really show on the public site, and every text / photo is editable by the owner.
Invented values only; temporary database, upload folder and export folder. The source of the site is never changed —
tests that need «the source changed later» work on a COPY of src/website."""
import json
import re
import shutil
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path

from django.test import TestCase, override_settings

from apps.branch.tests import make_users
from . import services, versions
from .build import WORDS_RE, Site
from .models import SiteDraft, SiteRelease
from .places import STRIP_RE, to_text

TMP = tempfile.mkdtemp(prefix="dorin-test-t108-")
OLD_NUMBERING = json.loads((Path(__file__).parent / "testdata" / "old_numbering.json").read_text(encoding="utf-8"))
ASSET = re.compile(r'(?:href|src)="(assets/(?:css|js)/[^"?]+)\?v=([^"]+)"')


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


@override_settings(MEDIA_ROOT=TMP + "/media", WEBSITE_EXPORT_DIR=TMP + "/export")
class SiteCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.mgr, cls.other, cls.shahin, cls.fatemi = make_users()

    def setUp(self):
        self.client.force_login(self.owner)

    def save(self, key, value="", ok=True, **more):
        r = self.client.post("/owner/website/save/", {"key": key, "value": value, **more})
        self.assertEqual(r.json()["ok"], ok, r.json())
        return r.json()

    def edited(self, path="index.html"):
        """One file of the site as the draft would publish it."""
        return services.draft_site().build(path).decode("utf-8")

    def publish(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post("/owner/website/publish/", {"note": "آزمون", "confirm": "yes"})
        self.assertEqual(r.status_code, 302)
        return SiteRelease.objects.first()

    def copy_source(self):
        """A private copy of the site source that a test may change (= a later change by the website session)."""
        Path(TMP).mkdir(exist_ok=True)       # T-107b: tests_t108_all cleans the shared folder when it runs first
        d = Path(tempfile.mkdtemp(dir=TMP)) / "website"
        shutil.copytree(services.source_dir(), d, ignore=shutil.ignore_patterns(".shots", "upload-ready", "video"))
        over = override_settings(WEBSITE_SOURCE_DIR=str(d))
        over.enable()
        self.addCleanup(over.disable)
        return d


class FreshAddressTests(SiteCase):
    """Part A: an address that does not change is seen OLD for days, so addresses change with the content."""

    def page(self, name="index.html", content=None):
        return Site(content or services.default_content()).build(name).decode("utf-8")

    def test_app_js_loads_data_versioned_and_never_from_cache(self):
        js = (services.source_dir() / "assets/js/app.js").read_text(encoding="utf-8")
        self.assertIn("fetch('data/' + name + '.json?v=' + DATA_V, { cache: 'no-cache' })", js)
        for page in services.pages():
            self.assertNotIn("t079", services.source_html(page), page)
            self.assertNotIn("fresh1", services.source_html(page), page)

    def test_every_local_asset_has_the_hash_of_its_built_file(self):
        content = services.default_content()
        for page in services.pages():
            doc = self.page(f"{page}.html", content)
            found = ASSET.findall(doc)
            self.assertEqual(sorted(p for p, _ in found), sorted(versions.local_assets(doc)), page)
            self.assertGreaterEqual(len(found), 5, page)
            for path, v in found:
                self.assertEqual(v, versions.short_hash(Site(content).read(path)), (page, path))

    def test_hash_changes_only_with_its_file(self):
        src = self.copy_source()
        before = dict(ASSET.findall(self.page()))
        self.assertEqual(before, dict(ASSET.findall(self.page())))
        (src / "assets/css/enhance.css").write_text("/* changed */", encoding="utf-8")
        after = dict(ASSET.findall(self.page()))
        self.assertEqual([p for p in before if before[p] != after[p]], ["assets/css/enhance.css"])

    def test_changed_data_gives_data_and_app_js_a_new_address(self):
        content = services.default_content()
        js = Site(content).build("assets/js/app.js")
        v = dict(ASSET.findall(self.page()))["assets/js/app.js"]
        content["menu"]["items"][0]["variants"][0]["price_rial"] = 12345670
        self.assertNotEqual(js, Site(content).build("assets/js/app.js"))
        self.assertNotEqual(v, dict(ASSET.findall(self.page(content=content)))["assets/js/app.js"])


class OldKeysTests(SiteCase):
    def test_old_numbering_of_all_pages_is_unchanged(self):
        """Saved texts / images are keyed by position (index.1, about.4, index.img2) and compared with the original:
        key + original of EVERY page must stay exactly as before T-108."""
        now = {p: {"texts": [[s.key, s.text, s.area] for s in services.text_slots(p)],
                   "images": [[s.key, s.src] for s in services.image_slots(p)]} for p in services.pages()}
        self.assertEqual(now, OLD_NUMBERING)


class SourceChangedLaterTests(SiteCase):
    """Part B: an export never undoes a newer change of the site, and never drops an owner value silently."""

    def setUp(self):
        super().setUp()
        self.src = self.copy_source()

    def edit_json(self, name, change):
        p = self.src / "data" / f"{name}.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        change(d)
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

    def download(self, release, query=""):
        r = self.client.get(f"/owner/website/releases/{release.number}/download/{query}")
        self.assertEqual(r["Content-Type"], "application/zip")
        return zipfile.ZipFile(BytesIO(b"".join(r.streaming_content)))

    def item(self, menu, i):
        return next(x for x in menu["items"] if x["id"] == i)

    def price(self, menu, i, label):
        return next(v["price_rial"] for v in self.item(menu, i)["variants"] if v["label"] == label)

    def owner_release(self):
        """A release saved in the OLD shape (whole copies, no new keys), as they are on the server today."""
        c = {n: services.source_json(n) for n in services.DATA_NAMES}
        self.item(c["menu"], "barg")["variants"][1]["price_rial"] = 19999990          # «با برنج»
        self.item(c["menu"], "barg")["name"] = "برگ آزمایشی"
        c["branches"]["branches"][0]["address"] = "نشانی آزمایشی مالک"
        slot = next(s for s in services.text_slots("about") if s.tag == "p")
        c["texts"], c["images"] = {slot.key: {"orig": slot.text, "value": "متن مالک در درباره ما"}}, {}
        SiteDraft.objects.all().delete()
        SiteDraft.objects.create(content=c)
        return SiteRelease.objects.create(number=1, content=c, created_by=self.owner)

    def later_changes(self):
        def menu(d):
            d["items"].insert(0, {"id": "new-dish", "category": "meat", "name": "غذای تازه سایت", "description": "",
                                  "variants": [{"label": "خوراک", "price_rial": 1230000}], "image": None, "featured": False})
            self.item(d, "barg")["variants"].reverse()
            d["layout"][0]["rows"].insert(0, {"item": "new-dish", "v": "خوراک"})
            d["layout"].reverse()
        self.edit_json("menu", menu)
        self.edit_json("branches", lambda d: d["branches"][0].update(neshanUrl="https://nshn.ir/_new-link"))

    def check(self, z):
        menu = json.loads(z.read("data/menu.json"))
        self.assertEqual(menu["items"][0]["name"], "غذای تازه سایت")                  # the newer site change …
        self.assertEqual([s["id"] for s in menu["layout"]], ["other", "chelo", "kebab"])
        self.assertEqual(self.price(menu, "barg", "با برنج"), 19999990)               # … and the owner's values
        self.assertEqual(self.price(menu, "barg", "خوراک"), 12700000)                 # by label, not by position
        self.assertEqual(self.item(menu, "barg")["name"], "برگ آزمایشی")
        b = json.loads(z.read("data/branches.json"))["branches"][0]
        self.assertEqual((b["address"], b["neshanUrl"]), ("نشانی آزمایشی مالک", "https://nshn.ir/_new-link"))
        self.assertIn("متن مالک در درباره ما", z.read("about.html").decode("utf-8"))

    def test_next_export_keeps_both(self):
        self.owner_release()
        self.later_changes()
        self.assertEqual(services.pending_changes(), [])
        page = self.client.get("/owner/website/menu/").content.decode()
        self.assertIn("غذای تازه سایت", page)                                         # the draft shows the new dish
        draft = SiteDraft.objects.get()
        self.item(draft.content["menu"], "soltani")["variants"][0]["price_rial"] = 18888880
        draft.save()
        rel = self.publish()
        z = self.download(rel)
        self.check(z)
        self.assertEqual(self.price(json.loads(z.read("data/menu.json")), "soltani", "با برنج"), 18888880)

    def test_download_is_rebuilt_only_when_the_source_changed(self):
        rel = self.owner_release()
        self.download(rel)
        package = services.release_dir(rel).with_suffix(".zip")
        package.write_bytes(package.read_bytes() + b" ")                               # a mark: not rebuilt
        size = package.stat().st_size
        self.download(rel)
        self.assertEqual(package.stat().st_size, size)
        self.later_changes()
        self.check(self.download(rel))
        services.release_dir(rel).with_suffix(".source").unlink()                      # a zip from before T-108
        package.write_bytes(b"old")
        self.check(self.download(rel))

    def test_value_without_a_place_is_named_never_dropped_silently(self):
        rel = self.owner_release()
        key = next(iter(rel.content["texts"]))
        def menu(d):
            d["items"] = [i for i in d["items"] if i["id"] != "soup"]
            self.item(d, "barg")["variants"][1]["label"] = "با برنج ایرانی"
        self.edit_json("menu", menu)
        about = self.src / "about.html"
        about.write_text(about.read_text(encoding="utf-8").replace(rel.content["texts"][key]["orig"], "متن تازه‌ی سایت"),
                         encoding="utf-8")
        for url in ("/owner/website/publish/", "/owner/website/", "/owner/website/releases/1/download/"):
            page = self.client.get(url).content.decode()
            for text in ("متن مالک در درباره ما", "سوپ جو", "۱۹٬۹۹۹٬۹۹۰", "درباره ما"):
                self.assertIn(text, page, url)
        z = self.download(rel, "?ok=1")                                                # still given, without them
        self.assertIn("متن تازه‌ی سایت", z.read("about.html").decode("utf-8"))
        # saving another field keeps them; only the owner puts them away
        draft = SiteDraft.objects.get()
        self.save("dish.soltani.price.با برنج", "17,000,000")
        draft.refresh_from_db()
        self.assertEqual(len(Site(draft.content).left_out), 3)
        self.client.post("/owner/website/publish/", {"action": "drop"})
        draft.refresh_from_db()
        self.assertEqual(Site(draft.content).left_out, [])
        self.assertEqual(self.item(draft.content["menu"], "barg")["name"], "برگ آزمایشی")



def plain(doc):
    """A source page without the marks that are taken out of every built page."""
    return re.sub(r"<!--(?:e:[\w.\-]+|/e)-->", "", STRIP_RE.sub("", doc))


class TextTests(SiteCase):
    """Part C: every text of the site."""

    def test_without_edits_the_built_pages_are_the_source_pages(self):
        """Also proves that the server writes the same markup as the blocks app.js fills (data-render)."""
        site = Site(services.default_content())
        for page in services.pages():
            self.assertEqual(plain(services.source_html(page)), site.page(page), page)
        self.assertIsNone(site.build("assets/css/theme.css"))

    def test_caption_under_a_dish_photo(self):
        self.save("dish.barg.caption", "برگ دُرین روی ذغال")
        menu = self.edited("menu.html")
        self.assertIn("<figcaption>برگ دُرین روی ذغال</figcaption>", menu)
        self.assertIn("کباب برگ مخصوص<small>", menu)                                   # the dish name stays
        self.assertIn('"caption": "برگ دُرین روی ذغال"', self.edited("data/menu.json"))
        self.save("dish.barg.caption", "")                                              # empty = the dish name
        self.assertIn("<figcaption>کباب برگ مخصوص</figcaption>", self.edited("menu.html"))
        self.assertNotIn("caption", self.edited("data/menu.json"))

    def test_popular_dish_caption_and_choice(self):
        self.save("pop.kubideh.name", "کوبیده‌ی محبوب")
        self.assertIn("<h3>کوبیده‌ی محبوب</h3>", self.edited())
        self.save("pop.kubideh.name", revert="1")
        self.save("pop.kubideh.dish", "soltani")                                        # another dish: its name and photo
        doc = self.edited()
        self.assertIn('<img src="assets/img/dish-soltani.webp" alt="چلوکباب سلطانی"', doc)
        self.assertIn("<h3>چلوکباب سلطانی</h3>", doc)
        first = json.loads(self.edited("data/menu.json"))["popular"][0]
        self.assertEqual(first, {"item": "soltani", "name": "چلوکباب سلطانی"})
        self.save("pop.kubideh.dish", "no-such-dish", ok=False)

    def test_menu_rows_and_section_titles(self):
        self.save("row.chelo.barg.با برنج.name", "چلو برگ تازه")
        self.save("row.chelo.barg.با برنج.desc", "با کره")
        self.save("sec.kebab.subtitle", "")
        self.save("sec.other.title", "کنار غذا")
        doc = self.edited("menu.html")
        self.assertIn("چلو برگ تازه<small>با کره</small>", doc)
        self.assertIn('<p class="mp-sub">قیمت‌ها به تومان</p>', doc)                      # hidden, no gap
        self.assertIn('<a href="#mp-other">کنار غذا</a>', doc)
        self.assertNotIn("چلوکباب برگ مخصوص", doc)

    def test_no_field_without_effect(self):
        """Descriptions that no row shows and the unused name of «سوپ جو» are not offered."""
        fields = services.draft_site().fields
        for i in ("mix", "dosikh", "zereshk", "gheyme-ghorme", "chelokareh", "soup"):
            self.assertNotIn(f"dish.{i}.description", fields)
        self.assertNotIn("dish.soup.name", fields)
        self.assertNotIn("site.hours", fields)

    def test_text_with_line_breaks_and_links(self):
        self.save("index.hero.title", "طعم خوب\nروزهای <b>تازه</b>\nامروز")
        self.save("index.hero.brand", "خانه کباب ما")
        doc = self.edited()
        self.assertIn('<h1 class="hm-title">طعم خوب<br>روزهای &lt;b&gt;تازه&lt;/b&gt;<br>امروز<span>خانه کباب ما</span></h1>', doc)
        self.save("index.story", "ما در [ستارخان]، [فاطمی] و [شاهین] هستیم.")
        self.assertIn('<p>ما در <a href="shahrara.html">ستارخان</a>، <a href="fatemi.html">فاطمی</a> و '
                      '<a href="shahin.html">شاهین</a> هستیم.</p>', self.edited())
        for bad in ("بدون پیوند", "[یک] و [دو]", "[یک] [دو] [سه] ]"):
            self.assertIn("پیوند", self.save("index.story", bad, ok=False)["error"])

    def test_styled_word_is_one_value_everywhere(self):
        self.save("nav.vip1", "بسته‌های")
        self.save("vip.lead", "برای مهمانی [هرچه این‌جا باشد] ما را بخواهید.")
        for page in services.pages():
            doc = self.edited(f"{page}.html")
            self.assertNotIn("<span>پک‌های</span>", doc, page)
            self.assertIn('<span>بسته‌های</span><span class="pv-v">VIP</span>', doc, page)
        self.assertIn('برای مهمانی <span class="pv"><span>بسته‌های</span><span class="pv-v">VIP</span></span> ما را بخواهید.',
                      self.edited("vip.html"))

    def test_menu_footer_and_phone_bar_once_for_all_pages(self):
        foot = next(s for s in services.text_slots("about") if s.text == "ما را دنبال کنید")
        key = next(f.key for f in services.draft_site().fields.values() if f.orig == foot.text)
        for k, v in (("nav.branches", "شعبه‌های ما"), ("foot.copy", "متن آخر آزمایشی"), ("bar.call", "زنگ بزنید"), (key, "با ما باشید")):
            self.save(k, v)
        for page in services.pages():
            doc = self.edited(f"{page}.html")
            for text in ("متن آخر آزمایشی", "زنگ بزنید", "با ما باشید", '<a href="branches.html">شعبه‌های ما</a>'):
                self.assertIn(text, doc, page)
            self.assertNotIn("ما را دنبال کنید", doc, page)

    def test_words_of_app_js(self):
        self.save("word.call", "زنگ \"بزنید\" </script>")
        js = self.edited("assets/js/app.js")
        self.assertIn('"call": "زنگ \\"بزنید\\" \\u003c/script>"', js)
        self.assertNotIn("تماس برای سفارش", js)
        for page in ("branches", "shahin", "vip", "order"):
            self.assertIn("زنگ &quot;بزنید&quot; &lt;/script&gt;", self.edited(f"{page}.html"), page)
            self.assertNotIn("تماس برای سفارش", self.edited(f"{page}.html"), page)

    def test_app_js_writes_no_other_persian_text(self):
        """Every Persian word app.js puts on a page is in its W block, so it is editable."""
        js = (services.source_dir() / "assets/js/app.js").read_text(encoding="utf-8")
        code = re.sub(r"/\*.*?\*/", "", WORDS_RE.sub("", js), flags=re.S)
        left = [line.strip() for line in code.splitlines() if re.search(r"[\u0621-\u06cc]{2}", line)]
        allowed = ("این نسخه پیش‌نمایش است",              # only in the owner's preview, never on the public site
                   "خواندن اطلاعات سایت ممکن نشد")        # needs data-render="menu-note", which no page has
        self.assertEqual([x for x in left if not any(a in x for a in allowed)], [])
        self.assertFalse(any('data-render="menu-note"' in services.source_html(p) for p in services.pages()))

    def test_search_and_share_texts(self):
        self.save("head.about.title", 'عنوان "تازه" & <خوب>')
        self.save("head.about.desc", "توضیح تازه")
        doc = self.edited("about.html")
        self.assertEqual(doc.count("عنوان &quot;تازه&quot; &amp; &lt;خوب&gt;"), 3)
        self.assertEqual(doc.count('content="توضیح تازه"'), 3)

    def test_branch_values_from_one_place(self):
        src = services.source_json("branches")["branches"][1]
        new = {"name": "شعبه آزمایش", "address": "خیابان نمونه، کوچه‌ی یک", "phoneDisplay": "۰۲۱۰۰۰۰۰۰۰۱", "hours": "۱۲:۰۰ تا ۲۲:۰۰"}
        for f, v in new.items():
            self.save(f"branch.fatemi.{f}", v)
        self.save("branch.fatemi.geo", "https://www.google.com/maps/place/x/@35.7001,51.4002,17z")
        self.save("branch.fatemi.neshanUrl", "https://nshn.ir/_test")
        for page in services.pages():
            doc = self.edited(f"{page}.html")
            for old in (src["name"] + "<", src["address"], src["phoneDisplay"], "+982186126409", src["neshanUrl"], str(src["lat"])):
                self.assertNotIn(old, doc, page)
            self.assertIn('href="tel:+982100000001"', doc, page)
        own = self.edited("fatemi.html")
        self.assertIn('<h1 class="glow-title big">شعبه آزمایش</h1>', own)
        self.assertIn("همه‌روزه از ساعت ۱۲:۰۰ تا ۲۲:۰۰", own)
        self.assertIn("query=35.7001%2C51.4002", own)
        head = own.split("</head>", 1)[0]
        self.assertIn("خیابان نمونه، کوچه‌ی یک. تلفن ۰۲۱۰۰۰۰۰۰۰۱، همه‌روزه ۱۲:۰۰ تا ۲۲:۰۰", head)
        # the review form shows the new name and still sends the value submit.php knows
        self.assertIn('<option value="شعبه فاطمی">شعبه آزمایش</option>', self.edited("reviews.html"))
        # one branch differs: the sentence for all branches is left for the owner, who is told
        self.assertIn("ساعت کار شعبه‌ها یکی نیست", " ".join(services.draft_site().notes))
        for b in ("shahrara", "shahin"):
            self.save(f"branch.{b}.hours", new["hours"])
        for page in services.pages():
            self.assertNotIn("۱۱:۳۰", self.edited(f"{page}.html"), page)
        self.save("branch.fatemi.phoneDisplay", "۱۲۳", ok=False)
        self.save("branch.fatemi.neshanUrl", "javascript:alert(1)", ok=False)
        self.save("branch.fatemi.neshanUrl", 'https://nshn.ir/"><script>', ok=False)
        self.save("site.instagramUrl", "https://example.com/x", ok=False)

    def test_old_text_key_of_a_branch_title_still_counts(self):
        slot = next(s for s in services.text_slots("shahin") if s.tag == "h1")
        d = services.get_draft()
        d.content["texts"] = {slot.key: {"orig": slot.text, "value": "شاهینِ ما"}}
        d.save()
        self.assertIn(">شاهینِ ما</h1>", self.edited("shahin.html"))
        self.save(slot.key, revert="1")
        self.assertIn(">شعبه شاهین</h1>", self.edited("shahin.html"))
        self.assertNotIn(slot.key, services.draft_site().fields)

    def test_same_key_has_the_same_original_everywhere(self):
        site, seen = Site(services.default_content()), {}
        for page in site.pages.values():
            for p in page.places:
                text = to_text(p.inner, site.value_of)
                self.assertEqual(seen.setdefault(p.key, text), text, (page.name, p.key))
                self.assertEqual(text, site.fields[p.key].orig, (page.name, p.key))

    def test_empty_and_original_values_go_back(self):
        key = next(s.key for s in services.text_slots("about") if s.tag == "p")
        orig = services.draft_site().fields[key].orig
        self.save(key, "چیز دیگر")
        self.assertTrue(services.draft_site().fields[key].changed)
        self.save(key, "")
        self.assertEqual(services.get_draft().content["texts"], {})
        self.save(key, "چیز دیگر")
        self.save(key, orig)
        self.assertFalse(services.has_unpublished_changes())

    def test_long_text_gives_a_soft_warning(self):
        self.assertIn("بلندتر", self.save("bar.call", "برای سفارش همین حالا با نزدیک‌ترین شعبه تماس بگیرید")["warning"])
        self.assertEqual(self.save("bar.call", "زنگ بزنید")["warning"], "")

    def test_edit_view_has_the_keys_and_only_there(self):
        page = self.client.get("/owner/website/edit/").content.decode()
        for part in ('data-edit="index.story"', '<dorin-e data-edit="index.hero.title">', 'data-edit="pop.kubideh.name"', "edit.js"):
            self.assertIn(part, page)
        self.save("nav.menu", "منوی ما")
        self.publish()
        out = services.release_dir(SiteRelease.objects.get())
        for f in out.rglob("*"):
            if f.suffix in (".html", ".js", ".css", ".json"):
                text = f.read_text(encoding="utf-8")
                for mark in ("dorin-e", "data-edit", "data-photo", "<!--e:", "ed-box"):
                    self.assertNotIn(mark, text.replace("dorin-edit", "") if f.suffix == ".js" else text, (f.name, mark))
        self.assertEqual([f.name for f in out.rglob("edit.*")], [])

    def test_every_page_of_the_owner_opens(self):
        self.save("dish.barg.caption", "نوشته‌ی آزمایشی")
        for u in ("", "menu/", "packs/", "info/", "texts/", "images/", "publish/", "history/", "field/?key=index.story"):
            self.assertEqual(self.client.get(f"/owner/website/{u}").status_code, 200, u)
        for p in services.pages():
            self.assertEqual(self.client.get(f"/owner/website/edit/{p}.html").status_code, 200, p)
