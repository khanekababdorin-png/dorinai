"""T-106 (owner, D-124): a salary changed on any day of a Jalali month counts from the 1st of that month and for later
months; earlier months never change. Salary history (SalaryRate), THE ONE reader salary_for, THE ONE writer set_salary,
the data migration (changes no figure), and the owner's «اصلاح حقوق ماه‌های قبل». Three branches + central kitchen,
person form and ✎. Invented data only (no real names or salaries)."""
import ast
import importlib
import pathlib
from datetime import date, datetime, time, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.apps import apps as django_apps
from django.conf import settings
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.models import Expense, PaymentSource
from apps.branch.tests import PW
from apps.core import audit, jalali
from apps.core.models import Location
from apps.personnel import salary_fix
from apps.personnel import services as ps
from apps.personnel.models import Employee, SalaryRate, SalaryReview
from .tests import Base, data, nid, post_data, req

TEHRAN = ZoneInfo("Asia/Tehran")
A, B, C = 30_000_000, 36_000_000, 42_000_000


def jd(y, m, d):
    return date(*jalali.jalali_to_gregorian(y, m, d))


def at(day, hh=12, mm=0):
    """An aware moment in Tehran (mock of timezone.now)."""
    return datetime.combine(day, time(hh, mm), tzinfo=TEHRAN)


def frozen(moment):
    return mock.patch("django.utils.timezone.now", return_value=moment)


def figs(e, months, today=None):
    """Every figure of each month, the person's balance and last month's open state (for «identical» checks)."""
    e = Employee.objects.get(pk=e.pk)
    out = []
    for m in months:
        r = ps.month_salary(e, *m, today=today)
        out.append((m, r.salary, r.daily, r.base, r.worked_days, r.leave_bonus, r.leave_deduction, r.absence_deduction,
                    r.overtime_pay, r.bonus, r.penalty, r.advances, r.settlements, r.payable, r.remaining, r.settled,
                    r.full_paid, tuple(r.warnings), r.inside_opening, ps.describe(r)))
    return out, ps.employee_balance(e, today=today).amount


def rates_of(e):
    """(from_month, amount) with «از ابتدا» (empty) first — said explicitly: PostgreSQL sorts NULL last, SQLite first."""
    return (SalaryRate.objects.filter(employee=e).order_by(F("from_month").asc(nulls_first=True), "pk")
            .values_list("from_month", "amount"))


class T106Base(Base):
    def setUp(self):
        super().setUp()
        self.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)
        self.partner = User.objects.create_user("t_partner106", password=PW, role=Role.PARTNER)
        self.cur = ps.month_of(self.today)
        self.n = 0

    def person(self, loc, user=None, **over):
        self.n += 1
        over.setdefault("national_id", nid(f"7{self.n:02d}456789"[:9]))
        over.setdefault("first", f"نفر{self.n}")
        return ps.create_employee(req(user or self.owner), location=loc, data=data(**over))

    def edit(self, e, user=None, **over):
        e = Employee.objects.get(pk=e.pk)
        d = data(first=e.first_name, last=e.last_name, national_id=e.national_id, hire_date=e.hire_date,
                 hire_half=e.hire_half, monthly_salary=e.monthly_salary)
        d.update(over)
        return ps.update_employee(req(user or self.owner), employee=e, data=d)

    def payer(self, e):
        return self.locs["fatemi"] if e.is_central else e.location

    def pay(self, e, kind, day, amount=None, month=None):
        loc = self.payer(e)
        return ps.record_staff_payment(req(self.owner), location=loc, employee=e, kind=kind, day=day, amount=amount,
                                       source=PaymentSource.objects.get(location=loc, code="cash"), salary_month=month)

    def pencil(self, e, user=None, **over):
        """The ✎ editor's save (owner.record_edit.save_edit) with every editable field as stored, plus `over`."""
        from django.forms.models import model_to_dict
        from apps.owner import record_edit as re_
        e = Employee.objects.get(pk=e.pk)
        d = {k: v for k, v in model_to_dict(e, fields=re_.editable_fields(Employee)).items()}
        d.update(over)
        d = {k: ("" if v is None else (v.isoformat() if hasattr(v, "isoformat") else v)) for k, v in d.items()}
        form = re_.form_class(Employee)(d, instance=e)
        self.assertTrue(form.is_valid(), form.errors)
        return re_.save_edit(req(user or self.owner), e, form)

    def locations(self):
        return list(self.locs.values()) + [self.kitchen]

    def m(self, k):
        return ps.shift_month(*self.cur, k)

    def first(self, k):
        return ps.month_bounds(*self.m(k))[0]


class ReaderWriterTests(T106Base):
    def test_change_on_first_middle_last_day_counts_from_the_first(self):
        for i, day in enumerate((jd(1405, 7, 1), jd(1405, 7, 15), jd(1405, 7, 30))):
            loc = self.locations()[i % 4]
            with frozen(at(jd(1405, 1, 1))):
                e = self.person(loc, hire_date=jd(1405, 1, 1), monthly_salary=A)
            with frozen(at(day)):
                self.edit(e, monthly_salary=B)
            e.refresh_from_db()
            self.assertEqual(ps.salary_for(e, 1405, 6), A)                  # Shahrivar unchanged
            self.assertEqual(ps.salary_for(e, 1405, 7), B)                  # from 1 Mehr
            self.assertEqual(ps.salary_for(e, 1405, 9), B)
            self.assertEqual(e.monthly_salary, B)                           # the copy = latest row
            self.assertEqual(list(rates_of(e)),
                             [(None, A), (jd(1405, 7, 1), B)])

    def test_midnight_in_tehran_and_esfand_to_farvardin(self):
        cases = [(at(jd(1405, 6, 31), 23, 59), jd(1405, 6, 1)), (at(jd(1405, 7, 1), 0, 1), jd(1405, 7, 1)),
                 (at(jd(1404, 12, 29), 23, 59), jd(1404, 12, 1)), (at(jd(1405, 1, 1), 0, 1), jd(1405, 1, 1))]
        for moment, key in cases:
            with frozen(at(jd(1404, 1, 1))):
                e = self.person(self.locs["shahin"], hire_date=jd(1404, 1, 1), monthly_salary=A)
            with frozen(moment.astimezone(ZoneInfo("UTC"))):              # the server clock is UTC; Tehran decides
                self.edit(e, monthly_salary=B)
            self.assertTrue(SalaryRate.objects.filter(employee=e, from_month=key, amount=B).exists(), moment)
            before = ps.shift_month(*ps.month_of(key), -1)
            self.assertEqual(ps.salary_for(Employee.objects.get(pk=e.pk), *before), A)

    def test_two_changes_same_month_two_months_lower_back_cleared(self):
        with frozen(at(jd(1405, 1, 1))):
            e = self.person(self.locs["shahrara"], hire_date=jd(1405, 1, 1), monthly_salary=A)
        with frozen(at(jd(1405, 7, 5))):
            self.edit(e, monthly_salary=B)
        with frozen(at(jd(1405, 7, 20))):
            self.edit(e, monthly_salary=C)                                  # the last one of the month wins
        self.assertEqual(SalaryRate.objects.filter(employee=e, from_month=jd(1405, 7, 1)).count(), 1)
        self.assertEqual((ps.salary_for(e, 1405, 6), ps.salary_for(e, 1405, 7)), (A, C))
        with frozen(at(jd(1405, 8, 3))):
            self.edit(e, monthly_salary=A - 1_000_000)                      # lower, another month
        with frozen(at(jd(1405, 9, 3))):
            self.edit(e, monthly_salary=C)                                  # back to an older amount
        self.assertEqual([ps.salary_for(e, 1405, m) for m in (6, 7, 8, 9)], [A, C, A - 1_000_000, C])
        with frozen(at(jd(1405, 10, 2))):
            self.edit(e, monthly_salary=None)                               # cleared from Dey on
        e.refresh_from_db()
        self.assertIsNone(e.monthly_salary)
        r = ps.month_salary(e, 1405, 10)
        self.assertIsNone(r.payable)
        self.assertIn(ps.SALARY_LABEL, r.pay_missing)
        self.assertEqual(ps.month_salary(e, 1405, 9).salary, C)             # earlier months stay calculated
        with frozen(at(jd(1405, 10, 20))):
            self.edit(e, monthly_salary=B)                                  # entered again, same month
        self.assertEqual(ps.salary_for(e, 1405, 10), B)
        with frozen(at(jd(1405, 11, 2))):
            self.edit(e, monthly_salary=None)
        with frozen(at(jd(1405, 12, 2))):
            self.edit(e, monthly_salary=A)                                  # entered again a month later
        self.assertIsNone(ps.salary_for(e, 1405, 11))
        self.assertEqual(ps.salary_for(e, 1405, 12), A)

    def test_copy_without_history_cleared_then_entered_again(self):
        from apps.core.models import AuditLog
        e = self.person(self.locs["shahin"], hire_date=self.first(-2), monthly_salary=None)
        Employee.objects.filter(pk=e.pk).update(monthly_salary=A)              # a stored copy with no history row
        self.edit(e, monthly_salary=None)
        self.assertEqual(list(rates_of(e)),
                         [(self.first(0), None)])
        self.assertEqual(AuditLog.objects.filter(action="employee.salary").count(), 1)
        self.edit(e, monthly_salary=B)                                         # counts from this month at once
        e = Employee.objects.get(pk=e.pk)
        self.assertEqual((e.monthly_salary, ps.salary_for(e, *self.cur), ps.salary_for(e, *self.m(-1))), (B, B, None))

    def test_saving_other_fields_writes_nothing(self):
        e = self.person(self.locs["fatemi"], hire_date=self.first(-3), monthly_salary=A)
        n = SalaryRate.objects.count()
        self.edit(e, address="نشانی دیگر")
        self.assertEqual(SalaryRate.objects.count(), n)
        self.assertFalse(SalaryRate.objects.filter(employee=e, from_month__isnull=False).exists())

    def test_hire_mid_month_and_hire_date_moves(self):
        with frozen(at(jd(1405, 7, 10))):
            e = self.person(self.kitchen, user=self.central, hire_date=jd(1405, 7, 10), monthly_salary=A)
        with frozen(at(jd(1405, 7, 20))):
            self.edit(e, monthly_salary=B)                                  # «از ابتدا» is never changed
        self.assertEqual(SalaryRate.objects.get(employee=e, from_month__isnull=True).amount, A)
        with frozen(at(jd(1405, 9, 1))):
            r = ps.month_salary(e, 1405, 7)
            self.assertEqual((r.salary, r.partial), (B, True))
            self.edit(e, hire_date=jd(1405, 6, 20))                         # moved earlier
            self.assertEqual(ps.month_salary(e, 1405, 6).salary, A)
            self.edit(e, hire_date=jd(1405, 7, 25))                         # moved later
            self.assertTrue(ps.month_salary(e, 1405, 6).out_of_period)
            self.assertEqual(ps.month_salary(e, 1405, 7).salary, B)
            self.edit(e, hire_date=jd(1405, 9, 15))                         # into the future (owner)
            self.assertEqual(ps.month_salary(e, 1405, 9).salary, B)
            self.assertTrue(ps.month_salary(e, 1405, 8).out_of_period)

    def test_first_salary_months_after_hiring_and_no_hire_date(self):
        with frozen(at(jd(1405, 3, 1))):
            e = self.person(self.locs["shahin"], hire_date=jd(1405, 3, 1), monthly_salary=None)
        self.assertIsNone(ps.month_salary(e, 1405, 4).payable)
        with frozen(at(jd(1405, 7, 12))):
            self.edit(e, user=self.mgr["shahin"], monthly_salary=A)        # first entry, by the manager (D-093)
        self.assertEqual(list(rates_of(e)), [(None, A)])
        self.assertEqual(ps.month_salary(e, 1405, 3).salary, A)            # months that were «ناقص» are calculated
        n = self.person(self.locs["fatemi"], hire_date=None, monthly_salary=A)
        r = ps.month_salary(n, *self.cur)
        self.assertEqual((r.salary, r.pay_missing), (A, ["تاریخ شروع به کار"]))

    def test_left_before_change_and_came_back(self):
        e = self.person(self.locs["shahrara"], hire_date=self.first(-4), monthly_salary=A)
        last = self.first(-1) - timedelta(days=3)                          # left in month −2
        fs = ps.resign_employee(req(self.owner), employee=e, last_day=last)
        before = (fs.total, fs.remaining, fs.earlier_negative)
        self.edit(e, monthly_salary=B)
        e = Employee.objects.get(pk=e.pk)
        fs2 = ps.final_settlement(e, ps.departed_period(e))
        self.assertEqual((fs2.total, fs2.remaining, fs2.earlier_negative), before)
        self.assertEqual(ps.employment_status(e)[0], ps.Status.LEFT_UNSETTLED)
        ps.reactivate_employee(req(self.owner), employee=e, start_date=self.first(0))
        self.assertEqual(ps.month_salary(Employee.objects.get(pk=e.pk), *self.cur).salary, B)
        self.assertEqual(ps.month_salary(Employee.objects.get(pk=e.pk), *self.m(-3)).salary, A)


class EarlierMonthsIdenticalTests(T106Base):
    def scenario(self, loc, cashier=False):
        e = self.person(loc, hire_date=self.first(-5), monthly_salary=A,
                        role=ps.CASHIER_ROLE if cashier else "کباب‌زن")
        # −5 unpaid; −4 partly paid; −3 paid exactly with «تسویه حقوق»; −2 closed with «تسویه حقوق کامل»;
        # −1 bonus / penalty / leave / half day / absence (/ overtime), an advance, unpaid
        self.pay(e, "settlement", self.first(-3) + timedelta(days=4), 10_000_000, self.m(-4))
        rem = ps.month_salary(e, *self.m(-3)).remaining
        self.pay(e, "settlement", self.first(-2) + timedelta(days=4), rem, self.m(-3))
        self.pay(e, "settlement_full", self.first(-1) + timedelta(days=4), None, self.m(-2))
        d = self.first(-1)
        ps.save_attendance_day(req(self.owner), employee=e, day=d + timedelta(days=1), kind="leave")
        ps.save_attendance_day(req(self.owner), employee=e, day=d + timedelta(days=5), kind="off", is_half=True)
        ps.save_attendance_day(req(self.owner), employee=e, day=d + timedelta(days=9), kind="absence")
        ps.save_attendance_day(req(self.owner), employee=e, day=d + timedelta(days=12), kind="leave")
        ps.save_attendance_day(req(self.owner), employee=e, day=d + timedelta(days=15), kind="leave")
        ps.save_adjustment(req(self.owner), employee=e, kind="bonus", day=d + timedelta(days=2), salary_month=self.m(-1),
                           amount=2_000_000, description="کار خوب")
        ps.save_adjustment(req(self.owner), employee=e, kind="penalty", day=d + timedelta(days=3),
                           salary_month=self.m(-1), amount=500_000, description="تأخیر")
        if cashier:
            ps.save_adjustment(req(self.owner), employee=e, kind="overtime", day=d + timedelta(days=4))
        return e

    def test_every_state_unchanged_three_branches_and_central_form_and_pencil(self):
        months = [self.m(k) for k in range(-5, 0)]
        for i, loc in enumerate(self.locations()):
            e = self.scenario(loc, cashier=(i == 1))
            self.assertTrue(ps.month_salary(e, *self.m(-2)).settled)
            self.assertTrue(ps.month_salary(e, *self.m(-3)).settled)
            before = figs(e, months)
            if i % 2 == 0:
                self.edit(e, monthly_salary=B)                                         # person form
            else:
                self.pencil(e, monthly_salary=B)                                       # ✎ editor
            self.assertEqual(figs(e, months), before, loc.code)
            self.assertEqual(ps.month_salary(Employee.objects.get(pk=e.pk), *self.cur).salary, B)
            self.assertEqual(Employee.objects.get(pk=e.pk).monthly_salary, B)

    def test_inside_opening_unchanged(self):
        e = self.person(self.locs["fatemi"], hire_date=self.first(-5), monthly_salary=A)
        ps.set_opening(req(self.owner), employee=e, direction="we_owe", amount=5_000_000, start_date=self.first(-2),
                       note="شروع آزمایشی")
        months = [self.m(k) for k in range(-5, 0)]
        before = figs(e, months)
        self.edit(e, monthly_salary=C)
        self.assertEqual(figs(e, months), before)

    def test_advance_after_raise_stays_advance(self):
        for loc in self.locations():
            e = self.person(loc, hire_date=self.first(-2), monthly_salary=A)
            rem = ps.month_salary(e, *self.m(-1)).remaining
            self.pay(e, "settlement", self.today, rem, self.m(-1))             # last month paid EXACTLY (not «کامل»)
            self.assertTrue(ps.month_salary(e, *self.m(-1)).settled)
            self.edit(e, monthly_salary=B)
            parts, _ = self.pay(e, "advance", self.today, 3_000_000)
            self.assertEqual([x.employee_kind for x in parts], [Expense.EmployeeKind.ADVANCE], loc.code)
            self.assertIsNone(ps.open_previous_month(Employee.objects.get(pk=e.pk), self.today))


class AccessTests(T106Base):
    def test_non_owner_cannot_change_any_path(self):
        e = self.person(self.locs["shahin"], hire_date=self.first(-2), monthly_salary=A)
        for user in (self.mgr["shahin"], self.partner):
            with self.assertRaises(ps.BusinessError):
                self.edit(e, user=user, monthly_salary=B)
            with self.assertRaises(ps.BusinessError):
                ps.set_salary(req(user), employee=e, amount=B)
        self.login(self.mgr["shahin"])
        self.client.post(f"/branch/shahin/personnel/{e.pk}/edit/",
                         post_data(first=e.first_name, national_id=e.national_id, monthly_salary=str(B)))
        self.client.post(reverse("record_edit", args=["employee", e.pk]), {"save": "1", "monthly_salary": str(B)})
        e.refresh_from_db()
        self.assertEqual(e.monthly_salary, A)
        self.assertEqual(SalaryRate.objects.filter(employee=e).count(), 1)

    def test_correction_page_owner_only(self):
        e = self.person(self.locs["fatemi"], hire_date=self.first(-2), monthly_salary=A)
        for user, codes in ((self.mgr["fatemi"], (403, 404)), (self.partner, (403, 404)), (self.central, (404,))):
            self.login(user)
            for url in (reverse("owner:salary_fix"), reverse("owner:salary_fix_person", args=[e.pk])):
                self.assertIn(self.client.get(url).status_code, codes)
                self.assertIn(self.client.post(url, {"action": "confirm", "choice": "apply"}).status_code, codes)
        self.assertEqual(SalaryRate.objects.filter(employee=e).count(), 1)


class OldWrongMonthsTests(T106Base):
    """People changed BEFORE T-106: the log holds the old salary; the data migration made «از ابتدا» = today's amount."""

    def legacy(self, loc, change_months_ago=1, action="employee.update", new=B):
        with frozen(at(self.first(-4))):
            e = self.person(loc, hire_date=self.first(-4), monthly_salary=A)
        self.legacy_change(e, change_months_ago, action, new)
        return Employee.objects.get(pk=e.pk)

    def legacy_change(self, e, months_ago, action, new):
        """What a salary change did before T-106: one number overwritten + the log row; the migration then put the
        stored amount into «از ابتدا»."""
        e = Employee.objects.get(pk=e.pk)
        with frozen(at(self.first(-months_ago) + timedelta(days=9))):
            before = e.snapshot()                                             # holds the old amount
            Employee.objects.filter(pk=e.pk).update(monthly_salary=new)
            SalaryRate.objects.filter(employee=e, from_month__isnull=True).update(amount=new, source="migration")
            e.refresh_from_db()
            audit.log(req(self.owner), action, obj=e, location=e.location, before=before, after=e.snapshot())

    def page(self, e, post=None):
        self.login(self.owner)
        url = reverse("owner:salary_fix_person", args=[e.pk])
        return self.client.post(url, post) if post is not None else self.client.get(url)

    def form_post(self, resp, **over):
        post = {f"amount_{r.name}": "" if r.amount is None else str(r.amount) for r in resp.context["rows"]}
        post.update(choice="apply", action="preview")
        post.update(over)
        return post

    def test_listed_preview_confirm_and_second_confirm_does_nothing(self):
        for loc in self.locations():
            e = self.legacy(loc)
            self.assertEqual([d[0] for d in salary_fix.differences(e)], [self.m(-4), self.m(-3), self.m(-2)])
            self.assertIn(e.pk, [x.pk for x, _ in salary_fix.waiting()])
            rows_before = list(rates_of(e))
            r = self.page(e)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(len(r.context["months"]), 3)                     # the preview of the prefilled amounts
            p = self.page(e, self.form_post(r))
            self.assertEqual(p.context["stage"], "preview")
            self.assertEqual(list(rates_of(e)),
                             rows_before)                                      # nothing changes before confirming
            post = self.form_post(r, action="confirm", token=p.context["token"])
            self.assertEqual(self.page(e, post).status_code, 302)
            e = Employee.objects.get(pk=e.pk)
            self.assertEqual([ps.salary_for(e, *self.m(k)) for k in (-4, -3, -2, -1, 0)], [A, A, A, B, B])
            self.assertEqual(e.monthly_salary, B)
            self.assertEqual(salary_fix.differences(e), [])
            self.assertNotIn(e.pk, [x.pk for x, _ in salary_fix.waiting()])
            n = SalaryRate.objects.count(), SalaryReview.objects.count()
            again = self.page(e, post)                                         # the same confirmation again
            self.assertEqual(again.status_code, 200)
            self.assertEqual((SalaryRate.objects.count(), SalaryReview.objects.count()), n)

    def test_keep_choice_writes_no_row_and_new_difference_brings_back(self):
        e = self.legacy(self.locs["shahin"])
        r = self.page(e)
        p = self.page(e, self.form_post(r, choice="keep"))
        self.page(e, self.form_post(r, choice="keep", action="confirm", token=p.context["token"]))
        self.assertEqual(SalaryReview.objects.get(employee=e).choice, "keep")
        self.assertEqual(ps.salary_for(e, *self.m(-4)), B)                    # left as it is
        self.assertEqual(salary_fix.waiting(), [])
        self.legacy_change(e, 0, "owner.record_edit", C)                       # a NEW difference (from ✎)
        self.assertIn(e.pk, [x.pk for x, _ in salary_fix.waiting()])

    def test_several_changes_form_and_pencil_edited_amount_and_newer_row_kept(self):
        e = self.legacy(self.locs["shahrara"], change_months_ago=3, action="owner.record_edit", new=B)
        self.legacy_change(e, 1, "employee.update", C)
        self.edit(e, monthly_salary=C + 1_000_000)                            # a NEWER normal change (this month)
        e = Employee.objects.get(pk=e.pk)
        changes = salary_fix.log_changes(e)
        self.assertEqual([(c.old, c.new) for c in changes], [(None, A), (A, B), (B, C), (C, C + 1_000_000)])
        r = self.page(e)
        rows = {row.key: row for row in r.context["rows"]}
        self.assertTrue(rows[self.first(0)].newer)
        self.assertEqual(rows[self.first(0)].amount, C + 1_000_000)
        post = self.form_post(r, amount_start=str(A + 500_000))               # the owner edits the old amount
        p = self.page(e, post)
        post.update(action="confirm", token=p.context["token"])
        self.page(e, post)
        e = Employee.objects.get(pk=e.pk)
        self.assertEqual([ps.salary_for(e, *self.m(k)) for k in (-4, -3, -2, -1, 0)],
                         [A + 500_000, B, B, C, C + 1_000_000])
        self.assertEqual(SalaryRate.objects.get(employee=e, from_month=self.first(0)).source, "entry")   # kept

    def test_payments_after_change_shown_and_data_changed_since_preview(self):
        e = self.legacy(self.locs["fatemi"])
        self.pay(e, "settlement", self.first(-1) + timedelta(days=12), 1_000_000, self.m(-2))
        r = self.page(e)
        month2 = next(m for m in r.context["months"] if m.month == self.m(-2))
        self.assertEqual(len(month2.payments), 1)
        p = self.page(e, self.form_post(r))
        self.pay(e, "settlement", self.today, 500_000, self.m(-3))           # data changes after the preview
        resp = self.page(e, self.form_post(r, action="confirm", token=p.context["token"]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("تغییر کرده", resp.context["error"])
        self.assertEqual(ps.salary_for(e, *self.m(-4)), B)                    # nothing written

    def test_back_to_old_amount_same_month_not_listed_and_inside_opening_not_listed(self):
        e = self.legacy(self.locs["shahin"], change_months_ago=2)
        self.legacy_change(e, 2, "employee.update", A)                         # back to the old amount, same month
        self.assertEqual(salary_fix.differences(Employee.objects.get(pk=e.pk)), [])
        o = self.legacy(self.locs["shahrara"], change_months_ago=1)
        ps.set_opening(req(self.owner), employee=o, direction="settled", amount=0, start_date=self.first(-1),
                       note="شروع")
        self.assertEqual(salary_fix.differences(Employee.objects.get(pk=o.pk)), [])

    def test_service_checks_token_and_audits_each_row(self):
        from apps.core.models import AuditLog
        e = self.legacy(self.locs["shahin"])
        changes = salary_fix.log_changes(e)
        proposed = {r.key: r.amount for r in salary_fix.form_rows(e, changes)}
        with self.assertRaises(salary_fix.StalePreview):
            salary_fix.confirm(req(self.owner), employee=e, choice="apply", proposed=proposed,
                               preview_token="wrong")
        self.assertEqual(ps.salary_for(e, *self.m(-4)), B)
        tok = salary_fix.token(e, proposed, "apply", salary_fix.preview(e, proposed, changes), changes)
        with self.assertRaises(ps.BusinessError):                              # owner only, also in the service
            salary_fix.confirm(req(self.partner), employee=e, choice="apply", proposed=proposed,
                               preview_token=tok)
        salary_fix.confirm(req(self.owner), employee=e, choice="apply", proposed=proposed,
                           preview_token=tok)
        self.assertEqual(AuditLog.objects.filter(action="employee.salary_correction").count(), 2)   # start + month −1
        self.assertEqual(ps.salary_for(Employee.objects.get(pk=e.pk), *self.m(-4)), A)

    def test_salary_changed_in_another_tab_survives_two_confirms(self):
        """finance-reviewer BLOCKER: a row that appeared after the form was opened is never read as «cleared»."""
        e = self.legacy(self.locs["shahin"])
        first = self.page(e)
        p = self.page(e, self.form_post(first))
        self.edit(e, monthly_salary=C)                                         # another tab: a normal change now
        old_tab = self.form_post(first, action="confirm", token=p.context["token"])
        p2 = self.page(e, old_tab)
        self.assertEqual(p2.context["stage"], "preview")
        self.assertEqual({r.key: r.amount for r in p2.context["rows"]}[self.first(0)], C)
        for post in (self.form_post(first, action="confirm", token=p2.context["token"]),      # the old fields again
                     self.form_post(p2, action="confirm", token=p2.context["token"])):         # the fresh form
            self.page(e, post)
            e = Employee.objects.get(pk=e.pk)
            self.assertEqual((e.monthly_salary, ps.salary_for(e, *self.cur)), (C, C))
        self.assertEqual([ps.salary_for(e, *self.m(k)) for k in (-4, -1)], [A, B])

    def test_refused_confirm_refills_untouched_fields_from_the_stored_rows(self):
        """T-107a part 4: the row was already in the form and changed in another tab: the old amount never comes back."""
        def full(resp, **over):
            post = self.form_post(resp, **over)
            post.update({f"orig_{r.name}": "" if r.orig is None else str(r.orig) for r in resp.context["rows"]})
            return post
        for loc in self.locations():
            e = self.person(loc, hire_date=self.first(-3), monthly_salary=A)
            self.edit(e, monthly_salary=B)                                     # a stored row from this month
            now = f"amount_{self.first(0).isoformat()}"
            first = self.page(e)
            self.assertContains(first, f'name="orig_{self.first(0).isoformat()}" value="{B}"')
            p = self.page(e, full(first, amount_start=str(A + 1_000_000)))     # only «از ابتدا» is touched
            self.edit(e, monthly_salary=C)                                     # the other tab
            old = full(p, action="confirm", token=p.context["token"])
            self.assertEqual(old[now], str(B))
            p2 = self.page(e, old)
            self.assertEqual((p2.status_code, p2.context["stage"]), (200, "preview"))
            self.assertEqual({r.key: r.amount for r in p2.context["rows"]}, {None: A + 1_000_000, self.first(0): C})
            self.assertEqual(self.page(e, full(p2, action="confirm", token=p2.context["token"])).status_code, 302)
            self.assertEqual(list(rates_of(e)), [(None, A + 1_000_000), (self.first(0), C)])
            self.assertEqual(Employee.objects.get(pk=e.pk).monthly_salary, C)

    def test_old_form_after_a_decision_in_another_tab_is_refused(self):
        e = self.legacy(self.locs["shahrara"])
        first = self.page(e)
        p = self.page(e, self.form_post(first, choice="keep"))
        self.page(e, self.form_post(first, choice="keep", action="confirm", token=p.context["token"]))
        r = self.page(e, self.form_post(first))                                # the other tab still has the log's rows
        self.assertEqual((r.context["stage"], r.context["token"]), ("form", ""))
        self.assertIn("قدیمی", r.context["error"])
        self.assertEqual(SalaryRate.objects.get(employee=e).amount, B)

    def test_preview_shows_a_changed_current_salary_without_worked_months(self):
        e = self.person(self.locs["fatemi"], hire_date=None, monthly_salary=A)
        p = self.page(e, self.form_post(self.page(e), amount_start=str(B)))
        self.assertEqual((p.context["months"], p.context["current_change"]), ([], (A, B)))
        self.assertIn("حقوق فعلی", p.content.decode())
        self.assertNotIn("رقم هیچ ماهی عوض نمی‌شود", p.content.decode())

    def test_preview_shows_the_current_month(self):
        e = self.person(self.locs["fatemi"], hire_date=self.first(-2), monthly_salary=A)
        self.edit(e, monthly_salary=B)
        r = self.page(e)
        p = self.page(e, self.form_post(r, **{f"amount_{self.first(0).isoformat()}": str(C)}))
        self.assertEqual([(m.month, m.now.salary, m.after.salary) for m in p.context["months"]], [(self.cur, B, C)])

    def test_reopened_page_never_brings_the_log_amounts_back(self):
        e = self.legacy(self.locs["shahrara"])
        r = self.page(e)
        post = self.form_post(r, amount_start=str(A + 500_000))                # corrected to another amount
        p = self.page(e, post)
        self.page(e, {**post, "action": "confirm", "token": p.context["token"]})
        self.assertEqual(self.page(e).context["rows"][0].amount, A + 500_000)
        self.assertEqual(self.page(e).context["months"], [])
        k = self.legacy(self.locs["shahin"])                                   # «همین بماند»
        r = self.page(k)
        p = self.page(k, self.form_post(r, choice="keep"))
        self.page(k, self.form_post(r, choice="keep", action="confirm", token=p.context["token"]))
        self.assertEqual([(x.key, x.amount) for x in self.page(k).context["rows"]], [(None, B)])

    def test_waiting_line_on_home(self):
        self.legacy(self.locs["shahin"])
        self.login(self.owner)
        page = self.client.get(reverse("owner:dashboard")).content.decode()
        self.assertIn("اصلاح حقوق ماه‌های قبل", page)
        self.assertIn(reverse("owner:salary_fix"), page)


class MigrationTests(T106Base):
    def test_data_migration_changes_no_figure_and_runs_once(self):
        mig = importlib.import_module("apps.personnel.migrations.0018_t106_salary_rate_data")
        people = []
        for loc in self.locations():
            e = self.person(loc, hire_date=self.first(-4), monthly_salary=A)
            self.pay(e, "settlement", self.first(-2) + timedelta(days=3), 7_000_000, self.m(-3))
            self.pay(e, "settlement_full", self.first(-1) + timedelta(days=3), None, self.m(-2))
            people.append(e)
        left = self.person(self.locs["fatemi"], hire_date=self.first(-4), monthly_salary=B)
        ps.resign_employee(req(self.owner), employee=left, last_day=self.first(-1) - timedelta(days=2))
        empty = self.person(self.locs["shahin"], hire_date=self.first(-2), monthly_salary=None)
        everyone = people + [left, empty]
        SalaryRate.objects.all().delete()                  # the state before T-106 (test database only)
        months = [self.m(k) for k in range(-4, 1)]

        def all_figs():
            out = []
            for e in everyone:
                e = Employee.objects.get(pk=e.pk)
                f, bal = figs(e, months)
                fs = ps.final_settlement(e, ps.departed_period(e)) if ps.departed_period(e) else None
                out.append((f, bal, (fs.total, fs.remaining) if fs else None))
            return out

        with mock.patch.object(ps, "salary_for", lambda e, jy, jm, rates=None: e.monthly_salary):   # the old live read
            before = all_figs()
        mig.forward(django_apps, None)
        self.assertEqual(all_figs(), before)
        self.assertEqual(SalaryRate.objects.count(), len(everyone) - 1)        # none for the empty salary
        self.assertFalse(SalaryRate.objects.filter(employee=empty).exists())
        mig.forward(django_apps, None)                                         # again: nothing new
        self.assertEqual(SalaryRate.objects.count(), len(everyone) - 1)


class GuardTests(T106Base):
    ROOT = pathlib.Path(settings.BASE_DIR) / "apps"
    WRITER = ("personnel/services.py", "_sync_salary_copy")
    READERS_OK = {("personnel/services.py", f) for f in ("can_change_salary", "check_salary_change", "set_salary",
                                                          "_sync_salary_copy", "clean_employee_data")}

    def _files(self):
        for p in self.ROOT.rglob("*.py"):
            rel = p.relative_to(self.ROOT).as_posix()
            if "/migrations/" in rel or "/tests" in rel or rel.split("/")[-1].startswith("tests"):
                continue
            yield rel, ast.parse(p.read_text(encoding="utf-8"))

    def _func_of(self, tree):
        owner = {}
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for n in ast.walk(fn):
                    owner.setdefault(id(n), fn.name)
        return owner

    def test_only_the_one_writer_writes_the_copy(self):
        bad = []
        for rel, tree in self._files():
            owner = self._func_of(tree)
            for n in ast.walk(tree):
                hit = ((isinstance(n, ast.Attribute) and n.attr == "monthly_salary" and isinstance(n.ctx, ast.Store))
                       or (isinstance(n, ast.keyword) and n.arg == "monthly_salary"))
                if hit and (rel, owner.get(id(n))) != self.WRITER:
                    bad.append(f"{rel}:{n.lineno} {owner.get(id(n))}")
        # owner.record_edit puts the stored value back before its plain save (the salary goes through set_salary)
        bad = [b for b in bad if not b.startswith("owner/record_edit.py") or " save_edit" not in b]
        self.assertEqual(bad, [])

    def test_no_pay_calculation_reads_the_copy(self):
        bad = []
        for rel, tree in self._files():
            if not rel.startswith("personnel/") or rel.endswith("models.py") or rel.endswith("forms.py"):
                continue
            owner = self._func_of(tree)
            for n in ast.walk(tree):
                if isinstance(n, ast.Attribute) and n.attr == "monthly_salary" and isinstance(n.ctx, ast.Load):
                    if (rel, owner.get(id(n))) not in self.READERS_OK:
                        bad.append(f"{rel}:{n.lineno} {owner.get(id(n))}")
        self.assertEqual(bad, [])
        detail = (pathlib.Path(settings.BASE_DIR) / "templates/personnel/detail.html").read_text(encoding="utf-8")
        self.assertEqual(detail.count("e.monthly_salary"), 2)                 # only the current salary (profile)
        self.assertIn("sal.salary", detail)


class PageTests(T106Base):
    def test_form_hint_message_and_history_list(self):
        e = self.person(self.locs["shahin"], hire_date=self.first(-3), monthly_salary=A)
        self.login(self.owner)
        month = jalali.MONTHS[self.cur[1] - 1]
        page = self.client.get(f"/branch/shahin/personnel/{e.pk}/edit/").content.decode()
        self.assertIn(f"از ۱ {month} حساب می‌شود؛ ماه‌های قبل تغییر نمی‌کند", page)
        r = self.client.post(f"/branch/shahin/personnel/{e.pk}/edit/",
                             post_data(first=e.first_name, national_id=e.national_id, hire_date=e.hire_date,
                                       monthly_salary=str(B)), follow=True)
        self.assertIn(f"از ۱ {month} حساب می‌شود", r.content.decode())
        page = self.client.get(f"/branch/shahin/personnel/{e.pk}/?month={self.m(-1)[0]}/{self.m(-1)[1]:02d}")
        html = page.content.decode()
        self.assertIn("سابقه‌ی حقوق", html)
        self.assertIn("اصلاح حقوق ماه‌های قبل", html)
        self.assertEqual(page.context["sal"].salary, A)                        # last month shows ITS salary
        self.login(self.mgr["shahin"])
        html = self.client.get(f"/branch/shahin/personnel/{e.pk}/").content.decode()
        self.assertIn("سابقه‌ی حقوق", html)
        self.assertNotIn(reverse("owner:salary_fix_person", args=[e.pk]), html)

    def test_rates_read_once_on_person_page(self):
        e = self.person(self.locs["fatemi"], hire_date=self.first(-12), monthly_salary=A)
        self.edit(e, monthly_salary=B)
        self.login(self.owner)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as q:
            self.client.get(f"/branch/fatemi/personnel/{e.pk}/")
        rate_reads = [x for x in q.captured_queries if 'personnel_salaryrate' in x["sql"]
                      and x["sql"].lstrip().upper().startswith("SELECT")]
        self.assertLessEqual(len(rate_reads), 2)
