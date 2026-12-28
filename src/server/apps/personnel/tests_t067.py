"""T-067 (owner, D-087): personnel documents from the phone's camera / gallery, stored under MEDIA_ROOT/پرسنل/<نام>/
with readable names, duplicate names and renames handled, never public. Plus the owner menu fix (item 1) and the
owner dashboard's four cards (item 2). All three branches + central. Invented test data only."""
import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from apps.core.models import AuditLog, Location
from apps.personnel import documents, services as ps
from apps.personnel.models import Employee, EmployeeDocument
from .tests import Base, data, post_data, req

TMP = tempfile.mkdtemp(prefix="dorin-t067-")
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200
PDF = b"%PDF-1.4 test"


def jpg(name="IMG_0001.jpg", body=JPEG):
    return SimpleUploadedFile(name, body, content_type="image/jpeg")


@override_settings(MEDIA_ROOT=TMP)
class DocumentTests(Base):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        super().setUp()
        shutil.rmtree(Path(TMP) / documents.ROOT, ignore_errors=True)
        self.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)

    def folder(self, e):
        e.refresh_from_db()
        return Path(TMP) / documents.ROOT / e.doc_folder

    def test_add_with_documents_every_branch_and_central(self):
        for loc in list(self.locs.values()) + [self.kitchen]:
            user = self.central if loc.kind == Location.Kind.KITCHEN else self.mgr[loc.code]
            self.login(user)
            page = self.client.get(f"/branch/{loc.code}/personnel/new/").content.decode()
            self.assertIn('enctype="multipart/form-data"', page)
            self.assertIn('capture="environment"', page)                 # camera
            self.assertIn('accept="image/*,.pdf"', page)                  # gallery / file
            last = f"احمدی {loc.code}"
            d = post_data(first="علی", last=last, doc_national_card=jpg(), doc_photo=jpg("p.png", b"\x89PNG\r\n\x1a\n" + b"0" * 50))
            r = self.client.post(f"/branch/{loc.code}/personnel/new/", d)
            self.assertEqual(r.status_code, 302, loc.code)
            e = Employee.objects.get(last_name=last)
            self.assertEqual(e.doc_folder, f"علی {last}")
            files = sorted(p.name for p in self.folder(e).iterdir())
            self.assertEqual(files, ["عکس پرسنلی.png", "کارت ملی.jpg"])
            self.assertEqual(AuditLog.objects.filter(action="employee_document.upload").count(),
                             2 * (list(self.locs.values()) + [self.kitchen]).index(loc) + 2)
            # the person's page lists them and streams one after the access check
            doc = EmployeeDocument.objects.get(employee=e, kind="national_card")
            page = self.client.get(f"/branch/{loc.code}/personnel/{e.pk}/").content.decode()
            self.assertIn('id="docs"', page)
            self.assertIn("کارت ملی", page)
            resp = self.client.get(f"/branch/{loc.code}/personnel/{e.pk}/documents/{doc.pk}/")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(b"".join(resp.streaming_content), JPEG)
            self.assertIn("no-store", resp["Cache-Control"])

    def test_same_kind_twice_and_edit_upload(self):
        e = ps.create_employee(req(self.mgr["shahin"]), location=self.locs["shahin"], data=data(last="دوبار"))
        self.login(self.mgr["shahin"])
        url = f"/branch/shahin/personnel/{e.pk}/edit/"
        self.assertIn('id="docs-form"', self.client.get(url).content.decode())
        self.assertEqual(self.client.post(url, post_data(last="دوبار", doc_id_card=jpg())).status_code, 302)
        self.assertEqual(self.client.post(url, post_data(last="دوبار", doc_id_card=jpg())).status_code, 302)
        self.assertEqual(sorted(p.name for p in self.folder(e).iterdir()), ["کارت شناسایی (2).jpg", "کارت شناسایی.jpg"])

    def test_wrong_type_or_content_refused_nothing_saved(self):
        self.login(self.mgr["fatemi"])
        bad = SimpleUploadedFile("x.exe", b"MZ....")
        r = self.client.post("/branch/fatemi/personnel/new/", post_data(last="بد", doc_photo=bad))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Employee.objects.filter(last_name="بد").exists())       # person not created either
        fake = jpg("a.jpg", b"not a jpeg at all")
        r = self.client.post("/branch/fatemi/personnel/new/", post_data(last="بد", doc_photo=fake))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(EmployeeDocument.objects.count(), 0)
        ok = SimpleUploadedFile("scan.pdf", PDF, content_type="application/pdf")
        r = self.client.post("/branch/fatemi/personnel/new/", post_data(last="خوب", doc_birth_cert=ok))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(EmployeeDocument.objects.get().file_name, "شناسنامه.pdf")

    def test_duplicate_names_get_an_id_folder(self):
        a = ps.create_employee(req(self.owner), location=self.locs["shahin"], data=data(first="علی", last="احمدی"))
        b = ps.create_employee(req(self.owner), location=self.locs["fatemi"], data=data(first="علی", last="احمدی"))
        documents.save_document(req(self.owner), employee=a, kind="photo", f=jpg())
        documents.save_document(req(self.owner), employee=b, kind="photo", f=jpg())
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual(a.doc_folder, "علی احمدی")
        self.assertEqual(b.doc_folder, f"علی احمدی ({b.pk})")
        self.assertTrue((self.folder(b) / "عکس پرسنلی.jpg").exists())

    def test_rename_moves_the_folder_after_commit(self):
        e = ps.create_employee(req(self.owner), location=self.locs["shahrara"], data=data(first="رضا", last="قدیمی"))
        d = documents.save_document(req(self.owner), employee=e, kind="national_card", f=jpg())
        with self.captureOnCommitCallbacks(execute=True):
            ps.update_employee(req(self.owner), employee=e, data=data(first="رضا", last="جدید"))
        e.refresh_from_db(); d.refresh_from_db()
        self.assertEqual(e.doc_folder, "رضا جدید")
        self.assertEqual(d.file.name, f"{documents.ROOT}/رضا جدید/کارت ملی.jpg")
        self.assertTrue((Path(TMP) / d.file.name).exists())
        self.assertFalse((Path(TMP) / documents.ROOT / "رضا قدیمی").exists())
        log = AuditLog.objects.get(action="employee_document.rename")             # reviewer WARN 1: audited
        self.assertEqual((log.before, log.after), ({"folder": "رضا قدیمی"}, {"folder": "رضا جدید"}))

    def test_failed_save_leaves_no_orphan_files(self):
        """Reviewer WARN 2: a later failure rolls the database back AND removes the files already written."""
        from unittest import mock
        from apps.branch.services import BusinessError
        real, calls = documents.save_document, []

        def second_fails(request, **kw):
            calls.append(1)
            if len(calls) == 2:
                raise BusinessError("خطای آزمایشی")
            return real(request, **kw)
        self.login(self.mgr["shahin"])
        with mock.patch.object(documents, "save_document", side_effect=second_fails):
            r = self.client.post("/branch/shahin/personnel/new/",
                                 post_data(first="یتیم", last="فایل", doc_national_card=jpg(), doc_photo=jpg()))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Employee.objects.filter(last_name="فایل").exists())
        self.assertFalse((Path(TMP) / documents.ROOT / "یتیم فایل").exists())

    def test_access_other_branch_404_void_keeps_file(self):
        e = ps.create_employee(req(self.mgr["shahin"]), location=self.locs["shahin"], data=data(last="محرمانه"))
        d = documents.save_document(req(self.mgr["shahin"]), employee=e, kind="photo", f=jpg())
        self.login(self.mgr["fatemi"])
        self.assertEqual(self.client.get(f"/branch/shahin/personnel/{e.pk}/documents/{d.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/branch/fatemi/personnel/{e.pk}/documents/{d.pk}/").status_code, 404)
        self.login(self.central)
        self.assertEqual(self.client.get(f"/branch/shahin/personnel/{e.pk}/documents/{d.pk}/").status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(f"/branch/shahin/personnel/{e.pk}/documents/{d.pk}/").status_code, 302)
        self.login(self.mgr["shahin"])
        url = f"/branch/shahin/personnel/{e.pk}/documents/{d.pk}/void/"
        self.client.post(url, {"reason": ""})
        d.refresh_from_db(); self.assertFalse(d.is_void)                          # reason required
        self.client.post(url, {"reason": "عکس اشتباه"})
        d.refresh_from_db(); self.assertTrue(d.is_void)
        self.assertTrue((Path(TMP) / d.file.name).exists())                       # never deleted
        self.assertEqual(self.client.get(f"/branch/shahin/personnel/{e.pk}/documents/{d.pk}/").status_code, 404)
        self.login(self.owner)
        self.assertEqual(self.client.get(f"/branch/shahin/personnel/{e.pk}/documents/{d.pk}/").status_code, 200)

    def test_safe_names(self):
        self.assertEqual(documents.safe_name('علی/..\\:*?"<>|احمدی'), "علی .. احمدی")
        self.assertEqual(documents.safe_name("  ..  "), "")
        self.assertEqual(documents.safe_name("زهرا‌سادات"), "زهرا‌سادات")      # ZWNJ kept


class OwnerMenuTests(Base):
    """Item 1 (owner bug): under «شعب و مرکزی» picking a branch must not open the cash report; every owner menu link
    opens its own page. Item 2: the owner dashboard shows Shahin, Shahrara, Fatemi and Central."""

    def nav(self, html, label):
        import re
        m = re.search(r'<nav class="nav[^"]*" aria-label="%s">(.*?)</nav>' % re.escape(label), html, re.S)
        return dict((t, h) for h, t in re.findall(r'<a href="([^"]*)"[^>]*>([^<]*)</a>', m.group(1))) if m else {}

    def test_branches_menu_keeps_the_section_and_central_tab_opens_central(self):
        self.login(self.owner)
        top = self.nav(self.client.get("/owner/").content.decode(), "منوی اصلی")
        self.assertTrue(top["شعب و مرکزی"].endswith("/central/"))             # not the cash report any more
        self.assertTrue(top["گزارش صندوق"].endswith("/cash/"))
        for code, loc in self.locs.items():
            r = self.client.get(f"/branch/{code}/central/")
            self.assertEqual(r.status_code, 200)
            self.assertTemplateUsed(r, "central/home.html")
            html = r.content.decode()
            sub = self.nav(html, "زیرمنو")
            for other in self.locs.values():                                     # «X» keeps «حساب با مرکزی»
                self.assertEqual(sub[other.name], f"/branch/{other.code}/central/")   # T-086: short names
            self.assertEqual(sub["مرکزی"], "/central-office/")
            tabs = self.nav(html, f"بخش‌های شعبه {loc.name}")
            self.assertEqual(tabs["حساب با مرکزی"], f"/branch/{code}/central/")
            # on a page under «بیشتر» (personnel) the branch picker keeps «بیشتر» (T-086)
            # (Superseded 1405/10/06 (2026-12-27), T-095 / D-116: the picker opens the SAME page of the other branch)
            sub = self.nav(self.client.get(f"/branch/{code}/personnel/").content.decode(), "زیرمنو")
            self.assertEqual(sub[self.locs['fatemi'].name], "/branch/fatemi/personnel/")

    def test_every_owner_menu_link_opens_its_own_page(self):
        self.login(self.owner)
        seen, todo = set(), ["/owner/"]
        while todo:
            url = todo.pop()
            if url in seen:
                continue
            seen.add(url)
            r = self.client.get(url)
            self.assertIn(r.status_code, (200, 302), url)
            if r.status_code == 302:                                              # e.g. cards → the first card
                self.assertTrue(r["Location"].startswith(url.rstrip("/")), url)
                continue
            self.assertEqual(r.request["PATH_INFO"], url)
            html = r.content.decode()
            for label in ("منوی اصلی", "زیرمنو"):
                todo += [h for h in self.nav(html, label).values() if h not in seen]
            import re                                                             # T-086: the «بیشتر» page's buttons
            todo += [h for h in re.findall(r'<a class="hub__item" href="([^"]*)"', html) if h not in seen]
        self.assertGreater(len(seen), 15)

    def test_dashboard_four_cards(self):
        self.login(self.owner)
        # T-086: the former page is removed — the new home links each branch's «حساب با مرکزی»; the menu «شعب و مرکزی»
        # holds the three branches and «مرکزی» (the central dashboard)
        r = self.client.get("/owner/")
        html = r.content.decode()
        for loc in self.locs.values():
            self.assertIn(f'href="/branch/{loc.code}/central/?date=', html)      # T-102: the card's day in the link
        tabs = {t["label"]: t["url"] for t in self.client.get("/central-office/", follow=True).context["owner_tabs"]}
        self.assertEqual(tabs.get("مرکزی"), "/central-office/")

    def test_version_tag_beside_title(self):
        # (Superseded 1405/10/01 (2026-12-22), T-072 owner: the version sits under the user's name, in the right block)
        from apps.core.version import app_version_label
        self.login(self.owner)
        html = self.client.get("/owner/").content.decode()
        title = html.split('<div class="topbar__who">', 1)[1].split("</div>", 1)[0]
        if app_version_label():
            self.assertIn(f'<span class="ver-badge">{app_version_label()}</span>', title)
            brand = html.split('<a class="brand"', 1)[1].split("</a>", 1)[0]
            self.assertNotIn("ver-badge", brand)
