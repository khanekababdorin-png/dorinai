"""Website content management: owner-only, draft vs published, preview, explicit publish, discard, history, export.
Temporary test database, upload folder and export folder only — the real site and the source files are never changed."""
import json
import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.services import BusinessError
from apps.branch.tests import PW, make_users
from apps.core.models import AuditLog
from . import services
from .build import Site
from .models import SiteDraft, SiteImage, SiteRelease

SOLTANI = "dish.soltani.price.با برنج"
TMP = tempfile.mkdtemp(prefix="dorin-test-website-")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


@override_settings(MEDIA_ROOT=TMP + "/media", WEBSITE_EXPORT_DIR=TMP + "/export")
class WebsiteTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.login(self.owner)
        self.src_menu = (services.source_dir() / "data" / "menu.json").read_bytes()

    def tearDown(self):
        # the source of the site is never modified by anything the dashboard does
        self.assertEqual((services.source_dir() / "data" / "menu.json").read_bytes(), self.src_menu)

    def login(self, user):
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW})

    def menu_post(self, over=None):
        """The menu form as the browser sends it: every field, with the changed ones on top."""
        data = {f.key: f.value for f in services.draft_site().fields.values() if f.group == "menu-data" and f.kind != "photo"}
        return self.client.post("/owner/website/menu/", {**data, **(over or {})})

    def set(self, key, value):
        return self.client.post("/owner/website/save/", {"key": key, "value": value})

    def publish(self, confirm=True, note="آزمون"):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post("/owner/website/publish/", {"note": note, **({"confirm": "yes"} if confirm else {})})

    # ---------------------------------------------------------------- content preserved
    def test_initial_content_is_current_site(self):
        c = services.default_content()
        soltani = next(i for i in c["menu"]["items"] if i["id"] == "soltani")
        self.assertEqual(soltani["variants"][0]["price_rial"], 17650000)        # prices unchanged, in rial
        self.assertEqual(len(c["branches"]["branches"]), 3)
        self.assertEqual(services.get_draft().content, services.published_content())
        self.assertFalse(services.has_unpublished_changes())

    def test_staff_login_link_in_every_page_menu(self):
        for page in services.pages():
            html = services.source_html(page)
            nav = html.split('data-nav aria-label="منوی اصلی">', 1)[1].split("</nav>", 1)[0]
            self.assertIn('href="https://app.khanekababdorin.ir"', nav, page)
            self.assertIn("ورود کارکنان", nav, page)
            self.assertLess(nav.index("ثبت نظرات"), nav.index("ورود کارکنان"), page)   # right under «ثبت نظرات»
            self.assertIn("enhance.css", html, page)

    # ---------------------------------------------------------------- access
    def test_only_owner(self):
        urls = ["/owner/website/", "/owner/website/menu/", "/owner/website/texts/", "/owner/website/images/",
                "/owner/website/packs/", "/owner/website/info/", "/owner/website/history/", "/owner/website/publish/",
                "/owner/website/preview/", "/owner/website/preview/menu.html", "/owner/website/edit/",
                "/owner/website/edit/menu.html", "/owner/website/editor/edit.js", "/owner/website/field/?key=nav.menu"]
        cm = User.objects.create_user("t_cm", password=PW, role=Role.CENTRAL_MANAGER)
        for u in (self.mgr, self.other, cm):
            self.login(u)
            code = 404 if u is cm else 403                   # T-012: central manager -> 404 on owner pages
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, code, (u.username, url))
            self.assertEqual(self.menu_post().status_code, code)
            self.assertEqual(self.client.post("/owner/website/discard/").status_code, code)
            self.assertEqual(self.set("nav.menu", "x").status_code, code)
            self.assertEqual(self.client.post("/owner/website/upload/").status_code, code)
        self.client.logout()
        self.assertEqual(self.client.get("/owner/website/preview/").status_code, 302)
        req = self.client.get("/").wsgi_request
        req.user = self.mgr
        with self.assertRaises(BusinessError):
            services.save_values(req, {"nav.menu": "x"})
        with self.assertRaises(BusinessError):
            services.publish(req, "", True)

    # ---------------------------------------------------------------- draft, preview, publish
    def test_price_change_stays_in_draft_until_explicit_publish(self):
        r = self.menu_post({SOLTANI: "18,500,000", "dish.barg.name": "کباب برگ ویژه"})
        self.assertEqual(r.status_code, 302)
        draft = services.get_draft().content
        soltani = next(i for i in draft["menu"]["items"] if i["id"] == "soltani")
        self.assertEqual(soltani["variants"][0]["price_rial"], 18500000)
        # the public (published) content is unchanged
        pub = next(i for i in services.published_content()["menu"]["items"] if i["id"] == "soltani")
        self.assertEqual(pub["variants"][0]["price_rial"], 17650000)
        self.assertTrue(services.has_unpublished_changes())
        # preview shows the draft
        r = self.client.get("/owner/website/preview/data/menu.json")
        self.assertIn(b"18500000", r.content)
        page = self.client.get("/owner/website/").content.decode()
        self.assertIn("کباب برگ ویژه", page)
        self.assertIn("۱۸٬۵۰۰٬۰۰۰", page)
        # publishing needs the explicit confirmation
        self.publish(confirm=False)
        self.assertEqual(SiteRelease.objects.count(), 0)
        self.publish(confirm=True, note="قیمت جدید سلطانی")
        rel = SiteRelease.objects.get()
        self.assertEqual((rel.number, rel.created_by, rel.note), (1, self.owner, "قیمت جدید سلطانی"))
        out = services.release_dir(rel)
        menu = json.loads((out / "data" / "menu.json").read_text(encoding="utf-8"))
        self.assertEqual(next(i for i in menu["items"] if i["id"] == "soltani")["variants"][0]["price_rial"], 18500000)
        self.assertTrue(out.with_suffix(".zip").exists())
        self.assertFalse(services.has_unpublished_changes())
        self.assertTrue(AuditLog.objects.filter(action="website.publish").exists())
        self.assertTrue(AuditLog.objects.filter(action="website.draft_update", actor=self.owner).exists())

    def test_invalid_price_rejected(self):
        r = self.menu_post({SOLTANI: "abc"})
        self.assertContains(r, "عدد صحیح")
        self.assertFalse(services.has_unpublished_changes())

    def test_discard_draft(self):
        self.menu_post({SOLTANI: "1"})
        self.client.post("/owner/website/discard/")
        self.assertFalse(services.has_unpublished_changes())
        self.assertTrue(AuditLog.objects.filter(action="website.draft_discard").exists())
        self.assertEqual(SiteRelease.objects.count(), 0)

    def test_nothing_to_publish(self):
        self.publish()
        self.assertEqual(SiteRelease.objects.count(), 0)

    # ---------------------------------------------------------------- texts
    def test_text_override_baked_escaped_and_published(self):
        slot = services.text_slots("index")[0]                     # hero title
        r = self.set(slot.key, "طعم <b>اصیل</b> دُرین")
        self.assertEqual(r.json(), {"ok": True, "warning": ""})
        html = self.client.get("/owner/website/preview/index.html").content.decode()
        self.assertIn("طعم &lt;b&gt;اصیل&lt;/b&gt; دُرین", html)  # plain text only, never HTML
        self.assertNotIn(slot.text, html.split("<main", 1)[1].split("</main>", 1)[0])
        self.assertIn('<script src="__preview__.js"></script>', html)
        self.publish()
        exported = (services.release_dir(SiteRelease.objects.get()) / "index.html").read_text(encoding="utf-8")
        self.assertIn("طعم &lt;b&gt;اصیل&lt;/b&gt; دُرین", exported)
        self.assertNotIn("__preview__", exported)
        # going back to the original text removes the override
        self.set(slot.key, slot.text)
        self.assertEqual(services.get_draft().content["texts"], {})

    def test_export_and_preview_leave_out_working_files(self):
        """Owner follow-up (after T-049): .shots/, CLAUDE.md and upload-ready/ are never exported, zipped or served."""
        import zipfile
        from pathlib import Path
        self.assertTrue(services._excluded(Path(".shots/frames/a.png")))
        self.assertTrue(services._excluded(Path("upload-ready/site.zip")))
        self.assertTrue(services._excluded(Path("CLAUDE.md")))
        self.assertTrue(services._excluded(Path("submit.php")))
        self.assertFalse(services._excluded(Path("assets/css/theme.css")))
        self.assertIsNone(services.render_path(services.get_draft().content, "CLAUDE.md"))
        slot = services.text_slots("index")[0]
        self.set(slot.key, "متن آزمون خروجی")
        self.publish()
        out = services.release_dir(SiteRelease.objects.get())
        names = {p.relative_to(out).as_posix() for p in out.rglob("*")}
        self.assertIn("index.html", names)
        self.assertFalse([n for n in names if n.startswith((".shots", "upload-ready")) or n.endswith("CLAUDE.md")])
        with zipfile.ZipFile(out.with_suffix(".zip")) as z:
            self.assertFalse([n for n in z.namelist() if "CLAUDE.md" in n or n.startswith((".shots", "upload-ready"))])

    def test_preview_has_back_to_app_button_never_exported(self):
        """T-088 (owner): every preview page carries an always visible «بازگشت به برنامه» (also in the installed
        app); it lives only in the preview script — never in the public website or the exported / zipped files."""
        import zipfile
        page = self.client.get("/owner/website/preview/").content.decode()
        self.assertIn('<script src="__preview__.js"></script>', page)
        js = self.client.get("/owner/website/preview/__preview__.js").content.decode("utf-8")
        self.assertIn("بازگشت به برنامه", js)
        self.assertIn('"/owner/website/"', js)
        self.assertIn("position:fixed", js)
        js_sub = self.client.get("/owner/website/preview/blog/__preview__.js")             # a page in a sub-folder
        self.assertEqual(js_sub.status_code, 200)
        for link_page in ("/owner/website/", "/owner/website/menu/", "/owner/website/history/"):
            html = self.client.get(link_page).content.decode()
            self.assertNotIn('target="_blank" rel="noopener">پیش', html)                     # stays in the app window
        slot = services.text_slots("index")[0]
        self.set(slot.key, "متن آزمون بازگشت")
        self.publish()
        out = services.release_dir(SiteRelease.objects.get())
        for p in out.rglob("*"):
            if p.is_file() and p.suffix in (".html", ".js"):
                text = p.read_text(encoding="utf-8", errors="ignore")
                self.assertNotIn("بازگشت به برنامه", text, p)
                self.assertNotIn("__preview__", text, p)
                self.assertNotIn("data-dorin-back", text, p)
        with zipfile.ZipFile(out.with_suffix(".zip")) as z:
            for n in z.namelist():
                if n.endswith((".html", ".js")):
                    data = z.read(n).decode("utf-8", errors="ignore")
                    self.assertNotIn("data-dorin-back", data, n)
                    self.assertNotIn("__preview__", data, n)

    def test_host_only_folder_never_exported_or_served(self):
        """T-081 (owner, D-098): src/website/host-only/ (site-feed.php + its contract) is never exported, zipped or
        served by the preview; and host PHP lives ONLY in that folder (project rule)."""
        import zipfile
        from pathlib import Path
        for rel in ("host-only/site-feed.php", "host-only/SITE-FEED-CONTRACT.md", "host-only/x/y.txt"):
            self.assertTrue(services._excluded(Path(rel)), rel)
        self.assertIsNone(services.render_path(services.get_draft().content, "host-only/SITE-FEED-CONTRACT.md"))
        self.assertEqual(self.client.get("/owner/website/preview/host-only/SITE-FEED-CONTRACT.md").status_code, 404)
        slot = services.text_slots("index")[0]
        self.set(slot.key, "متن آزمون host-only")
        self.publish()
        out = services.release_dir(SiteRelease.objects.get())
        names = {p.relative_to(out).as_posix() for p in out.rglob("*")}
        self.assertFalse([n for n in names if "host-only" in n or n.endswith(".php")])
        with zipfile.ZipFile(out.with_suffix(".zip")) as z:
            self.assertFalse([n for n in z.namelist() if "host-only" in n or n.endswith(".php")])
        # project rule: every host PHP file of the website source is inside host-only/
        src = services.source_dir()
        stray = [p.relative_to(src).as_posix() for p in src.rglob("*.php")
                 if "host-only" not in p.relative_to(src).parts and ".shots" not in p.relative_to(src).parts]
        self.assertEqual(stray, [], "host PHP may live only in src/website/host-only/")

    def test_footer_text_applies_to_every_page(self):
        foot = next(s for s in services.text_slots("index") if s.area == "footer" and "۱۱:۳۰" in s.text)
        self.set(foot.key, "همه‌روزه ۱۲ تا ۲۴")
        texts = services.get_draft().content["texts"]
        pages_with = {k.split(".")[0] for k, v in texts.items() if v["value"] == "همه‌روزه ۱۲ تا ۲۴"}
        self.assertEqual(pages_with, set(services.pages()))

    def test_stale_override_not_applied(self):
        doc = services.source_html("index")
        slot = services.text_slots("index", doc)[0]
        content = {"texts": {slot.key: {"orig": "متنی که دیگر در صفحه نیست", "value": "جدید"}}, "images": {}}
        site = Site({**services.default_content(), **content})
        self.assertNotIn("جدید", site.page("index"))
        self.assertEqual([x.path for x in site.left_out], [("texts", slot.key)])

    # ---------------------------------------------------------------- images
    def test_image_upload_validation_and_assignment(self):
        r = self.client.post("/owner/website/upload/", {"file": SimpleUploadedFile("x.png", b"<svg/>")})
        self.assertEqual((r.status_code, r.json()["ok"]), (400, False))
        self.assertEqual(SiteImage.objects.count(), 0)
        slot = services.image_slots("index")[0]
        self.client.post("/owner/website/upload/", {"file": SimpleUploadedFile("hero.png", PNG), "key": slot.key})
        img = SiteImage.objects.get()
        self.set("dish.soltani.image", img.site_path)
        draft = services.get_draft().content
        self.assertEqual(draft["images"][slot.key]["value"], img.site_path)
        self.assertEqual(next(i for i in draft["menu"]["items"] if i["id"] == "soltani")["image"], img.site_path)
        self.assertEqual(self.client.get(f"/owner/website/preview/{img.site_path}").status_code, 200)
        self.publish()
        out = services.release_dir(SiteRelease.objects.get())
        self.assertEqual((out / img.site_path).read_bytes(), PNG)
        self.assertIn(img.site_path, (out / "index.html").read_text(encoding="utf-8"))
        # an invalid path is refused
        self.assertEqual(self.set(slot.key, "../../../etc/passwd").status_code, 400)
        self.assertEqual(services.get_draft().content["images"][slot.key]["value"], img.site_path)

    # ---------------------------------------------------------------- history and preview safety
    def test_history_and_release_preview(self):
        self.menu_post({SOLTANI: "18,000,000"})
        self.publish(note="نسخه‌ی اول")
        page = self.client.get("/owner/website/history/").content.decode()
        self.assertIn("نسخه‌ی اول", page)
        self.assertIn("انتشار نسخه‌ی سایت", page)
        self.assertEqual(self.client.get("/owner/website/releases/1/preview/data/menu.json").status_code, 200)
        r = self.client.get("/owner/website/releases/1/download/")
        self.assertEqual(r["Content-Type"], "application/zip")

    def test_package_never_replaces_host_files(self):
        """The reviews form, review inbox, visit counter and host config stay on the host: never in a package."""
        self.assertEqual(list(services.source_dir().glob("*.php")), [])
        self.menu_post({SOLTANI: "18,000,000"})
        self.publish()
        out = services.release_dir(SiteRelease.objects.get())
        names = {p.relative_to(out).as_posix() for p in out.rglob("*")}
        self.assertFalse([n for n in names if n.endswith(".php") or n.endswith(".htaccess") or "dorin-messages" in n])
        import zipfile
        with zipfile.ZipFile(out.with_suffix(".zip")) as z:
            self.assertFalse([n for n in z.namelist() if n.endswith((".php", ".htaccess"))])
        self.assertIn("reviews.html", names)                                     # the form page itself is kept
        self.assertIn('submit.php', (out / "reviews.html").read_text(encoding="utf-8") + (out / "assets/js/app.js").read_text(encoding="utf-8"))
        self.assertEqual(self.client.get("/owner/website/preview/.htaccess").status_code, 404)

    def test_preview_cannot_escape_source(self):
        for p in ("../manage.py", "..%2Fmanage.py", "data/secret.json", "inbox.php/../../x"):
            self.assertEqual(self.client.get(f"/owner/website/preview/{p}").status_code, 404, p)
        r = self.client.get("/owner/website/preview/index.html")
        self.assertIn("noindex", r["X-Robots-Tag"])
        self.assertIn("form-action 'none'", r["Content-Security-Policy"])
