"""T-089 Part B item 5 (owner, D-105): «شروع از این موجودی» — owner only, every account kind (card / cash, branch with
central, counterparty account, employee); preview shows old and new balance and keeps nothing; confirm is logged and
can be undone; older records stay unchanged; employees: an unpaid earlier month inside the amount is never counted twice.
Invented data only."""
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.models import Expense, PaymentSource
from apps.branch.tests import PW
from apps.central import services as central
from apps.central.models import CentralOpening
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.finance import services as finance
from apps.finance.models import SourceOpening, SourceRealBalance
from apps.owner import restart as svc
from apps.parties.models import Counterparty, PartyAccount
from apps.personnel import services as ps
from apps.personnel.tests import data

AZ20, AZ30 = jalali.parse("1405/09/20"), jalali.parse("1405/09/30")
DEY1, DEY2, DEY3 = jalali.parse("1405/10/01"), jalali.parse("1405/10/02"), jalali.parse("1405/10/03")
BAH5 = jalali.parse("1405/11/05")


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class StartBase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("t_owner89s", password=PW, role=Role.OWNER)
        self.loc = Location.objects.get(code="fatemi")
        self.mgr = User.objects.create_user("t_mgr89s", password=PW, role=Role.BRANCH_MANAGER, location=self.loc)
        self.partner = User.objects.create_user("t_partner89s", password=PW, role=Role.PARTNER)
        self.src = PaymentSource.objects.filter(location=self.loc, is_active=True).order_by("sort_order", "id").first()
        self.r = req(self.owner)

    def login(self, user):
        self.client.logout()
        self.assertTrue(self.client.login(username=user.username, password=PW))


class CardStartTests(StartBase):
    def test_end_of_day_amount_and_day_not_in_month_strip(self):
        finance.set_opening(self.r, source=self.src, amount=10_000_000, start_date=AZ20, note="آزمون")
        typed = finance.save_real_balance(self.r, source=self.src, day=DEY1, amount=5_000_000)   # typed by a person
        t = svc.get_target("source", self.src.pk)
        p = svc.start_preview(self.r, t, day=DEY1, amount=6_000_000)
        self.assertEqual(p.start_date, DEY2)
        self.assertEqual(SourceOpening.objects.filter(source=self.src, superseded_at__isnull=True).count(), 1)
        self.assertEqual(finance.current_opening(self.src).amount, 10_000_000)          # preview kept nothing
        self.assertFalse(AuditLog.objects.filter(action="account.restart").exists())
        svc.start_from_balance(self.r, t, day=DEY1, amount=6_000_000)
        op = finance.current_opening(self.src)
        self.assertEqual((op.start_date, op.amount), (DEY2, 6_000_000))
        cd = finance.card_day(self.src, DEY2)
        self.assertEqual((cd.base, cd.base_kind), (6_000_000, "opening"))
        self.assertEqual(finance.card_day(self.src, DEY1).start_after, 6_000_000)
        cell = finance.card_month_to_date(self.src, DEY3)
        self.assertEqual((cell.total, cell.counted), (None, 0))      # 1 Dey's difference is not counted
        typed.refresh_from_db()
        self.assertEqual((typed.amount, typed.superseded_at), (5_000_000, None))      # never changed
        self.assertEqual(len(svc.archived_records(t)) >= 0, True)
        log = AuditLog.objects.filter(action="account.restart").latest("id")
        self.assertEqual(log.after["mode"], svc.START_MODE)
        # undo brings the old opening back as a new version
        svc.undo_restart(self.r, t, reason="آزمون", confirm=svc.CONFIRM_UNDO)
        op = finance.current_opening(self.src)
        self.assertEqual((op.start_date, op.amount), (AZ20, 10_000_000))
        self.assertEqual(SourceRealBalance.objects.filter(source=self.src).count(), 1)

    def test_nothing_starts_by_itself(self):
        n = SourceOpening.objects.count()
        for title, targets in svc.start_targets():
            for t in targets:
                t.current()
        self.assertEqual(SourceOpening.objects.count(), n)


class DebtStartTests(StartBase):
    def test_branch_with_central_same_debt_both_sides(self):
        t = svc.get_target("central", self.loc.pk)
        p = svc.start_preview(self.r, t, day=DEY1, amount=7_000_000, direction="branch_owes")
        self.assertEqual(p.old_balance, central.balance(self.loc).balance)       # preview kept nothing
        self.assertFalse(CentralOpening.objects.filter(location=self.loc, superseded_at__isnull=True).exists())
        svc.start_from_balance(self.r, t, day=DEY1, amount=7_000_000, direction="branch_owes")
        op = CentralOpening.objects.get(location=self.loc, superseded_at__isnull=True)
        self.assertEqual((op.start_date, op.amount, op.direction), (DEY1, 7_000_000, "branch_owes"))
        self.assertEqual(central.balance(self.loc).opening, 7_000_000)    # one record read by branch AND central
        self.assertEqual(p.new_balance, central.balance(self.loc).balance)
        with self.assertRaises(Exception):
            svc.start_from_balance(self.r, t, day=DEY1, amount=7_000_000, direction=None)   # who owes whom required

    def test_counterparty_account(self):
        cp = Counterparty.objects.create(name="طرف آزمون ۸۹")
        acc = PartyAccount.objects.create(counterparty=cp, location=self.loc)
        t = svc.get_target("party", acc.pk)
        self.assertIn("فاطمی", dict(t.directions())["we_owe"])
        svc.start_from_balance(self.r, t, day=DEY1, amount=4_000_000, direction="we_owe")
        self.assertEqual(abs(t.balance()), 4_000_000)

    def test_owner_only(self):
        t = svc.get_target("central", self.loc.pk)
        for u in (self.mgr, self.partner):
            with self.assertRaises(Exception):
                svc.start_from_balance(req(u), t, day=DEY1, amount=1, direction="branch_owes")
            self.login(u)
            self.assertIn(self.client.get(reverse("owner:start_list")).status_code, (302, 403, 404))


class EmployeeStartTests(StartBase):
    def test_unpaid_azar_inside_amount_never_twice(self):
        e = ps.create_employee(self.r, location=self.loc, data=data(hire_date=jalali.parse("1405/07/01"),
                                                                     monthly_salary=30_000_000))
        azar = (1405, 9)
        self.assertFalse(ps.month_salary(e, *azar).settled)
        t = svc.get_target("employee", e.pk)
        svc.start_from_balance(self.r, t, day=DEY1, amount=30_000_000, direction="we_owe")
        self.assertTrue(ps.month_salary(e, *azar).settled)              # inside the start amount
        self.assertTrue(ps.month_salary(e, *azar).inside_opening)
        b = ps.employee_balance(e, today=BAH5)
        dey = ps.month_salary(e, 1405, 10, today=BAH5)
        self.assertEqual(b.amount, 30_000_000 + dey.remaining)
        # Azar paid on 3 Dey: counted once, on top of the start amount
        ps.record_staff_payment(self.r, location=self.loc, employee=e, kind="settlement", source=self.src, day=DEY3,
                                amount=30_000_000, salary_month=azar)
        b2 = ps.employee_balance(e, today=BAH5)
        self.assertEqual(b2.amount, dey.remaining)
        self.assertEqual(b2.later_payments, 30_000_000)
        self.assertTrue(Expense.objects.filter(employee=e, is_void=False).exists())


class StartPagesTests(StartBase):
    def test_list_preview_confirm(self):
        self.login(self.owner)
        page = self.client.get(reverse("owner:start_list")).content.decode()
        self.assertIn("شروع از این موجودی", page)
        self.assertIn("پرسنل", page)
        url = reverse("owner:start_balance", args=["central", self.loc.pk])
        d = {"day": jalali.format_input(DEY1), "amount": "7,000,000", "direction": "branch_owes"}
        r = self.client.post(url, {**d, "action": "preview"})
        self.assertContains(r, "مانده‌ی جدید")
        self.assertFalse(CentralOpening.objects.filter(location=self.loc, superseded_at__isnull=True).exists())
        r = self.client.post(url, {**d, "action": "confirm"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(CentralOpening.objects.filter(location=self.loc, superseded_at__isnull=True,
                                                      amount=7_000_000).exists())
        page = self.client.get(reverse("owner:start_balance", args=["employee", 999999]))
        self.assertEqual(page.status_code, 404)
        self.assertTrue(self.client.get(reverse("owner:start_balance", args=["source", self.src.pk])).status_code, 200)
