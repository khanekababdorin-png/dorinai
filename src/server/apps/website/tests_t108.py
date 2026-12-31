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
from .build import Site
from .models import SiteDraft, SiteRelease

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

    def publish(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post("/owner/website/publish/", {"note": "آزمون", "confirm": "yes"})
        self.assertEqual(r.status_code, 302)
        return SiteRelease.objects.first()

    def copy_source(self):
        """A private copy of the site source that a test may change (= a later change by the website session)."""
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
        self.client.post("/owner/website/menu/", self.menu_form(**{"price-soltani-0": "17,000,000"}))
        draft.refresh_from_db()
        self.assertEqual(len(Site(draft.content).left_out), 3)
        self.client.post("/owner/website/publish/", {"action": "drop"})
        draft.refresh_from_db()
        self.assertEqual(Site(draft.content).left_out, [])
        self.assertEqual(self.item(draft.content["menu"], "barg")["name"], "برگ آزمایشی")

    def menu_form(self, **over):
        data = {}
        for it in services.draft_site().data["menu"]["items"]:
            data.update({f"name-{it['id']}": it["name"], f"desc-{it['id']}": it["description"]})
            data.update({f"price-{it['id']}-{k}": v["price_rial"] for k, v in enumerate(it["variants"])})
        return {**data, **over}
