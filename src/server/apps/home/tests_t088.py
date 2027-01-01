"""T-088 (owner, fixes after v1.6): every window of the home page opens its details (no dead tap, no empty dark
screen), the service worker is renewed by every release, the counterparty list shows every row inside its window,
the daily «this month beside last month» chart is gone, and the site section always shows the comments button or one
clear sentence. Invented data only (test database)."""
import re
from pathlib import Path
from unittest import mock

from django.test import override_settings
from django.urls import reverse

from apps.home.models import ContestMonthSales, ContestPeriod
from apps.home.tests import HomeBase, NAMES
from apps.parties import services as parties
from apps.parties.tests_t013_flow import D, req

M = 1_000_000
STATIC = Path(__file__).resolve().parents[2] / "static"


def sheet_targets(html):
    """(every data-sheet target, every in-page «#…» window link, every sheet id) of a rendered home page."""
    wanted = set(re.findall(r'data-sheet="([^"]+)"', html))
    wanted |= set(re.findall(r'class="win__open" href="#([^"]+)"', html))
    have = set(re.findall(r'<section class="sheet[^"]*" id="([^"]+)"', html))
    return wanted, have


class WindowsOpenTests(HomeBase):
    """Every tap target of every role's home has its details on the page (else the tap did nothing)."""

    def users(self):
        return [self.owner, self.partner] + list(self.mgr.values())

    def check_all(self, label):
        for u in self.users():
            html = self.page(u)
            wanted, have = sheet_targets(html)
            if u in (self.owner, self.partner):          # T-110 part H: the sales have no sheet any more; a manager may have none
                self.assertTrue(wanted, (label, u.username))
            self.assertEqual(wanted - have, set(), (label, u.username))

    def test_without_contest(self):
        self.save_cash("shahin", "12000000")
        self.check_all("no contest")

    def test_contest_not_started_yet(self):
        # the owner started a period whose first contest month is still ahead: no details exist yet → the window
        # must not point to a missing window (the dead tap of v1.6); the owner's tap opens the contest page
        ContestPeriod.objects.create(first_jy=1405, first_jm=7, start_jy=1406, start_jm=1, created_by=self.owner)
        self.check_all("not started")
        html = self.page(self.owner)
        self.assertNotIn('data-sheet="contest-sheet"', html)
        self.assertIn(f'class="win__open" href="{reverse("home:contest")}"', html)

    def test_contest_live(self):
        period = ContestPeriod.objects.create(first_jy=1405, first_jm=7, start_jy=1405, start_jm=9, created_by=self.owner)
        for loc in self.locs.values():
            for m in (7, 8):
                ContestMonthSales.objects.create(period=period, location=loc, jy=1405, jm=m, amount=300 * M,
                                                 created_by=self.owner)
        for code in NAMES:
            self.save_cash(code, "12000000")
        self.check_all("live")
        self.assertIn('data-sheet="contest-sheet"', self.page(self.owner))

    def test_central_and_accountant_pages_do_not_use_the_home_windows(self):
        """Central manager / accountant dashboards are not this page (they were not affected by the bug)."""
        for u in (self.cm, self.accountant):
            self.login(u)
            r = self.client.get("/", follow=True)
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("js/home.js", r.content.decode())


class WindowCssTests(HomeBase):
    def test_window_parts_keep_their_height(self):
        """The cause of «tap = only a darker screen»: flex: 1 (0 % base) inside a box without a fixed height
        collapses to 0 px in Safari / older engines. The window parts must use the content height."""
        css = (STATIC / "css" / "home.css").read_text(encoding="utf-8")
        for sel in ("dialog.hdlg .sheet {", "dialog.hdlg .sheet__body {"):
            rule = css[css.index(sel):css.index("}", css.index(sel))]
            self.assertNotRegex(rule, r"flex:\s*1\s*;", sel)
            self.assertIn("flex: 0 1 auto", rule, sel)
        backdrop = css[css.index("dialog.hdlg::backdrop"):]
        self.assertNotIn("var(", backdrop[:backdrop.index("}")])
        js = (STATIC / "js" / "home.js").read_text(encoding="utf-8")
        self.assertIn("function drawn(", js)                  # an undrawn window falls back to the page
        self.assertIn("function inline(", js)


class ServiceWorkerTests(HomeBase):
    def test_new_release_renews_worker_and_cache(self):
        from apps.core import assets
        r1 = self.client.get("/sw.js").content.decode()
        name1 = re.search(r'dorin-static-v\d+-([0-9a-f]+)', r1).group(1)
        assets.assets_version.cache_clear()
        try:
            with mock.patch("apps.core.version.read_version", return_value=("9.9.9", False)):
                r2 = self.client.get("/sw.js").content.decode()
            name2 = re.search(r'dorin-static-v\d+-([0-9a-f]+)', r2).group(1)
        finally:
            assets.assets_version.cache_clear()
        self.assertNotEqual(name1, name2)                     # another version = another cache = old files deleted
        self.assertEqual(self.client.get("/sw.js")["Cache-Control"], "no-cache")
        sw = (STATIC / "js" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("caches.delete", sw)
        self.assertIn("skipWaiting", sw)
        self.assertIn("clients.claim", sw)


class PartyListTests(HomeBase):
    def test_every_counterparty_in_its_window_largest_debt_first(self):
        o = req(self.owner)
        loc = self.locs["fatemi"]
        for i in range(8):
            cp = parties.create_counterparty(o, name=f"طرف آزمایشی {i}", scope="branch", location=loc)
            acc = parties.branch_accounts(loc).get(counterparty=cp)
            parties.set_opening(o, acc=acc, direction="we_owe", amount=(i + 1) * M, start_date=D, note="آزمون")
        html = self.page(self.owner)
        start = html.index('id="pl-fatemi"')
        block = html[start:html.index("</ul>", start)]
        self.assertIn("rows--scroll", block)
        names = re.findall(r"<bdi>([^<]+)</bdi>", block)
        from apps.home.tests import on_day          # T-102: the same clock as self.page (the dashboard ignores «date»)
        with on_day(D):
            pl = next(p for p in self.client.get(reverse("owner:dashboard")).context["party_lists"] if p.key == "fatemi")
        self.assertGreater(len(pl.rows), 8)
        self.assertEqual(len(names), len(pl.rows))            # all of them, not only the first five
        self.assertEqual(names, [a.counterparty.name for a in pl.rows])
        balances = [a.balance for a in pl.rows if a.balance is not None]   # «افتتاحیه ثبت نشده» rows come last
        self.assertEqual(balances, sorted(balances, reverse=True))
        self.assertEqual(balances[0], 21 * M)


class DailyChartRemovedTests(HomeBase):
    def test_no_month_beside_last_month_chart_anywhere(self):
        for code in NAMES:
            self.save_cash(code, "12000000")
        for u in [self.owner, self.partner] + list(self.mgr.values()):
            html = self.page(u)
            self.assertNotIn("-daily", html, u.username)
            self.assertNotRegex(html, r"فروش هر روز \S+ کنار", u.username)
            if u.is_owner or u.is_partner:
                self.assertIn("-money", html)                # the other charts stay
            self.assertIn("-weekday", html)
        from apps.home import charts
        self.assertFalse(hasattr(charts, "daily_chart"))


class SitePanelTests(HomeBase):
    def test_button_or_one_sentence(self):
        from apps.sitefeed.models import SiteComment
        self.login(self.owner)
        url = reverse("sitefeed:panel")
        with override_settings(SITE_FEED_URL="", SITE_FEED_KEY=""):
            html = self.client.get(url).content.decode()
            self.assertIn("به سایت وصل نیست", html)
            self.assertNotIn("نظرات مشتریان", html)
            SiteComment.objects.create(remote_id=1, message="خیلی خوب بود")
            html = self.client.get(url).content.decode()
            self.assertIn("نظرات مشتریان", html)              # stored comments stay reachable
        home = self.page(self.owner)
        self.assertIn('data-comments="' + reverse("sitefeed:comments") + '"', home)
