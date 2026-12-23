"""Owner oversight of expenses (apps/branch/review.py): never waits or blocks, per-branch status, standing approval,
revoke, audit, and no effect on any financial figure. Temporary test database only."""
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
        return self.client.post(f"/owner/expense-reviews/{rv.pk}/decide/", {"decision": decision, "note": note})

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

    def test_revoke_sends_later_ones_back_to_review(self):
        e = self.add("خرید یخ")
        self.login(self.owner)
        self.decide(e.review, S.STANDING)
        sa = StandingApproval.objects.get()
        r = self.client.post(f"/owner/standing-approvals/{sa.pk}/revoke/", {"reason": "باید دوباره بررسی شود"})
        self.assertEqual(r.status_code, 302)
        sa.refresh_from_db()
        self.assertTrue(sa.revoked_at)                                         # kept, not deleted
        e.review.refresh_from_db()
        self.assertEqual(e.review.status, S.STANDING)                          # earlier decision unchanged
        self.login(self.mgr)
        self.assertEqual(self.add("خرید یخ").review.status, S.PENDING)
        self.assertTrue(AuditLog.objects.filter(action="standing_approval.revoke", object_id=str(sa.pk)).exists())

    def test_decisions_audited_and_owner_only(self):
        e = self.add("خرید ذغال")
        for u in (self.mgr, self.other):
            self.login(u)
            self.assertEqual(self.decide(e.review, S.APPROVED).status_code, 403)
            self.assertEqual(self.client.get("/owner/expense-reviews/").status_code, 403)
        e.review.refresh_from_db()
        self.assertEqual(e.review.status, S.PENDING)
        req = self.client.get("/").wsgi_request
        with self.assertRaises(services.BusinessError):
            review.decide(req, e.review, S.APPROVED)                           # service refuses too
        self.login(self.owner)
        self.decide(e.review, S.APPROVED, "درست است")
        self.decide(e.review, S.REJECTED, "بعداً معلوم شد اشتباه است")       # a decision can be changed, with history
        logs = AuditLog.objects.filter(action="expense_review.decide", object_id=str(e.review.pk)).order_by("id")
        self.assertEqual([(l.before["status"], l.after["status"]) for l in logs],
                         [("pending", "approved"), ("approved", "rejected")])
        self.assertTrue(all(l.actor == self.owner for l in logs))
        e.review.refresh_from_db()
        self.assertEqual((e.review.decided_by, e.review.note), (self.owner, "بعداً معلوم شد اشتباه است"))

    def test_owner_pages_list_status_date_history(self):
        e = self.add("خرید ذغال")
        self.login(self.owner)
        page = self.client.get("/owner/expense-reviews/").content.decode()
        self.assertIn("خرید ذغال", page)
        self.assertIn("در انتظار بررسی مالک", page)
        self.assertIn("فعلاً مورد تأیید هست", page)
        self.assertIn("بررسی خرج‌ها (۱)", page)                                # menu badge
        self.assertIn('href="/owner/expense-reviews/">خرج <b>۱</b>', self.client.get("/owner/").content.decode())   # T-084: «منتظر شما»
        self.decide(e.review, S.APPROVED)
        row = f'href="/owner/expense-reviews/{e.pk}/"'
        self.assertNotIn(row, self.client.get("/owner/expense-reviews/").content.decode())        # pending list
        self.assertIn(row, self.client.get("/owner/expense-reviews/?status=all").content.decode())
        detail = self.client.get(f"/owner/expense-reviews/{e.pk}/").content.decode()
        self.assertIn("ثبت هزینه", detail)
        self.assertIn("تصمیم مالک درباره‌ی خرج", detail)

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
