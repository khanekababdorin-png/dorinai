"""T-041 (owner, UI only): phone layout causes fixed (cash-table columns, LTR cells in stacked cards, cards totals),
cache-busting for CSS/JS + service-worker cache, logo / gold wordmark / «سامانه مدیریت» in the header and on the login
page, a daily motivational sentence, the version badge, and the owner's sources page split by sub-tabs.
Invented test data only."""
from datetime import date, timedelta

from django.contrib.staticfiles import finders
from django.test import TestCase

from apps.branch.models import PersonAccount
from apps.core import daily
from apps.core.assets import assets_version, file_hash
from apps.core.models import Location
from apps.core.version import app_version_label
from apps.personnel.tests import Base

BRANCHES = ("shahin", "shahrara", "fatemi")


class DailySentenceTests(TestCase):
    def test_file_has_about_thirty_sentences_and_no_comments(self):
        s = daily.load_sentences()
        self.assertGreaterEqual(len(s), 28)
        self.assertFalse(any(x.startswith("#") for x in s))

    def test_one_per_day_in_order_then_again(self):
        lst = ("الف", "ب", "ج")
        d = date(2026, 12, 16)
        picked = [daily.sentence_for(d + timedelta(days=i), lst) for i in range(6)]
        self.assertEqual(picked[:3], picked[3:])                 # cycles
        self.assertEqual(len(set(picked[:3])), 3)                # a different one each day
        self.assertEqual(daily.sentence_for(d, ()), "")          # empty list → nothing shown


class LoginAndHeaderTests(Base):
    def test_login_page_logo_wordmark_sentence_no_dorin_ai(self):
        # (Superseded 1405/10/01 (2026-12-22), T-072 owner: the login page keeps ONLY the Nastaliq wordmark, the form
        #  and the small footer version — no logo, no «سامانه مدیریت», no daily sentence, no version box)
        page = self.client.get("/accounts/login/").content.decode()
        self.assertNotIn("img/logo.jpg", page)
        self.assertIn("img/logo-nastaliq.png", page)
        self.assertNotIn("سامانه مدیریت", page.split("<body", 1)[1])      # the tab title keeps it
        self.assertNotIn("DORIN AI", page)
        self.assertNotIn('brand__mark', page)                   # the «د» circle is gone
        self.assertIn(f'<footer class="app-footer"><small>{app_version_label()}</small></footer>', page)

    def test_header_logo_version_badge_every_role(self):
        for user in (self.owner, self.mgr["shahin"], self.central):
            self.login(user)
            page = self.client.get("/", follow=True).content.decode()
            # T-063 (owner): the header has no logo and no «سامانه مدیریت» any more; the wordmark stays (centre)
            self.assertNotIn('class="brand__logo"', page)
            self.assertIn("img/logo-nastaliq.png", page)
            self.assertNotIn('<span class="brand__sub">سامانه مدیریت</span>', page)
            self.assertIn(f'<span class="ver-badge">{app_version_label()}</span>', page)   # T-072: under the name
            self.assertNotIn("DORIN AI", page)

    def test_images_exist(self):
        for p in ("img/logo.jpg", "img/logo-nastaliq.png"):
            self.assertTrue(finders.find(p), p)


class CacheBustingTests(Base):
    def test_css_and_js_carry_a_content_hash(self):
        self.login(self.owner)
        page = self.client.get("/", follow=True).content.decode()
        self.assertIn(f"css/app.css?v={file_hash('css/app.css')}", page)
        self.assertIn(f"js/app.js?v={file_hash('js/app.js')}", page)
        self.assertNotEqual(file_hash("css/app.css"), "0")

    def test_service_worker_cache_name_follows_the_files(self):
        body = self.client.get("/sw.js").content.decode()
        self.assertNotIn("__ASSETS__", body)
        self.assertIn(f'"dorin-static-v16-{assets_version()}"', body)      # T-071: v16 (cache-first for versioned files)


class PhoneLayoutTests(Base):
    def test_cash_table_has_explicit_columns_every_branch(self):
        for code in BRANCHES:
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/cash/").content.decode()
            self.assertIn('<colgroup><col class="c0">', page, code)


class OwnerSourcesTabsTests(Base):
    def setUp(self):
        super().setUp()
        self.login(self.owner)

    def test_one_tab_per_branch_then_central(self):
        page = self.client.get("/owner/sources/").content.decode()
        for code in BRANCHES:
            self.assertIn(f"?loc={code}&", page)
        kitchen = Location.objects.get(kind=Location.Kind.KITCHEN, is_active=True)
        self.assertIn(f"?loc={kitchen.code}&", page)
        self.assertIn(">مرکزی</a>", page)

    def test_branch_tab_shows_only_its_sources_and_pos(self):
        for code in BRANCHES:
            loc = self.locs[code]
            page = self.client.get(f"/owner/sources/?loc={code}").content.decode()
            self.assertIn(f'id="branch-{code}"', page)
            for other in BRANCHES:
                if other != code:
                    self.assertNotIn(f'id="branch-{other}"', page)
            self.assertIn("پوزهای X این شعبه", page)
            for p in PersonAccount.objects.filter(location=loc):
                self.assertIn(p.pos_label, page)
            self.assertIn("مقایسه‌ی شعب", page)              # the all-branch comparison stays

    def test_central_tab_is_empty_for_now(self):
        kitchen = Location.objects.get(kind=Location.Kind.KITCHEN, is_active=True)
        page = self.client.get(f"/owner/sources/?loc={kitchen.code}").content.decode()
        self.assertIn("کارت‌های مرکزی بعداً اضافه می‌شوند", page)

    def test_day_navigation_keeps_the_tab(self):
        page = self.client.get("/owner/sources/?loc=fatemi").content.decode()
        self.assertIn('<input type="hidden" name="loc" value="fatemi">', page)
        # (Superseded 1405/09/27 (2026-12-18), T-056: the → / ← day links with «&loc=» were removed by the owner; the
        # hidden «loc» field above keeps the tab when a day is picked)
        self.assertNotIn("datechip__step", page)

    def test_managers_cannot_open_it(self):
        self.login(self.mgr["shahin"])
        self.assertIn(self.client.get("/owner/sources/?loc=shahin").status_code, (302, 403, 404))
