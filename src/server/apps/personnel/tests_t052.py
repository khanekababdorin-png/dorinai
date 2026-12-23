"""T-052 (owner, D-062): unexcused absence entered per DATE on the same page as off / leave (half day allowed); salary
rules unchanged (a whole day = daily pay as before); older count-only absence untouched. Invented test data only."""
from datetime import timedelta
from decimal import Decimal

from apps.core import jalali
from apps.core.models import Location
from apps.personnel import services as ps
from apps.personnel.models import Attendance, AttendanceDay
from .tests import Base, data, nid, req


class AbsenceByDateTests(Base):
    def setUp(self):
        super().setUp()
        self.d = self.today - timedelta(days=20)
        self.ym = ps.month_of(self.d)

    def test_absence_dates_drive_the_deduction_old_counts_untouched(self):
        e = self.emp("shahin")
        start = ps.month_bounds(*self.ym)[0]
        ps.save_attendance_day(req(self.mgr["shahin"]), employee=e, day=start + timedelta(days=2), kind="absence")
        ps.save_attendance_day(req(self.mgr["shahin"]), employee=e, day=start + timedelta(days=3), kind="absence",
                               is_half=True)
        r = ps.month_salary(e, *self.ym)
        self.assertEqual(r.absence_days, Decimal("1.5"))
        self.assertEqual(r.absence_deduction, ps.half_day_pay(Decimal("1.5"), r.daily))
        # an older count-only month: unchanged, whole days = days × daily (same as before)
        prev = ps.shift_month(*self.ym, -1)
        Attendance.objects.create(employee=e, jyear=prev[0], jmonth=prev[1], off_days=0, leave_days=0, absence_days=2,
                                  created_by=self.owner)
        r = ps.month_salary(e, *prev)
        self.assertEqual((r.absence_days, r.absence_deduction), (2, 2 * r.daily))
        # absence dates replace only the absence count; off / leave counts of that month stay in force
        a = Attendance.objects.create(employee=e, jyear=self.ym[0], jmonth=self.ym[1], off_days=1, leave_days=2,
                                      absence_days=5, created_by=self.owner)
        r = ps.month_salary(e, *self.ym)
        self.assertEqual((r.off_used, r.leave_used, r.absence_days), (1, 2, Decimal("1.5")))
        a.refresh_from_db()
        self.assertEqual(a.absence_days, 5)

    def test_absence_has_no_off_rule_and_page_works_everywhere(self):
        e = self.emp("fatemi")
        ps.save_attendance_day(req(self.mgr["fatemi"]), employee=e, day=self.d, kind="off")
        ps.save_attendance_day(req(self.mgr["fatemi"]), employee=e, day=self.d + timedelta(days=1), kind="absence")
        kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)
        c = ps.create_employee(req(self.owner), location=kitchen, data=data(first="آشپز", national_id=nid("223456789")))
        for code, user, emp in (("fatemi", self.mgr["fatemi"], e), (kitchen.code, self.central, c)):
            self.login(user)
            url = f"/branch/{code}/personnel/{emp.pk}/days/{self.ym[0]}/{self.ym[1]}/"
            self.assertContains(self.client.get(url), 'value="absence"')
            r = self.client.post(url, {"day": jalali.format_input(self.d + timedelta(days=5)), "kind": "absence",
                                       "portion": "half"})
            self.assertEqual(r.status_code, 302)
            self.assertTrue(AttendanceDay.objects.filter(employee=emp, kind="absence", is_half=True).exists())
            self.assertContains(self.client.get(f"/branch/{code}/personnel/{emp.pk}/"), "ثبت آف / مرخصی / غیبت")


class CardPastDaysTests(Base):
    """T-052 (finance-reviewer W3): card past days show the REAL balance or «ناقص», and کسر / اضافه only with a real one."""

    def test_real_or_incomplete_and_diff(self):
        from apps.branch.models import PaymentSource
        from apps.finance import cards, services as finance
        src = PaymentSource.objects.get(location=self.locs["shahin"], code="cash")
        d1, d2 = self.today - timedelta(days=2), self.today - timedelta(days=1)
        self.login(self.mgr["shahin"])
        r = self.client.post(f"/branch/shahin/cards/{src.pk}/save/", {"action": "real", "date": jalali.format_input(d1),
                                                                       "amount": "5,000,000"})
        self.assertEqual(r.status_code, 302)
        rows = {x["day"]: x for x in cards.past_days(src, self.today)}
        self.assertEqual(rows[d1]["real"], 5_000_000)
        self.assertEqual(rows[d1]["diff"], finance.card_day(src, d1).diff)
        self.assertIsNone(rows[d2]["real"])
        self.assertIsNone(rows[d2]["diff"])
        page = self.client.get(f"/branch/shahin/cards/{src.pk}/").content.decode()
        self.assertIn('title="موجودی واقعی ثبت نشده">ناقص</span>', page)       # T-086: short mark
        self.assertIn("datechip", page)
        self.assertNotIn("محاسبه‌ی سیستم</small>", page.split("روزهای گذشته")[-1])

