"""T-100 item 1 (owner): the selected date never changes when moving between pages — every dashboard, every role.

The walker chooses a past day once (one dated page with «?date=…»), then opens, per role, every link of the menus, the
tab bars, the branch / place switchers and every «بازگشت» button page after page (breadth first, bounded) WITHOUT
«date» in the address. Every page that shows a day (the template context has `day`) must show the chosen day. Also:
the browser's back to an address without «date», a redirect after saving, a branch switch, and the next calendar day
(the choice is forgotten). Display only; invented data."""
import re
from datetime import date, timedelta
from unittest import mock
from urllib.parse import urlsplit

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.tests import PW, make_users
from apps.core import dayselect, jalali
from apps.core.models import Location
from apps.core.tests_t095_nav import SKIP, _Links

MAX_PAGES = 60


CHIP = re.compile(r'class="datechip[^"]*"[^>]*>.*?name="date" value="([^"]*)"', re.S)
# pages without the date chip that still show the chosen day (their own day tabs / period)
# T-102 (D-120): the two main dashboards are no longer here — they always show the current state (tests_t102_dashboard)
DAY_VIEWS = ("sales:analysis",)


def _day_of(resp):
    """The day the page shows: the value of its date chip, else (pages with day tabs) the context's `day`."""
    m = CHIP.search(resp.content.decode())
    if m:
        return jalali.parse(m.group(1))
    rm = resp.wsgi_request.resolver_match
    if resp.context is not None and rm is not None and rm.view_name in DAY_VIEWS:
        try:
            v = resp.context["day"]
        except KeyError:
            return None
        return v if isinstance(v, date) else None
    return None


class T100SelectedDay(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.partner = User.objects.create_user("t_partner", password=PW, role=Role.PARTNER, exit_letter="A")
        self.acc = User.objects.create_user("t_acc", password=PW, role=Role.ACCOUNTANT)
        self.cm = User.objects.create_user("t_cm", password=PW, role=Role.CENTRAL_MANAGER)
        self.day = timezone.localdate() - timedelta(days=3)
        self.q = jalali.format_input(self.day)

    def choose(self, user, page):
        self.client.logout()
        self.client.login(username=user.username, password=PW)
        r = self.client.get(f"{page}?date={self.q}", follow=True)
        self.assertEqual(r.status_code, 200, page)
        self.assertEqual(dayselect.remembered(r.wsgi_request), self.day, page)

    def walk(self, user, start):
        seen, queue, dated = set(), list(start), 0
        while queue and len(seen) < MAX_PAGES:
            url = queue.pop(0)
            path = urlsplit(url).path
            if path in seen or any(s in url for s in SKIP):
                continue
            seen.add(path)
            r = self.client.get(path, follow=True)     # never with «date»: the address alone must not reset it
            if r.status_code != 200 or "text/html" not in r.get("Content-Type", ""):
                continue
            d = _day_of(r)
            if d is not None:
                dated += 1
                self.assertEqual(d, self.day, f"{user.role}: {path} showed {d}, chosen {self.day}")
            p = _Links()
            p.feed(r.content.decode())
            queue += p.back + p.nav
        return seen, dated

    def test_owner(self):
        self.choose(self.owner, "/branch/shahin/cash/")
        seen, dated = self.walk(self.owner, ["/owner/", "/branch/shahin/cash/", "/branch/fatemi/cash/",
                                             "/branch/shahin/central/", "/sales-analysis/", "/warehouse/"])
        self.assertGreater(dated, 5)

    def test_partner(self):
        self.choose(self.partner, "/branch/shahin/cash/")        # T-102: the dashboard no longer remembers a day
        seen, dated = self.walk(self.partner, ["/home/", "/branch/shahin/cash/", "/central-office/", "/warehouse/"])
        self.assertGreater(dated, 3)

    def test_branch_managers(self):
        for u in (self.mgr, self.other):
            code = u.location.code
            self.choose(u, f"/branch/{code}/cash/")
            seen, dated = self.walk(u, [f"/branch/{code}/cash/", "/home/", f"/branch/{code}/more/"])
            self.assertGreater(dated, 2, code)

    def test_central_manager_and_accountant(self):
        self.choose(self.cm, "/central-office/")
        self.walk(self.cm, ["/central-office/", "/warehouse/"])
        self.choose(self.acc, "/accountant/")
        self.walk(self.acc, ["/accountant/", "/branch/shahin/cash/"])

    def test_switch_back_and_save(self):
        self.choose(self.owner, "/branch/shahin/cash/")
        # a branch switch (the link the switcher shows), then the browser's back to an address without «date»
        r = self.client.get("/branch/fatemi/cash/")
        self.assertEqual(_day_of(r), self.day)
        r = self.client.get("/branch/shahin/cash/")
        self.assertEqual(_day_of(r), self.day)
        # menu links carry the chosen day on to the card pages as before
        self.assertIn(f"date={self.q}", r.content.decode())
        # return after saving: a save redirects to a page without «date» → still the chosen day
        r = self.client.post("/branch/shahin/cash/note/", {"date": self.q, "text": "یادداشت آزمایشی"}, follow=True)
        self.assertEqual(_day_of(r), self.day)

    def test_new_choice_replaces_and_next_day_forgets(self):
        self.choose(self.owner, "/branch/shahin/cash/")
        other = self.day - timedelta(days=2)
        self.client.get(f"/branch/fatemi/cash/?date={jalali.format_input(other)}")
        self.assertEqual(_day_of(self.client.get("/branch/shahin/cash/")), other)
        tomorrow = timezone.localdate() + timedelta(days=1)
        with mock.patch("apps.core.dayselect.timezone.localdate", return_value=tomorrow):
            self.assertIsNone(dayselect.remembered(self.client.get("/branch/shahin/cash/").wsgi_request))

    def test_post_is_never_touched(self):
        self.choose(self.owner, "/branch/shahin/cash/")
        r = self.client.post("/branch/shahin/cash/note/", {"text": "x"})
        self.assertNotIn("date", r.wsgi_request.GET)
