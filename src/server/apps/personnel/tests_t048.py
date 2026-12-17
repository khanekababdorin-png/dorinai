"""T-048 (owner, D-057): real Jalali month lengths for pay (31 / 30 / Esfand 29 or 30). A full month = the fixed
monthly salary; daily = salary ÷ days of THAT month for partial months, half days, leave above the allowance, absence
and the unused-leave bonus. Grace allowance rule (D-056) kept. All three branches. Invented test data only."""
import datetime
from decimal import Decimal

from apps.core import jalali
from apps.personnel import services as ps
from apps.personnel.tests import Base, req


def jd(jy, jm, d):
    return datetime.date(*jalali.jalali_to_gregorian(jy, jm, d))


class RealMonthLengthTests(Base):
    def test_month_lengths(self):
        self.assertEqual([ps.month_days(1405, m) for m in range(1, 13)], [31] * 6 + [30] * 5 + [29])
        self.assertEqual(ps.month_days(1403, 12), 30)                     # leap Esfand

    def test_full_31_day_month_pays_fixed_salary_daily_by_31(self):
        for code in self.locs:
            e = self.emp(code, hire_date=jd(1405, 1, 1), monthly_salary=31_000_000)
            ps.save_attendance(req(self.owner), employee=e, jy=1405, jm=6, off_days=0, leave_days=0, absence_days=1)
            r = ps.month_salary(e, 1405, 6)
            self.assertEqual((r.month_days, r.daily, r.worked_days, r.partial), (31, 1_000_000, 31, False), code)
            # 31M fixed + 2 unused leave − 1 absence (daily ÷ 31)
            self.assertEqual((r.base, r.leave_bonus, r.absence_deduction, r.payable),
                             (31_000_000, 2_000_000, 1_000_000, 32_000_000), code)

    def test_same_salary_different_daily_by_month(self):
        e = self.emp(hire_date=jd(1404, 1, 1), monthly_salary=29_000_000)
        self.assertEqual(ps.month_salary(e, 1404, 12).daily, 1_000_000)   # Esfand 1404: 29 days
        self.assertEqual(ps.month_salary(e, 1404, 12).base, 29_000_000)   # full month = fixed salary
        self.assertEqual(ps.month_salary(e, 1405, 7).daily, 29_000_000 // 30)
        self.assertEqual(ps.month_salary(e, 1405, 6).daily, 29_000_000 // 31)
        self.assertEqual(ps.month_salary(e, 1405, 6).base, 29_000_000)

    def test_leap_esfand_30_days(self):
        e = self.emp(hire_date=jd(1403, 1, 1), monthly_salary=30_000_000)
        r = ps.month_salary(e, 1403, 12)
        self.assertEqual((r.month_days, r.daily, r.worked_days, r.base), (30, 1_000_000, 30, 30_000_000))
        e2 = self.emp(first="دوم", hire_date=jd(1403, 12, 21), monthly_salary=30_000_000)   # 21..30 = 10 days
        r2 = ps.month_salary(e2, 1403, 12)
        self.assertEqual((r2.worked_days, r2.partial, r2.base, r2.leave_allowed), (10, True, 10_000_000, 0))

    def test_day_31_question_solved(self):
        """Leaving «صبح ۳۱» = 30.5 days; leaving «بعدازظهر ۳۰» = 30 days (more work, more pay)."""
        a = self.emp(hire_date=jd(1405, 1, 1), monthly_salary=31_000_000)
        ps.resign_employee(req(self.owner), employee=a, last_day=jd(1405, 6, 31), last_half="am")
        b = self.emp(first="دوم", hire_date=jd(1405, 1, 1), monthly_salary=31_000_000)
        ps.resign_employee(req(self.owner), employee=b, last_day=jd(1405, 6, 30), last_half="pm")
        ra, rb = ps.month_salary(a, 1405, 6), ps.month_salary(b, 1405, 6)
        self.assertEqual((ra.worked_days, ra.base), (Decimal("30.5"), 30_500_000))
        self.assertEqual((rb.worked_days, rb.base), (Decimal(30), 30_000_000))
        self.assertGreater(ra.base, rb.base)

    def test_partial_31_day_month_and_grace_rule(self):
        e = self.emp(hire_date=jd(1405, 6, 6), monthly_salary=31_000_000)   # 6..31 = 26 days -> 2
        r = ps.month_salary(e, 1405, 6)
        self.assertEqual((r.worked_days, r.leave_allowed, r.base, r.payable), (26, 2, 26_000_000, 28_000_000))
        e2 = self.emp(first="دوم", hire_date=jd(1405, 6, 21))               # 21..31 = 11 days -> 1
        self.assertEqual(ps.month_salary(e2, 1405, 6).leave_allowed, 1)
