"""T-047 (owner, D-056): grace allowance rule, half-day hire / «ترک کار» dates, name-only lists, the person's window
(actions first), choice buttons. All three branches. Invented test data only."""
import datetime
from decimal import Decimal

from apps.core import jalali
from apps.personnel import services as ps
from apps.personnel.models import EmploymentPeriod, Half
from apps.personnel.tests import Base, post_data, req


def jd(jy, jm, d):
    return datetime.date(*jalali.jalali_to_gregorian(jy, jm, d))


class GraceRuleTests(Base):
    def test_boundaries(self):
        for days, want in ((0, 0), (5, 0), (10, 0), (Decimal("10.5"), 0), (11, 1), (15, 1), (25, 1),
                           (Decimal("25.5"), 1), (26, 2), (29, 2), (30, 2)):
            self.assertEqual(ps.leave_allowance(days), want, days)

    def test_month_figures_all_branches(self):
        # Mehr 1405 (30 days), salary 30,000,000 -> daily 1,000,000
        for code in self.locs:
            e = self.emp(code, hire_date=jd(1405, 7, 5))                    # 5..30 = 26 days -> 2
            r = ps.month_salary(e, 1405, 7)
            self.assertEqual((r.worked_days, r.off_allowed, r.leave_allowed, r.base, r.leave_bonus, r.payable),
                             (26, 2, 2, 26_000_000, 2_000_000, 28_000_000), code)
            e2 = self.emp(code, first="دوم", hire_date=jd(1405, 7, 21))     # 21..30 = 10 days -> 0
            r2 = ps.month_salary(e2, 1405, 7)
            self.assertEqual((r2.worked_days, r2.leave_allowed, r2.payable), (10, 0, 10_000_000), code)

    def test_leave_above_grace_allowance_deducted(self):
        e = self.emp(hire_date=jd(1405, 7, 16))                            # 15 days -> 1
        ps.save_attendance(req(self.owner), employee=e, jy=1405, jm=7, off_days=0, leave_days=Decimal("2.5"),
                           absence_days=0)
        r = ps.month_salary(e, 1405, 7)
        self.assertEqual((r.leave_allowed, r.leave_extra_days, r.leave_deduction, r.payable),
                         (1, Decimal("1.5"), 1_500_000, 13_500_000))


class HalfDayDateTests(Base):
    def test_owner_example_start_afternoon_leave_morning(self):
        """Start «بعدازظهر ۵ مهر», leave «صبح ۱۲ مهر»: 8 dates − 0.5 − 0.5 = 7 days (all three branches)."""
        for code in self.locs:
            e = self.emp(code, hire_date=jd(1405, 7, 5), hire_half="pm")
            self.assertEqual(e.periods.get().start_half, Half.PM)
            ps.resign_employee(req(self.owner), employee=e, last_day=jd(1405, 7, 12), last_half="am")
            r = ps.month_salary(e, 1405, 7)
            self.assertEqual((r.worked_days, r.leave_allowed, r.base), (Decimal(7), 0, 7_000_000), code)
            p = e.periods.get()
            self.assertEqual(p.start_label, "بعدازظهر ۵ مهر ۱۴۰۵")
            self.assertEqual(p.end_label, "صبح ۱۲ مهر ۱۴۰۵")

    def test_half_day_pay_rounds_down_once(self):
        e = self.emp(hire_date=jd(1405, 7, 20), hire_half="pm", monthly_salary=30_000_001)   # daily 1,000,000
        r = ps.month_salary(e, 1405, 7)
        self.assertEqual((r.worked_days, r.base, r.leave_allowed), (Decimal("10.5"), 10_500_000, 0))
        e2 = self.emp(first="دوم", hire_date=jd(1405, 7, 20), hire_half="pm", monthly_salary=30_000_030)  # daily 1,000,001
        self.assertEqual(ps.month_salary(e2, 1405, 7).base, 21 * 1_000_001 // 2)

    def test_whole_day_defaults_unchanged(self):
        e = self.emp(hire_date=jd(1405, 7, 20))
        self.assertEqual((e.hire_half, e.periods.get().start_half, e.periods.get().end_half), ("am", "am", "pm"))
        ps.resign_employee(req(self.owner), employee=e, last_day=jd(1405, 7, 25))
        self.assertEqual(ps.month_salary(e, 1405, 7).worked_days, 6)

    def test_final_settlement_uses_half_day(self):
        e = self.emp(hire_date=jd(1405, 1, 1))
        fs = ps.resign_employee(req(self.owner), employee=e, last_day=jd(1405, 7, 26), last_half="am")
        self.assertEqual((fs.final.worked_days, fs.final.leave_allowed), (Decimal("25.5"), 1))   # 25.5 -> 1
        self.assertEqual(fs.final.base, 25_500_000)

    def test_reactivate_same_day_afternoon_after_morning_leave(self):
        e = self.emp(hire_date=jd(1405, 7, 1))
        ps.resign_employee(req(self.owner), employee=e, last_day=jd(1405, 7, 10), last_half="am")
        ps.reactivate_employee(req(self.owner), employee=e, start_date=jd(1405, 7, 10), start_half="pm")
        self.assertEqual(ps.month_salary(e, 1405, 7).worked_days, 30)            # 9.5 + 20.5

    def test_edit_hire_half_syncs_first_period_and_audit(self):
        e = self.emp(hire_date=jd(1405, 7, 5))
        ps.update_employee(req(self.owner), employee=e, data={**post_data(), "hire_date": jd(1405, 7, 5),
                                                               "monthly_salary": 30_000_000, "hire_half": "pm"})
        e.refresh_from_db()
        self.assertEqual((e.hire_half, e.periods.get().start_half), ("pm", "pm"))
        self.assertEqual(e.hire_label, "بعدازظهر ۵ مهر ۱۴۰۵")

    def test_forms_post_half_days(self):
        self.login(self.mgr["shahin"])
        r = self.client.post("/branch/shahin/personnel/new/", post_data(hire_date=jd(1405, 7, 5), hire_half="pm"))
        self.assertEqual(r.status_code, 302)
        e = self.locs["shahin"].employees.get()
        self.assertEqual(e.periods.get().start_half, "pm")
        r = self.client.post(f"/branch/shahin/personnel/{e.pk}/resign/", {"last_day": jalali.format_input(jd(1405, 7, 12)),
                                                                          "last_half": "am"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(e.periods.get().end_half, "am")
        page = self.client.get(f"/branch/shahin/personnel/{e.pk}/").content.decode()
        self.assertIn("از بعدازظهر ۵ مهر ۱۴۰۵ تا صبح ۱۲ مهر ۱۴۰۵", page)


class UiPatternTests(Base):
    def test_lists_show_only_names_and_link_to_detail(self):
        for code in self.locs:
            e = self.emp(code, hire_date=jd(1405, 7, 1))
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/personnel/").content.decode()
            self.assertIn(f'href="/branch/{code}/personnel/{e.pk}/"', page)
            self.assertIn("name-list", page)
            self.assertNotIn("5678", page)                                   # no card / Sheba digits in the list
            self.assertNotIn("حقوق ماهانه", page)

    def test_detail_actions_before_details(self):
        e = self.emp("fatemi", hire_date=jd(1405, 7, 1))
        self.login(self.mgr["fatemi"])
        page = self.client.get(f"/branch/fatemi/personnel/{e.pk}/").content.decode()
        self.assertLess(page.index("ثبت آف / مرخصی / غیبت (با تاریخ)"), page.index("مشخصات کامل"))   # T-051 wording
        # (Superseded 1405/09/27 (2026-12-18), T-056: the month heading is «حقوق ماه» + a month selector)
        self.assertLess(page.index("مساعده / تسویه حقوق"), page.index("<h2>حقوق ماه</h2>"))
        self.assertIn('name="hire_half"', self.client.get(f"/branch/fatemi/personnel/{e.pk}/edit/").content.decode())

    def test_other_branch_detail_still_404(self):
        e = self.emp("fatemi", hire_date=jd(1405, 7, 1))
        self.login(self.mgr["shahin"])
        self.assertEqual(self.client.get(f"/branch/fatemi/personnel/{e.pk}/").status_code, 404)
