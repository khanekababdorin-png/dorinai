"""T-007 (owner request 1405/09/23, layout only): every branch dashboard has the same 5 tabs, from ONE shared list.
Tab 2 shows one panel per main source read from the branch's own PaymentSource rows (never a hardcoded list)."""
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.models import PaymentSource
from apps.branch.tests import PW
from apps.core.models import Location

BRANCHES = ("shahin", "shahrara", "fatemi")


def titles(loc):
    # T-028 (owner, ui-redesign-v2.md §2): the menu items, same for every branch
    # T-086 (owner, D-101): 4 items; suppliers / personnel / file sending under «بیشتر»
    return ["گزارش صندوق", "کارت‌ها", "حساب با مرکزی", "بیشتر"]


class BranchTabsTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("t7_owner", password=PW, role=Role.OWNER)
        self.locs = {c: Location.objects.get(code=c) for c in BRANCHES}
        self.mgrs = {c: User.objects.create_user(f"t7_{c}", password=PW, role=Role.BRANCH_MANAGER, location=loc)
                     for c, loc in self.locs.items()}

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"),
                                          {"username": user.username, "password": PW}).status_code, 302)

    @staticmethod
    def bar(page, cls):
        return page.split(f'<nav class="{cls}"', 1)[1].split("</nav>", 1)[0]

    def test_each_branch_manager_sees_the_five_tabs_in_order(self):
        for code, loc in self.locs.items():
            self.login(self.mgrs[code])
            nav = self.bar(self.client.get(f"/branch/{code}/").content.decode(), "nav")
            pos = [nav.index(t) for t in titles(loc)]
            self.assertEqual(pos, sorted(pos), code)                   # right-to-left order = document order
            self.assertEqual(nav.count("<a "), 5, code)                # T-084: «داشبورد» first; T-086: 4 branch items
            for other in BRANCHES:                                     # no link to another branch
                if other != code:
                    self.assertNotIn(f"/branch/{other}/", nav, code)

    def test_owner_sees_the_same_tabs_on_every_branch_page(self):
        self.login(self.owner)
        for code, loc in self.locs.items():
            page = self.client.get(f"/branch/{code}/").content.decode()
            tabs = page.split('aria-label="بخش‌های شعبه')[1]      # T-024: the owner's heading tabs come first
            for t in titles(loc):
                self.assertIn(t, tabs, code)
        self.assertNotIn("بخش‌های شعبه", self.client.get("/owner/").content.decode())   # no branch tabs there

    def test_every_tab_opens_and_is_marked_active(self):
        self.login(self.mgrs["fatemi"])
        loc = self.locs["fatemi"]
        for url, title in zip(("/branch/fatemi/cash/", "/branch/fatemi/sources/", "/branch/fatemi/central/",
                               "/branch/fatemi/more/"), titles(loc)):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertIn(f'aria-current="page">{title}</a>', r.content.decode(), url)
        # pages reached from a tab keep that tab active (existing URLs still work)
        for url, title in (("/branch/fatemi/", "گزارش صندوق"), ("/branch/fatemi/closings/", "گزارش صندوق"),
                           ("/branch/fatemi/expenses/", "کارت‌ها"),
                           ("/branch/fatemi/pos-x/", "بیشتر"), ("/branch/fatemi/suppliers/", "بیشتر"),
                           ("/branch/fatemi/personnel/", "بیشتر"), ("/branch/fatemi/files/", "بیشتر")):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertIn(f'aria-current="page">{title}</a>', r.content.decode(), url)

    def test_tab2_has_one_panel_per_source_of_that_branch(self):
        for code, loc in self.locs.items():
            self.login(self.mgrs[code])
            page = self.client.get(f"/branch/{code}/sources/").content.decode()
            for src in PaymentSource.objects.filter(location=loc, is_active=True):
                self.assertIn(f'id="source-{src.pk}"', page, (code, src.name))
            for src in PaymentSource.objects.exclude(location=loc):
                self.assertNotIn(f'id="source-{src.pk}"', page, code)
            self.assertIn('name="next" value="sources"', page)         # the existing expense form, back to tab 2

    def test_tab1_shows_closing_and_month_sales(self):
        self.login(self.mgrs["shahrara"])
        page = self.client.get("/branch/shahrara/").content.decode()
        for text in ("گزارش بستن صندوق امروز", "کل فروش روز", "فروش از ابتدای ماه تا"):   # T-008: heading ends with the picked date
            self.assertIn(text, page)
