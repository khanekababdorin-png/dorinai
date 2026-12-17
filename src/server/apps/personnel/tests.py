"""T-011 (owner 1405/09/23): tab «پرسنل» for all three branches. Only invented test data (no real people)."""
import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.models import Expense, ExpenseReview, PaymentSource
from apps.branch.services import BusinessError, day_summary
from apps.branch.tests import PW
from apps.core import audit, jalali
from apps.core.models import AuditLog, Location
from apps.personnel import services as ps
from apps.personnel.models import Employee


def nid(nine: str) -> str:
    """A checksum-valid, invented national ID built from 9 digits."""
    s = sum(int(nine[i]) * (10 - i) for i in range(9)) % 11
    return nine + str(s if s < 2 else 11 - s)


def req(user):
    return type("R", (), {"user": user, "META": {}})()


def data(first="آزمون", last="نمونه", **over):
    d = {"first_name": first, "last_name": last, "national_id": nid("123456789"), "address": "نشانی آزمایشی",
         "relative_phone": "02100000000", "phone": "09000000001", "card_number": "1111222233334444",
         "sheba": "IR" + "0" * 20 + "5678", "hire_date": datetime.date(2026, 1, 1), "monthly_salary": 30_000_000}
    d.update(over)
    return d


def post_data(**over):
    d = data(**over)
    d["hire_date"] = jalali.format_input(d["hire_date"])
    d["monthly_salary"] = str(d["monthly_salary"])
    d.setdefault("nationality", "iranian")
    return d


class Base(TestCase):
    def setUp(self):
        self.locs = {c: Location.objects.get(code=c) for c in ("shahin", "shahrara", "fatemi")}
        self.owner = User.objects.create_user("t_owner", password=PW, role=Role.OWNER)
        self.mgr = {c: User.objects.create_user(f"t_{c}", password=PW, role=Role.BRANCH_MANAGER, location=l)
                    for c, l in self.locs.items()}
        self.central = User.objects.create_user("t_central", password=PW, role=Role.CENTRAL_MANAGER)
        self.today = timezone.localdate()

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW}).status_code, 302)

    def emp(self, code="fatemi", **over):
        return ps.create_employee(req(self.owner), location=self.locs[code], data=data(**over))


class ValidationTests(Base):
    def test_national_id_checksum(self):
        self.assertTrue(ps.valid_national_id(nid("123456789")))
        self.assertFalse(ps.valid_national_id("1234567890"))
        self.assertFalse(ps.valid_national_id("1111111111"))
        self.assertFalse(ps.valid_national_id("12345"))

    def test_every_field_required_and_formats_checked(self):
        # (Superseded 1405/09/26 (2026-12-17), T-049 / D-058: «ایرانی = every field required».) Now only the name and
        # the national ID are required; the other fields may be empty.
        for field in ("first_name", "last_name", "national_id"):
            with self.assertRaises(BusinessError, msg=field):
                ps.clean_employee_data(data(**{field: ""}))
        for field in ("address", "relative_phone", "phone", "card_number", "sheba", "hire_date", "monthly_salary"):
            ps.clean_employee_data(data(**{field: None if field in ("hire_date", "monthly_salary") else ""}))
        for k, v in (("national_id", "1234567890"), ("card_number", "111122223333444"), ("sheba", "IR123"),
                     ("phone", "9121234567"), ("relative_phone", "abc"), ("monthly_salary", 0),
                     ("hire_date", self.today + datetime.timedelta(days=1))):
            with self.assertRaises(BusinessError, msg=k) as cm:
                ps.clean_employee_data(data(**{k: v}))
            self.assertIn(k, cm.exception.fields)

    def test_persian_digits_and_sheba_without_ir_accepted(self):
        d = ps.clean_employee_data(data(card_number="۱۱۱۱-۲۲۲۲-۳۳۳۳-۴۴۴۴", sheba="0" * 20 + "5678",
                                        national_id=jalali.to_fa_digits(nid("123456789"))))
        self.assertEqual((d["card_number"], d["sheba"], d["national_id"]),
                         ("1111222233334444", "IR" + "0" * 20 + "5678", nid("123456789")))

    def test_form_refuses_missing_field(self):
        self.login(self.mgr["shahin"])
        d = post_data()
        d["last_name"] = ""                                  # T-049: the name is still required
        r = self.client.post("/branch/shahin/personnel/new/", d)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Employee.objects.exists())
        d = post_data(national_id="1234567890")
        self.assertEqual(self.client.post("/branch/shahin/personnel/new/", d).status_code, 200)
        self.assertFalse(Employee.objects.exists())

    def test_same_active_name_in_branch_refused(self):
        self.emp()
        with self.assertRaises(BusinessError):
            self.emp()
        self.emp("shahin")                                   # another branch: separate


class AccessAndMaskingTests(Base):
    def test_each_branch_manages_own_staff_only(self):
        for code in self.locs:
            self.login(self.mgr[code])
            r = self.client.post(f"/branch/{code}/personnel/new/", post_data(first=f"کارمند {code}"))
            self.assertEqual(r.status_code, 302, code)
            e = Employee.objects.get(location=self.locs[code])
            self.assertEqual(self.client.get(f"/branch/{code}/personnel/").status_code, 200)
            other = next(c for c in self.locs if c != code)
            self.assertEqual(self.client.get(f"/branch/{other}/personnel/").status_code, 404)
            self.assertEqual(self.client.get(f"/branch/{other}/personnel/new/").status_code, 404)
            # edit
            r = self.client.post(f"/branch/{code}/personnel/{e.pk}/edit/", post_data(first=f"کارمند {code}",
                                                                                   monthly_salary=40_000_000))
            self.assertEqual(r.status_code, 302)
            e.refresh_from_db()
            self.assertEqual(e.monthly_salary, 40_000_000)
        # an employee of another branch through my branch URL -> 404
        e_fatemi = Employee.objects.get(location=self.locs["fatemi"])
        self.login(self.mgr["shahin"])
        self.assertEqual(self.client.get(f"/branch/shahin/personnel/{e_fatemi.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/branch/fatemi/personnel/{e_fatemi.pk}/").status_code, 404)
        # owner sees every branch; central manager nothing
        self.login(self.owner)
        for code in self.locs:
            self.assertContains(self.client.get(f"/branch/{code}/personnel/"), f"کارمند {code}")
        self.login(self.central)
        for code in self.locs:
            self.assertEqual(self.client.get(f"/branch/{code}/personnel/").status_code, 404)
        for action in ("employee.create", "employee.update"):
            self.assertEqual(AuditLog.objects.filter(action=action).count(), 3)

    def test_masked_in_list_full_on_detail(self):
        e = self.emp()
        self.login(self.mgr["fatemi"])
        page = self.client.get("/branch/fatemi/personnel/").content.decode()
        self.assertNotIn("1111222233334444", page)
        self.assertNotIn(jalali.to_fa_digits("1111222233334444"), page)
        self.assertNotIn(e.national_id, page)
        # (Superseded 1405/09/26 (2026-12-17), T-047: the list shows only names — no masked numbers either.)
        for tail in ("4444", "5678", e.national_id[-4:]):
            self.assertNotIn(jalali.to_fa_digits(f"•••• {tail}"), page)
        detail = self.client.get(f"/branch/fatemi/personnel/{e.pk}/").content.decode()
        self.assertIn(jalali.to_fa_digits("1111222233334444"), detail)
        self.assertIn(e.sheba, detail)

    def test_tab_in_every_branch(self):
        self.login(self.mgr["shahrara"])
        self.assertContains(self.client.get("/branch/shahrara/"), "/branch/shahrara/personnel/")

    def test_deactivate_keeps_row_with_date_and_reason(self):
        e = self.emp()
        self.login(self.mgr["fatemi"])
        r = self.client.post(f"/branch/fatemi/personnel/{e.pk}/deactivate/",
                             {"day": jalali.format_input(self.today), "reason": ""})
        self.assertEqual(r.status_code, 200)                 # reason required
        r = self.client.post(f"/branch/fatemi/personnel/{e.pk}/deactivate/",
                             {"day": jalali.format_input(self.today), "reason": "پایان همکاری"})
        self.assertEqual(r.status_code, 302)
        e.refresh_from_db()
        self.assertEqual((e.is_active, e.deactivated_on, e.deactivation_reason), (False, self.today, "پایان همکاری"))
        self.assertTrue(AuditLog.objects.filter(action="employee.deactivate").exists())
        self.assertEqual(Employee.objects.count(), 1)


class ExpenseLinkTests(Base):
    def setUp(self):
        super().setUp()
        self.e = self.emp(first="رضا", last="آزمایشی")
        self.cash = PaymentSource.objects.get(location=self.locs["fatemi"], code="cash")

    def suggest(self, code, q):
        return self.client.get(f"/branch/{code}/suggest/expense.description/", {"q": q}).json()["suggestions"]

    def post_expense(self, description, amount="500,000"):
        return self.client.post("/branch/fatemi/expenses/new/", {
            "expense_date": jalali.format_input(self.today), "expense_time": "10:00", "amount": amount,
            "description": description, "payment_source": self.cash.pk, "source_note": "",
            "confirm_duplicate": "1"})        # T-036: same amount on purpose; the duplicate warning is tested elsewhere

    def test_suggestions_only_in_own_branch_and_only_active(self):
        self.login(self.mgr["fatemi"])
        self.assertIn("مساعده رضا آزمایشی", self.suggest("fatemi", "مساعده"))
        self.assertIn("تسویه حقوق رضا آزمایشی", self.suggest("fatemi", "رضا"))
        self.post_expense("مساعده رضا آزمایشی")
        self.login(self.mgr["shahin"])
        self.assertEqual([s for s in self.suggest("shahin", "رضا")], [])   # never shared to another branch
        ps.deactivate_employee(req(self.owner), employee=self.e, day=self.today, reason="آزمون")
        self.login(self.mgr["fatemi"])
        self.assertNotIn("مساعده رضا آزمایشی", self.suggest("fatemi", "مساعده"))

    def test_expense_linked_with_normal_source_and_review(self):
        self.e.periods.update(start_date=ps.month_bounds(*ps.month_of(self.today))[0])   # T-042: no open last month
        self.login(self.mgr["fatemi"])
        self.assertEqual(self.post_expense("مساعده رضا آزمايشي").status_code, 302)   # Arabic ی/ي still matches
        x = Expense.objects.get()
        self.assertEqual((x.employee, x.employee_kind), (self.e, Expense.EmployeeKind.ADVANCE))
        self.assertEqual(x.review.status, ExpenseReview.Status.PENDING)             # same owner review
        self.assertEqual(day_summary(self.locs["fatemi"], self.today).expenses, 500_000)
        # edit: the link follows the description
        r = self.client.post(f"/branch/fatemi/expenses/{x.pk}/edit/", {
            "expense_date": jalali.format_input(self.today), "expense_time": "10:00", "amount": "500,000",
            "description": "تسویه حقوق رضا آزمایشی", "payment_source": self.cash.pk, "source_note": ""})
        self.assertEqual(r.status_code, 302)
        x.refresh_from_db()
        self.assertEqual(x.employee_kind, Expense.EmployeeKind.SETTLEMENT)
        self.client.post(f"/branch/fatemi/expenses/{x.pk}/edit/", {
            "expense_date": jalali.format_input(self.today), "expense_time": "10:00", "amount": "500,000",
            "description": "نان", "payment_source": self.cash.pk, "source_note": ""})
        x.refresh_from_db()
        self.assertIsNone(x.employee)
        # another branch's employee name never links
        other = self.emp("shahin", first="سارا", last="آزمایشی")
        self.post_expense("مساعده سارا آزمایشی")
        self.assertIsNone(Expense.objects.get(description="مساعده سارا آزمایشی").employee)
        self.assertEqual(other.expenses.count(), 0)


class SalaryTests(Base):
    """Month 1405/07 (Mehr, 30 days). Salary 30,000,000 -> daily 1,000,000.
    (Superseded 1405/09/26 (2026-12-17), T-048 / D-057: was Shahrivar with ÷30; real month lengths now — a 31-day month
    has daily = salary ÷ 31, tested in tests_t048.py.)"""
    JY, JM = 1405, 7

    def setUp(self):
        super().setUp()
        self.start, self.end = ps.month_bounds(self.JY, self.JM)
        self.cash = PaymentSource.objects.get(location=self.locs["fatemi"], code="cash")

    def expense(self, e, kind, amount, day=None, void=False):
        return Expense.objects.create(location=e.location, expense_date=day or self.start, expense_time="10:00",
                                      amount=amount, description="x", payment_source=self.cash, created_by=self.owner,
                                      employee=e, employee_kind=kind, is_void=void)

    def att(self, e, off=2, leave=0, absence=0):
        return ps.save_attendance(req(self.owner), employee=e, jy=self.JY, jm=self.JM, off_days=off, leave_days=leave,
                                  absence_days=absence)

    def test_full_month_formula(self):
        e = self.emp(hire_date=self.start - datetime.timedelta(days=100))
        self.expense(e, "advance", 3_000_000)
        self.expense(e, "advance", 9_999, void=True)                       # void: not counted
        self.expense(e, "settlement", 10_000_000)
        self.expense(e, "advance", 7, day=self.end + datetime.timedelta(days=1))   # next month
        r = ps.month_salary(e, self.JY, self.JM)
        # T-042 (D-051): no attendance = full month without leave / absence: 30M + 2 unused leave days − 3M advances
        self.assertEqual(r.payable, 29_000_000)
        self.assertTrue(r.notes)
        self.att(e, off=2, leave=0, absence=1)
        r = ps.month_salary(e, self.JY, self.JM)
        self.assertEqual(r.daily, 1_000_000)
        # 30,000,000 + 2 × 1,000,000 − 1 × 1,000,000 − 3,000,000
        self.assertEqual((r.base, r.leave_bonus, r.absence_deduction, r.advances, r.payable),
                         (30_000_000, 2_000_000, 1_000_000, 3_000_000, 28_000_000))
        self.assertEqual((r.settlements, r.remaining), (10_000_000, 18_000_000))
        self.assertEqual(r.warnings, [])

    def test_leave_used_above_allowance_gives_no_negative_bonus_and_off_warning(self):
        e = self.emp(hire_date=self.start - datetime.timedelta(days=100))
        self.att(e, off=3, leave=4, absence=0)
        r = ps.month_salary(e, self.JY, self.JM)
        # T-042 (D-051): no leave cap — 2 days above the allowance are deducted; off never changes the pay
        self.assertEqual((r.leave_bonus, r.leave_deduction, r.payable), (0, 2_000_000, 28_000_000))
        self.assertEqual(len(r.warnings), 1)                                # off above allowance: warning only
        self.att(e, off=2, leave=1, absence=0)
        self.assertEqual(ps.month_salary(e, self.JY, self.JM).payable, 31_000_000)

    def test_daily_rounded_down(self):
        e = self.emp(hire_date=self.start - datetime.timedelta(days=100), monthly_salary=100_000_005)
        self.assertEqual(ps.month_salary(e, self.JY, self.JM).daily, 3_333_333)

    def test_partial_first_month_pro_rated(self):
        hire = self.start + datetime.timedelta(days=20)                    # 21 Mehr -> days 21..30 = 10
        e = self.emp(hire_date=hire)
        self.att(e, off=0, leave=2, absence=0)
        r = ps.month_salary(e, self.JY, self.JM)
        # T-042 (D-051): allowance 0 in a 10-day month -> 2 leave days deducted
        self.assertEqual((r.partial, r.worked_days, r.base, r.payable), (True, 10, 10_000_000, 8_000_000))
        prev = ps.shift_month(self.JY, self.JM, -1)
        self.assertTrue(ps.month_salary(e, *prev).before_hire)
        with self.assertRaises(BusinessError):
            ps.save_attendance(req(self.owner), employee=e, jy=prev[0], jm=prev[1], off_days=2, leave_days=0,
                               absence_days=0)

    def test_attendance_window_for_manager(self):
        e = self.emp(hire_date=self.start - datetime.timedelta(days=400))
        mgr = req(self.mgr["fatemi"])
        jy, jm = ps.month_of(self.today)
        ps.save_attendance(mgr, employee=e, jy=jy, jm=jm, off_days=2, leave_days=0, absence_days=0)
        old = ps.shift_month(jy, jm, -3)
        with self.assertRaises(BusinessError):
            ps.save_attendance(mgr, employee=e, jy=old[0], jm=old[1], off_days=2, leave_days=0, absence_days=0)
        nxt = ps.shift_month(jy, jm, 1)
        with self.assertRaises(BusinessError):
            ps.save_attendance(mgr, employee=e, jy=nxt[0], jm=nxt[1], off_days=2, leave_days=0, absence_days=0)
        with self.assertRaises(BusinessError):                             # more days than the month has
            ps.save_attendance(mgr, employee=e, jy=jy, jm=jm, off_days=20, leave_days=10, absence_days=10)
        ps.save_attendance(req(self.owner), employee=e, jy=old[0], jm=old[1], off_days=2, leave_days=0, absence_days=0)
        self.assertTrue(AuditLog.objects.filter(action="attendance.create").exists())
        # page: manager edits current month via the form
        self.login(self.mgr["fatemi"])
        # (Superseded 1405/09/26 (2026-12-17), T-051 / D-061: off / leave are entered per date; the monthly form keeps
        # only absence + note and leaves the month's off / leave counts unchanged.)
        r = self.client.post(f"/branch/fatemi/personnel/{e.pk}/attendance/{jy}/{jm}/",
                             {"off_days": "۵", "leave_days": "1", "absence_days": "۱", "note": ""})   # Persian digits ok
        self.assertEqual(r.status_code, 302)
        a = e.attendance.get(jyear=jy, jmonth=jm)
        self.assertEqual((a.off_days, a.leave_days, a.absence_days), (2, 0, 1))
        self.assertEqual(self.client.get(f"/branch/fatemi/personnel/{e.pk}/").status_code, 200)
