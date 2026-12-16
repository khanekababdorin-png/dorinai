"""T-043 (finance-reviewer finding of T-042): the owner's ✎ on a central payment keeps the same double-use cap as
creating one — never more than its «پوز X» row or its expense. Invented test data only."""
import datetime

from django.test import TestCase
from django.utils import timezone

from apps.branch.models import CashClosing, Expense, PaymentSource
from apps.branch.tests import closing_post, make_users
from apps.central.models import CentralPayment
from apps.core import jalali


class OwnerPencilPaymentCapTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.d = jalali.format_input(self.today)

    def edit(self, p, amount):
        self.client.force_login(self.owner)
        page = self.client.get(f"/owner/record/central_payment/{p.pk}/")
        self.assertEqual(page.status_code, 200)
        post = {k: ("" if v is None else v) for k, v in page.context["form"].initial.items()}
        post.update({"save": "1", "amount": str(amount), "paid_on": str(self.today), "next": "/owner/"})
        return self.client.post(f"/owner/record/central_payment/{p.pk}/", post, follow=True)

    def test_expense_source_cap_on_owner_edit(self):
        src = PaymentSource.objects.filter(location=self.shahin, is_active=True).first()
        e = Expense.objects.create(location=self.shahin, expense_date=self.today, expense_time=datetime.time(9),
                                   amount=1_000_000, description="خرید تست", payment_source=src, created_by=self.mgr)
        p1 = CentralPayment.objects.create(location=self.shahin, paid_on=self.today, amount=600_000, expense=e,
                                           source_kind="expense", created_by=self.mgr)
        CentralPayment.objects.create(location=self.shahin, paid_on=self.today, amount=400_000, expense=e,
                                      source_kind="expense", created_by=self.mgr)
        r = self.edit(p1, 700_000)                                   # 700k + 400k > 1,000k: refused
        self.assertContains(r, "دو بار حساب نمی‌شود")
        p1.refresh_from_db()
        self.assertEqual(p1.amount, 600_000)
        self.edit(p1, 500_000)                                       # within the cap: saved
        p1.refresh_from_db()
        self.assertEqual(p1.amount, 500_000)

    def test_person_pos_cap_on_owner_edit(self):
        self.client.force_login(self.mgr)
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.d, 1))
        c = CashClosing.objects.get()
        # the report's automatic settlements already use the rows; take them out of the count so the whole row is free
        CentralPayment.objects.update(is_void=True)
        line = c.person_lines.filter(superseded_at__isnull=True).first()
        self.assertIsNotNone(line)
        row_total = sum(l.amount for l in c.person_lines.filter(superseded_at__isnull=True, person=line.person))
        p = CentralPayment.objects.create(location=self.shahin, paid_on=self.today, amount=1000, closing=c,
                                          source_kind="person_pos", person=line.person, created_by=self.mgr)
        self.edit(p, row_total + 1)                                  # above the «پوز X» row: refused
        p.refresh_from_db()
        self.assertEqual(p.amount, 1000)
        self.edit(p, row_total)
        p.refresh_from_db()
        self.assertEqual(p.amount, row_total)

    def test_person_pos_cap_counts_only_central_account_rows(self):
        """finance-reviewer T-043 BLOCKER: a row NOT on a central account is never room for a central payment."""
        self.client.force_login(self.mgr)
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.d, 1))
        c = CashClosing.objects.get()
        CentralPayment.objects.update(is_void=True)
        line = c.person_lines.filter(superseded_at__isnull=True).first()
        central_total = line.amount
        p = CentralPayment.objects.create(location=self.shahin, paid_on=self.today, amount=1000, closing=c,
                                          source_kind="person_pos", person=line.person, created_by=self.mgr)
        # the same person's row moved off the central account: all rows together still look large enough
        type(line).objects.filter(pk=line.pk).update(account=None)
        r = self.edit(p, central_total)
        self.assertContains(r, "دو بار حساب")
        p.refresh_from_db()
        self.assertEqual(p.amount, 1000)

    def test_payment_date_stays_on_its_source_day(self):
        src = PaymentSource.objects.filter(location=self.shahin, is_active=True).first()
        e = Expense.objects.create(location=self.shahin, expense_date=self.today, expense_time=datetime.time(9),
                                   amount=1_000_000, description="خرید تست", payment_source=src, created_by=self.mgr)
        p = CentralPayment.objects.create(location=self.shahin, paid_on=self.today, amount=500_000, expense=e,
                                          source_kind="expense", created_by=self.mgr)
        self.client.force_login(self.owner)
        page = self.client.get(f"/owner/record/central_payment/{p.pk}/")
        post = {k: ("" if v is None else v) for k, v in page.context["form"].initial.items()}
        post.update({"save": "1", "amount": "500000", "next": "/owner/",
                     "paid_on": str(self.today - datetime.timedelta(days=1))})
        self.client.post(f"/owner/record/central_payment/{p.pk}/", post)
        p.refresh_from_db()
        self.assertEqual(p.paid_on, self.today)

    def test_link_markers_not_editable(self):
        from apps.owner.record_edit import editable_fields
        self.assertNotIn("auto_expense", editable_fields(CentralPayment))
        self.assertNotIn("staff_split", editable_fields(Expense))
