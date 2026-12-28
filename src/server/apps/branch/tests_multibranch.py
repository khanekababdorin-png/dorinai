"""
Three branches on ONE shared template and engine (owner decision 1405/09/23): Shahrara and Fatemi configured only by
data (branch/0012), each with its own sources, cash-closing fields, balances and access. Temporary test database only.
"""
import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.models import CashClosing, CashFieldDef, Expense, PaymentSource
from apps.branch.tests import PW, closing_post, make_users
from apps.core import jalali
from apps.core.models import Location
from apps.finance import services as finance


class Base(TestCase):
    def setUp(self):
        self.owner, self.shahin_mgr, self.fatemi_mgr, self.shahin, self.fatemi = make_users()
        self.shahrara = Location.objects.get(code="shahrara")
        self.shahrara_mgr = User.objects.create_user("t_shahrara", password=PW, role=Role.BRANCH_MANAGER,
                                                     location=self.shahrara, exit_access="full")   # T-074: pre-D-093 access
        self.today = timezone.localdate()
        self.d = jalali.format_input(self.today)

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW}).status_code, 302)

    def src(self, loc, code):
        return PaymentSource.objects.get(location=loc, code=code)

    def shahrara_closing(self, shift=3, pm="8,000,000"):
        self.login(self.shahrara_mgr)
        r = self.client.post(f"/branch/shahrara/closings/new/?shift={shift}", {
            "business_date": self.d, "shift": str(shift), "f_pos_pm": pm, "f_deposit_bs": "1000000",
            "f_cash_received": "500000", "f_returned_receipts": "0", "f_total_receipts": "9500000", "note": ""})
        self.assertEqual(r.status_code, 302, r.content.decode()[:600] if r.status_code != 302 else "")
        return CashClosing.objects.get(location=self.shahrara, business_date=self.today, shift=shift)


class MultiBranchTests(Base):
    def test_configuration_per_branch(self):
        for loc in (self.shahin, self.shahrara, self.fatemi):
            self.assertTrue(loc.branch_ops_enabled)
        names = lambda loc: [s.name for s in PaymentSource.objects.filter(location=loc, is_active=True)]
        self.assertEqual(names(self.shahin), ["پوز EO", "پوز PM شاهین", "واریزی آقا امید", "واریزی آقا میثم", "منبع نقدی"])
        self.assertEqual(names(self.shahrara), ["پوز PM شهرآرا", "واریزی BS", "منبع نقدی"])
        self.assertEqual(names(self.fatemi), ["پوز GF", "واریزی BH", "انتقال تنخواه", "منبع نقدی"])
        for loc in (self.shahrara, self.fatemi):
            roles = list(CashFieldDef.objects.filter(location=loc, is_active=True).values_list("role", flat=True))
            # same structure as Shahin: source rows, «اشخاص», receivables, returns, the three calculated totals
            self.assertEqual(roles[-8:], ["deposit", "receivable_created", "receivable_paid", "returned", "total_register",
                                          "total_after_returns", "total_slips", "over_short"])
            for f in CashFieldDef.objects.filter(location=loc, source__isnull=False):
                self.assertEqual(f.source.location, loc)            # a field never points to another branch's source
        self.assertNotEqual(self.src(self.shahin, "pos_pm_shahin").pk, self.src(self.shahrara, "pos_pm_shahrara").pk)

    def test_shahrara_pm_and_shahin_pm_never_mix(self):
        self.login(self.shahin_mgr)
        self.assertEqual(self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.d, 1)).status_code, 302)
        self.shahrara_closing()
        self.assertEqual(finance.source_status(self.src(self.shahin, "pos_pm_shahin"), self.today).inflow, 20_000_000)
        self.assertEqual(finance.source_status(self.src(self.shahrara, "pos_pm_shahrara"), self.today).inflow, 8_000_000)
        self.assertEqual(finance.source_status(self.src(self.shahrara, "deposit_bs"), self.today).inflow, 1_000_000)
        # the shared formulas work on roles: Shahrara's day sales = POS + deposits + cash (no returns)
        from apps.branch.services import day_summary
        self.assertEqual(day_summary(self.shahrara, self.today).sales, 9_500_000)
        self.assertEqual(day_summary(self.shahin, self.today).sales, 37_000_000)

    def test_fatemi_expense_from_its_own_sources_and_review(self):
        self.login(self.fatemi_mgr)
        petty = self.src(self.fatemi, "petty_transfer")
        r = self.client.post("/branch/fatemi/expenses/new/", {
            "expense_date": self.d, "expense_time": "10:00", "amount": "250000", "description": "نان سنگک",
            "payment_source": petty.pk})
        self.assertEqual(r.status_code, 302)
        e = Expense.objects.get(location=self.fatemi)
        self.assertEqual(finance.source_status(petty, self.today).expenses, 250_000)
        self.assertEqual(e.review.status, "pending")                      # owner oversight works for Fatemi too
        # another branch's source is refused
        r = self.client.post("/branch/fatemi/expenses/new/", {
            "expense_date": self.d, "expense_time": "10:00", "amount": "1000", "description": "x",
            "payment_source": self.src(self.shahin, "cash").pk})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Expense.objects.filter(location=self.fatemi).count(), 1)

    def test_every_branch_page_works_and_access_is_separate(self):
        pages = ["", "expenses/", "expenses/new/", "closings/", "closings/new/?shift=1", "receivables/", "sources/",
                 "central/", "central/returns/new/", "files/", "suppliers/"]
        for user, code in ((self.shahrara_mgr, "shahrara"), (self.fatemi_mgr, "fatemi")):
            self.login(user)
            self.assertEqual(self.client.get(f"/branch/{code}/pos-x/").status_code, 403, code)     # T-093c: owner only
            for p in pages:
                self.assertEqual(self.client.get(f"/branch/{code}/{p}").status_code, 200, (code, p))
            for other in ({"shahin", "shahrara", "fatemi"} - {code}):
                self.assertEqual(self.client.get(f"/branch/{other}/").status_code, 404, (code, other))
                self.assertEqual(self.client.get(f"/branch/{other}/sources/").status_code, 404, (code, other))
            self.assertEqual(self.client.get("/owner/").status_code, 403)
            self.assertNotIn("/branch/shahin/", self.client.get(f"/branch/{code}/").content.decode())

    def test_owner_sees_each_branch_and_the_total(self):
        self.login(self.shahin_mgr)
        self.assertEqual(self.client.post("/branch/shahin/closings/new/?shift=3", closing_post(self.d, 3)).status_code, 302)
        self.shahrara_closing()
        from apps.branch.services import day_summary
        shahin_sales = day_summary(self.shahin, self.today).sales
        self.login(self.owner)
        r = self.client.get("/owner/")          # T-086: the new home (the former page is removed)
        page = r.content.decode()
        for name in ("شاهین", "شهرآرا", "فاطمی"):
            self.assertIn(name, page)
        entered = [t.total.sales for t in r.context["sales"] if t.total.sales is not None]
        self.assertEqual(sum(entered), shahin_sales + 9_500_000)
        self.assertEqual(len(entered), 2)                                    # Fatemi has no report: missing
        r = self.client.get("/owner/sources/")
        self.assertEqual(r.context["totals"]["inflow"],
                         sum(b["data"].inflow for b in r.context["branches"] if b["data"]))
        self.assertIn("پوز PM شهرآرا", r.content.decode())
        self.assertEqual(self.client.get("/owner/central/").status_code, 200)
        for code in ("shahrara", "fatemi"):                                  # the owner opens every branch page
            self.assertEqual(self.client.get(f"/branch/{code}/").status_code, 200)
        tabs = self.client.get("/branch/shahin/").context["owner_tabs"]        # T-024: heading «شعب و مرکزی»
        self.assertTrue({"شاهین", "شهرآرا", "فاطمی"} <= {i["label"] for i in tabs})      # T-086: short names

    def test_owner_creates_managers_for_the_new_branches(self):
        self.login(self.owner)
        page = self.client.get(reverse("accounts:user_create")).content.decode()
        for name in ("شهرآرا", "فاطمی", "شاهین"):
            self.assertIn(name, page)


class BranchExitTitleTests(Base):
    """«خروج» per branch (owner 1405/09/23): شاهین A F M O (unchanged)، شهرآرا A F M، فاطمی A F M H. One shared logic."""

    def exit(self, code, src, title, amount, user):
        self.login(user)
        return self.client.post(f"/branch/{code}/sources/{src.pk}/exit/", {
            "exit_date": self.d, "title": title, "amount": str(amount), "note": "آزمون خروج"})

    def test_titles_per_branch(self):
        titles = lambda loc: [c for c, _ in finance.exit_titles(loc)]
        self.assertEqual(titles(self.shahin), ["A", "F", "M", "O"])
        self.assertEqual(titles(self.shahrara), ["A", "F", "M"])
        self.assertEqual(titles(self.fatemi), ["A", "F", "M", "H", "C"])   # C = «خروج مرکزی» (T-010)
        self.login(self.shahrara_mgr)
        page = self.client.get(f"/branch/shahrara/sources/{self.src(self.shahrara, 'cash').pk}/exit/").content.decode()
        self.assertIn("خروج M", page)
        self.assertNotIn("خروج O", page)
        self.assertNotIn("خروج H", page)
        self.login(self.fatemi_mgr)
        page = self.client.get(f"/branch/fatemi/sources/{self.src(self.fatemi, 'cash').pk}/exit/").content.decode()
        self.assertIn("خروج H", page)
        self.assertNotIn("خروج O", page)
        self.login(self.shahin_mgr)
        page = self.client.get(f"/branch/shahin/sources/{self.src(self.shahin, 'cash').pk}/exit/").content.decode()
        self.assertIn("خروج O", page)
        self.assertNotIn("خروج H", page)

    def test_record_edit_and_balance_stay_in_their_branch(self):
        from apps.finance.models import SourceExit
        from apps.core.models import AuditLog
        self.login(self.shahin_mgr)
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.d, 1))
        self.shahrara_closing()                                         # Shahrara «پوز PM شهرآرا» 8,000,000
        pm_r, pm_s = self.src(self.shahrara, "pos_pm_shahrara"), self.src(self.shahin, "pos_pm_shahin")
        self.assertEqual(self.exit("shahrara", pm_r, "M", 1_000_000, self.shahrara_mgr).status_code, 302)
        ex = SourceExit.objects.get(location=self.shahrara)
        self.assertEqual((ex.title, ex.source), ("M", pm_r))
        st = finance.source_status(pm_r, self.today)
        self.assertEqual((st.exits, st.computed), (1_000_000, 7_000_000))
        self.assertEqual(finance.source_status(pm_s, self.today).exits, 0)       # Shahin's PM untouched
        self.assertEqual(finance.branch_sources(self.shahin).exits, 0)
        # titles not configured for the branch are refused (form and service)
        self.assertEqual(self.exit("shahrara", pm_r, "O", 1000, self.shahrara_mgr).status_code, 200)
        self.assertEqual(self.exit("shahrara", pm_r, "H", 1000, self.shahrara_mgr).status_code, 200)
        self.assertEqual(SourceExit.objects.filter(location=self.shahrara).count(), 1)
        # edit: same logic as Shahin (audited before/after, capped at the source balance)
        r = self.client.post(f"/branch/shahrara/exits/{ex.pk}/edit/", {
            "exit_date": self.d, "title": "F", "amount": "2000000", "note": "اصلاح"})
        self.assertEqual(r.status_code, 302)
        ex.refresh_from_db()
        self.assertEqual((ex.title, ex.amount), ("F", 2_000_000))
        log = AuditLog.objects.filter(action="source_exit.update").latest("pk")
        self.assertEqual((log.before["title"], log.after["title"]), ("M", "F"))
        self.assertEqual(finance.source_status(pm_r, self.today).computed, 6_000_000)
        r = self.client.post(f"/branch/shahrara/exits/{ex.pk}/edit/", {
            "exit_date": self.d, "title": "F", "amount": "9000000", "note": ""})
        self.assertEqual(r.status_code, 302)          # D-034 (T-016a): above the balance = saved, warning only
        ex.refresh_from_db()
        self.assertEqual(ex.amount, 9_000_000)
        page = self.client.get(f"/branch/shahrara/sources/?date={self.d}").content.decode()
        self.assertIn("خروج F", page)
        # another branch's manager cannot use or see Shahrara's sources
        self.assertEqual(self.exit("shahrara", pm_r, "A", 1000, self.fatemi_mgr).status_code, 404)
        self.assertEqual(self.client.get(f"/branch/shahrara/exits/{ex.pk}/edit/").status_code, 404)

    def test_fatemi_h_and_shahin_o_unchanged(self):
        from apps.finance.models import SourceExit
        from apps.finance import services as fs
        for loc in (self.shahin, self.fatemi):
            fs.set_opening(type("R", (), {"user": self.owner, "META": {}})(), source=self.src(loc, "cash"),
                           amount=1_000_000, start_date=self.today, note="شمارش")
        self.assertEqual(self.exit("fatemi", self.src(self.fatemi, "cash"), "H", 300_000, self.fatemi_mgr).status_code, 302)
        self.assertEqual(self.exit("shahin", self.src(self.shahin, "cash"), "H", 1000, self.shahin_mgr).status_code, 200)
        self.assertEqual(self.exit("shahin", self.src(self.shahin, "cash"), "O", 200_000, self.shahin_mgr).status_code, 302)
        self.assertEqual(sorted(SourceExit.objects.values_list("location__code", "title")), [("fatemi", "H"), ("shahin", "O")])
        self.assertEqual(finance.source_status(self.src(self.fatemi, "cash"), self.today).computed, 700_000)
        self.assertEqual(finance.source_status(self.src(self.shahin, "cash"), self.today).computed, 800_000)


class PartnerExitTests(Base):
    """«خروج شرکا» (owner 1405/09/23): a withdrawal from ONE source of the branch, only by a partner allowed for that
    source; never an operating expense; month-to-date boxes on the owner dashboard only."""

    def setUp(self):
        super().setUp()
        from apps.finance import services as fs
        self.fs = fs
        self.month_start = jalali.month_start(self.today)
        self.owner_req = type("R", (), {"user": self.owner, "META": {}})()
        for loc in (self.shahin, self.shahrara, self.fatemi):
            fs.set_opening(self.owner_req, source=self.src(loc, "cash"), amount=10_000_000,
                           start_date=self.month_start - datetime.timedelta(days=40), note="شمارش")

    def add(self, loc, title, amount, day=None):
        return self.fs.save_exit(self.owner_req, location=loc, source=self.src(loc, "cash"), day=day or self.today,
                                 title=title, amount=amount, note="")

    def test_allowed_partners_per_source(self):
        cash = self.src(self.shahin, "cash")
        self.assertEqual(cash.exit_titles, "AFMO")                      # migration: all partners of the branch
        self.login(self.owner)
        self.assertNotIn('value="H"', self.client.get(f"/owner/sources/s/{cash.pk}/exit-titles/").content.decode())
        r = self.client.post(f"/owner/sources/s/{cash.pk}/exit-titles/", {"titles": ["A"], "reason": "تصمیم مالک"})
        self.assertEqual(r.status_code, 302)
        self.fs.set_source_exit_titles(self.owner_req, source=cash, titles=["A", "H"], reason="آزمون")
        cash.refresh_from_db()
        self.assertEqual(cash.exit_titles, "A")                         # H is not a Shahin partner: ignored
        self.login(self.shahin_mgr)
        url = f"/branch/shahin/sources/{cash.pk}/exit/"
        page = self.client.get(url).content.decode()
        self.assertIn("خروج A", page)
        self.assertNotIn("خروج F", page)
        self.assertEqual(self.client.post(url, {"exit_date": self.d, "title": "F", "amount": "1000", "note": ""}).status_code, 200)
        self.assertEqual(self.client.post(url, {"exit_date": self.d, "title": "A", "amount": "1000", "note": ""}).status_code, 302)
        # T-089 (owner): a person not allowed for the source is refused on the server for everyone but the owner
        # (the owner is never blocked, D-040 — saved with a warning)
        mgr_req = type("R", (), {"user": self.shahin_mgr, "META": {}})()
        with self.assertRaises(Exception):
            self.fs.save_exit(mgr_req, location=self.shahin, source=cash, day=self.today, title="O", amount=1000)
        self.assertEqual(self.add(self.shahin, "O", 1000).amount, 1000)
        omid = self.src(self.shahin, "deposit_omid")
        self.fs.set_source_exit_titles(self.owner_req, source=omid, titles=[], reason="هیچ‌کس")
        self.assertEqual(self.client.get(f"/branch/shahin/sources/{omid.pk}/exit/").status_code, 302)   # nobody allowed
        from apps.core.models import AuditLog
        self.assertTrue(AuditLog.objects.filter(action="source.exit_titles").exists())

    def test_record_edit_void_balance_and_not_an_expense(self):
        from apps.branch.services import day_summary
        from apps.core.models import AuditLog
        cash = self.src(self.fatemi, "cash")
        ex = self.add(self.fatemi, "H", 400_000)
        self.assertEqual(self.fs.source_status(cash, self.today).computed, 9_600_000)
        self.assertIsNone(day_summary(self.fatemi, self.today).expenses)        # never an operating expense
        self.fs.save_exit(self.owner_req, location=self.fatemi, source=cash, exit_obj=ex, day=self.today, title="A",
                          amount=500_000, note="اصلاح")
        self.assertEqual(self.fs.source_status(cash, self.today).computed, 9_500_000)
        self.fs.void_exit(self.owner_req, ex, "اشتباه")
        self.assertEqual(self.fs.source_status(cash, self.today).computed, 10_000_000)
        for action in ("source_exit.create", "source_exit.update", "source_exit.void"):
            self.assertTrue(AuditLog.objects.filter(action=action).exists())
        self.assertEqual(self.fs.source_status(self.src(self.shahin, "cash"), self.today).computed, 10_000_000)

    def test_owner_dashboard_four_boxes_month_to_date(self):
        self.add(self.shahin, "A", 100)
        self.add(self.shahin, "O", 50)
        self.add(self.shahrara, "F", 200)
        self.add(self.shahrara, "M", 10)
        self.add(self.fatemi, "H", 300)
        self.add(self.fatemi, "A", 5)
        self.fs.void_exit(self.owner_req, self.add(self.fatemi, "A", 7777), "باطل")       # void: not counted
        prev = self.month_start - datetime.timedelta(days=1)
        self.add(self.shahin, "A", 999, day=prev)                                        # previous Jalali month
        self.login(self.owner)
        # T-086: the former page is removed — the same function (partner_exits) feeds the new home's «خروج‌ها»
        from apps.finance.services import partner_exits
        live = [self.shahrara, self.fatemi, self.shahin]
        pe_start, pe_boxes, pe_total = partner_exits(timezone.localdate(), live)
        # T-083: today explicitly — before 15:00 the home shows yesterday (T-084), so the test failed at night
        r = self.client.get("/owner/", {"date": jalali.format_input(timezone.localdate())})
        self.assertEqual(r.context["exits"].total, sum(b.total for b in pe_boxes))
        self.assertEqual(sum(v for _, v in r.context["exits"].by_title), sum(b.total for b in pe_boxes))   # per title
        boxes = {b.location.code: b for b in pe_boxes}
        self.assertEqual((boxes["shahrara"].total, boxes["shahin"].total, boxes["fatemi"].total), (210, 150, 305))
        self.assertEqual(boxes["shahrara"].titles, ["A", "F", "M"])
        self.assertEqual(boxes["shahin"].titles, ["A", "F", "M", "O"])
        self.assertEqual(boxes["fatemi"].titles, ["A", "F", "M", "H"])   # «خروج مرکزی» is not a partner (T-010a)
        total = pe_total
        self.assertEqual((total.titles, total.total), (["A", "F", "M"], 100 + 200 + 10 + 5))   # O and H left out
        self.assertEqual(pe_start, self.month_start)
        self.assertEqual(r.context["exits"].start, self.month_start)
        # another day: the period follows the chosen day's Jalali month
        self.assertEqual({b.location.code: b.total for b in partner_exits(prev, live)[1]}["shahin"], 999)
        # T-102 (D-120): the dashboard ignores «date» — the clock stands on that day instead
        from apps.home.tests import on_day
        with on_day(prev):
            r = self.client.get("/owner/", {"date": jalali.format_input(prev)})
        self.assertEqual(r.context["exits"].total, 999)
        # operating expenses on the home are untouched by exits
        self.assertEqual([s.expenses for _, s in r.context["expenses"]], [None, None, None])

    def test_managers_never_see_partner_exit_totals(self):
        self.add(self.shahin, "A", 123_456)
        self.login(self.shahin_mgr)
        self.assertEqual(self.client.get("/owner/").status_code, 403)
        for url in ("/branch/shahin/", "/branch/shahin/sources/", "/branch/shahin/expenses/"):
            page = self.client.get(url).content.decode()
            self.assertNotIn("خروج شرکا</h2>", page, url)
            self.assertNotIn('<th class="num-col">خروج</th>', page, url)
        # the manager still sees the individual exits of the day (details within its access)
        self.assertIn("خروج‌های این روز", self.client.get("/branch/shahin/sources/").content.decode())
