"""T-024 Part A (owner rules, pilot fixes): central manager user, central POS rows not an expense,
owner-only counterparty notes, unmasked personnel for the owner, owner pencil edit / soft delete with audit."""
import datetime

from django.test import TestCase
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
        self.assertContains(self.client.get("/owner/"), "/central-office/")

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
        self.assertContains(self.client.get("/owner/personnel/"), "۶۰۳۷۹۹۱۲۳۴۵۶۷۸۹۰")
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
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertNotContains(self.client.get(f"/branch/shahin/expenses/?date={jalali.format_input(self.today)}"),
                               "/owner/record/")
        self.login(self.owner)
        page = self.client.get(f"/branch/shahin/expenses/?date={jalali.format_input(self.today)}")
        self.assertContains(page, url)
        r = self.client.post(url, {"save": "1", "next": "/owner/", "expense_date": self.today.isoformat(),
                                   "expense_time": "09:00", "amount": "7000", "source_note": ""})
        self.assertEqual(r.status_code, 302)
        e.refresh_from_db()
        self.assertEqual((e.amount, e.description), (7000, "قدیمی"))   # description only on the expense page
        log = AuditLog.objects.get(action="owner.record_edit", object_id=str(e.pk))
        self.assertEqual((log.before["amount"], log.after["amount"]), (5000, 7000))
        r = self.client.post(url, {"delete": "1", "reason": "اشتباه", "next": "/owner/"})
        self.assertEqual(r.status_code, 302)
        e.refresh_from_db()
        self.assertTrue(e.is_void)                                  # soft delete: the row stays
        self.assertTrue(Expense.objects.filter(pk=e.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action="owner.record_delete", object_id=str(e.pk)).exists())
        self.assertEqual(self.client.get("/owner/record/nosuch/1/").status_code, 404)

    def test_closing_detail_has_owner_pencil_only_for_owner(self):
        self.login(self.mgr)
        d = jalali.format_input(self.today)
        self.client.post("/branch/shahin/closings/new/?shift=3", closing_post(d, 3))
        c = CashClosing.objects.get()
        self.assertNotContains(self.client.get(f"/branch/shahin/closings/{c.pk}/"), 'class="pencil"')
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

    def test_linked_money_fields_are_not_offered(self):
        from apps.owner import record_edit as re_
        from apps.branch.models import CashClosing as CC
        from apps.parties.models import Barat
        self.assertEqual(re_.editable_fields(CC), ["note"])
        self.assertEqual(re_.editable_fields(Barat), ["description"])
        self.assertNotIn("person_line", re_.REGISTRY)
        self.client.force_login(self.owner)
        r = self.client.get("/owner/record/expense/1/?next=/\evil.example/")
        self.assertIn(r.status_code, (404, 200))
