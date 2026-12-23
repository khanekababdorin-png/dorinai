"""Owner oversight of expenses (apps/branch/review.py): never waits or blocks, per-branch status, standing approval,
audit, and no effect on any financial figure. T-087 (D-102): the owner's approval (decide / revoke, pages, counts) is
removed — old decisions are simulated directly in the database. Temporary test database only."""
import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.branch import review, services
from apps.branch.models import Expense, ExpenseReview, PaymentSource, StandingApproval
from apps.branch.tests import PW, make_users
from apps.central import services as central_services
from apps.central.models import CentralPayment
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.finance import services as finance_services

S = ExpenseReview.Status


class ExpenseReviewTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.today_s = jalali.format_input(self.today)
        self.cash = PaymentSource.objects.get(location=self.shahin, code="cash")
        self.login(self.mgr)

    def login(self, user):
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW})

    def add(self, description, amount="100000", confirm=True):
        data = {"expense_date": self.today_s, "expense_time": "10:00", "amount": amount, "description": description,
                "payment_source": self.cash.pk}
        if confirm:     # T-036: these tests repeat the same expense on purpose -> already «باز هم ثبت شود»
            data["confirm_duplicate"] = "1"
        r = self.client.post("/branch/shahin/expenses/new/", data)
        self.assertEqual(r.status_code, 302)            # saved immediately: never waits for the owner
        return Expense.objects.latest("id")

    def decide(self, rv, decision, note=""):
        """T-087: an OLD owner decision (made before the approval step was removed), written directly."""
        ExpenseReview.objects.filter(pk=rv.pk).update(status=decision, note=note, decided_by=self.owner,
                                                       decided_at=timezone.now())
        if decision == S.STANDING:
            StandingApproval.objects.create(location=rv.location, key=rv.key, label=rv.expense.description,
                                            granted_by=self.owner)
            ExpenseReview.objects.filter(location=rv.location, key=rv.key, status=S.PENDING).update(status=S.COVERED)

    def test_expense_saved_without_waiting_and_marked_first(self):
        e = self.add("خرید ذغال")
        self.assertEqual(e.review.status, S.PENDING)
        self.assertTrue(e.review.is_first)
        self.assertEqual(services.day_summary(self.shahin, self.today).expenses, 100000)   # already in the totals
        r = self.client.post("/branch/shahin/expenses/new/", {          # T-036: likely duplicate -> warning first
            "expense_date": self.today_s, "expense_time": "10:00", "amount": "100000", "description": "خريد ذغال",
            "payment_source": self.cash.pk})
        self.assertContains(r, "احتمالاً این هزینه قبلاً ثبت شده است")
        e2 = self.add("خريد ذغال", confirm=True)         # same description (Arabic yeh): same key, not first
        self.assertEqual((e2.review.status, e2.review.is_first), (S.PENDING, False))
        self.assertEqual(e2.review.key, e.review.key)

    def test_reject_never_blocks_deletes_or_changes_figures(self):
        e = self.add("خرید ذغال", "500000")
        before = (services.day_summary(self.shahin, self.today).expenses,
                  finance_services.source_status(self.cash, self.today).computed)
        self.login(self.owner)
        self.decide(e.review, S.REJECTED, "گران است")
        e.refresh_from_db()
        self.assertEqual((e.review.status, e.is_void, e.amount), (S.REJECTED, False, 500000))
        after = (services.day_summary(self.shahin, self.today).expenses,
                 finance_services.source_status(self.cash, self.today).computed)
        self.assertEqual(before, after)
        # still usable as a payment source to central, counted once
        self.login(self.mgr)
        r = self.client.post(f"/branch/shahin/central/payments/new/?date={self.today_s}", {
            "date": self.today_s, "pay_source": [f"e:{e.pk}"], "pay_amount": ["200000"], "pay_note": [""]})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(CentralPayment.objects.get().expense, e)
        self.assertEqual(finance_services.source_status(self.cash, self.today).computed, before[1])
        self.assertEqual(services.day_summary(self.shahin, self.today).expenses, 300000)  # settlement rule unchanged
        # later expenses of a rejected description are still recorded (and sent for review)
        self.assertEqual(self.add("خرید ذغال").review.status, S.PENDING)

    def test_standing_approval_covers_later_and_pending_same_branch(self):
        e1, e2 = self.add("خرید یخ"), self.add("خرید یخ")
        self.login(self.owner)
        self.decide(e1.review, S.STANDING)
        e1.review.refresh_from_db(); e2.review.refresh_from_db()
        self.assertEqual((e1.review.status, e2.review.status), (S.STANDING, S.COVERED))
        self.assertTrue(StandingApproval.objects.filter(location=self.shahin, revoked_at__isnull=True).exists())
        self.login(self.mgr)
        self.assertEqual(self.add("  خرید   یخ ").review.status, S.COVERED)     # normalised spacing
        self.assertEqual(self.add("خرید نان").review.status, S.PENDING)         # another description

    def test_branch_independence(self):
        e = self.add("خرید یخ")
        self.login(self.owner)
        self.decide(e.review, S.STANDING)
        # the same description in Fatemi is NOT covered by Shahin's approval
        src = PaymentSource.objects.get(location=self.fatemi, code="cash")          # configured by branch/0012
        fe = Expense.objects.create(location=self.fatemi, expense_date=self.today, expense_time=datetime.time(9),
                                    amount=1000, description="خرید یخ", payment_source=src, created_by=self.other)
        req = self.client.get("/owner/").wsgi_request
        req.user = self.other
        rv = review.on_expense_saved(req, fe)
        self.assertEqual((rv.status, rv.is_first), (S.PENDING, True))
        shahrara = Location.objects.get(code="shahrara")
        self.assertFalse(review.active_standing(shahrara, rv.key))

    def test_t087_approval_removed_everywhere(self):
        e = self.add("خرید ذغال")
        self.assertEqual(e.review.status, S.PENDING)
        self.assertEqual(e.review.get_status_display(), "بررسی‌نشده")              # kept for a later AI review
        self.assertFalse(hasattr(review, "decide") or hasattr(review, "revoke") or hasattr(review, "pending_count"))
        self.login(self.owner)
        for url in ("/owner/expense-reviews/", f"/owner/expense-reviews/{e.pk}/",
                    f"/owner/expense-reviews/{e.review.pk}/decide/", "/owner/exit-reviews/"):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(f"/owner/expense-reviews/{e.review.pk}/decide/",
                                          {"decision": "approved"}).status_code, 404)
        home = self.client.get("/owner/").content.decode()
        self.assertNotIn("بررسی خرج‌ها", home)                                   # no menu item, count or chip
        self.assertNotIn("بررسی خروج‌ها", home)
        self.assertNotIn("expense-reviews", home)
        e.review.refresh_from_db()
        self.assertEqual(e.review.status, S.PENDING)                             # never marked approved

    def test_owner_expense_not_sent_for_review_and_edit_resets(self):
        self.login(self.owner)
        e = self.add("خرید مالک")
        self.assertEqual(e.review.status, S.NOT_REQUIRED)
        self.login(self.mgr)
        e2 = self.add("خرید ذغال")
        self.login(self.owner)
        self.decide(e2.review, S.APPROVED)
        self.login(self.mgr)
        # changing only the amount keeps the decision; changing the description sends it for review again
        self.client.post(f"/branch/shahin/expenses/{e2.pk}/edit/", {"expense_date": self.today_s, "expense_time": "10:00",
                         "amount": "150000", "description": "خرید ذغال", "payment_source": self.cash.pk})
        e2.review.refresh_from_db()
        self.assertEqual(e2.review.status, S.APPROVED)
        self.client.post(f"/branch/shahin/expenses/{e2.pk}/edit/", {"expense_date": self.today_s, "expense_time": "10:00",
                         "amount": "150000", "description": "خرید زغال سنگ", "payment_source": self.cash.pk})
        e2.review.refresh_from_db()
        self.assertEqual(e2.review.status, S.PENDING)
        self.assertTrue(AuditLog.objects.filter(action="expense_review.reset").exists())

    def test_central_balance_untouched(self):
        e = self.add("خرید ذغال", "500000")
        self.login(self.owner)
        b0 = central_services.balance(self.shahin).balance
        self.decide(e.review, S.REJECTED)
        self.assertEqual(central_services.balance(self.shahin).balance, b0)
