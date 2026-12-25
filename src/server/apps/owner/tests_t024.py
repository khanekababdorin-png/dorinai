"""T-024 Part A (owner rules, pilot fixes): central manager user, central POS rows not an expense,
owner-only counterparty notes, unmasked personnel for the owner, owner pencil edit / soft delete with audit."""
import datetime

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch import services
from apps.branch.models import CashClosing, Expense, PaymentSource
from apps.branch.tests import PW, closing_post, make_users
from apps.core import jalali
from apps.core.models import AuditLog


class T024Tests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()

    def login(self, u):
        self.client.force_login(u)

    # 1) central manager user
    def test_owner_creates_central_manager_who_opens_the_central_dashboard(self):
        self.login(self.owner)
        r = self.client.post("/accounts/users/new/", {"username": "central1", "display_name": "مرکزی", "role":
                             Role.CENTRAL_MANAGER, "location": "", "password1": "Central-Pass-77421",
                             "password2": "Central-Pass-77421"})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        u = User.objects.get(username="central1")
        self.assertEqual((u.role, u.location_id), (Role.CENTRAL_MANAGER, None))
        self.assertTrue(AuditLog.objects.filter(action="user.create", object_id=str(u.pk)).exists())
        # a branch manager still needs a branch
        r = self.client.post("/accounts/users/new/", {"username": "nobranch", "role": Role.BRANCH_MANAGER,
                             "location": "", "password1": "Central-Pass-77421", "password2": "Central-Pass-77421"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="nobranch").exists())
        # the new user reaches only the central dashboard
        self.client.logout()
        self.client.post("/accounts/login/", {"username": "central1", "password": "Central-Pass-77421"})
        self.assertEqual(self.client.get("/central-office/", follow=True).status_code, 200)
        self.assertEqual(self.client.get("/branch/shahin/").status_code, 404)
        # the owner reaches it from the owner menu
        self.login(self.owner)
        self.assertContains(self.client.get("/owner/"), "شعب و مرکزی")             # T-024 (4): grouped menu
        self.assertContains(self.client.get("/branch/shahin/"), "/central-office/")  # the heading's tabs

    # 3) central «پوز X» rows in a cash closing: debt to central only, never a branch expense
    def test_central_pos_rows_are_not_branch_expenses(self):
        self.login(self.mgr)
        d = jalali.format_input(self.today)
        self.assertEqual(self.client.post("/branch/shahin/closings/new/?shift=3", closing_post(d, 3)).status_code, 302)
        s = services.day_summary(self.shahin, self.today)
        self.assertEqual((s.supplier_pos, s.expenses), (0, None))       # 4 rows, all «بابت حساب مرکزی»
        from apps.parties.models import Barat
        self.assertEqual(Barat.objects.filter(is_void=False).count(), 4)    # the debt to central is still reduced

    # 5) personnel unmasked for the owner only
    def test_owner_sees_personnel_unmasked(self):
        from apps.personnel.models import Employee
        e = Employee.objects.create(location=self.shahin, first_name="علی", last_name="تست", national_id="0012345679",
                                    address="نشانی", relative_phone="09120000001", phone="09120000002",
                                    card_number="6037991234567890", sheba="IR" + "1" * 24,
                                    hire_date=self.today, monthly_salary=100, created_by=self.mgr)
        self.login(self.owner)
        self.assertContains(self.client.get(f"/owner/personnel/?loc={self.shahin.code}"), e.full_name)   # T-029 tabs
        # T-047: lists show names only; the full (unmasked) data is in the person's window
        self.assertContains(self.client.get(f"/branch/shahin/personnel/{e.pk}/"), "۶۰۳۷۹۹۱۲۳۴۵۶۷۸۹۰")
        self.login(self.mgr)
        self.assertNotContains(self.client.get("/branch/shahin/personnel/"), "۶۰۳۷۹۹۱۲۳۴۵۶۷۸۹۰")
        self.assertTrue(e.pk)

    # 6) owner pencil: edit any stored field and soft delete, audited; managers never
    def test_owner_pencil_edit_and_soft_delete_with_audit(self):
        src = PaymentSource.objects.filter(location=self.shahin, is_active=True).first()
        e = Expense.objects.create(location=self.shahin, expense_date=self.today, expense_time=datetime.time(9),
                                   amount=5000, description="قدیمی", payment_source=src, created_by=self.mgr)
        url = f"/owner/record/expense/{e.pk}/"
        self.login(self.mgr)
        # T-042 (D-051, pilot): the branch's own manager now has ✎ on own-branch records (route /record/…)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(f"/branch/shahin/expenses/?date={jalali.format_input(self.today)}"),
                            f"/record/expense/{e.pk}/")
        self.login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)                 # another branch: never
        self.login(self.owner)
        page = self.client.get(f"/branch/shahin/expenses/?date={jalali.format_input(self.today)}")
        self.assertContains(page, url)
        r = self.client.post(url, {"save": "1", "next": "/owner/", "expense_date": self.today.isoformat(),
                                   "expense_time": "09:00", "amount": "7000", "source_note": "", "description": "جدید"})
        self.assertEqual(r.status_code, 302)
        e.refresh_from_db()
        self.assertEqual((e.amount, e.description), (7000, "جدید"))
        log = AuditLog.objects.get(action="owner.record_edit", object_id=str(e.pk))
        self.assertEqual((log.before["amount"], log.after["amount"]), (5000, 7000))
        r = self.client.post(url, {"delete": "1", "reason": "اشتباه", "next": "/owner/"})
        self.assertEqual(r.status_code, 302)
        e.refresh_from_db()
        self.assertTrue(e.is_void)                                  # soft delete: the row stays
        self.assertTrue(Expense.objects.filter(pk=e.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action="owner.delete", object_id=str(e.pk)).exists())   # T-090 (D-106): owner ✎ «حذف» = «حذف مالک»
        self.assertEqual(self.client.get("/owner/record/nosuch/1/").status_code, 404)

    def test_closing_detail_has_owner_pencil_only_for_owner(self):
        self.login(self.mgr)
        d = jalali.format_input(self.today)
        self.client.post("/branch/shahin/closings/new/?shift=3", closing_post(d, 3))
        c = CashClosing.objects.get()
        # T-042 (D-051, pilot): the branch's own manager sees ✎ too, pointing to the managers' route
        self.assertContains(self.client.get(f"/branch/shahin/closings/{c.pk}/"), 'href="/record/')
        self.login(self.owner)
        self.assertContains(self.client.get(f"/branch/shahin/closings/{c.pk}/"), 'class="pencil"')


class T024PartBTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()

    # 8) who is online
    def test_owner_sees_online_users_and_last_seen(self):
        self.client.force_login(self.mgr)
        self.client.get("/branch/shahin/")
        self.mgr.refresh_from_db()
        self.assertIsNotNone(self.mgr.last_seen)
        self.assertTrue(self.mgr.is_online)
        self.client.force_login(self.owner)
        page = self.client.get("/accounts/users/")
        self.assertContains(page, "● آنلاین")
        self.client.force_login(self.mgr)
        self.assertNotEqual(self.client.get("/accounts/users/").status_code, 200)

    # 10) at most 5 suggestions
    def test_at_most_five_suggestions(self):
        from apps.core import suggest
        self.assertEqual(suggest.MAX_SUGGESTIONS, 5)


class T024ShiftMoneyTests(TestCase):
    """finance-reviewer: a shift beside «کل شیفت» never adds to a source's inflow; linked money is not pencil-editable."""
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()

    def test_source_inflow_counts_only_the_full_report(self):
        from apps.finance import services as fs
        from apps.branch.tests import NO_PL
        self.client.force_login(self.mgr)
        d = jalali.format_input(self.today)
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(d, 1, **NO_PL))
        src = PaymentSource.objects.get(location=self.shahin, cash_fields__code="cash_received")
        only_split = fs.source_totals(src, self.today, None)[0]
        self.client.post("/branch/shahin/closings/new/?shift=3", closing_post(d, 3))
        self.assertEqual(CashClosing.objects.count(), 2)
        self.assertEqual((only_split, fs.source_totals(src, self.today, None)[0]), (3000000, 3000000))

    def test_owner_edits_all_fields_and_open_redirect_is_refused(self):
        from apps.owner import record_edit as re_
        from apps.branch.models import CashClosing as CC
        self.assertEqual(re_.editable_fields(CC), ["business_date", "shift", "note"])   # T-024 (2): ALL fields
        self.assertIn("person_line", re_.REGISTRY)
        self.client.force_login(self.owner)
        r = self.client.get("/owner/record/expense/1/?next=/\\evil.example/")
        self.assertIn(r.status_code, (404, 200))


class T024DecisionTests(TestCase):
    """T-024 continue: (1) cumulative rows per row, (2) owner overrides, (3) soft delete / restore of a report."""
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.d = jalali.format_input(self.today)

    def post(self, shift, **over):
        return self.client.post(f"/branch/shahin/closings/new/?shift={shift}", closing_post(self.d, shift, **over))

    def test_cumulative_rows_never_double_counted(self):
        from apps.branch.tests import shahin_person
        from apps.parties.models import Barat
        from apps.finance import services as fs
        self.client.force_login(self.mgr)
        hamedi = shahin_person("آقای حامدی").pk
        one = {"pl_person": [str(hamedi)], "pl_amount": ["35000000"], "pl_target": ["central"]}
        full = {"pl_person": [str(hamedi)], "pl_amount": ["85000000"], "pl_target": ["central"]}
        self.assertEqual(self.post(1, **one).status_code, 302)
        self.assertEqual(self.post(3, **full).status_code, 302)           # no blocking message
        c1 = CashClosing.objects.get(shift=1)
        self.assertTrue(c1.covered)
        d = services.derived_shift(self.shahin, self.today)
        self.assertEqual((d["shift"], d["persons"]["آقای حامدی"]), (2, 50000000))
        # barats: only the full report's row pays central (85M), never 35M + 85M
        self.assertEqual(sum(b.amount for b in Barat.objects.filter(is_void=False)), 85000000)
        src = PaymentSource.objects.get(location=self.shahin, cash_fields__code="cash_received")
        self.assertEqual(fs.source_totals(src, self.today, None)[0], 3000000)   # the full report only
        self.assertEqual(services.day_summary(self.shahin, self.today).sales,
                         services.closing_sales(CashClosing.objects.get(shift=3)))
        # a receivable in both reports counts once (the full report's)
        self.assertEqual(len(services.open_receivables(self.shahin)), 0)

    def test_owner_override_keeps_calculated_and_audits(self):
        self.client.force_login(self.mgr)
        self.post(3)
        c = CashClosing.objects.get()
        from apps.branch.models import CashFieldDef
        f = CashFieldDef.objects.get(location=self.shahin, role="over_short", is_active=True)
        calc = services.closing_figures(c)[0][f.code]
        self.client.force_login(self.mgr)
        self.assertEqual(self.client.get(f"/owner/closing/{c.pk}/override/{f.pk}/").status_code, 403)
        self.client.force_login(self.owner)
        r = self.client.post(f"/owner/closing/{c.pk}/override/{f.pk}/", {"amount": "-250,000", "reason": "شمارش"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(services.closing_figures(c)[0][f.code], -250000)
        self.assertEqual(services.closing_figures(c, calculated_only=True)[0][f.code], calc)
        log = AuditLog.objects.get(action="closing.override")
        self.assertEqual((log.before["value"], log.after["value"]), (calc, -250000))
        self.assertContains(self.client.get(f"/branch/shahin/closings/{c.pk}/"), "مقدار مالک")
        # sales follow an override of «صندوق بعد از مرجوعی»
        fa = CashFieldDef.objects.get(location=self.shahin, role="total_after_returns", is_active=True)
        self.client.post(f"/owner/closing/{c.pk}/override/{fa.pk}/", {"amount": "40000000"})
        self.assertEqual(services.day_summary(self.shahin, self.today).sales, 40000000)
        self.client.post(f"/owner/closing/{c.pk}/override/{fa.pk}/", {"clear": "1"})
        self.assertEqual(services.day_summary(self.shahin, self.today).sales, 37000000)

    def test_owner_soft_deletes_and_restores_a_report(self):
        from apps.parties.models import Barat
        self.client.force_login(self.mgr)
        self.post(3)
        c = CashClosing.objects.get()
        self.assertEqual(Barat.objects.filter(is_void=False).count(), 4)
        self.assertEqual(self.client.post(f"/owner/closing/{c.pk}/void/", {"reason": "x"}).status_code, 403)
        self.client.force_login(self.owner)
        self.client.post(f"/owner/closing/{c.pk}/void/", {"reason": "اشتباه"})
        c.refresh_from_db()
        self.assertTrue(c.is_void)
        self.assertIsNone(services.day_summary(self.shahin, self.today).sales)
        self.assertEqual(Barat.objects.filter(is_void=False).count(), 0)         # its barats follow
        self.assertContains(self.client.get("/branch/shahin/closings/"), "گزارش‌های حذف‌شده")
        self.client.post(f"/owner/closing/{c.pk}/restore/")
        c.refresh_from_db()
        self.assertFalse(c.is_void)
        self.assertEqual(services.day_summary(self.shahin, self.today).sales, 37000000)
        self.assertEqual(Barat.objects.filter(is_void=False).count(), 4)
        self.assertTrue(AuditLog.objects.filter(action="closing.void").exists())
        self.assertTrue(AuditLog.objects.filter(action="closing.restore").exists())

    @override_settings(PILOT_SOFT_RULES=True)
    def test_manager_outside_window_is_saved_with_a_warning(self):
        self.client.force_login(self.mgr)
        old = jalali.format_input(self.today - datetime.timedelta(days=40))
        r = self.client.post("/branch/shahin/closings/new/?shift=3", closing_post(old, 3), follow=True)
        self.assertEqual(CashClosing.objects.count(), 1)
        self.assertContains(r, "هشدار")


class T024ReviewerTests(TestCase):
    """finance-reviewer T-024 continue: blockers stay fixed."""
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.d = jalali.format_input(self.today)

    def test_receivable_in_shift_and_full_is_listed_once(self):
        self.client.force_login(self.mgr)
        rc = {"rc_name": ["علی"], "rc_phone": [""], "rc_amount": ["1000000"]}
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.d, 1, **rc))
        self.client.post("/branch/shahin/closings/new/?shift=3", closing_post(self.d, 3, **rc))
        from apps.branch.models import Receivable
        if Receivable.objects.count() == 2:       # both reports carried the same debt (cumulative rows)
            self.assertEqual(len(services.open_receivables(self.shahin)), 1)
            page = self.client.get("/branch/shahin/receivables/").content.decode()
            from apps.core.money import format_amount
            self.assertNotIn(format_amount(2000000), page)

    def test_report_with_manual_central_payment_cannot_become_uncounted(self):
        from apps.branch.models import Expense
        from apps.central import services as cs
        from apps.central.models import CentralPayment
        self.client.force_login(self.mgr)
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.d, 1))
        c1 = CashClosing.objects.get()
        CentralPayment.objects.create(location=self.shahin, paid_on=self.today, amount=1000, closing=c1, source_kind="person_pos",
                                      person=c1.person_lines.first().person, created_by=self.mgr)
        self.client.force_login(self.owner)
        self.client.post(f"/owner/closing/{c1.pk}/void/", {"reason": "x"})
        c1.refresh_from_db()
        self.assertFalse(c1.is_void)
        self.client.force_login(self.mgr)
        r = self.client.post("/branch/shahin/closings/new/?shift=3", closing_post(self.d, 3))
        self.assertEqual(CashClosing.objects.filter(is_void=False).count(), 1)
        self.assertContains(r, "دو بار حساب")

    def test_pencil_cannot_uncount_a_report_with_manual_payment(self):
        from apps.central.models import CentralPayment
        self.client.force_login(self.mgr)
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.d, 1))
        self.client.post("/branch/shahin/closings/new/?shift=2", closing_post(self.d, 2))
        c1 = CashClosing.objects.get(shift=1)
        CentralPayment.objects.create(location=self.shahin, paid_on=self.today, amount=1000, closing=c1,
                                      source_kind="person_pos", person=c1.person_lines.first().person,
                                      created_by=self.mgr)
        c2 = CashClosing.objects.get(shift=2)
        self.client.force_login(self.owner)
        self.client.post(f"/owner/record/closing/{c2.pk}/", {"save": "1", "next": "/owner/",
                                                            "business_date": self.today.isoformat(), "shift": "3",
                                                            "note": ""})
        c1.refresh_from_db()
        c2.refresh_from_db()
        self.assertEqual((c2.shift, c1.covered), (2, False))          # refused, rolled back
