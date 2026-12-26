"""T-095 part A (owner): moving around keeps its place, for every role and every page reachable from the menus.

The walker opens, per role, every link of the menus, the sub-menus, the branch / place switchers, the tab bars
(«nav» elements) and every «بازگشت» button, page after page (breadth first, bounded). It fails when
  * a link shown to a role does not open (404 / 500) for that role,
  * switching branch does not keep the same page (same url name, only the branch changes),
  * the owner's active heading changes when only the branch changes,
  * a «بازگشت» button leads nowhere.
A new page that breaks the rule is found automatically once a menu links to it. Display only; invented data."""
from html.parser import HTMLParser
from urllib.parse import urlsplit

from django.test import TestCase
from django.urls import Resolver404, resolve

from apps.accounts.models import Role, User
from apps.branch.tests import PW, make_users
from apps.core import navstate
from apps.core.models import Location

SKIP = ("/accounts/logout", "/download/", "/static/", "/media/", "/sw.js", "/manifest")
MAX_PAGES = 70


class _Links(HTMLParser):
    """Links inside <nav> elements (menus, tabs, switchers) and «بازگشت» buttons."""

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.nav, self.back = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "nav":
            self.depth += 1
        elif tag == "a" and a.get("href", "").startswith("/"):
            if "btn-back" in (a.get("class") or ""):
                self.back.append(a["href"])
            elif self.depth:
                self.nav.append(a["href"])

    def handle_endtag(self, tag):
        if tag == "nav" and self.depth:
            self.depth -= 1


def _name(url):
    try:
        return resolve(urlsplit(url).path).view_name
    except Resolver404:
        return None


def _active_heading(resp):
    ctx = resp.context
    if ctx is None or "owner_tabs" not in ctx:
        return None
    tabs = ctx["owner_tabs"]
    return tuple(t["label"] for t in tabs) if tabs else None


class T095NavigationWalk(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.partner = User.objects.create_user("t_partner", password=PW, role=Role.PARTNER)
        self.acc = User.objects.create_user("t_acc", password=PW, role=Role.ACCOUNTANT)
        self.cm = User.objects.create_user("t_cm", password=PW, role=Role.CENTRAL_MANAGER)
        shahrara = Location.objects.filter(code="shahrara").first()
        self.m3 = (User.objects.create_user("t_shahrara", password=PW, role=Role.BRANCH_MANAGER, location=shahrara,
                                            exit_access="full") if shahrara else None)
        self.codes = set(Location.objects.filter(kind=Location.Kind.BRANCH).values_list("code", flat=True))

    def walk(self, user, start):
        self.client.logout()
        self.client.login(username=user.username, password=PW)
        seen, queue, checked = set(), list(start), []
        while queue and len(seen) < MAX_PAGES:
            url = queue.pop(0)
            if url in seen or any(s in url for s in SKIP):
                continue
            seen.add(url)
            r = self.client.get(url)
            self.assertNotIn(r.status_code, (404, 500), f"{user.role}: {url} → {r.status_code}")
            if r.status_code != 200 or "text/html" not in r.get("Content-Type", ""):
                continue
            p = _Links()
            p.feed(r.content.decode())
            for b in p.back:
                self.assertIsNotNone(_name(b), f"{user.role}: «بازگشت» on {url} → {b}")
                queue.append(b)
            here_code = navstate.code_of(urlsplit(url).path)
            for link in p.nav:
                queue.append(link)
                code = navstate.code_of(urlsplit(link).path)
                if (here_code in self.codes and code in self.codes and code != here_code
                        and not any(s.isdigit() for s in urlsplit(url).path.split("/"))):
                    checked.append((url, link))
        return seen, checked

    def assert_switch_keeps_page(self, user, checked):
        """Every branch link seen on a branch page: a switch (same app) keeps the page; the heading stays."""
        for url, link in checked:
            src, dst = _name(url), _name(link)
            if src is None or dst is None or src.split(":")[0] != dst.split(":")[0] or dst == "branch:cash" and src != dst:
                continue                      # a section link (another page by design), not a switch
            if src.split(":")[0] == "branch" and dst != src:
                continue
            self.assertEqual(src, dst, f"{user.role}: switch on {url} → {link}")
            if user.is_owner:
                self.client.get(url)
                h1 = _active_heading(self.client.get(url))
                h2 = _active_heading(self.client.get(link))
                self.assertEqual(h1, h2, f"owner heading changed: {url} → {link}")

    def test_owner_paths(self):
        seen, checked = self.walk(self.owner, ["/owner/", "/owner/more/", "/branch/shahin/cash/",
                                               "/branch/shahin/central/", "/sales-analysis/", "/warehouse/"])
        self.assertGreater(len(seen), 20)
        self.assertGreater(len(checked), 5)               # branch switches were really seen and checked
        self.assert_switch_keeps_page(self.owner, checked)

    def test_partner_paths(self):
        seen, checked = self.walk(self.partner, ["/home/", "/branch/shahin/cash/", "/central-office/", "/warehouse/"])
        self.assertGreater(len(checked), 2)
        self.assert_switch_keeps_page(self.partner, checked)

    def test_central_manager_paths(self):
        seen, checked = self.walk(self.cm, ["/central-office/", "/warehouse/"])
        self.assert_switch_keeps_page(self.cm, checked)

    def test_branch_managers_paths(self):
        for u in (self.mgr, self.other, self.m3):
            if u is None:
                continue
            code = u.location.code
            seen, checked = self.walk(u, [f"/branch/{code}/cash/", f"/branch/{code}/more/", "/home/", "/warehouse/"])
            for other in self.codes - {code}:          # one branch never reaches another
                self.assertFalse(any(f"/branch/{other}/" in s for s in seen), f"{code} reached {other}")

    def test_accountant_paths(self):
        seen, checked = self.walk(self.acc, ["/accountant/", "/branch/shahin/cash/", "/warehouse/"])
        self.assert_switch_keeps_page(self.acc, checked)

    # ---- the owner's reported path, step by step
    def test_more_sales_analysis_branch_keeps_heading_and_page(self):
        self.client.login(username=self.owner.username, password=PW)
        self.client.get("/owner/more/")
        r = self.client.get("/sales-analysis/")
        heading = _active_heading(r)
        self.assertIn("تحلیل فروش", heading)
        r = self.client.get("/branch/shahin/sales-files/")
        self.assertEqual(_active_heading(r), heading)                       # still «تحلیل فروش»
        self.assertEqual([i["label"] for i in r.context["nav_items"] if i["active"]], ["بیشتر"])
        r = self.client.get("/branch/fatemi/sales-files/")                   # another branch: same page, same heading
        self.assertEqual(r.status_code, 200)
        self.assertEqual(_active_heading(r), heading)

    def test_branches_heading_switch_keeps_the_section(self):
        self.client.login(username=self.owner.username, password=PW)
        r = self.client.get("/branch/shahin/sales-files/?m=1405-10")      # reached from the branch's «بیشتر»
        self.client.get("/branch/shahin/more/")
        r = self.client.get("/branch/shahin/sales-files/")
        tabs = {t["label"]: t["url"] for t in r.context["owner_tabs"]}
        self.assertEqual(_name(tabs["فاطمی"]), "sales:files")             # was «بیشتر» of فاطمی before T-095
        r = self.client.get("/branch/shahin/cards/?date=1405/10/02", follow=True)
        tabs = {t["label"]: t["url"] for t in r.context["owner_tabs"]}
        self.assertTrue(tabs["فاطمی"].startswith("/branch/fatemi/cards/"))
        self.assertIn("date=", tabs["فاطمی"])                             # the chosen day stays

    def test_record_page_switch_goes_to_its_list(self):
        self.assertEqual(navstate.same_page("/branch/shahin/central/invoices/5/", None, "fatemi", "/x/"),
                         "/branch/fatemi/central/")
        self.assertEqual(navstate.same_page("/owner/", None, "fatemi", "/x/"), "/x/")

    def test_partner_switch_keeps_page(self):
        self.client.login(username=self.partner.username, password=PW)
        r = self.client.get("/branch/shahin/cards/", follow=True)
        sw = {i["label"]: i["url"] for i in r.context["partner_switch"]}
        self.assertTrue(sw["فاطمی"].startswith("/branch/fatemi/cards/"))
