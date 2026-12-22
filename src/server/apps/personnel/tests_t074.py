"""T-074 (owner, D-093): monthly salary = owner only after the first save (managers / partners / central manager read
only, also through ✎), and «صندوقدار»: one shift of overtime / off / leave / absence = ONE FULL day from 1405/10/01
(2026-12-22); earlier records and other staff unchanged. Invented data only."""
from datetime import date, timedelta
from decimal import Decimal

from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.tests import PW
from apps.personnel import services as ps
from apps.personnel.models import AttendanceDay, SalaryAdjustment
from .tests import data, nid, post_data, req
from .tests_t057 import BRANCHES, T057Base

CUT = ps.CASHIER_FULL_DAY_FROM


class SalaryLockTests(T057Base):
    def setUp(self):
        super().setUp()
        self.partner = User.objects.create_user("t_partner74p", password=PW, role=Role.PARTNER)

    def test_manager_enters_first_salary_then_locked(self):
        for i, code in enumerate(BRANCHES):
            mgr = self.mgr[code]
            e = ps.create_employee(req(mgr), location=self.locs[code],
                                   data=data(first=f"تازه{i}", national_id=nid(f"31234567{i}"), monthly_salary=40_000_000))
            self.assertEqual(e.monthly_salary, 40_000_000)                     # first salary by the manager
            for user in (mgr, self.partner):
                with self.assertRaises(ps.BusinessError):
                    ps.update_employee(req(user), employee=e,
                                       data=data(first=f"تازه{i}", national_id=nid(f"31234567{i}"), monthly_salary=50_000_000))
                e.refresh_from_db()
                self.assertEqual(e.monthly_salary, 40_000_000)
                # other fields still editable when the salary is unchanged
                ps.update_employee(req(user), employee=e,
                                   data=data(first=f"تازه{i}", national_id=nid(f"31234567{i}"), monthly_salary=40_000_000,
                                             address="نشانی تازه"))
            ps.update_employee(req(self.owner), employee=e,
                               data=data(first=f"تازه{i}", national_id=nid(f"31234567{i}"), monthly_salary=55_000_000))
            e.refresh_from_db()
            self.assertEqual(e.monthly_salary, 55_000_000)

    def test_empty_salary_entered_once_then_locked(self):
        e = ps.create_employee(req(self.mgr["fatemi"]), location=self.locs["fatemi"],
                               data=data(first="بی‌حقوق", national_id=nid("321234567"), monthly_salary=None))
        ps.update_employee(req(self.mgr["fatemi"]), employee=e,                     # first salary (D-058 flow)
                           data=data(first="بی‌حقوق", national_id=nid("321234567"), monthly_salary=18_000_000))
        e.refresh_from_db()
        self.assertEqual(e.monthly_salary, 18_000_000)
        with self.assertRaises(ps.BusinessError):
            ps.update_employee(req(self.mgr["fatemi"]), employee=e,
                               data=data(first="بی‌حقوق", national_id=nid("321234567"), monthly_salary=20_000_000))

    def test_central_manager_locked(self):
        e = ps.create_employee(req(self.central), location=self.kitchen,
                               data=data(first="آشپز", national_id=nid("421234567"), monthly_salary=30_000_000))
        with self.assertRaises(ps.BusinessError):
            ps.update_employee(req(self.central), employee=e,
                               data=data(first="آشپز", national_id=nid("421234567"), monthly_salary=31_000_000))

    def test_edit_page_read_only_and_post_ignored(self):
        e = self.emp("shahin", first="صفحه", national_id=nid("521234567"))
        self.login(self.mgr["shahin"])
        page = self.client.get(f"/branch/shahin/personnel/{e.pk}/edit/").content.decode()
        self.assertIn("فقط مالک می‌تواند تغییر دهد", page)
        self.assertIn("disabled", page.split('name="monthly_salary"')[1][:200])
        r = self.client.post(f"/branch/shahin/personnel/{e.pk}/edit/",
                             post_data(first="صفحه", national_id=nid("521234567"), monthly_salary="99000000"))
        self.assertEqual(r.status_code, 302)
        e.refresh_from_db()
        self.assertEqual(e.monthly_salary, 30_000_000)
        self.login(self.owner)
        page = self.client.get(f"/branch/shahin/personnel/{e.pk}/edit/").content.decode()
        self.assertNotIn("فقط مالک می‌تواند تغییر دهد", page)

    def test_record_editor_refuses_salary_change(self):
        e = self.emp("fatemi", first="مداد", national_id=nid("621234567"))
        self.login(self.mgr["fatemi"])
        url = reverse("record_edit", args=["employee", e.pk])
        page = self.client.get(url)
        if page.status_code == 200:
            self.client.post(url, {"save": "1", "monthly_salary": "77000000"})
        e.refresh_from_db()
        self.assertEqual(e.monthly_salary, 30_000_000)


class CashierFullDayTests(T057Base):
    def setUp(self):
        super().setUp()
        self.e = ps.create_employee(req(self.owner), location=self.locs["shahin"],
                                    data=data(first="صندوق", national_id=nid("721234567"), role=self.cashier,
                                              hire_date=date(2026, 1, 1)))
        self.other = ps.create_employee(req(self.owner), location=self.locs["shahin"],
                                        data=data(first="کباب", national_id=nid("821234567"), role=self.kebab,
                                                  hire_date=date(2026, 1, 1)))
        self.day = max(CUT, self.today - timedelta(days=1))          # on / after the start date
        self.old = CUT - timedelta(days=5)                             # before: the old half-day count

    def test_overtime_full_day_after_start_half_before(self):
        new = ps.save_adjustment(req(self.owner), employee=self.e, kind="overtime", day=self.day)
        old = ps.save_adjustment(req(self.owner), employee=self.e, kind="overtime", day=self.old)
        self.assertEqual((ps.overtime_halves_of(new), ps.overtime_halves_of(old)), (2, 1))
        r = ps.month_salary(self.e, *ps.month_of(self.day))
        self.assertEqual(r.overtime_pay, r.daily)                      # ONE full day's pay
        r_old = ps.month_salary(self.e, *ps.month_of(self.old))
        self.assertEqual(r_old.overtime_pay, r_old.daily // 2)         # unchanged (before 1405/10/01)
        self.assertEqual(ps.adjustment_amount(new, r.daily), r.daily)

    def test_leave_off_absence_full_day_for_cashier_only(self):
        for kind, d in (("leave", self.day),):
            row = ps.save_attendance_day(req(self.owner), employee=self.e, day=d, kind=kind, is_half=True)
            self.assertFalse(row.is_half)                               # never half for a cashier
            row2 = ps.save_attendance_day(req(self.owner), employee=self.other, day=d, kind=kind, is_half=True)
            self.assertTrue(row2.is_half)                               # other staff unchanged
        jy, jm = ps.month_of(self.day)
        self.assertEqual(ps.month_off_leave(self.e, jy, jm)[1], Decimal(1))
        self.assertEqual(ps.month_off_leave(self.other, jy, jm)[1], Decimal("0.5"))

    def test_older_half_row_after_start_counts_full(self):
        # a «نیم‌روز» row stored for a cashier date on / after the start (e.g. saved before this change) counts 1
        AttendanceDay.objects.create(employee=self.e, day=self.day, kind="absence", is_half=True, created_by=self.owner)
        rows = ps.month_days_rows(self.e, *ps.month_of(self.day))
        self.assertEqual(ps.month_absence(rows)[0], Decimal(1))
        AttendanceDay.objects.create(employee=self.e, day=self.old, kind="off", is_half=True, created_by=self.owner)
        rows = ps.month_days_rows(self.e, *ps.month_of(self.old))
        self.assertEqual(ps.month_off_leave(self.e, *ps.month_of(self.old), rows)[0], Decimal("0.5"))   # before: kept

    def test_cashier_window_has_no_half_word(self):
        jy, jm = ps.month_of(self.day)
        self.login(self.mgr["shahin"])
        page = self.client.get(f"/branch/shahin/personnel/{self.e.pk}/days/{jy}/{jm}/").content.decode()
        self.assertNotIn("نیم‌روز", page)
        page = self.client.get(f"/branch/shahin/personnel/{self.other.pk}/days/{jy}/{jm}/").content.decode()
        self.assertIn("نیم‌روز", page)                                   # other staff unchanged
        ps.save_adjustment(req(self.owner), employee=self.e, kind="overtime", day=self.day)
        page = self.client.get(f"/branch/shahin/personnel/{self.e.pk}/?month={jy}/{jm:02d}").content.decode()
        self.assertNotIn("نیم‌روز", page.split("اضافه‌کاری", 1)[1][:400])
        self.assertIn("۱ روز", page)

    def test_report_command_read_only(self):
        from io import StringIO
        from django.core.management import call_command
        ps.save_adjustment(req(self.owner), employee=self.e, kind="overtime", day=self.day)
        n = SalaryAdjustment.objects.count()
        out = StringIO()
        call_command("cashier_full_day_report", stdout=out)
        self.assertIn("صندوق", out.getvalue())
        self.assertIn("۰٫۵ روز → ۱ روز", out.getvalue())
        self.assertEqual(SalaryAdjustment.objects.count(), n)
