"""T-058 (owner, D-070): job role = free text typed by the manager (suggestions from roles already used), changeable
any time while employed, dated history in the person window; «اضافه‌کاری» only on dates when the role was «صندوقدار»
(normalized match incl. Arabic ي / ك). The owner's role list page is gone. All three branches + central. Invented data."""
from datetime import timedelta

from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.personnel import services as ps
from apps.personnel.models import RoleChange
from .tests import Base, data, post_data, req

BRANCHES = ("shahin", "shahrara", "fatemi")


class T058Base(Base):
    def setUp(self):
        super().setUp()
        self.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)
        self.ym = ps.month_of(self.today)
        self.start = ps.month_bounds(*self.ym)[0]


class RoleTextTests(T058Base):
    def test_free_text_history_and_change_every_branch_and_central(self):
        for loc in list(self.locs.values()) + [self.kitchen]:
            user = self.central if loc.kind == Location.Kind.KITCHEN else self.mgr[loc.code]
            e = ps.create_employee(req(user), location=loc, data=data(last=f"نمونه {loc.code}", role="کباب‌زن"))
            first = ps.role_history(e)
            self.assertEqual([(r.title, r.from_date) for r in first], [("کباب‌زن", e.hire_date)])
            ps.set_role(req(user), employee=e, title="صندوقدار", from_date=self.start)
            self.assertEqual(ps.current_role(e).title, "صندوقدار")
            self.assertEqual(ps.role_on(e, self.start - timedelta(days=1)).title, "کباب‌زن")
            # the same date again = correction of that row, not a new row
            ps.set_role(req(user), employee=e, title="صندوقدار ارشد", from_date=self.start)
            self.assertEqual(RoleChange.objects.filter(employee=e).count(), 2)
            self.assertEqual(AuditLog.objects.filter(action="employee.role", object_type="RoleChange").filter(
                object_id__in=[str(r.pk) for r in ps.role_history(e)]).count(), 3)

    def test_edit_form_changes_role_with_date_and_panel_lists_history(self):
        for code in BRANCHES:
            e = ps.create_employee(req(self.mgr[code]), location=self.locs[code], data=data(role="کباب زن"))
            self.login(self.mgr[code])
            url = f"/branch/{code}/personnel/{e.pk}/edit/"
            page = self.client.get(url).content.decode()
            self.assertIn('data-suggest="employee.role"', page)
            self.assertIn('value="کباب زن"', page)
            d = post_data(role="صندوقدار", role_from=jalali.format_input(self.start))
            self.assertEqual(self.client.post(url, d).status_code, 302)
            self.assertEqual([r.title for r in ps.role_history(e)], ["کباب زن", "صندوقدار"])
            # saving again without a change adds nothing
            self.assertEqual(self.client.post(url, {**d, "role_from": ""}).status_code, 302)
            self.assertEqual(RoleChange.objects.filter(employee=e).count(), 2)
            page = self.client.get(f"/branch/{code}/personnel/{e.pk}/").content.decode()
            self.assertIn('id="roles"', page)
            self.assertIn("کباب زن", page)
            self.assertIn("فعلی", page)

    def test_suggestions_from_used_roles_and_list_page_removed(self):
        ps.create_employee(req(self.mgr["shahin"]), location=self.locs["shahin"], data=data(role="کباب‌زن"))
        self.login(self.mgr["fatemi"])
        r = self.client.get("/branch/fatemi/suggest/employee.role/", {"q": "کب"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("کباب‌زن", r.json()["suggestions"])
        self.login(self.owner)
        self.assertEqual(self.client.get("/owner/personnel/roles/").status_code, 404)

    def test_only_while_employed_and_never_deleted(self):
        e = self.emp("shahrara", role="کباب‌زن")
        ps.deactivate_employee(req(self.owner), employee=e, day=self.today, reason="اشتباه ثبت شد")
        with self.assertRaises(ps.BusinessError):
            ps.set_role(req(self.mgr["shahrara"]), employee=e, title="صندوقدار", from_date=self.today)
        self.assertEqual(RoleChange.objects.filter(employee=e).count(), 1)


class OvertimeByRoleDateTests(T058Base):
    def test_overtime_only_on_cashier_dates_normalized(self):
        e = self.emp("fatemi", role="کباب‌زن")
        mgr = self.mgr["fatemi"]
        day_cashier = max(self.start, self.today - timedelta(days=1))
        # Arabic ي / ك, ZWNJ and spaces still match «صندوقدار»
        ps.set_role(req(mgr), employee=e, title="صندوق‌دار", from_date=day_cashier)
        self.assertTrue(ps.is_cashier_title("صندوق دار"))
        self.assertTrue(ps.is_cashier_title("صندوقدار"))
        self.assertTrue(ps.is_cashier_title("صنــدوقدار"))
        self.assertFalse(ps.is_cashier_title("کمک صندوقدار"))
        self.assertEqual(ps._role_key("كباب زني"), ps._role_key("کباب‌زنی"))      # Arabic ك / ي = Persian
        row = ps.save_adjustment(req(mgr), employee=e, kind="overtime", day=day_cashier)
        self.assertIsNone(row.amount)
        if day_cashier > self.start:                   # the day before = still «کباب‌زن»: refused
            with self.assertRaises(ps.BusinessError):
                ps.save_adjustment(req(mgr), employee=e, kind="overtime", day=day_cashier - timedelta(days=1))
        # role changed away later: overtime after that date refused, the earlier one stays counted
        if self.today > day_cashier:
            ps.set_role(req(mgr), employee=e, title="کباب‌زن", from_date=self.today)
            with self.assertRaises(ps.BusinessError):
                ps.save_adjustment(req(mgr), employee=e, kind="overtime", day=self.today)
        # T-074 (D-093): a cashier date from 1405/10/01 = one full day (2 half units)
        self.assertEqual(ps.month_salary(e, *self.ym).overtime_halves, 2 if day_cashier >= ps.CASHIER_FULL_DAY_FROM else 1)

    def test_arabic_letters_role(self):
        e = self.emp("shahin", role="كباب زن")
        self.assertEqual(ps.current_role(e).title, "كباب زن")                   # stored as typed
        ps.set_role(req(self.mgr["shahin"]), employee=e, title=" صندوق‌دار ", from_date=self.start)
        ps.save_adjustment(req(self.mgr["shahin"]), employee=e, kind="overtime", day=self.start)
        self.assertEqual(ps.month_salary(e, *self.ym).overtime_halves,
                         2 if self.start >= ps.CASHIER_FULL_DAY_FROM else 1)                 # T-074 (D-093)

    def test_no_role_refused(self):
        e = self.emp("shahrara")
        with self.assertRaises(ps.BusinessError):
            ps.save_adjustment(req(self.owner), employee=e, kind="overtime", day=self.start)
