"""T-057 (owner, D-068 / D-069): «پاداش» / «جریمه» (amount + required description + date + salary month; bonus adds to,
penalty subtracts from the salary remaining), job role from an editable list, «اضافه‌کاری» only for «صندوقدار» = one
«نیم‌روز» per date with NO typed amount (half a day's pay of that Jalali month), rows in the person panel, and no typed
half day anywhere. All three branches + central. Invented data only."""
from datetime import timedelta

from apps.core.models import AuditLog, Location
from apps.personnel import services as ps
from apps.personnel.models import SalaryAdjustment
from .tests import Base, data, req

BRANCHES = ("shahin", "shahrara", "fatemi")


class T057Base(Base):
    def setUp(self):
        super().setUp()
        self.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)
        # (Superseded 1405/09/27, T-058 / D-070: roles are free text, no JobRole list.)
        self.cashier = "صندوقدار"
        self.kebab = "کباب‌زن"
        # the current month (inside the managers' edit window); a past day of it, never before the 1st
        self.ym = ps.month_of(self.today)
        start = ps.month_bounds(*self.ym)[0]
        self.d = max(start, self.today - timedelta(days=3))
        # T-071 note: a SECOND day of the same month, different from self.d. On the 1st of a month there is no earlier
        # day, so it is tomorrow — recorded by the owner (future = owner only, D-050). The tests failed on 1405/10/01.
        self.d2 = self.today if self.d != self.today else self.today + timedelta(days=1)
        self.d2_owner = self.d2 > self.today

    def adj(self, user, e, kind, amount=None, description="", day=None, month=None):
        return ps.save_adjustment(req(user), employee=e, kind=kind, day=day or self.d, salary_month=month or self.ym,
                                  amount=amount, description=description)


# (Superseded 1405/09/27, T-058 / D-070: RolesTests of the owner's role list removed — see tests_t058.py.)


class BonusPenaltyTests(T057Base):
    def test_bonus_adds_penalty_subtracts_every_branch_and_central(self):
        for loc in list(self.locs.values()) + [self.kitchen]:
            e = ps.create_employee(req(self.owner), location=loc, data=data(last=f"نمونه {loc.code}"))
            user = self.central if loc.kind == Location.Kind.KITCHEN else self.mgr[loc.code]
            base = ps.month_salary(e, *self.ym).remaining
            b = self.adj(user, e, "bonus", 2_000_000, "کار خوب")
            # (T-073 / D-092: a manager's bonus counts only after the owner approves it — see tests_t073.py)
            ps.decide_bonus(req(self.owner), row=b, approve=True)
            self.adj(user, e, "penalty", 700_000, "تأخیر")
            r = ps.month_salary(e, *self.ym)
            self.assertEqual((r.bonus, r.penalty), (2_000_000, 700_000))
            self.assertEqual(r.remaining - r.rounding, base + 2_000_000 - 700_000)    # T-107a (D-126): rounded from Dey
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
        self.adj(self.owner if self.d2_owner else self.mgr["fatemi"], e, "overtime", day=self.d2, description="شلوغی")
        with self.assertRaises(ps.BusinessError):                         # one half day per date
            self.adj(self.mgr["fatemi"], e, "overtime")
        r = ps.month_salary(e, *self.ym)
        daily = 30_000_000 // ps.month_days(*self.ym)                     # D-057: that month's real length
        self.assertEqual(r.daily, daily)
        # T-074 (D-093): from 1405/10/01 each cashier overtime = one FULL day (2 half units); before = half a day
        u = 2 if self.d >= ps.CASHIER_FULL_DAY_FROM else 1
        self.assertEqual((r.overtime_halves, r.overtime_pay), (2 * u, ps.overtime_pay(2 * u, daily)))
        self.assertEqual(r.remaining, base.remaining + ps.overtime_pay(2 * u, daily))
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
            one = "۱ روز" if self.d >= ps.CASHIER_FULL_DAY_FROM else "۰٫۵ روز"      # T-074 (D-093)
            for label in ("پاداش", "جریمه", "اضافه‌کاری", one):
                self.assertIn(label, page)
            # POST through the page: overtime without amount
            if self.d2_owner:
                self.login(self.owner)
            r = self.client.post(f"/branch/{code}/personnel/{cash.pk}/adjustments/{ym}/",
                                 {"kind": "overtime", "day": ps.jalali.format_input(self.d2), "description": ""})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(ps.month_salary(cash, *self.ym).overtime_halves,
                             4 if self.d >= ps.CASHIER_FULL_DAY_FROM else 2)       # T-074 (D-093): full days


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
