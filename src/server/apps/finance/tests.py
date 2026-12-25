"""
Tests for independent main-source balances, exits, real balance / Shaparak fee, owner-only source management,
central-account opening and «پوزهای X» management (owner decision 1405/09/21). Temporary test database only.
"""
import datetime

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch import services as branch_services
from apps.branch.models import CashClosing, CashFieldDef, Expense, PaymentSource, PersonAccount
from apps.branch.tests import PW, closing_post, legacy_closings, make_users, shahin_person
from apps.central import services as central_services
from apps.central.models import CentralInvoice, CentralOpening, CentralPayment
from apps.core import jalali
from apps.core.models import AuditLog
from . import services
from .models import SourceExit, SourceOpening, SourceRealBalance

D = datetime.timedelta


class Base(TestCase):
    def setUp(self):
        legacy_closings(self)            # pre-T-014 (historic) closings: no automatic barat
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.yesterday = self.today - D(days=1)
        self.today_s = jalali.format_input(self.today)
        self.login(self.mgr)

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW}).status_code, 302)

    def src(self, code):
        return PaymentSource.objects.get(location=self.shahin, code=code)

    def closing(self, shift=1, day=None, **over):
        d = jalali.format_input(day or self.today)
        r = self.client.post(f"/branch/shahin/closings/new/?shift={shift}", closing_post(d, shift, **over))
        self.assertEqual(r.status_code, 302, r.content.decode()[:1200] if r.status_code != 302 else "")
        return CashClosing.objects.get(location=self.shahin, business_date=day or self.today, shift=shift)

    def expense(self, code, amount, day=None):
        return Expense.objects.create(location=self.shahin, expense_date=day or self.today, expense_time=datetime.time(9),
                                      amount=amount, description="آزمون", payment_source=self.src(code), created_by=self.mgr)

    def status(self, code, day=None):
        return services.source_status(self.src(code), day or self.today)

    def exit(self, code, amount, title="A", day=None):
        return self.client.post(f"/branch/shahin/sources/{self.src(code).pk}/exit/", {
            "exit_date": jalali.format_input(day or self.today), "title": title, "amount": str(amount), "note": ""})

    def real(self, code, amount, day=None):
        return self.client.post(f"/branch/shahin/sources/{self.src(code).pk}/real/",
                                {"date": jalali.format_input(day or self.today), "amount": str(amount), "note": ""})


class SourceCalculationTests(Base):
    def test_initial_main_sources_and_links(self):
        names = [s.name for s in PaymentSource.objects.filter(location=self.shahin, is_active=True)]
        self.assertEqual(names, ["پوز EO", "پوز PM شاهین", "واریزی آقا امید", "واریزی آقا میثم", "منبع نقدی"])
        self.assertEqual([self.src(c).kind for c in ("pos_eo", "pos_pm_shahin", "deposit_omid", "deposit_meysam", "cash")],
                         ["pos", "pos", "deposit", "deposit", "cash"])
        links = dict(CashFieldDef.objects.filter(location=self.shahin, source__isnull=False).values_list("code", "source__code"))
        self.assertEqual(links, {"pos_eo": "pos_eo", "pos_pm": "pos_pm_shahin", "deposit_omid": "deposit_omid",
                                 "deposit_meysam": "deposit_meysam", "cash_received": "cash"})
        # «پوزهای X» are never main sources
        rows = services.branch_sources(self.shahin).rows
        self.assertFalse(any("قاسمی" in r.source.name for r in rows))
        self.assertFalse(PaymentSource.objects.filter(location=self.fatemi, name__contains="قاسمی").exists())

    def test_inflow_to_its_own_source_only_no_x_pos_no_returns(self):
        self.closing(1)          # EO 10M, PM 20M, Omid 1M, Meysam 2M, cash 3M, «اشخاص» 1M, returns 0.5M
        self.closing(2, f_pos_eo="4,000,000")
        got = {c: self.status(c).inflow for c in ("pos_eo", "pos_pm_shahin", "deposit_omid", "deposit_meysam", "cash")}
        self.assertEqual(got, {"pos_eo": 14000000, "pos_pm_shahin": 40000000, "deposit_omid": 2000000,
                               "deposit_meysam": 4000000, "cash": 6000000})
        data = services.branch_sources(self.shahin)
        self.assertEqual(data.inflow, 66000000)       # «اشخاص» 2M and returns 1M are not in any source

    def test_expenses_and_exits_only_from_their_source(self):
        self.closing(1)
        self.expense("cash", 500000)
        self.expense("deposit_omid", 200000)
        self.assertEqual(self.exit("pos_eo", 1000000, "F").status_code, 302)
        eo, cash, omid = self.status("pos_eo"), self.status("cash"), self.status("deposit_omid")
        self.assertEqual((eo.inflow, eo.expenses, eo.exits, eo.computed), (10000000, 0, 1000000, 9000000))
        self.assertEqual((cash.expenses, cash.computed), (500000, 2500000))
        self.assertEqual((omid.expenses, omid.computed), (200000, 800000))
        self.assertEqual(self.status("pos_pm_shahin").computed, 20000000)
        # exits are never operating expenses; the closing's «اشخاص» rows (1,000,000) are supplier payments (T-014a)
        self.assertEqual(branch_services.day_summary(self.shahin, self.today).expenses, 700_000)   # T-024 (D-039)

    def test_no_double_count_with_central_payments(self):
        c = self.closing(1)
        e = self.expense("cash", 500000)
        self.client.post(f"/branch/shahin/central/payments/new/?date={self.today_s}", {
            "date": self.today_s, "pay_source": [f"e:{e.pk}"], "pay_amount": ["300000"], "pay_note": [""]})
        from apps.parties import services as party_services        # «پوز X» -> central: barat only (1405/09/23)
        party_services.create_barat(type("R", (), {"user": self.mgr, "META": {}})(), location=self.shahin, day=self.today,
                                    source_key=f"p:{c.pk}:{shahin_person('آقای آرش').pk}", amount=400000, client_token="t")
        self.assertEqual(CentralPayment.objects.count(), 2)
        self.assertEqual(self.status("cash").computed, 3000000 - 500000)    # the expense once, not again for central
        self.assertEqual(services.branch_sources(self.shahin).computed, 36000000 - 500000)   # X POS payment: no effect

    def test_opening_and_start_date(self):
        self.closing(1, day=self.yesterday)                 # before the opening's start: inside the opening
        self.closing(1)
        self.login(self.owner)
        r = self.client.post(f"/owner/sources/s/{self.src('cash').pk}/opening/",
                             {"amount": "5,000,000", "start_date": self.today_s, "note": "شمارش صندوق"})
        self.assertEqual(r.status_code, 302)
        st = self.status("cash")
        self.assertEqual((st.opening, st.inflow, st.computed), (5000000, 3000000, 8000000))
        # correction keeps the earlier version
        self.client.post(f"/owner/sources/s/{self.src('cash').pk}/opening/",
                         {"amount": "4,000,000", "start_date": self.today_s, "note": "اصلاح شمارش"})
        self.assertEqual(self.status("cash").computed, 7000000)
        self.assertEqual(SourceOpening.objects.filter(source=self.src("cash")).count(), 2)
        self.assertEqual(AuditLog.objects.filter(action="source_opening.update").count(), 1)


class ExitTests(Base):
    def test_exit_limit_edit_void_history(self):
        self.closing(1)                                                   # EO = 10M
        # D-034 (T-016a): an exit above the balance is no longer blocked (tests_t016a.py); here only normal amounts
        self.assertEqual(self.exit("pos_eo", 6_000_000, "M").status_code, 302)
        ex = SourceExit.objects.get()
        self.assertEqual((ex.location, ex.source, ex.title, ex.created_by), (self.shahin, self.src("pos_eo"), "M", self.mgr))
        # edit (the exit's own amount is available again), with before/after audit
        r = self.client.post(f"/branch/shahin/exits/{ex.pk}/edit/", {"exit_date": self.today_s, "title": "O",
                                                                       "amount": "9,000,000", "note": "اصلاح"})
        self.assertEqual(r.status_code, 302)
        log = AuditLog.objects.get(action="source_exit.update")
        self.assertEqual((log.before["amount"], log.after["amount"]), (6000000, 9000000))
        self.client.post(f"/branch/shahin/exits/{ex.pk}/void/", {"reason": "اشتباه ثبت شد"})
        ex.refresh_from_db()
        self.assertTrue(ex.is_void)
        self.assertEqual(self.status("pos_eo").computed, 10000000)

    @override_settings(BRANCH_BACKFILL_UNTIL="")   # T-006: one-day rule, backfill period off
    def test_exit_on_inactive_source_and_window(self):
        self.closing(1)
        old = jalali.format_input(self.today - D(days=5))
        r = self.client.post(f"/branch/shahin/sources/{self.src('cash').pk}/exit/",
                             {"exit_date": old, "title": "A", "amount": "1000", "note": ""})
        self.assertContains(r, "فقط برای امروز و دیروز")
        self.login(self.owner)
        self.client.post(f"/owner/sources/s/{self.src('cash').pk}/toggle/", {"reason": "آزمون"})
        self.login(self.mgr)
        self.assertEqual(self.exit("cash", 1000).status_code, 404)


class RealBalanceAndFeeTests(Base):
    def test_missing_real_balance_is_not_zero(self):
        self.closing(1)
        st = self.status("pos_eo")
        self.assertIsNone(st.real)
        self.assertEqual(st.status, "no_real")
        page = self.client.get("/branch/shahin/sources/").content.decode()
        self.assertIn("موجودی واقعی ثبت نشده", page)
        self.assertIsNone(services.branch_sources(self.shahin).real)          # never a partial total

    def test_pos_fee_threshold(self):
        self.closing(1)                                                       # EO 10M, PM 20M
        self.real("pos_eo", 10_000_000 - 1_500_000)                           # exactly 150,000 toman
        self.real("pos_pm_shahin", 20_000_000 - 1_500_001)                    # one rial more
        eo, pm = self.status("pos_eo"), self.status("pos_pm_shahin")
        self.assertEqual((eo.diff, eo.status), (-1500000, "fee"))
        self.assertEqual((pm.status, pm.shortfall), ("mismatch", 1500001))
        self.assertEqual(Expense.objects.count() + SourceExit.objects.count(), 0)   # never booked automatically
        page = self.client.get("/branch/shahin/sources/").content.decode()
        self.assertNotIn("کارمزد شاپرک", page)                      # T-093c (D-111): no shortage is called expected
        self.assertIn('<span class="pill pill--bad">کسری</span>', page)
        self.assertNotIn("pill--warn\">کسری", page)
        self.assertIn("هشدار مغایرت", page)

    def test_fee_is_judged_per_day_not_cumulatively(self):
        self.closing(1, day=self.yesterday)                                   # EO +10M yesterday
        self.real("pos_eo", 10_000_000 - 1_000_000, day=self.yesterday)       # fee 100k toman
        self.closing(1)                                                       # EO +10M today (computed 20M)
        self.real("pos_eo", 20_000_000 - 2_200_000)                           # new shortfall today: 1.2M rial
        st = self.status("pos_eo")
        self.assertEqual((st.diff, st.new_diff, st.status), (-2200000, -1200000, "fee"))

    def test_non_pos_shortfall_is_mismatch_and_surplus_shown(self):
        self.closing(1)
        self.real("cash", 2_999_000)
        self.real("deposit_omid", 1_200_000)
        self.assertEqual(self.status("cash").status, "mismatch")
        st = self.status("deposit_omid")
        self.assertEqual((st.status, st.diff), ("surplus", 200000))

    @override_settings(BRANCH_BACKFILL_UNTIL="")   # T-006: one-day rule, backfill period off
    def test_real_balance_versions_and_window(self):
        self.closing(1)
        self.real("cash", 3_000_000)
        self.real("cash", 2_900_000)
        self.assertEqual(SourceRealBalance.objects.filter(source=self.src("cash")).count(), 2)
        self.assertEqual(self.status("cash").real, 2900000)
        old = self.today - D(days=5)
        self.real("cash", 1, day=old)
        self.assertFalse(SourceRealBalance.objects.filter(day=old).exists())


class OwnerSourceManagementTests(Base):
    def test_only_owner_manages_sources_server_side(self):
        src = self.src("cash")
        for url, data in ((f"/owner/sources/shahin/new/", {"name": "x", "kind": "pos", "reason": "r"}),
                          (f"/owner/sources/s/{src.pk}/rename/", {"name": "x", "reason": "r"}),
                          (f"/owner/sources/s/{src.pk}/toggle/", {"reason": "r"}),
                          (f"/owner/sources/s/{src.pk}/delete/", {"reason": "r"}),
                          (f"/owner/sources/s/{src.pk}/opening/", {"amount": "1", "start_date": self.today_s, "note": "r"}),
                          ("/owner/central/shahin/opening/", {"direction": "settled", "start_date": self.today_s, "note": "r"})):
            self.assertEqual(self.client.post(url, data).status_code, 403, url)
        self.assertEqual(PaymentSource.objects.filter(location=self.shahin).count(), 6)
        self.assertFalse(SourceOpening.objects.exists())
        # the service layer refuses too, even if a view forgot the check
        req = self.client.get("/branch/shahin/").wsgi_request
        with self.assertRaises(branch_services.BusinessError):
            services.set_opening(req, source=src, amount=1, start_date=self.today, note="x")
        with self.assertRaises(branch_services.BusinessError):
            central_services.set_opening(req, location=self.shahin, direction="settled", amount=0, start_date=self.today, note="x")

    def test_add_source_gets_cash_closing_row_only_in_its_branch(self):
        self.login(self.owner)
        r = self.client.post("/owner/sources/shahin/new/", {"name": "پوز سامان", "kind": "pos", "reason": "دستگاه جدید"})
        self.assertEqual(r.status_code, 302)
        new = PaymentSource.objects.get(location=self.shahin, name="پوز سامان")
        f = CashFieldDef.objects.get(source=new)
        self.assertEqual((f.role, f.kind, f.location), ("pos", "manual", self.shahin))
        self.assertFalse(PaymentSource.objects.filter(location=self.fatemi, name="پوز سامان").exists())  # only its branch
        # it is entered in the cash closing and counted in «کل صندوق» and in its own source
        self.login(self.mgr)
        page = self.client.get("/branch/shahin/closings/new/?shift=1").content.decode()
        self.assertIn(f'name="f_{f.code}"', page)
        self.assertLess(page.index("مجموع دریافتی نقدی"), page.index("پوز سامان"))
        self.assertLess(page.index("پوز سامان"), page.index("اشخاص"))
        c = self.closing(1, **{f"f_{f.code}": "700000"})
        self.assertEqual(branch_services.closing_amounts(c)["total_register"], 37500000 + 700000)
        self.assertEqual(services.source_status(new, self.today).inflow, 700000)
        self.assertIn("پوز سامان", self.client.get("/branch/shahin/expenses/new/").content.decode())
        self.assertTrue(AuditLog.objects.filter(action="source.create").exists())

    def test_rename_deactivate_delete(self):
        self.login(self.owner)
        self.client.post("/owner/sources/shahin/new/", {"name": "واریزی تست", "kind": "deposit", "reason": "آزمون"})
        temp = PaymentSource.objects.get(name="واریزی تست")
        self.client.post(f"/owner/sources/s/{temp.pk}/rename/", {"name": "واریزی جدید", "reason": "تغییر نام"})
        temp.refresh_from_db()
        self.assertEqual((temp.name, CashFieldDef.objects.get(source=temp).label), ("واریزی جدید", "واریزی جدید"))
        # no history -> deletable
        self.client.post(f"/owner/sources/s/{temp.pk}/delete/", {"reason": "اشتباه ساخته شد"})
        self.assertFalse(PaymentSource.objects.filter(pk=temp.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action="source.delete").exists())
        # a source with history cannot be deleted, only deactivated; its history still counts
        self.login(self.mgr)
        c = self.closing(1)
        before_total = branch_services.closing_amounts(c)["total_register"]
        self.login(self.owner)
        eo = self.src("pos_eo")
        r = self.client.post(f"/owner/sources/s/{eo.pk}/delete/", {"reason": "حذف"})
        self.assertContains(r, "سابقه‌ی مالی دارد")
        self.client.post(f"/owner/sources/s/{eo.pk}/toggle/", {"reason": "دستگاه جمع شد"})
        eo.refresh_from_db()
        self.assertFalse(eo.is_active)
        self.assertEqual(branch_services.closing_amounts(c)["total_register"], before_total)   # history not rewritten
        self.assertEqual(services.source_status(eo, self.today).inflow, 10000000)
        self.login(self.mgr)
        self.assertNotIn('name="f_pos_eo"', self.client.get("/branch/shahin/closings/new/?shift=2").content.decode())
        self.assertNotIn(">پوز EO<", self.client.get("/branch/shahin/expenses/new/").content.decode())
        self.assertIn("پوز EO", self.client.get("/branch/shahin/sources/").content.decode())   # still listed


class CentralOpeningTests(Base):
    def test_owner_opening_directions_and_correction(self):
        CentralInvoice.objects.create(location=self.shahin, invoice_date=self.yesterday, description="قبل",
                                      amount=9_000_000, created_by=self.mgr)
        CentralInvoice.objects.create(location=self.shahin, invoice_date=self.today, description="بعد",
                                      amount=1_000_000, created_by=self.mgr)
        self.login(self.owner)
        r = self.client.post("/owner/central/shahin/opening/", {"direction": "central_owes", "amount": "3,000,000",
                                                                "start_date": self.today_s, "note": "صورت‌حساب مرکزی"})
        self.assertEqual(r.status_code, 302)
        b = central_services.balance(self.shahin)
        self.assertEqual((b.opening, b.invoices, b.balance, b.status), (-3000000, 1000000, -2000000, "central_owes"))
        self.client.post("/owner/central/shahin/opening/", {"direction": "branch_owes", "amount": "500,000",
                                                            "start_date": self.today_s, "note": "اصلاح"})
        b = central_services.balance(self.shahin)
        self.assertEqual(b.balance, 1500000)
        self.assertEqual(CentralInvoice.objects.count(), 2)                       # nothing deleted or changed
        self.assertEqual(CentralOpening.objects.filter(location=self.shahin).count(), 2)
        self.client.post("/owner/central/shahin/opening/", {"direction": "settled", "amount": "", "start_date": self.today_s,
                                                            "note": "تسویه"})
        self.assertEqual(central_services.balance(self.shahin).balance, 1000000)
        rows = central_services.ledger(self.shahin)
        self.assertTrue([r for r in rows if r["kind"] == "invoice" and r["before_opening"]])
        page = self.client.get("/branch/shahin/central/").content.decode()
        self.assertIn("پیش از مانده افتتاحیه", page)
        self.assertIn("مانده افتتاحیه", page)


class PosXManagementTests(Base):
    def test_owner_manages_pos_x_of_a_branch(self):
        from apps.parties.models import Counterparty
        from apps.parties.models import PartyAccount
        cp = Counterparty.objects.create(name="آقای رضایی")         # counterparties are defined by the owner
        acc = PartyAccount.objects.create(counterparty=cp, location=None)
        r = self.client.post("/branch/shahin/pos-x/new/", {"pos_name": "پوز ملت رضایی", "account": acc.pk})
        self.assertEqual(r.status_code, 403)                        # T-093c (D-111): the branch manager is refused
        self.login(self.owner)
        r = self.client.post("/branch/shahin/pos-x/new/", {"pos_name": "پوز ملت رضایی", "account": acc.pk})
        self.assertEqual(r.status_code, 302)
        p = PersonAccount.objects.get(name="آقای رضایی")
        self.assertEqual((p.location, p.pos_label), (self.shahin, "پوز ملت رضایی"))
        self.assertIn(">پوز ملت رضایی</option>", self.client.get("/branch/shahin/closings/new/?shift=1").content.decode())
        self.assertFalse(PaymentSource.objects.filter(name__contains="رضایی").exists())      # not a main source
        self.client.post(f"/branch/shahin/pos-x/{p.pk}/toggle/")
        p.refresh_from_db()
        self.assertFalse(p.is_active)
        self.assertNotIn(">پوز ملت رضایی</option>", self.client.get("/branch/shahin/closings/new/?shift=1").content.decode())
        self.assertContains(self.client.get("/branch/shahin/pos-x/"), "غیرفعال")
        self.assertTrue(AuditLog.objects.filter(action="person.deactivate").exists())

    def test_inactive_pos_x_not_offered_for_central_payment_history_kept(self):
        c = self.closing(1)
        arash = shahin_person("آقای آرش")
        key = f"p:{c.pk}:{arash.pk}"
        from apps.parties import services as party_services
        party_services.create_barat(type("R", (), {"user": self.mgr, "META": {}})(), location=self.shahin, day=self.today,
                                    source_key=key, amount=100000, client_token="t")
        self.login(self.owner)                                      # T-093c (D-111): owner only
        self.client.post(f"/branch/shahin/pos-x/{arash.pk}/toggle/")
        self.login(self.mgr)
        self.assertNotIn(key, [s.key for s in central_services.sources_for_day(self.shahin, self.today)])
        r = self.client.post(f"/branch/shahin/central/payments/new/?date={self.today_s}",
                             {"date": self.today_s, "pay_source": [key], "pay_amount": ["100000"], "pay_note": [""]})
        self.assertContains(r, "برای این روز ثبت نشده")
        self.assertEqual(CentralPayment.objects.count(), 1)
        self.assertContains(self.client.get(f"/branch/shahin/central/payments/{CentralPayment.objects.get().pk}/"), "پوز آقای آرش")
        # the earlier report can still be edited with the now-inactive person on it
        r = self.client.post(f"/branch/shahin/closings/{c.pk}/edit/", closing_post(self.today_s, 1))
        self.assertEqual(r.status_code, 302)

    def test_access_isolation(self):
        p = shahin_person("آقای قاسمی")
        self.login(self.other)
        self.assertEqual(self.client.get("/branch/shahin/pos-x/").status_code, 403)       # T-093c: not the owner
        self.assertEqual(self.client.post(f"/branch/shahin/pos-x/{p.pk}/toggle/").status_code, 403)
        self.assertEqual(self.client.get("/branch/shahin/sources/").status_code, 404)
        self.assertEqual(self.client.get("/owner/sources/").status_code, 403)
        cm = User.objects.create_user("t_cm", password=PW, role=Role.CENTRAL_MANAGER)
        self.login(cm)
        self.assertEqual(self.client.get("/branch/shahin/sources/").status_code, 404)
        self.login(self.owner)
        self.assertEqual(self.client.get("/owner/sources/").status_code, 200)
        self.assertEqual(self.client.get("/owner/pos-x/").status_code, 200)
        from apps.parties.models import Counterparty
        from apps.parties.models import PartyAccount
        cp = Counterparty.objects.create(name="آقای مالک‌افزود")
        acc = PartyAccount.objects.create(counterparty=cp, location=None)
        r = self.client.post("/branch/shahin/pos-x/new/", {"pos_name": "", "account": acc.pk})
        self.assertEqual(r.status_code, 302)                                   # the owner manages every branch

    def test_owner_dashboard_shows_per_source_breakdown(self):
        self.closing(1)
        self.real("pos_eo", 9_000_000)
        self.login(self.owner)
        page = self.client.get("/owner/sources/").content.decode()
        for text in ("مقایسه‌ی شعب", "پوز EO", "منبع نقدی", "موجودی محاسباتی", "پوز EO: کسری", "جمع کل منابع"):
            self.assertIn(text, page)
        self.assertContains(self.client.get("/branch/shahin/sources/"), "موجودی محاسباتی")   # T-007: sources on tab 2
