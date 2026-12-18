"""T-057 (owner, D-068 / D-069): «پاداش» / «جریمه» (amount + required description + date + salary month; bonus adds to,
penalty subtracts from the salary remaining), job role from an editable list, «اضافه‌کاری» only for «صندوقدار» = one
«نیم‌روز» per date with NO typed amount (half a day's pay of that Jalali month), rows in the person panel, and no typed
half day anywhere. All three branches + central. Invented data only."""
from datetime import timedelta

from apps.core.models import AuditLog, Location
from apps.personnel import services as ps
from apps.personnel.models import JobRole, SalaryAdjustment
from .tests import Base, data, req

BRANCHES = ("shahin", "shahrara", "fatemi")


class T057Base(Base):
    def setUp(self):
        super().setUp()
        self.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)
        self.cashier = JobRole.objects.get(name="صندوقدار")
        self.kebab = JobRole.objects.get(name="کباب‌زن")
        # the current month (inside the managers' edit window); a past day of it, never before the 1st
        self.ym = ps.month_of(self.today)
        start = ps.month_bounds(*self.ym)[0]
        self.d = max(start, self.today - timedelta(days=3))

    def adj(self, user, e, kind, amount=None, description="", day=None, month=None):
        return ps.save_adjustment(req(user), employee=e, kind=kind, day=day or self.d, salary_month=month or self.ym,
                                  amount=amount, description=description)


class RolesTests(T057Base):
    def test_seeded_roles_owner_edits_list_managers_cannot(self):
        self.assertTrue(self.cashier.is_cashier)
        self.assertFalse(self.kebab.is_cashier)
        r = ps.save_role(req(self.owner), name="ظرف‌شور", sort_order=3)
        ps.save_role(req(self.owner), name="ظرف‌شوی", sort_order=3, is_active=False, role=r)
        r.refresh_from_db()
        self.assertEqual((r.name, r.is_active), ("ظرف‌شوی", False))
        with self.assertRaises(ps.BusinessError):
            ps.save_role(req(self.owner), name="صندوقدار")                  # duplicate
        with self.assertRaises(ps.BusinessError):
            ps.save_role(req(self.mgr["fatemi"]), name="پیک")
        self.assertTrue(AuditLog.objects.filter(action="job_role.update", object_id=str(r.pk)).exists())
        self.login(self.owner)
        self.assertEqual(self.client.get("/owner/personnel/roles/").status_code, 200)
        self.login(self.mgr["fatemi"])
        self.assertNotEqual(self.client.get("/owner/personnel/roles/").status_code, 200)

    def test_role_on_the_employee_form_every_branch(self):
        for code in BRANCHES:
            e = ps.create_employee(req(self.mgr[code]), location=self.locs[code], data=data(role=self.kebab))
            self.assertEqual(e.role, self.kebab)
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/personnel/{e.pk}/edit/").content.decode()
            self.assertIn('name="role"', page)
            self.assertIn("صندوقدار", page)


class BonusPenaltyTests(T057Base):
    def test_bonus_adds_penalty_subtracts_every_branch_and_central(self):
        for loc in list(self.locs.values()) + [self.kitchen]:
            e = ps.create_employee(req(self.owner), location=loc, data=data(last=f"نمونه {loc.code}"))
            user = self.central if loc.kind == Location.Kind.KITCHEN else self.mgr[loc.code]
            base = ps.month_salary(e, *self.ym).remaining
            self.adj(user, e, "bonus", 2_000_000, "کار خوب")
            self.adj(user, e, "penalty", 700_000, "تأخیر")
            r = ps.month_salary(e, *self.ym)
            self.assertEqual((r.bonus, r.penalty), (2_000_000, 700_000))
            self.assertEqual(r.remaining, base + 2_000_000 - 700_000)
            # another salary month is not touched
            other = ps.shift_month(*self.ym, -1)
            self.assertEqual(ps.month_salary(e, *other).bonus, 0)

    def test_required_fields_and_void(self):
        e = self.emp("shahin")
        mgr = self.mgr["shahin"]
        for kw in ({"amount": None, "description": "x"}, {"amount": 0, "description": "x"},
                   {"amount": 1_000_000, "description": "  "}):
            with self.assertRaises(ps.BusinessError, msg=kw):
                self.adj(mgr, e, "bonus", **kw)
        with self.assertRaises(ps.BusinessError):
            ps.save_adjustment(req(mgr), employee=e, kind="penalty", day=self.d, salary_month=None, amount=1, description="x")
        with self.assertRaises(ps.BusinessError):
            self.adj(mgr, e, "gift", 1_000_000, "x")
        row = self.adj(mgr, e, "penalty", 1_000_000, "خرابی")
        base = ps.month_salary(e, *self.ym).remaining
        ps.void_adjustment(req(mgr), row=row)
        self.assertTrue(SalaryAdjustment.objects.get(pk=row.pk).is_void)              # kept, not deleted
        self.assertEqual(ps.month_salary(e, *self.ym).remaining, base + 1_000_000)
        self.assertEqual(AuditLog.objects.filter(object_type="SalaryAdjustment", object_id=str(row.pk)).count(), 2)

    def test_other_branch_404(self):
        e = self.emp("shahin")
        self.login(self.mgr["fatemi"])
        url = f"/branch/shahin/personnel/{e.pk}/adjustments/{self.ym[0]}/{self.ym[1]}/"
        self.assertEqual(self.client.get(url).status_code, 404)


class OvertimeTests(T057Base):
    def test_only_cashier_half_day_pay_of_that_month(self):
        e = self.emp("fatemi", role=self.cashier)
        other = self.emp("fatemi", last="دیگری", national_id="0012345679", role=self.kebab)
        with self.assertRaises(ps.BusinessError):
            self.adj(self.mgr["fatemi"], other, "overtime")
        with self.assertRaises(ps.BusinessError):
            self.adj(self.owner, self.emp("fatemi", last="سوم", national_id="0023456781"), "overtime")   # no role
        base = ps.month_salary(e, *self.ym)
        # a typed amount / another salary month are ignored: the amount is calculated, the month = the date's month
        row = self.adj(self.mgr["fatemi"], e, "overtime", amount=99, month=ps.shift_month(*self.ym, -3))
        self.assertIsNone(row.amount)
        self.assertEqual((row.salary_jyear, row.salary_jmonth), self.ym)
        self.adj(self.mgr["fatemi"], e, "overtime", day=self.today, description="شلوغی")
        with self.assertRaises(ps.BusinessError):                         # one half day per date
            self.adj(self.mgr["fatemi"], e, "overtime")
        r = ps.month_salary(e, *self.ym)
        daily = 30_000_000 // ps.month_days(*self.ym)                     # D-057: that month's real length
        self.assertEqual(r.daily, daily)
        self.assertEqual((r.overtime_halves, r.overtime_pay), (2, daily))  # 2 × half a day
        self.assertEqual(r.remaining, base.remaining + daily)
        self.assertEqual(ps.overtime_pay(1, daily), daily // 2)

    def test_page_offers_overtime_only_to_cashier_and_panel_rows(self):
        for code in BRANCHES:
            cash = self.emp(code, role=self.cashier)
            kebab = self.emp(code, last="کباب", national_id="0012345679", role=self.kebab)
            self.adj(self.owner, cash, "bonus", 1_000_000, "پاداش آزمون")
            self.adj(self.owner, cash, "penalty", 500_000, "جریمه آزمون")
            self.adj(self.owner, cash, "overtime")
            self.login(self.mgr[code])
            ym = f"{self.ym[0]}/{self.ym[1]}"
            page = self.client.get(f"/branch/{code}/personnel/{cash.pk}/adjustments/{ym}/").content.decode()
            self.assertIn('value="overtime"', page)
            self.assertNotIn('name="hours"', page)
            page = self.client.get(f"/branch/{code}/personnel/{kebab.pk}/adjustments/{ym}/").content.decode()
            self.assertNotIn('value="overtime"', page)
            # the person panel: bonus, penalty and overtime as rows
            page = self.client.get(f"/branch/{code}/personnel/{cash.pk}/?month={self.ym[0]}/{self.ym[1]:02d}").content.decode()
            for label in ("پاداش", "جریمه", "اضافه‌کاری", "۱ نیم‌روز"):
                self.assertIn(label, page)
            # POST through the page: overtime without amount
            r = self.client.post(f"/branch/{code}/personnel/{cash.pk}/adjustments/{ym}/",
                                 {"kind": "overtime", "day": ps.jalali.format_input(self.today), "description": ""})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(ps.month_salary(cash, *self.ym).overtime_halves, 2)


class NoTypedHalfDayTests(T057Base):
    def test_owner_editor_old_counts_is_a_list(self):
        e = self.emp("shahin")
        a = ps.Attendance.objects.create(employee=e, jyear=self.ym[0], jmonth=self.ym[1], off_days=1, leave_days=0,
                                         absence_days=0, created_by=self.owner)
        self.login(self.owner)
        page = self.client.get(f"/owner/record/attendance/{a.pk}/").content.decode()
        self.assertIn('<select name="off_days"', page)
        self.assertIn('<option value="0.5">۰٫۵</option>', page)
        self.assertIn('<option value="1.0" selected>', page)
