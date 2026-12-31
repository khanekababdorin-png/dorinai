"""T-107d part 3 (owner, D-129): «جمع هر هزینه در ماه» — the total is the sum of the listed payments. Invented data."""
from datetime import time

from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.expense_month import month_titles
from apps.branch.models import Expense
from apps.parties.tests_t013_flow import BRANCHES, PW, Base
from apps.personnel import services as ps

URL = "/home/expense-month/"


class ExpenseMonthTests(Base):
    def setUp(self):
        super().setUp()
        self.month = ps.month_of(timezone.localdate())
        self.first, self.last = ps.month_bounds(*self.month)
        self.before = ps.month_bounds(*ps.shift_month(*self.month, -1))
        self.src = {c: self.bank_source(self.locs[c])[0] for c in BRANCHES}

    def pay(self, code, amount, text, day=None, category="", void=False):
        return Expense.objects.create(location=self.locs[code], expense_date=day or self.first, expense_time=time(10), amount=amount,
                                      description=text, category=category, payment_source=self.src[code],
                                      created_by=self.owner, is_void=void)

    def titles(self, q="", days=None):
        return {t.text: t for t in month_titles(*(days or (self.first, self.last)), q)}

    def test_total_is_the_sum_of_the_listed_payments(self):
        for n, code in enumerate(BRANCHES, 1):
            self.pay(code, n * 1_000_000, "نان آزمون")
            self.pay(code, 500_000, "نان آزمون", day=self.last)
            self.pay(code, 9_000_000, "نان آزمون", void=True)                                  # voided: never
            self.pay(code, 7_000_000, "نان آزمون", day=self.before[1])                         # another month
        t = self.titles("نان آزمون")["نان آزمون"]
        self.assertEqual(t.total, 7_500_000)
        self.assertEqual(t.total, sum(e.amount for e in t.rows))
        self.assertEqual({loc.code: n for loc, n in t.branches}, {c: n * 1_000_000 + 500_000 for n, c in enumerate(BRANCHES, 1)})
        self.assertEqual(sum(n for _loc, n in t.branches), t.total)
        self.assertEqual(len({e.pk for e in t.rows}), 6)
        e = t.rows[0]
        e.is_void = True
        e.save()
        self.assertEqual(self.titles("نان آزمون")["نان آزمون"].total, 7_500_000 - e.amount)
        every = month_titles(self.first, self.last)
        self.assertEqual(sum(x.total for x in every),
                         sum(Expense.objects.filter(is_void=False, expense_date__range=(self.first, self.last)).values_list("amount", flat=True)))

    def test_similar_titles_stay_apart_exact_first(self):
        self.pay("fatemi", 10, "نان سنگک")
        self.pay("fatemi", 20, "نان")
        self.pay("shahin", 5_000, "خرید روزانه", category="نان")
        self.pay("shahin", 40, "ذغال")
        got = month_titles(self.first, self.last, "نان")
        self.assertEqual([(t.text, t.total) for t in got], [("نان", 20), ("خرید روزانه", 5_000), ("نان سنگک", 10)])
        self.assertEqual([t.text for t in month_titles(self.first, self.last, "زغال")], ["ذغال"])        # one letter
        self.assertEqual(month_titles(self.first, self.last, "برق"), [])

    def test_only_owner_and_partners_and_read_only(self):
        self.pay("shahin", 1_234_567, "نان آزمون")
        partner = User.objects.create_user("t107d_partner", password=PW, role=Role.PARTNER)
        n = Expense.objects.count()
        for user in (self.owner, partner):
            self.client.force_login(user)
            r = self.client.get(URL, {"q": "نان آزمون"})
            self.assertContains(r, "۱٬۲۳۴٬۵۶۷")
            self.assertContains(self.client.get(URL, {"m": "9999/77", "q": "هیچ"}), "ثبت نشده است")
            home = self.client.get("/", follow=True)
            self.assertContains(home, URL)
        for user in (self.mgr["shahin"], self.cm):
            self.client.force_login(user)
            self.assertEqual(self.client.get(URL).status_code, 404)
            self.assertNotContains(self.client.get("/", follow=True), URL)
        self.client.logout()
        self.assertEqual(self.client.get(URL).status_code, 302)
        self.assertEqual(Expense.objects.count(), n)
        self.assertEqual(reverse("home:expense_month"), URL)
