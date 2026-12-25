"""T-039 (owner, D-049): «مساعده» / «تسویه حقوق» from the cards page («پرسنل») and from the person's page — ONE expense,
counted once on the source and on the salary account; a person who left gets only the final settlement; paying more
than what is left = saved with a warning. App version in the footer. Invented test data only."""
from datetime import timedelta

from apps.branch.models import Expense, PaymentSource
from apps.core import jalali
from apps.core.version import read_version, version_label
from apps.finance import cards
from apps.finance import services as finance
from apps.personnel import services as ps
from .tests import Base, nid, req

BRANCHES = ("shahin", "shahrara", "fatemi")


class StaffPaymentTests(Base):
    def setUp(self):
        super().setUp()
        self.day = jalali.format_input(self.today)

    def cash(self, code):
        return PaymentSource.objects.get(location=self.locs[code], code="cash")

    def test_cards_tab_one_record_on_source_and_salary_every_branch(self):
        for i, code in enumerate(BRANCHES):
            e = self.emp(code, first=f"کارمند{i}", national_id=nid(f"12345678{i}"))
            e.periods.update(start_date=ps.month_bounds(*ps.month_of(self.today))[0])   # T-042: no open last month
            src = self.cash(code)
            bal0 = finance.computed_balance(src, self.today)
            self.login(self.mgr[code])
            r = self.client.post(f"/branch/{code}/cards/{src.pk}/save/", {
                "action": "staff", "date": self.day, "employee": str(e.pk), "kind": "advance", "amount": "2,000,000"})
            self.assertEqual(r.status_code, 302, code)
            x = Expense.objects.get(location=self.locs[code], employee=e)
            self.assertEqual((x.employee_kind, x.amount, x.payment_source, x.category),
                             (Expense.EmployeeKind.ADVANCE, 2_000_000, src, ps.STAFF_CATEGORY))
            self.assertEqual(finance.computed_balance(src, self.today), bal0 - 2_000_000)         # source: once
            self.assertEqual(ps.month_salary(e, *ps.month_of(self.today)).advances, 2_000_000)    # salary: once
            self.assertEqual(Expense.objects.filter(employee=e).count(), 1)
            page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={self.day}").content.decode()
            self.assertIn("+ پرسنل", page)
            self.assertIn(f"مساعده {e.full_name}", page)                                        # row on the card

    def test_person_page_settlement_with_salary_month_and_source(self):
        code = "fatemi"
        e = self.emp(code)
        src = self.cash(code)
        bal0 = finance.computed_balance(src, self.today)
        prev = ps.shift_month(*ps.month_of(self.today), -1)
        self.login(self.mgr[code])
        r = self.client.post(f"/branch/{code}/personnel/{e.pk}/pay/", {
            "kind": "settlement", "source": str(src.pk), "date": self.day, "amount": "5,000,000",
            "salary_month": "%d/%02d" % prev})
        self.assertEqual(r.status_code, 302)
        x = Expense.objects.get(employee=e)
        self.assertEqual((x.employee_kind, x.salary_jyear, x.salary_jmonth, x.payment_source),
                         (Expense.EmployeeKind.SETTLEMENT, prev[0], prev[1], src))
        self.assertEqual(ps.month_salary(e, *prev).settlements, 5_000_000)
        self.assertEqual(finance.computed_balance(src, self.today), bal0 - 5_000_000)
        rows = cards.entries(self.locs[code], src, self.today, "/")
        self.assertEqual([r.amount for r in rows if r.obj is not None and getattr(r.obj, "pk", None) == x.pk], [5_000_000])

    def test_departed_only_final_settlement_in_final_month(self):
        code = "shahin"
        e = self.emp(code)
        last = self.today - timedelta(days=1)
        ps.resign_employee(req(self.owner), employee=e, last_day=last)
        e.refresh_from_db()
        src = self.cash(code)
        period = ps.departed_period(e)
        self.assertIsNotNone(period)
        self.assertIn(e, [p for p, _ in ps.staff_payment_people(self.locs[code])])
        with self.assertRaises(ps.BusinessError):
            ps.record_staff_payment(req(self.mgr[code]), location=self.locs[code], employee=e, kind="advance",
                                    source=src, day=self.today, amount=1_000)
        before = ps.final_settlement(e, period).final.settlements
        (x,), _ = ps.record_staff_payment(req(self.mgr[code]), location=self.locs[code], employee=e, kind="settlement",
                                       source=src, day=self.today, amount=1_000_000,
                                       salary_month=ps.month_of(self.today - timedelta(days=60)))
        self.assertEqual((x.salary_jyear, x.salary_jmonth), ps.month_of(last))                  # forced final month
        self.assertEqual(ps.final_settlement(e, period).final.settlements, before + 1_000_000)
        self.login(self.mgr[code])                       # finance-reviewer BLOCKER: the person's page opens
        r = self.client.get(f"/branch/{code}/personnel/{e.pk}/")
        self.assertContains(r, "ترک کار کرده است")
        r = self.client.post(f"/branch/{code}/personnel/{e.pk}/pay/", {
            "kind": "settlement", "source": str(src.pk), "date": jalali.format_input(self.today), "amount": "500,000",
            "salary_month": "%d/%02d" % ps.month_of(self.today)})
        self.assertEqual(r.status_code, 302)
        y = Expense.objects.filter(employee=e).latest("pk")
        self.assertEqual((y.salary_jyear, y.salary_jmonth), ps.month_of(last))
        # finance-reviewer WARN: an older settlement (paid while employed) keeps its month when edited after leaving
        old = Expense.objects.create(location=self.locs[code], expense_date=last, expense_time="10:00", amount=300_000,
                                     description=f"تسویه حقوق {e.full_name}", payment_source=src, created_by=self.owner,
                                     employee=e, employee_kind=Expense.EmployeeKind.SETTLEMENT)
        prev = ps.shift_month(*ps.month_of(last), -1)
        ps.link_expense(old, prev)
        self.assertEqual((old.salary_jyear, old.salary_jmonth), prev)
        # a person deactivated by mistake (not «ترک کار») is never offered
        other = self.emp(code, first="دیگری", national_id=nid("223456789"))
        ps.deactivate_employee(req(self.owner), employee=other, day=self.today, reason="اشتباه")
        other.refresh_from_db()
        self.assertNotIn(other, [p for p, _ in ps.staff_payment_people(self.locs[code])])

    def test_overpay_saved_with_warning(self):
        code = "shahrara"
        e = self.emp(code)
        e.periods.update(start_date=ps.month_bounds(*ps.month_of(self.today))[0])   # T-042: no open last month
        src = self.cash(code)
        y, m = ps.month_of(self.today)
        ps.save_attendance(req(self.owner), employee=e, jy=y, jm=m, off_days=0, leave_days=0, absence_days=0)
        self.login(self.mgr[code])
        r = self.client.post(f"/branch/{code}/cards/{src.pk}/save/", {
            "action": "staff", "date": self.day, "employee": str(e.pk), "kind": "advance", "amount": "90,000,000"},
            follow=True)
        self.assertEqual(Expense.objects.filter(employee=e).count(), 1)                          # never blocked
        self.assertContains(r, "بیشتر از حقوق قابل پرداخت")

    def test_other_branch_employee_or_page_refused(self):
        e = self.emp("fatemi")
        src = self.cash("shahin")
        self.login(self.mgr["shahin"])
        r = self.client.post(f"/branch/shahin/cards/{src.pk}/save/", {
            "action": "staff", "date": self.day, "employee": str(e.pk), "kind": "advance", "amount": "1,000"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Expense.objects.filter(employee=e).exists())
        self.assertEqual(self.client.post(f"/branch/fatemi/personnel/{e.pk}/pay/", {}).status_code, 404)
        with self.assertRaises(ps.BusinessError):
            ps.record_staff_payment(req(self.owner), location=self.locs["shahin"], employee=e, kind="advance",
                                    source=src, day=self.today, amount=1_000)


class VersionTests(Base):
    def test_version_file_and_footer(self):
        v, pilot = read_version()          # (T-083, 1405/10/03: version 1.6, «آزمایشی» removed by the owner; T-088: 1.6.1; T-089: 1.7)
        self.assertEqual((v, pilot), ("1.8", False))
        self.assertEqual(version_label(v, pilot), "نسخه ۱.۸")
        self.assertEqual(version_label("1.5", True), "نسخه ۱.۵ آزمایشی")
        self.assertEqual(version_label("1.1", False), "نسخه ۱.۱")
        self.login(self.mgr["fatemi"])
        page = self.client.get("/branch/fatemi/personnel/")
        self.assertContains(page, "نسخه ۱.۸")
        self.assertNotContains(page, "آزمایشی")
