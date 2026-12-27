"""T-086 (owner, D-101): short menus, «بیشتر» pages, the manager's badge, «تغییر رمز» out of the header, and the
former owner page removed. Display only: the tests check what is shown and where, never a figure."""
from django.test import TestCase
from django.utils import timezone

from apps.branch.tests import PW, make_users
from apps.central.models import CentralInvoice


class T086MenuTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()

    def login(self, u):
        self.client.login(username=u.username, password=PW)

    def labels(self, r, key="nav_items"):
        return [i["label"] for i in r.context[key]]

    def test_owner_bar_has_four_items_and_more_page_lists_the_rest(self):
        self.login(self.owner)
        r = self.client.get("/owner/")
        self.assertEqual(self.labels(r), ["داشبورد", "گزارش صندوق", "شعب و مرکزی", "انبار", "بیشتر"])   # T-099: + انبار
        more = self.client.get("/owner/more/")
        self.assertEqual(more.status_code, 200)
        page = more.content.decode()
        for url in ("/owner/messages/", "/owner/sources/",          # T-087: the two review pages are removed
                    "/owner/parties/", "/owner/central/", "/owner/start/", "/owner/personnel/", "/owner/files/",
                    "/home/contest/", "/accounts/users/", "/owner/allowances/", "/owner/website/", "/owner/audit/",
                    "/accounts/password/"):
            self.assertIn(f'href="{url}"', page, url)          # nothing removed: every former menu page is here
        self.assertNotIn("/owner/expense-reviews/", page)
        self.assertNotIn("/owner/exit-reviews/", page)
        r = self.client.get("/owner/sources/")                  # a page under «بیشتر»: the bar marks «بیشتر»
        self.assertEqual([i["label"] for i in r.context["nav_items"] if i["active"]], ["بیشتر"])
        self.assertIn("طرف‌حساب‌ها", self.labels(r, "owner_tabs"))

    def test_no_duplicate_links_in_the_owner_bar(self):
        self.login(self.owner)
        r = self.client.get("/branch/shahin/cash/")
        urls = [i["url"] for i in r.context["nav_items"]]
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(self.labels(r, "owner_tabs")[:3], ["شهرآرا", "فاطمی", "شاهین"])

    def test_manager_menu_and_branch_more_page(self):
        self.login(self.mgr)
        r = self.client.get("/branch/shahin/cash/")
        self.assertEqual(self.labels(r), ["داشبورد", "گزارش صندوق", "کارت‌ها", "حساب با مرکزی", "انبار", "بیشتر"])  # T-099
        page = self.client.get("/branch/shahin/more/").content.decode()
        for url in ("/branch/shahin/suppliers/", "/branch/shahin/personnel/", "/branch/shahin/files/",
                    "/accounts/password/"):
            self.assertIn(f'href="{url}"', page, url)
        self.assertEqual(self.client.get("/branch/fatemi/more/").status_code, 404)    # another branch: never
        r = self.client.get("/branch/shahin/personnel/")       # a page under «بیشتر» marks «بیشتر»
        self.assertEqual([i["label"] for i in r.context["nav_items"] if i["active"]], ["بیشتر"])

    def test_manager_badge_on_central_account(self):
        self.login(self.mgr)
        nav = {i["label"]: i for i in self.client.get("/branch/shahin/cash/").context["nav_items"]}
        self.assertEqual(nav["حساب با مرکزی"]["badge"], 0)
        CentralInvoice.objects.create(location=self.shahin, invoice_date=timezone.localdate(), description="x",
                                      amount=1_000_000, status=CentralInvoice.Status.PENDING,
                                      created_side=CentralInvoice.Side.CENTRAL, created_by=self.owner)
        r = self.client.get("/branch/shahin/cash/")
        nav = {i["label"]: i for i in r.context["nav_items"]}
        self.assertEqual(nav["حساب با مرکزی"]["badge"], 1)       # waits for THIS manager's approval
        self.assertContains(r, 'class="nav__badge"')
        self.login(self.other)                                  # the other branch: no badge
        nav = {i["label"]: i for i in self.client.get("/branch/fatemi/cash/").context["nav_items"]}
        self.assertEqual(nav["حساب با مرکزی"]["badge"], 0)

    def test_password_link_left_the_header_version_stays(self):
        self.login(self.mgr)
        page = self.client.get("/branch/shahin/cash/").content.decode()
        header = page.split('<header class="topbar">', 1)[1].split("</header>", 1)[0]
        self.assertNotIn("تغییر رمز", header)
        self.assertIn('class="ver-badge"', header)                # T-072: the version under the name
        self.assertIn('<p class="app-pw"><a href="/accounts/password/">تغییر رمز</a></p>', page)

    def test_old_dashboard_removed(self):
        self.login(self.owner)
        self.assertEqual(self.client.get("/owner/old-dashboard/").status_code, 404)
        self.assertNotIn("داشبورد قبلی", self.client.get("/owner/").content.decode())
