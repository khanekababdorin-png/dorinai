"""Smart autocomplete (apps/core/suggest.py): branch isolation, access, ranking, Persian matching, free text.
Temporary test database only."""
import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.models import Expense, PaymentSource, Receivable
from apps.branch.tests import PW, make_users
from apps.central.models import CentralInvoice
from apps.core import jalali, suggest


class SuggestTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.cash = PaymentSource.objects.get(location=self.shahin, code="cash")
        self.fsrc = PaymentSource.objects.create(location=self.fatemi, code="cash", name="نقدی فاطمی", kind="cash")
        self.login(self.mgr)

    def login(self, user):
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW})

    def exp(self, text, loc=None, void=False, n=1):
        for _ in range(n):
            Expense.objects.create(location=loc or self.shahin, expense_date=self.today, expense_time=datetime.time(9),
                                   amount=1000, description=text, payment_source=self.fsrc if loc == self.fatemi else self.cash,
                                   created_by=self.mgr, is_void=void, void_reason="اشتباه ثبت شد" if void else "")

    def get(self, key, q, branch="shahin"):
        return self.client.get(f"/branch/{branch}/suggest/{key}/", {"q": q})

    def items(self, key, q, branch="shahin"):
        r = self.get(key, q, branch)
        self.assertEqual(r.status_code, 200)
        return r.json()["suggestions"]

    def test_suggestions_from_saved_records_ranked(self):
        self.exp("خرید نان سنگک", n=1)
        self.exp("خرید نان لواش", n=3)
        self.exp("نان خشک")
        self.exp("گاز سیلندر")
        got = self.items("expense.description", "نان")
        # starts-with first, then most used
        self.assertEqual(got[0], "نان خشک")
        self.assertEqual(got[1:], ["خرید نان لواش", "خرید نان سنگک"])
        self.assertNotIn("گاز سیلندر", got)
        self.assertEqual(self.items("expense.description", "   "), [])
        self.assertEqual(self.items("expense.description", "نان خشک"), [])      # exact text: nothing to complete

    def test_void_records_never_suggested(self):
        self.exp("هزینه‌ی باطل‌شده", void=True)
        self.assertEqual(self.items("expense.description", "باطل"), [])
        self.assertEqual(self.items("void.reason", "اشتباه"), ["اشتباه ثبت شد"])

    def test_branch_isolation(self):
        self.exp("خرید یخ شاهین")
        self.exp("خرید یخ فاطمی", loc=self.fatemi)
        self.assertEqual(self.items("expense.description", "خرید یخ"), ["خرید یخ شاهین"])
        # another branch's manager cannot query Shahin at all
        self.login(self.other)
        self.assertEqual(self.get("expense.description", "خرید").status_code, 404)
        # the owner may query each branch, still scoped to the branch in the URL
        self.login(self.owner)
        self.assertEqual(self.items("expense.description", "خرید یخ"), ["خرید یخ شاهین"])

    def test_access_levels(self):
        self.exp("خرید یخ")
        cm = User.objects.create_user("t_cm", password=PW, role=Role.CENTRAL_MANAGER)
        self.login(cm)
        self.assertEqual(self.get("expense.description", "خرید").status_code, 404)
        self.client.logout()
        self.assertEqual(self.get("expense.description", "خرید").status_code, 302)        # login required
        self.login(self.mgr)
        self.assertEqual(self.get("no.such.key", "x").status_code, 404)
        self.assertEqual(self.get("source.name", "پوز").status_code, 404)                 # owner key via branch URL
        self.assertEqual(self.client.get("/owner/suggest/source.name/", {"q": "پوز"}).status_code, 403)
        self.assertEqual(self.client.post("/branch/shahin/suggest/expense.description/", {"q": "x"}).status_code, 405)
        self.login(self.owner)
        r = self.client.get("/owner/suggest/source.name/", {"q": "پوز"})
        self.assertIn("پوز EO", r.json()["suggestions"])

    def test_persian_normalisation(self):
        self.exp("خريد كيك")                                   # Arabic yeh/kaf as stored
        self.exp("پیش‌پرداخت اجاره")                           # with ZWNJ
        self.assertEqual(self.items("expense.description", "خرید کیک"[:6]), ["خريد كيك"])   # stored text unchanged
        self.assertEqual(self.items("expense.description", "پیش پرداخت"), ["پیش‌پرداخت اجاره"])
        self.assertEqual(suggest.normalize("  ۱۲۳  كاف‌ي "), "123 کاف ی")

    def test_new_free_text_always_saved_then_suggested(self):
        self.exp("خرید نان")
        src = self.cash
        r = self.client.post("/branch/shahin/expenses/new/", {
            "expense_date": jalali.format_input(self.today), "expense_time": "10:00", "amount": "5000",
            "description": "خرید نمک دریا", "payment_source": src.pk})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Expense.objects.filter(description="خرید نمک دریا").exists())
        self.assertIn("خرید نمک دریا", self.items("expense.description", "خرید"))

    def test_other_registered_fields(self):
        CentralInvoice.objects.create(location=self.shahin, invoice_date=self.today, description="مرغ منجمد",
                                      amount=5, created_by=self.mgr)
        CentralInvoice.objects.create(location=self.fatemi, invoice_date=self.today, description="مرغ تازه فاطمی",
                                      amount=5, created_by=self.owner)
        Receivable.objects.create(location=self.shahin, customer_name="آقای کریمی", amount=10, created_on=self.today,
                                  origin="legacy", created_by=self.mgr)
        self.assertEqual(self.items("invoice.description", "مرغ"), ["مرغ منجمد"])
        self.assertEqual(self.items("receivable.customer_name", "کریم"), ["آقای کریمی"])
        self.assertEqual(len(self.items("expense.description", "x")), 0)

    def test_limit(self):
        for i in range(12):
            self.exp(f"قلم {i:02d} خرید")
        self.assertEqual(len(self.items("expense.description", "خرید")), suggest.MAX_SUGGESTIONS)

    def test_forms_opt_in_and_body_scope(self):
        checks = {
            "/branch/shahin/expenses/new/": ['data-suggest="expense.description"', 'data-suggest="expense.source_note"'],
            "/branch/shahin/": ['data-suggest="expense.description"'],
            "/branch/shahin/closings/new/?shift=1": ['data-suggest="receivable.customer_name"', 'data-suggest="closing.note"'],
            "/branch/shahin/receivables/new/": ['data-suggest="receivable.customer_name"', 'data-suggest="receivable.note"'],
            "/branch/shahin/central/invoices/new/": ['data-suggest="invoice.description"', 'data-suggest="invoice.note"'],
            "/branch/shahin/files/": ['data-suggest="file.title"'],
        }
        for url, attrs in checks.items():
            page = self.client.get(url).content.decode()
            self.assertIn('data-suggest-branch="/branch/shahin/suggest/"', page, url)
            for a in attrs:
                self.assertIn(a, page, url)
        self.assertNotIn("data-suggest-owner", self.client.get("/branch/shahin/").content.decode())
        self.login(self.owner)
        page = self.client.get("/owner/sources/shahin/new/").content.decode()
        self.assertIn('data-suggest="source.name"', page)
        self.assertIn('data-suggest-owner="/owner/suggest/"', page)
