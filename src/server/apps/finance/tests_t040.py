"""T-040 (owner, D-050, pilot = minimal restrictions, all three branches): future dates = owner only (managers refused on
the server, the owner saved with a small warning); «پرداختی وجه مانده» saved also without an earlier «وجه مانده».
Temporary test database only; invented amounts."""
from datetime import timedelta

from django.utils import timezone

from apps.branch import services as branch_services
from apps.branch.models import CashClosing, CashFieldDef, Expense, Receivable, ReceivablePayment
from apps.central.models import CentralPayment
from apps.core import jalali
from apps.parties.tests_t013_flow import BRANCHES, Base, req
from apps.personnel import services as ps
from apps.personnel.tests import data as emp_data, nid
from .tests_t037 import field_code, grid_post

R = CashFieldDef.Role


class FutureDateTests(Base):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.tomorrow = self.today + timedelta(days=1)

    def test_rule(self):
        mgr = self.mgr["shahin"]
        self.assertTrue(branch_services.future_allowed(self.owner, self.tomorrow))
        self.assertFalse(branch_services.future_allowed(mgr, self.tomorrow))
        self.assertFalse(branch_services.future_allowed(self.cm, self.tomorrow))
        self.assertTrue(branch_services.future_allowed(mgr, self.today))
        loc = self.locs["shahin"]
        self.assertFalse(branch_services.can_edit_day(mgr, loc, self.tomorrow))       # also during the pilot
        self.assertTrue(branch_services.can_edit_day(self.owner, loc, self.tomorrow))
        with self.assertRaises(branch_services.BusinessError):
            branch_services.check_edit_day(mgr, loc, self.tomorrow)
        branch_services.check_edit_day(self.owner, loc, self.tomorrow)                 # no exception

    def test_card_expense_future_owner_saved_manager_refused_every_branch(self):
        d = jalali.format_input(self.tomorrow)
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            self.login(self.mgr[code])
            self.client.post(f"/branch/{code}/cards/{src.pk}/save/", {"action": "expense", "date": d,
                                                                      "category": "نان", "amount": "100,000"})
            self.assertFalse(Expense.objects.filter(location=loc, expense_date=self.tomorrow).exists(), code)
            self.login(self.owner)
            r = self.client.post(f"/branch/{code}/cards/{src.pk}/save/", {"action": "expense", "date": d,
                                                                          "category": "نان", "amount": "100,000"},
                                 follow=True)
            self.assertTrue(Expense.objects.filter(location=loc, expense_date=self.tomorrow).exists(), code)
            self.assertContains(r, "تاریخ در آینده است")                                  # small warning only

    def test_cash_report_future_owner_only(self):
        loc = self.locs["fatemi"]
        pos = field_code(loc, R.POS)
        self.login(self.mgr["fatemi"])
        self.client.post("/branch/fatemi/cash/save/", grid_post(loc, self.tomorrow, **{f"c3_f_{pos}": "1,000"}))
        self.assertFalse(CashClosing.objects.filter(location=loc, business_date=self.tomorrow).exists())
        self.login(self.owner)
        r = self.client.post("/branch/fatemi/cash/save/", grid_post(loc, self.tomorrow, **{f"c3_f_{pos}": "1,000"}))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(CashClosing.objects.filter(location=loc, business_date=self.tomorrow).exists())

    def test_staff_payment_future_owner_allowed_manager_refused(self):
        loc = self.locs["shahin"]
        e = ps.create_employee(req(self.owner), location=loc, data=emp_data(national_id=nid("323456789")))
        src, _ = self.bank_source(loc)
        url = f"/branch/shahin/personnel/{e.pk}/pay/"
        post = {"kind": "advance", "source": str(src.pk), "date": jalali.format_input(self.tomorrow), "amount": "1,000"}
        self.login(self.mgr["shahin"])
        self.client.post(url, post)
        self.assertFalse(Expense.objects.filter(employee=e).exists())
        self.login(self.owner)
        self.client.post(url, post)
        self.assertTrue(Expense.objects.filter(employee=e, expense_date=self.tomorrow).exists())

    def test_central_manager_refused_future(self):
        from apps.central import services as central
        with self.assertRaises(branch_services.BusinessError):
            central._check_day(self.cm, self.locs["shahin"], self.tomorrow)
        self.assertFalse(central.can_edit_invoice_day(self.cm, self.locs["shahin"], self.tomorrow))

    def test_future_hire_date_owner_only(self):
        loc = self.locs["fatemi"]
        future = self.tomorrow
        with self.assertRaises(branch_services.BusinessError):
            ps.create_employee(req(self.mgr["fatemi"]), location=loc,
                               data=emp_data(first="آینده", national_id=nid("423456789"), hire_date=future))
        e = ps.create_employee(req(self.owner), location=loc,
                               data=emp_data(first="آینده", national_id=nid("423456789"), hire_date=future))
        self.assertEqual(e.periods.first().start_date if e.periods.exists() else future, future)


class PaymentWithoutReceivableTests(Base):
    def test_payment_without_earlier_receivable_saved_counted_once_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            day = timezone.localdate()
            self.login(self.mgr[code])
            r = self.client.post(f"/branch/{code}/cash/save/", grid_post(loc, day, **{
                f"c3_f_{field_code(loc, R.POS)}": "1,000,000",
                "rp_receivable": "", "rp_name": "مشتری آزمایشی", "rp_a3": "700,000"}), follow=True)
            self.assertEqual(r.status_code, 200, code)
            self.assertContains(r, "وجه مانده‌ی قبلی ثبت نشده بود")                       # warning, not a block
            p = ReceivablePayment.objects.get(receivable__location=loc)
            self.assertEqual((p.amount, p.closing.business_date), (700_000, day))
            rec = p.receivable
            self.assertTrue(rec.auto_from_payment)
            self.assertEqual((rec.origin, rec.amount, rec.closing_id, rec.customer_name),
                             (Receivable.Origin.LEGACY, 700_000, None, "مشتری آزمایشی"))
            self.assertNotIn(rec, branch_services.open_receivables(loc))                 # never an open debt
            # accounting effect as before: the report's «پرداختی وجه مانده» = 700,000; no «وجه مانده» created
            amounts, _ = branch_services.closing_figures(p.closing)
            kinds = {f.code: f.kind for f in branch_services.closing_fields(loc)}
            paid = [v for k, v in amounts.items() if kinds.get(k) == CashFieldDef.Kind.RECEIVABLE_PAID]
            created = [v for k, v in amounts.items() if kinds.get(k) == CashFieldDef.Kind.RECEIVABLE_CREATED]
            self.assertEqual(paid, [700_000])
            self.assertEqual(created, [0])

    def test_auto_receivable_never_a_debt_when_payment_undone(self):
        """finance-reviewer BLOCKER: payment voided / report voided → no phantom debt on any page."""
        loc = self.locs["shahin"]
        day = timezone.localdate()
        self.login(self.mgr["shahin"])
        self.client.post("/branch/shahin/cash/save/", grid_post(loc, day, **{
            f"c3_f_{field_code(loc, R.POS)}": "1,000,000", "rp_receivable": "", "rp_name": "فرضی", "rp_a3": "400,000"}))
        p = ReceivablePayment.objects.get(receivable__location=loc)
        branch_services.void_payment(req(self.owner), p, "آزمون")
        CashClosing.objects.filter(pk=p.closing_id).update(is_void=True)
        rec = Receivable.objects.get(pk=p.receivable_id)
        self.assertEqual(rec.remaining, 0)
        self.assertNotIn(rec, branch_services.open_receivables(loc))
        page = self.client.get("/branch/shahin/receivables/")
        self.assertEqual(page.context["open_total"], 0)
        self.assertNotIn(rec, page.context["items"])

    def test_manager_cannot_record_future_legacy_receivable(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        self.login(self.mgr["shahin"])
        self.client.post("/branch/shahin/receivables/new/", {"customer_name": "x", "customer_phone": "",
                                                             "amount": "1,000", "created_on": jalali.format_input(tomorrow),
                                                             "note": ""})
        self.assertFalse(Receivable.objects.filter(location=self.locs["shahin"]).exists())

    def test_overpayment_of_existing_receivable_is_a_warning(self):
        from django.test import override_settings
        loc = self.locs["shahin"]
        day = timezone.localdate()
        rec = Receivable.objects.create(location=loc, customer_name="بدهکار", amount=100_000, created_on=day,
                                        origin=Receivable.Origin.LEGACY, created_by=self.owner)
        self.login(self.mgr["shahin"])
        with override_settings(PILOT_SOFT_RULES=False):                                # never a block now
            self.client.post("/branch/shahin/cash/save/", grid_post(loc, day, **{
                f"c3_f_{field_code(loc, R.POS)}": "1,000,000", "rp_receivable": str(rec.pk), "rp_a3": "150,000"}))
        self.assertEqual(ReceivablePayment.objects.get(receivable=rec).amount, 150_000)
        self.assertEqual(CentralPayment.objects.count(), 0)
