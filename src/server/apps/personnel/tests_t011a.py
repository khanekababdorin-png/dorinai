"""T-011a (owner 1405/09/23): 30-day pay months (Superseded 1405/09/26 (2026-12-17) by T-048 / D-057: real month lengths), pro-rated off/leave allowance, settlement salary month, due date,
«ترک کار» with final settlement, reactivation. All three branches. Invented test data only."""
import datetime

from django.utils import timezone

from apps.branch.models import Expense, PaymentSource
from apps.branch.services import BusinessError
from apps.core import jalali
from apps.core.models import AuditLog
from apps.personnel import services as ps
from apps.personnel.models import EmploymentPeriod
from apps.personnel.tests import Base, req


def jd(jy, jm, d):
    return datetime.date(*jalali.jalali_to_gregorian(jy, jm, d))


class PayRulesTests(Base):
    """Month 1405/07 (Mehr, 30 days) and 1405/06 (Shahrivar, 31 days). Salary 30,000,000 -> daily 1,000,000."""

    def setUp(self):
        super().setUp()
        self.owner_req = req(self.owner)

    def att(self, e, jy, jm, off=0, leave=0, absence=0):
        ps.save_attendance(self.owner_req, employee=e, jy=jy, jm=jm, off_days=off, leave_days=leave,
                           absence_days=absence)
        return ps.month_salary(e, jy, jm)

    def test_hire_on_20th_gives_11_days_and_one_day_allowance(self):
        # (Superseded 1405/09/26 (2026-12-17), T-047 / D-056: was «no allowance» under ⌊days ÷ 15⌋; 11 days = 1 now.)
        for code in self.locs:                                            # same rule in every branch
            e = self.emp(code, hire_date=jd(1405, 7, 20))
            r = self.att(e, 1405, 7)
            self.assertEqual((r.worked_days, r.off_allowed, r.leave_allowed, r.base, r.leave_bonus, r.payable),
                             (11, 1, 1, 11_000_000, 1_000_000, 12_000_000), code)
        # T-048 / D-057: real month length — hire on the 20th of Shahrivar (31 days) = 12 days (was 11 under 30 pay days)
        e = self.emp("fatemi", first="دیگر", hire_date=jd(1405, 6, 20))
        self.assertEqual(ps.month_salary(e, 1405, 6).worked_days, 12)

    def test_15_days_gives_one_off_one_leave(self):
        e = self.emp(hire_date=jd(1405, 7, 16))                           # 16..30 = 15 days
        r = self.att(e, 1405, 7, off=1, leave=0)
        self.assertEqual((r.worked_days, r.off_allowed, r.leave_allowed), (15, 1, 1))
        self.assertEqual((r.base, r.leave_bonus, r.payable), (15_000_000, 1_000_000, 16_000_000))
        self.assertEqual(r.warnings, [])
        r = self.att(e, 1405, 7, off=2, leave=1)
        self.assertEqual((r.leave_bonus, r.payable, len(r.warnings)), (0, 15_000_000, 1))   # off ≠ 1 -> warning

    def test_full_month_and_due_date(self):
        e = self.emp(hire_date=jd(1405, 1, 1))
        r = self.att(e, 1405, 7, off=2, leave=0, absence=1)
        self.assertEqual((r.worked_days, r.off_allowed, r.leave_allowed, r.partial), (30, 2, 2, False))
        self.assertEqual(r.payable, 30_000_000 + 2_000_000 - 1_000_000)
        self.assertEqual(r.due, jd(1405, 8, 10))
        self.assertTrue(ps.month_salary(e, 1405, 7, today=jd(1405, 8, 11)).overdue)
        self.assertFalse(ps.month_salary(e, 1405, 7, today=jd(1405, 8, 10)).overdue)
        # Esfand 1404 (29 days) worked fully: T-048 / D-057 real length = 29 days (was 30 pay days); a full month
        # keeps the exact salary
        e2 = self.emp(first="سوم", hire_date=jd(1404, 1, 1), monthly_salary=30_000_029)
        self.assertEqual(ps.month_salary(e2, 1404, 12).worked_days, 29)
        self.assertEqual(ps.month_salary(e2, 1404, 12).base, 30_000_029)

    def test_leave_on_13th(self):
        e = self.emp(hire_date=jd(1405, 1, 1))
        last = jd(1405, 7, 13)
        today = timezone.localdate()
        if last > today:                                                 # resignation date may not be in the future
            self.skipTest("test month in the future")
        ps.resign_employee(self.owner_req, employee=e, last_day=last)
        r = self.att(e, 1405, 7, off=0, leave=0)
        # T-047 / D-056: 13 days (11–25) = 1 off + 1 leave day; unused leave = +1 day (was 0 under ⌊13 ÷ 15⌋)
        self.assertEqual((r.worked_days, r.off_allowed, r.leave_allowed, r.base, r.payable),
                         (13, 1, 1, 13_000_000, 14_000_000))


class SettlementMonthTests(Base):
    def setUp(self):
        super().setUp()
        self.e = self.emp(first="رضا", last="آزمایشی", hire_date=datetime.date(2025, 1, 1))
        self.cash = PaymentSource.objects.get(location=self.locs["fatemi"], code="cash")
        self.today = timezone.localdate()

    def post(self, description, salary_month=None, amount="1,000,000"):
        d = {"expense_date": jalali.format_input(self.today), "expense_time": "10:00", "amount": amount,
             "description": description, "payment_source": self.cash.pk, "source_note": ""}
        if salary_month is not None:
            d["salary_month"] = salary_month
        return self.client.post("/branch/fatemi/expenses/new/", d)

    def test_default_previous_month_and_choice(self):
        self.login(self.mgr["fatemi"])
        prev = ps.shift_month(*ps.month_of(self.today), -1)
        page = self.client.get("/branch/fatemi/expenses/new/").content.decode()
        self.assertIn(f'value="{prev[0]}/{prev[1]:02d}" selected', page)          # form default = previous month
        self.assertEqual(self.post("تسویه حقوق رضا آزمایشی").status_code, 302)    # no choice sent -> previous
        x = Expense.objects.get()
        self.assertEqual((x.salary_jyear, x.salary_jmonth), prev)
        old = ps.shift_month(*prev, -2)
        self.post("تسویه حقوق رضا آزمایشی", f"{old[0]}/{old[1]:02d}", amount="2,000,000")
        y = Expense.objects.latest("id")
        self.assertEqual((y.salary_jyear, y.salary_jmonth), old)
        # shown under the SALARY month, not the payment month
        self.assertEqual(ps.month_salary(self.e, *prev).settlements, 1_000_000)
        self.assertEqual(ps.month_salary(self.e, *old).settlements, 2_000_000)
        self.assertEqual(ps.month_salary(self.e, *ps.month_of(self.today)).settlements, 0)
        # a future salary month is refused
        nxt = ps.shift_month(*ps.month_of(self.today), 1)
        r = self.post("تسویه حقوق رضا آزمایشی", f"{nxt[0]}/{nxt[1]:02d}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Expense.objects.count(), 2)

    def test_advance_stays_in_payment_month_and_has_no_salary_month(self):
        self.e.periods.update(start_date=ps.month_bounds(*ps.month_of(self.today))[0])   # T-042: no open last month
        self.login(self.mgr["fatemi"])
        prev = ps.shift_month(*ps.month_of(self.today), -1)
        self.post("مساعده رضا آزمایشی", f"{prev[0]}/{prev[1]:02d}", amount="500,000")
        x = Expense.objects.get()
        self.assertIsNone(x.salary_jyear)
        self.assertEqual(ps.month_salary(self.e, *ps.month_of(self.today)).advances, 500_000)


class ResignAndReactivateTests(Base):
    def setUp(self):
        super().setUp()
        self.cash = {c: PaymentSource.objects.get(location=l, code="cash") for c, l in self.locs.items()}

    def expense(self, e, kind, amount, day, salary_month=None):
        return Expense.objects.create(
            location=e.location, expense_date=day, expense_time="10:00", amount=amount, description="x",
            payment_source=self.cash[e.location.code], created_by=self.owner, employee=e, employee_kind=kind,
            salary_jyear=salary_month[0] if salary_month else None,
            salary_jmonth=salary_month[1] if salary_month else None)

    def test_resign_with_advances_final_settlement(self):
        """Hired 1405/05/01; resigns 1405/07/10. Shahrivar: advance 35,000,000 > pay (negative 5,000,000 left over).
        Mehr: 10 days -> 10,000,000, advance 1,000,000. Aban: advance after leaving 2,000,000."""
        e = self.emp(hire_date=jd(1405, 5, 1))
        mgr = req(self.mgr["fatemi"])
        for (y, m) in ((1405, 5), (1405, 6)):
            ps.save_attendance(req(self.owner), employee=e, jy=y, jm=m, off_days=2, leave_days=2, absence_days=0)
        self.expense(e, "advance", 35_000_000, jd(1405, 6, 5))                # Shahrivar: 30M − 35M = −5M
        self.expense(e, "settlement", 30_000_000, jd(1405, 6, 1), (1405, 5))  # Mordad fully paid
        self.expense(e, "advance", 1_000_000, jd(1405, 7, 3))
        last = jd(1405, 7, 10)
        if last > timezone.localdate():
            self.skipTest("test month in the future")
        self.login(self.mgr["fatemi"])
        r = self.client.post(f"/branch/fatemi/personnel/{e.pk}/resign/",
                             {"last_day": jalali.format_input(last), "reason": "استعفا"})
        self.assertEqual(r.status_code, 302)
        e.refresh_from_db()
        self.assertEqual((e.is_active, e.deactivated_on), (False, last + datetime.timedelta(days=1)))
        p = e.periods.get()
        self.assertEqual((p.end_date, p.end_kind), (last, EmploymentPeriod.EndKind.RESIGN))
        self.expense(e, "advance", 2_000_000, jd(1405, 8, 2))                 # after the final month
        ps.save_attendance(req(self.owner), employee=e, jy=1405, jm=7, off_days=0, leave_days=0, absence_days=0)
        fs = ps.final_settlement(e, p)
        self.assertEqual((fs.final.worked_days, fs.final.payable), (10, 10_000_000 - 1_000_000))
        self.assertEqual((fs.earlier_negative, fs.late_advances), (5_000_000, 2_000_000))
        self.assertEqual(fs.total, 9_000_000 - 5_000_000 - 2_000_000)
        self.assertTrue(AuditLog.objects.filter(action="employee.resign").exists())
        # owner sees it (branch page and owner list); the suggestion is gone
        self.login(self.owner)
        self.assertContains(self.client.get(f"/branch/fatemi/personnel/{e.pk}/"), "تسویه‌ی نهایی")
        self.assertContains(self.client.get("/owner/personnel/?loc=fatemi"), e.full_name)          # T-029 tabs
        self.assertEqual(ps.expense_suggestions(self.locs["fatemi"]), [])
        with self.assertRaises(BusinessError):
            ps.resign_employee(mgr, employee=e, last_day=last)               # already inactive

    def test_reactivation_new_period_history_kept_all_branches(self):
        today = timezone.localdate()
        for code in self.locs:
            e = self.emp(code, hire_date=today - datetime.timedelta(days=200))
            mgr = req(self.mgr[code])
            ps.resign_employee(mgr, employee=e, last_day=today - datetime.timedelta(days=100), reason="")
            with self.assertRaises(BusinessError):                         # must start after the last period
                ps.reactivate_employee(mgr, employee=e, start_date=today - datetime.timedelta(days=150))
            self.login(self.mgr[code])
            r = self.client.post(f"/branch/{code}/personnel/{e.pk}/reactivate/",
                                 {"start_date": jalali.format_input(today - datetime.timedelta(days=10)), "reason": ""})
            self.assertEqual(r.status_code, 302, code)
            e.refresh_from_db()
            self.assertTrue(e.is_active)
            periods = list(e.periods.order_by("start_date"))
            self.assertEqual(len(periods), 2)
            self.assertEqual((periods[0].end_kind, periods[1].end_date), (EmploymentPeriod.EndKind.RESIGN, None))
            self.assertEqual(e.hire_date, today - datetime.timedelta(days=200))          # first hire date kept
            # no pay in the gap between the periods
            gap = today - datetime.timedelta(days=60)
            if ps.month_of(gap) not in (ps.month_of(periods[0].end_date), ps.month_of(periods[1].start_date)):
                self.assertTrue(ps.month_salary(e, *ps.month_of(gap)).out_of_period)
        self.assertEqual(AuditLog.objects.filter(action="employee.reactivate").count(), 3)
        # owner may reactivate too; central manager has no access
        self.login(self.central)
        self.assertEqual(self.client.get(f"/branch/fatemi/personnel/{e.pk}/").status_code, 404)

    def test_deactivate_stays_for_data_errors(self):
        e = self.emp()
        ps.deactivate_employee(req(self.mgr["fatemi"]), employee=e, day=timezone.localdate(), reason="ثبت اشتباه")
        self.assertEqual(e.periods.get().end_kind, EmploymentPeriod.EndKind.DEACTIVATE)
