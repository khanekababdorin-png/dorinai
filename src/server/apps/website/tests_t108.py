"""T-108: website changes really show on the public site, and every text / photo is editable by the owner.
Invented values only; temporary database, upload folder and export folder. The source of the site is never changed —
tests that need «the source changed later» work on a COPY of src/website."""
import json
import re
import shutil
import tempfile
from pathlib import Path

from django.test import TestCase, override_settings

from apps.branch.tests import make_users
from . import services, versions
from .models import SiteRelease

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
        return services.build_file(content or services.default_content(), name).decode("utf-8")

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
                self.assertEqual(v, versions.short_hash(services._built_or_source(content, path)), (page, path))

    def test_hash_changes_only_with_its_file(self):
        src = self.copy_source()
        before = dict(ASSET.findall(self.page()))
        self.assertEqual(before, dict(ASSET.findall(self.page())))
        (src / "assets/css/enhance.css").write_text("/* changed */", encoding="utf-8")
        after = dict(ASSET.findall(self.page()))
        self.assertEqual([p for p in before if before[p] != after[p]], ["assets/css/enhance.css"])

    def test_changed_data_gives_data_and_app_js_a_new_address(self):
        content = services.default_content()
        js = services.build_file(content, "assets/js/app.js")
        v = dict(ASSET.findall(self.page()))["assets/js/app.js"]
        content["menu"]["items"][0]["variants"][0]["price_rial"] = 12345670
        self.assertNotEqual(js, services.build_file(content, "assets/js/app.js"))
        self.assertNotEqual(v, dict(ASSET.findall(self.page(content=content)))["assets/js/app.js"])


class OldKeysTests(SiteCase):
    def test_old_numbering_of_all_pages_is_unchanged(self):
        """Saved texts / images are keyed by position (index.1, about.4, index.img2) and compared with the original:
        key + original of EVERY page must stay exactly as before T-108."""
        now = {p: {"texts": [[s.key, s.text, s.area] for s in services.text_slots(p)],
                   "images": [[s.key, s.src] for s in services.image_slots(p)]} for p in services.pages()}
        self.assertEqual(now, OLD_NUMBERING)
