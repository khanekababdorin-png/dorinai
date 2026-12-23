"""T-087 (owner, D-102): «خرج‌های نیاز به بررسی» (apps/branch/expense_flags.py) — the five rules, at most 5 a week,
quiet with little history, never salary / central payment, owner + partners only, «دیدم» per user. Test database only."""
import datetime

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch import expense_flags as F
from apps.branch.models import Expense, ExpenseFlagSeen, PaymentSource
from apps.branch.tests import PW, make_users

TZ = timezone.get_current_timezone()
DAY = datetime.date(2026, 12, 23)                  # a Wednesday; its Jalali week starts Saturday 2026-12-19
WS = datetime.date(2026, 12, 19)


def row(i, day, amount, cat="زغال", desc="خرید زغال", loc=1, late=0, role="branch_manager", **kw):
    r = {"id": i, "location_id": loc, "expense_date": day, "amount": amount, "description": desc, "category": cat,
         "created_at": datetime.datetime.combine(day + datetime.timedelta(days=late), datetime.time(12), TZ),
         "updated_at": None, "employee_id": None, "employee_kind": "", "created_by__role": role,
         "updated_by__role": None}
    r.update(kw)
    return r


def history(n=12, amount=10_000_000, loc=1, cat="زغال", start=1000):
    return [row(start + k, WS - datetime.timedelta(days=3 + k * 5), amount + k * 10_000, cat=cat, loc=loc,
                desc=f"{cat} هفته {k}") for k in range(n)]


class RuleTests(TestCase):
    def test_week_is_saturday_to_friday(self):
        self.assertEqual(F.week_of(DAY), (WS, WS + datetime.timedelta(days=6)))
        self.assertEqual(F.week_of(WS), (WS, WS + datetime.timedelta(days=6)))

    def test_usual_rule_and_quiet_with_little_history(self):
        week = [row(1, DAY, 60_000_000)]
        flags = F.score_expenses(week, history())
        self.assertEqual([f.rule for f in flags], ["usual"])
        self.assertIn("برابر معمول «زغال»", flags[0].reason)
        self.assertEqual(F.score_expenses(week, history(n=F.MIN_HISTORY - 1)), [])          # too little history
        self.assertEqual(F.score_expenses([row(1, DAY, 25_000_000)], history()), [])        # 2.5× = not far

    def test_other_branches_rule(self):
        hist = history(loc=2) + history(loc=3, start=2000)           # branch 1 has no own history of «زغال»
        flags = F.score_expenses([row(1, DAY, 70_000_000, loc=1)], hist)
        self.assertEqual([f.rule for f in flags], ["others"])
        self.assertIn("شعبه‌های دیگر", flags[0].reason)

    def test_duplicate_only_the_later_and_not_routine(self):
        a, b = row(1, DAY, 8_000_000, desc="خرید زغال کیسه ای"), row(2, DAY + datetime.timedelta(days=1), 8_000_000,
                                                                     desc="خريد زغال کیسه‌ای")
        flags = F.score_expenses([a, b], [])
        self.assertEqual([(f.expense_id, f.rule) for f in flags], [(2, "duplicate")])
        # the same amount + description bought every few days = routine, not a duplicate
        routine = [row(10 + k, DAY - datetime.timedelta(days=4 * (k + 1)), 8_000_000, desc="خرید زغال کیسه ای")
                   for k in range(4)]
        self.assertEqual(F.score_expenses([a, b], routine), [])
        # 2 days apart = not a duplicate
        self.assertEqual(F.score_expenses([a, row(3, DAY + datetime.timedelta(days=2), 8_000_000,
                                                  desc="خرید زغال کیسه ای")], []), [])

    def test_large_without_description(self):
        hist = history(n=40, amount=5_000_000)
        flags = F.score_expenses([row(1, DAY, 45_000_000, cat="", desc="خرید")], hist)
        self.assertEqual([f.rule for f in flags], ["no_desc"])
        self.assertEqual(F.score_expenses([row(1, DAY, 45_000_000, cat="", desc="تعمیر کامل یخچال ویترینی")], hist), [])

    def test_late_but_not_by_owner(self):
        self.assertEqual([f.rule for f in F.score_expenses([row(1, DAY - datetime.timedelta(days=20), 5_000_000,
                                                                late=20)], [])], ["late"])
        self.assertEqual(F.score_expenses([row(1, DAY - datetime.timedelta(days=20), 5_000_000, late=20,
                                               role="owner")], []), [])
        self.assertEqual(F.score_expenses([row(1, DAY, 5_000_000, late=3)], []), [])        # a few days: normal

    def test_floor_max_five_strongest_never_filled(self):
        self.assertEqual(F.score_expenses([row(1, DAY - datetime.timedelta(days=30), F.FLOOR - 1, late=30)], []), [])
        week = [row(i, DAY - datetime.timedelta(days=15 + i), 4_000_000 + i, late=15 + i, desc=f"مورد {i}")
                for i in range(1, 9)]
        week.append(row(99, DAY, 60_000_000))
        flags = F.score_expenses(week, history())
        self.assertEqual(len(flags), F.MAX_PER_WEEK)
        self.assertEqual(flags[0].expense_id, 99)                                         # strongest first
        self.assertEqual(F.score_expenses([row(1, DAY, 9_000_000)], history()), [])        # nothing unusual → empty


    def test_late_only_ranks_last(self):
        """T-083 (owner, 1405/10/03): an item that is ONLY «recorded late» comes after unusual amounts / duplicates,
        even when its own score is higher, and it is the first left out by the weekly cap."""
        hist = history(n=40, amount=5_000_000)
        late = row(1, DAY - datetime.timedelta(days=60), 5_000_000, late=60, desc="زغال دیرثبت")   # score 2.0
        weak = row(2, DAY, 21_000_000, cat="", desc="خرید")                                        # no_desc ≈ 1.92
        flags = F.score_expenses([late, weak], hist)
        self.assertEqual([(f.expense_id, f.rule) for f in flags], [(2, "no_desc"), (1, "late")])
        self.assertGreater(flags[1].score, flags[0].score)
        lates = [row(10 + i, DAY - datetime.timedelta(days=40 + i), 5_000_000 + i, late=40 + i, desc=f"مورد {i}")
                 for i in range(F.MAX_PER_WEEK)]
        flags = F.score_expenses(lates + [weak], hist)
        self.assertEqual(len(flags), F.MAX_PER_WEEK)
        self.assertEqual(flags[0].expense_id, 2)
        self.assertTrue(all(f.late_only for f in flags[1:]))


class PageTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.partner = User.objects.create_user("t_partner87", password=PW, role=Role.PARTNER)
        self.src = PaymentSource.objects.get(location=self.shahin, code="cash")
        self.today = timezone.localdate()

    def exp(self, amount, desc="خرید زغال", cat="زغال", days_ago=0, **kw):
        d = self.today - datetime.timedelta(days=days_ago)
        e = Expense.objects.create(location=self.shahin, expense_date=d, expense_time=datetime.time(10),
                                   amount=amount, description=desc, category=cat, payment_source=self.src,
                                   created_by=self.mgr, **kw)
        # recorded on its own day (otherwise the history would look like late entries of this week)
        Expense.objects.filter(pk=e.pk).update(created_at=datetime.datetime.combine(d, datetime.time(12), TZ))
        return e

    def page(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("owner:dashboard" if user.is_owner else "home:dashboard")).content.decode()

    def test_window_roles_details_and_seen(self):
        start, _ = F.week_of(self.today)
        for k in range(10):
            self.exp(10_000_000 + k, desc=f"زغال {k}", days_ago=(self.today - start).days + 3 + k * 5)
        big = self.exp(90_000_000, desc="زغال عمده")
        salary = self.exp(900_000_000, desc="تسویه حقوق علی", cat="حقوق")             # never shown
        html = self.page(self.owner)
        self.assertIn("خرج‌های نیاز به بررسی", html)
        body = html.split('id="h-flags"')[1].split("</article>")[0]
        self.assertIn("زغال عمده", body)                                   # tap: description, card, who, reason
        self.assertIn(self.src.card_label, body)
        self.assertIn(self.mgr.label, body)
        self.assertIn("برابر معمول", body)
        self.assertNotIn("تسویه حقوق", body)
        self.assertNotIn(str(salary.pk) + "/seen", body)
        self.assertIn("خرج‌های نیاز به بررسی", self.page(self.partner))
        self.assertNotIn("خرج‌های نیاز به بررسی", self.page(self.mgr))      # managers never
        # «دیدم»: a manager may not; the owner hides it for himself only; nothing else changes
        self.client.force_login(self.mgr)
        self.assertEqual(self.client.post(reverse("home:flag_seen", args=[big.pk])).status_code, 404)
        self.client.force_login(self.owner)
        r = self.client.post(reverse("home:flag_seen", args=[big.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get(reverse("home:flag_seen", args=[big.pk])).status_code, 404)    # POST only
        self.assertTrue(ExpenseFlagSeen.objects.filter(user=self.owner, expense=big).exists())
        self.assertNotIn("زغال عمده", self.page(self.owner).split('id="h-flags"')[1].split("</article>")[0])
        self.assertIn("زغال عمده", self.page(self.partner).split('id="h-flags"')[1].split("</article>")[0])
        big.refresh_from_db()
        self.assertEqual((big.amount, big.is_void), (90_000_000, False))

    def test_central_payment_expense_and_void_never_shown_and_few_queries(self):
        from apps.central.models import CentralPayment
        start, _ = F.week_of(self.today)
        for k in range(10):
            self.exp(10_000_000 + k, desc=f"زغال {k}", days_ago=(self.today - start).days + 3 + k * 5)
        paid = self.exp(95_000_000, desc="پرداخت به مرکزی")
        CentralPayment.objects.create(location=self.shahin, paid_on=self.today, amount=95_000_000,
                                      source_kind="expense", expense=paid, created_by=self.mgr)
        void = self.exp(97_000_000, desc="زغال باطل", is_void=True)
        with CaptureQueriesContext(connection) as q:
            flags = F.week_flags([self.shahin, self.fatemi], self.today, self.owner)
        self.assertEqual([f.expense_id for f in flags if f.expense_id in (paid.pk, void.pk)], [])
        self.assertLessEqual(len(q), 5)
        self.assertEqual(F.week_flags([], self.today), [])
