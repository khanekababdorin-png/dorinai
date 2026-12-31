"""
Acceptance tests for the owner dashboard and the Shahin manager dashboard.
They run against a temporary test database that Django creates and destroys — never real data.

    python manage.py test
"""
import datetime
import re

from django.contrib.auth.hashers import identify_hasher
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.core.money import format_amount, parse_amount
from apps.core.testing import REAL_HASH
from .models import (CashClosing, CashClosingPersonLine, CashFieldDef, Expense, PaymentSource, PersonAccount,
                     Receivable, ReceivablePayment)
from . import services

PW = "Test-Only-Pass-9182"   # test database only


def make_users():
    shahin = Location.objects.get(code="shahin")
    fatemi = Location.objects.get(code="fatemi")
    owner = User.objects.create_user("t_owner", password=PW, role=Role.OWNER)
    mgr = User.objects.create_user("t_shahin", password=PW, role=Role.BRANCH_MANAGER, location=shahin,
                                   exit_access="full")   # T-074: tests written before D-093
    other = User.objects.create_user("t_fatemi", password=PW, role=Role.BRANCH_MANAGER, location=fatemi,
                                   exit_access="full")   # T-074: tests written before D-093
    return owner, mgr, other, shahin, fatemi


def legacy_closings(testcase):
    """Closings behave like HISTORIC closings (before T-014, auto_barat False): no automatic barat, «پوز X» rows are
    settled with central by hand (barat). Used by the older tests of that path, which is still valid for history."""
    from unittest import mock
    p = mock.patch("apps.parties.services.sync_closing_barats", lambda request, closing: None)
    p.start()
    testcase.addCleanup(p.stop)


def shahin_person(name):
    return PersonAccount.objects.get(location__code="shahin", name=name)


def closing_post(date_str, shift, **over):
    """The entered fields of Shahin's form (the 3 totals are calculated by the software).
    POS 30,000,000 + deposits 4,000,000 (incl. 1,000,000 in four «اشخاص» rows) + cash 3,000,000 = 37,000,000;
    returns 500,000 -> کل صندوق 37,500,000, صندوق بعد از مرجوعی (= sales) 37,000,000, کسر و اضافه +1,000,000."""
    persons = [shahin_person(n).pk for n in ("آقای قاسمی", "آقای حامدی", "آقای حیرانی", "آقای آرش")]
    data = {"business_date": date_str, "shift": str(shift),
            "f_pos_eo": "10,000,000", "f_pos_pm": "۲۰۰۰۰۰۰۰", "f_deposit_omid": "1000000",
            "f_deposit_meysam": "2000000", "f_cash_received": "3000000",
            "pl_person": [str(p) for p in persons], "pl_amount": ["100000", "200000", "300000", "400000"],
            # T-014a: all four rows «بابت حساب مرکزی» (as before T-014a; only «آقای آرش» also has a Shahin account)
            "pl_target": ["central"] * 4,
            "f_returned_receipts": "500000", "f_total_receipts": "36000000", "note": ""}
    data.update(over)
    return data


NO_PL = {"pl_person": [], "pl_amount": [], "pl_target": []}     # T-024: a report without «اشخاص» rows


class UnitTests(TestCase):
    def test_jalali_roundtrip(self):
        self.assertEqual(jalali.gregorian_to_jalali(2026, 12, 9), (1405, 9, 18))
        self.assertEqual(jalali.gregorian_to_jalali(2025, 3, 21), (1404, 1, 1))
        self.assertEqual(jalali.parse("۱۴۰۵/۰۹/۱۸"), datetime.date(2026, 12, 9))
        d = datetime.date(2020, 1, 1)
        for _ in range(2000):
            self.assertEqual(jalali.parse(jalali.format_input(d)), d)
            d += datetime.timedelta(days=1)
        with self.assertRaises(ValueError):
            jalali.parse("1405/07/31")

    def test_amount_parse_format(self):
        self.assertEqual(parse_amount("۱٬۲۵۰٬۰۰۰"), 1250000)
        self.assertEqual(parse_amount("1,250,000"), 1250000)
        self.assertEqual(parse_amount("−۵۰۰", allow_negative=True), -500)
        for bad in ("12.5", "abc", ""):
            with self.assertRaises(ValueError):
                parse_amount(bad)
        with self.assertRaises(ValueError):
            parse_amount("-5")
        self.assertEqual(format_amount(-1234567), "−۱٬۲۳۴٬۵۶۷")

    def test_shahin_configuration_exact(self):
        shahin = Location.objects.get(code="shahin")
        labels = list(CashFieldDef.objects.filter(location=shahin, is_active=True).values_list("label", flat=True))
        self.assertEqual(labels, [
            "گزارش پوز تجمیعی EO", "گزارش پوز تجمیعی PM", "مجموع واریزی آقا امید", "مجموع واریزی آقا میثم",
            "مجموع دریافتی نقدی", "اشخاص", "وجه مانده",
            "پرداختی وجه مانده", "فیش مرجوعی", "کل صندوق", "صندوق بعد از مرجوعی", "کل فیش", "کسر و اضافه"])
        sources = list(PaymentSource.objects.filter(location=shahin, is_active=True).values_list("name", flat=True))
        # 1405/09/21: «سایر موارد» deactivated (kept for older expenses), «منبع نقدی» added.
        self.assertEqual(sources, ["پوز EO", "پوز PM شاهین", "واریزی آقا امید", "واریزی آقا میثم", "منبع نقدی"])
        # «اشخاص» of Shahin (owner decision 1405/09/20). T-014 (D-032): every central supplier's «پوز X» also exists
        # in the other branches (data migration parties/0009), linked to the same central account.
        persons = list(PersonAccount.objects.filter(location=shahin, is_active=True).values_list("name", flat=True))
        self.assertEqual(persons, ["آقای قاسمی", "آقای حامدی", "آقای حیرانی", "آقای آرش", "آقای توکلی"])
        for code in ("shahrara", "fatemi"):
            others = PersonAccount.objects.filter(location__code=code)
            self.assertEqual(sorted(others.values_list("name", flat=True)), sorted(persons))
            # T-014a (D-033): «آقای آرش» and «آقای توکلی» default to the branch's own account; the rest are central
            self.assertEqual({p.name for p in others if not p.account.is_central}, {"آقای آرش", "آقای توکلی"})
        f = CashFieldDef.objects.get(location=shahin, code="person_accounts")
        self.assertEqual((f.kind, f.role), ("person_lines", "deposit"))
        # The old fixed fields are only deactivated (kept), never deleted.
        self.assertEqual(CashFieldDef.objects.filter(location=shahin, code__startswith="acct_", is_active=False).count(), 4)
        self.assertFalse(CashFieldDef.objects.filter(code="acct_ghasemi").exclude(location=shahin).exists())


@override_settings(PASSWORD_HASHERS=REAL_HASH)
class FlowTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.today_s = jalali.format_input(self.today)

    def login(self, user):
        self.client.logout()
        r = self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW})
        self.assertEqual(r.status_code, 302, "login should redirect")

    # 1. login -------------------------------------------------------------
    def test_01_login_redirects_by_role(self):
        r = self.client.post(reverse("accounts:login"), {"username": "t_owner", "password": PW}, follow=True)
        self.assertContains(r, "منتظر شما")                                 # T-084: the new home
        self.client.logout()
        r = self.client.post(reverse("accounts:login"), {"username": "t_shahin", "password": PW}, follow=True)
        self.assertEqual(r.request["PATH_INFO"], "/home/")     # T-084: lands on the new home (was T-028 «گزارش صندوق»)
        self.assertContains(r, "شعبه شاهین")

    def test_01b_wrong_password_and_lockout(self):
        for _ in range(5):
            r = self.client.post(reverse("accounts:login"), {"username": "t_shahin", "password": "wrong"})
            self.assertContains(r, "نام کاربری یا رمز عبور درست نیست")
        r = self.client.post(reverse("accounts:login"), {"username": "t_shahin", "password": PW})
        self.assertContains(r, "متوقف شده است")      # locked even with the right password
        self.assertFalse("_auth_user_id" in self.client.session)

    def test_01c_no_public_signup_and_login_required(self):
        self.assertEqual(self.client.get("/accounts/signup/").status_code, 404)
        for url in ("/", "/owner/", "/branch/shahin/", "/accounts/users/"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/accounts/login/", r["Location"])

    # 2. branch isolation ---------------------------------------------------
    def test_02_manager_sees_only_shahin(self):
        self.login(self.mgr)
        self.assertEqual(self.client.get("/branch/shahin/").status_code, 200)
        for url in ("/branch/fatemi/", "/branch/shahrara/", "/branch/fatemi/expenses/", "/owner/",
                    "/owner/audit/", "/accounts/users/", "/accounts/users/new/"):
            self.assertIn(self.client.get(url).status_code, (403, 404), url)
        page = self.client.get("/branch/shahin/").content.decode()
        self.assertNotIn("فاطمی", page)
        self.assertNotIn("شهرآرا", page)

    def test_02b_other_branch_manager_cannot_read_or_write_shahin(self):
        e = Expense.objects.create(location=self.shahin, expense_date=self.today, expense_time=datetime.time(10),
                                   amount=1000, description="x",
                                   payment_source=PaymentSource.objects.filter(location=self.shahin).first(),
                                   created_by=self.mgr)
        self.login(self.other)   # Fatemi manager (Fatemi dashboard not enabled yet)
        self.assertEqual(self.client.get("/branch/shahin/").status_code, 404)
        self.assertEqual(self.client.get(f"/branch/shahin/expenses/{e.pk}/edit/").status_code, 404)
        r = self.client.post("/branch/shahin/expenses/new/", {})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(Expense.objects.count(), 1)

    def test_02c_manager_cannot_use_another_branch_payment_source(self):
        foreign = PaymentSource.objects.create(location=self.fatemi, code="x", name="منبع فاطمی")
        self.login(self.mgr)
        r = self.client.post("/branch/shahin/expenses/new/", {
            "expense_date": self.today_s, "expense_time": "12:00", "amount": "1000", "description": "a",
            "payment_source": foreign.pk})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Expense.objects.count(), 0)

    def test_02d_central_manager_has_no_financial_access(self):
        """Since T-012 the central manager has ONE dashboard (central invoices); still no branch page, owner page,
        sales, cash, expenses or balance."""
        cm = User.objects.create_user("t_central", password=PW, role=Role.CENTRAL_MANAGER)
        self.login(cm)
        for url in ("/branch/shahin/", "/branch/shahin/expenses/", "/branch/shahin/closings/",
                    "/branch/shahin/receivables/", "/owner/", "/owner/audit/", "/accounts/users/"):
            self.assertIn(self.client.get(url).status_code, (403, 404), url)
        page = self.client.get("/", follow=True).content.decode()
        self.assertIn("فاکتورهای مرکزی", page)
        # (Superseded 1405/09/26 (2026-12-17), T-055 / D-042: «بدهی شعبه به مرکزی» is now shown to the central manager.)
        # T-092 (owner, D-108): «فروش به شعبه» (central's item invoice form) is not branch sales — that label is removed first
        page = page.replace("فروش به شعبه", "")
        for word in ("مانده", "فروش", "صندوق"):
            self.assertNotIn(word, page, word)

    # 3. expenses ----------------------------------------------------------
    def test_03_expense_create_list_total_and_history(self):
        self.login(self.mgr)
        src = PaymentSource.objects.get(location=self.shahin, code="deposit_omid")
        for amt, desc in (("۱٬۵۰۰٬۰۰۰", "خرید نان"), ("2500000", "گاز")):
            r = self.client.post("/branch/shahin/expenses/new/", {
                "expense_date": self.today_s, "expense_time": "13:45", "amount": amt,
                "description": desc, "payment_source": src.pk, "next": "dashboard"})
            self.assertEqual(r.status_code, 302)
        page = self.client.get("/branch/shahin/sources/").content.decode()   # T-007: expenses are on tab 2
        self.assertIn("خرید نان", page)
        self.assertIn("۴٬۰۰۰٬۰۰۰", page)   # daily total
        e = Expense.objects.get(description="گاز")
        self.assertEqual(e.created_by, self.mgr)
        # edit and void are recorded
        self.client.post(f"/branch/shahin/expenses/{e.pk}/edit/", {
            "expense_date": self.today_s, "expense_time": "14:00", "amount": "3000000", "description": "گاز",
            "payment_source": src.pk})
        self.client.post(f"/branch/shahin/expenses/{e.pk}/void/", {"reason": "ثبت تکراری"})
        e.refresh_from_db()
        self.assertTrue(e.is_void)
        actions = list(AuditLog.objects.filter(object_type="Expense", object_id=str(e.pk))
                       .order_by("id").values_list("action", flat=True))
        self.assertEqual(actions, ["expense.create", "expense.update", "expense.void"])
        self.assertEqual(services.day_summary(self.shahin, self.today).expenses, 1500000)

    def test_03b_other_source_requires_note_and_sources_are_separate(self):
        self.login(self.mgr)
        # A source that requires a note (configuration flag, not a hardcoded name).
        noted = PaymentSource.objects.create(location=self.shahin, code="t_note", name="آزمون توضیح",
                                             requires_note=True, sort_order=99)
        r = self.client.post("/branch/shahin/expenses/new/", {
            "expense_date": self.today_s, "expense_time": "10:00", "amount": "1000", "description": "x",
            "payment_source": noted.pk})
        self.assertContains(r, "توضیح منبع پرداخت را بنویسید")
        omid = PaymentSource.objects.get(location=self.shahin, code="deposit_omid")
        meysam = PaymentSource.objects.get(location=self.shahin, code="deposit_meysam")
        self.assertNotEqual(omid.pk, meysam.pk)

    # 4. two shifts --------------------------------------------------------
    def test_04_two_shifts_are_separate(self):
        self.login(self.mgr)
        r1 = self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.today_s, 1))
        self.assertEqual(r1.status_code, 302, r1.content.decode()[:3000] if r1.status_code != 302 else "")
        r2 = self.client.post("/branch/shahin/closings/new/?shift=2",
                              closing_post(self.today_s, 2, f_pos_eo="23000000"))
        self.assertEqual(r2.status_code, 302)
        c1 = CashClosing.objects.get(location=self.shahin, business_date=self.today, shift=1)
        c2 = CashClosing.objects.get(location=self.shahin, business_date=self.today, shift=2)
        self.assertEqual(services.closing_amounts(c1)["total_register"], 37500000)
        self.assertEqual(services.closing_amounts(c2)["total_register"], 50500000)
        self.assertEqual(services.closing_amounts(c1)["over_short"], 1500000)  # T-037 (D-047): کل صندوق − کل فیش, مرجوعی not taken out
        self.assertEqual(services.closing_amounts(c1)["person_accounts"], 1000000)
        self.assertEqual(c1.created_by, self.mgr)
        # a second "new" for shift 1 on the same day cannot overwrite it
        r = self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.today_s, 1, f_pos_eo="1"))
        self.assertContains(r, "قبلاً ثبت شده")
        self.assertEqual(services.closing_amounts(c1)["total_register"], 37500000)

    def test_04b_empty_amount_is_zero(self):
        """Owner decision 1405/09/21: an empty amount field counts as zero and never blocks saving."""
        self.login(self.mgr)
        data = closing_post(self.today_s, 1)
        data["f_pos_eo"] = ""
        r = self.client.post("/branch/shahin/closings/new/?shift=1", data)
        self.assertEqual(r.status_code, 302)
        a = services.closing_amounts(CashClosing.objects.get())
        self.assertEqual(a["pos_eo"], 0)
        self.assertEqual(a["total_register"], 27500000)
        # an invalid value (not empty) is still an error
        data = closing_post(self.today_s, 2, f_pos_eo="abc")
        self.assertContains(self.client.post("/branch/shahin/closings/new/?shift=2", data), "فقط باید عدد صحیح")

    # receivables + sales formula -----------------------------------------
    def test_04c_receivables_and_sales_formula(self):
        self.login(self.mgr)
        # Shift 1: a new anonymous debt of 2,000,000 and one with a name.
        data = closing_post(self.today_s, 1)
        data.update({"rc_name": ["", "علی"], "rc_phone": ["", "09120000000"], "rc_amount": ["2000000", "1000000"]})
        self.assertEqual(self.client.post("/branch/shahin/closings/new/?shift=1", data).status_code, 302)
        c1 = CashClosing.objects.get(shift=1)
        a = services.closing_amounts(c1)
        self.assertEqual(a["receivable_created"], 3000000)
        self.assertEqual(a["receivable_paid"], 0)
        # sales = 37,000,000 − 0 + 3,000,000 (+ 500,000 − 500,000 returns)
        self.assertEqual(services.closing_sales(c1), 40000000)

        # Shift 2: Ali pays 400,000 of his 1,000,000 debt (partial settlement).
        ali = Receivable.objects.get(customer_name="علی")
        data = closing_post(self.today_s, 2)
        data.update({"rp_receivable": [str(ali.pk)], "rp_amount": ["400000"]})
        self.assertEqual(self.client.post("/branch/shahin/closings/new/?shift=2", data).status_code, 302)
        c2 = CashClosing.objects.get(shift=2)
        self.assertEqual(ali.remaining, 600000)
        # sales = 37,000,000 − 400,000 + 0 (+ 500,000 − 500,000 returns)
        self.assertEqual(services.closing_sales(c2), 36600000)
        s = services.day_summary(self.shahin, self.today)
        self.assertEqual(s.sales, 40000000 + 36600000)
        self.assertTrue(s.sales_complete)

        # Overpayment: T-040 (owner, D-050) — saved with a warning, never refused (was: rejected).
        tomorrow = jalali.format_input(self.today - datetime.timedelta(days=1))   # yesterday: inside the edit window
        data = closing_post(tomorrow, 1)
        data.update({"rp_receivable": [str(ali.pk)], "rp_amount": ["700000"]})
        r = self.client.post("/branch/shahin/closings/new/?shift=1", data, follow=True)
        self.assertContains(r, "بیشتر از مانده")
        self.assertEqual(CashClosing.objects.count(), 3)
        self.assertEqual(ali.remaining, -100000)
        CashClosing.objects.filter(business_date=self.today - datetime.timedelta(days=1)).update(is_void=True)
        self.assertEqual(ali.remaining, 600000)                       # that report removed: back as before

        # Full settlement closes the receivable; it stays in the records.
        data = closing_post(tomorrow, 1)
        data.update({"rp_receivable": [str(ali.pk)], "rp_amount": ["600000"]})
        self.assertEqual(self.client.post("/branch/shahin/closings/new/?shift=1", data).status_code, 302)
        self.assertEqual(ali.remaining, 0)
        self.assertNotIn(ali.pk, [r.pk for r in services.open_receivables(self.shahin)])
        self.assertContains(self.client.get("/branch/shahin/receivables/?show=all"), "تسویه‌شده")

    def test_04d_legacy_receivable_and_void_payment(self):
        self.login(self.mgr)
        r = self.client.post("/branch/shahin/receivables/new/", {
            "customer_name": "", "customer_phone": "", "amount": "5000000", "created_on": self.today_s, "note": ""})
        self.assertEqual(r.status_code, 302)
        rec = Receivable.objects.get()
        self.assertEqual(rec.origin, "legacy")
        data = closing_post(self.today_s, 1)
        data.update({"rp_receivable": [str(rec.pk)], "rp_amount": ["1000000"]})
        self.client.post("/branch/shahin/closings/new/?shift=1", data)
        p = ReceivablePayment.objects.get()
        self.client.post(f"/branch/shahin/payments/{p.pk}/void/", {"reason": "اشتباه"})
        self.assertEqual(rec.remaining, 5000000)
        self.assertEqual(services.closing_amounts(CashClosing.objects.get())["receivable_paid"], 0)

    # 5. persistence -------------------------------------------------------
    def test_05_data_survives_logout_login(self):
        self.login(self.mgr)
        src = PaymentSource.objects.get(location=self.shahin, code="pos_eo")
        self.client.post("/branch/shahin/expenses/new/", {
            "expense_date": self.today_s, "expense_time": "09:00", "amount": "777000",
            "description": "ماندگاری", "payment_source": src.pk})
        self.client.post(reverse("accounts:logout"))
        self.assertEqual(self.client.get("/branch/shahin/").status_code, 302)
        self.login(self.mgr)
        self.assertContains(self.client.get("/branch/shahin/sources/"), "ماندگاری")   # T-007: tab 2

    # 6 + 7. owner dashboard ----------------------------------------------
    def test_06_owner_sees_shahin_data_and_missing_labels(self):
        self.login(self.owner)
        r = self.client.get("/owner/")          # T-086: the new home (the former page /owner/old-dashboard/ is removed)
        page = r.content.decode()
        self.assertEqual([t.total.sales for t in r.context["sales"]], [None, None, None])   # missing, never 0
        self.assertEqual([s.expenses for _, s in r.context["expenses"]], [None, None, None])
        self.assertIn('<p class="big big--missing">داده ثبت نشده</p>', page)   # shown as missing on the page
        for banned in ("تراز", "سود", "زیان"):
            self.assertNotIn(banned, page)

        self.login(self.mgr)
        src = PaymentSource.objects.get(location=self.shahin, code="pos_eo")
        self.client.post("/branch/shahin/expenses/new/", {
            "expense_date": self.today_s, "expense_time": "09:00", "amount": "1200000",
            "description": "x", "payment_source": src.pk})
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.today_s, 1))

        self.login(self.owner)
        r = self.client.get("/owner/")          # T-086: the new home (expenses, sales)
        sales = {t.location.code: t.total for t in r.context["sales"]}
        exp = {loc.code: s for loc, s in r.context["expenses"]}
        self.assertEqual(exp["shahin"].expenses, 1_200_000)  # T-024: central «اشخاص» rows are not expenses (D-039)
        self.assertEqual(sales["shahin"].sales, 37000000)    # Shahin sales (shift 1): 37M + 0.5M − 0.5M returns
        self.assertFalse(sales["shahin"].complete)           # only the first shift: not the whole day
        self.assertEqual((sales["shahrara"].sales, sales["fatemi"].sales), (None, None))   # still empty, never 0
        page = self.client.get("/owner/").content.decode()
        self.assertIn(format_amount(1_200_000), page)
        self.assertIn(format_amount(37000000), page)
        self.assertIn('<span class="pill pill--warn">ناقص</span>', page)    # only one shift: flagged on the page

    # 9. security ------------------------------------------------------------
    def test_09_passwords_hashed_and_only_owner_manages_users(self):
        for u in User.objects.all():
            self.assertEqual(identify_hasher(u.password).algorithm, "pbkdf2_sha256")
            self.assertNotIn(PW, u.password)
        self.login(self.mgr)
        self.assertEqual(self.client.post("/accounts/users/new/", {}).status_code, 403)
        self.assertEqual(self.client.post(f"/accounts/users/{self.other.pk}/toggle-active/").status_code, 403)
        self.assertEqual(self.client.post(f"/accounts/users/{self.mgr.pk}/password/", {}).status_code, 403)

        self.login(self.owner)
        r = self.client.post("/accounts/users/new/", {
            "username": "new.manager", "display_name": "مدیر تست", "role": "branch_manager",
            "location": self.shahin.pk, "password1": "Another-Test-Pass-55", "password2": "Another-Test-Pass-55"})
        self.assertEqual(r.status_code, 302)
        nm = User.objects.get(username="new.manager")
        self.assertEqual(nm.location, self.shahin)
        # weak password rejected
        r = self.client.post("/accounts/users/new/", {
            "username": "weak", "role": "branch_manager", "location": self.shahin.pk,
            "password1": "12345678", "password2": "12345678"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="weak").exists())
        # owner cannot create another owner through the form
        r = self.client.post("/accounts/users/new/", {
            "username": "owner2", "role": "owner", "location": self.shahin.pk,
            "password1": "Another-Test-Pass-55", "password2": "Another-Test-Pass-55"})
        self.assertFalse(User.objects.filter(username="owner2").exists())

    def test_09b_deactivation_and_password_change_end_sessions(self):
        mgr_client = self.client_class()
        mgr_client.post(reverse("accounts:login"), {"username": "t_shahin", "password": PW})
        self.assertEqual(mgr_client.get("/branch/shahin/").status_code, 200)
        self.login(self.owner)
        self.client.post(f"/accounts/users/{self.mgr.pk}/password/",
                         {"password1": "Brand-New-Pass-731", "password2": "Brand-New-Pass-731"})
        self.assertEqual(mgr_client.get("/branch/shahin/").status_code, 302)   # logged out
        mgr_client.post(reverse("accounts:login"), {"username": "t_shahin", "password": "Brand-New-Pass-731"})
        self.assertEqual(mgr_client.get("/branch/shahin/").status_code, 200)
        self.client.post(f"/accounts/users/{self.mgr.pk}/toggle-active/")
        self.assertEqual(mgr_client.get("/branch/shahin/").status_code, 302)
        r = mgr_client.post(reverse("accounts:login"), {"username": "t_shahin", "password": "Brand-New-Pass-731"})
        self.assertContains(r, "درست نیست")

    def test_09c_csrf_enforced(self):
        c = self.client_class(enforce_csrf_checks=True)
        r = c.post(reverse("accounts:login"), {"username": "t_owner", "password": PW})
        self.assertEqual(r.status_code, 403)

    def test_09d_security_headers(self):
        self.login(self.mgr)
        r = self.client.get("/branch/shahin/")
        self.assertIn("default-src 'self'", r["Content-Security-Policy"])
        self.assertEqual(r["X-Frame-Options"], "DENY")
        self.assertIn("no-store", r["Cache-Control"])

    # 10. audit log ----------------------------------------------------------
    def test_10_audit_log_records_and_is_append_only(self):
        self.login(self.mgr)
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.today_s, 1))
        actions = set(AuditLog.objects.values_list("action", flat=True))
        self.assertTrue({"auth.login", "closing.create"} <= actions)
        log = AuditLog.objects.filter(action="closing.create").get()
        self.assertEqual(log.actor, self.mgr)
        self.assertIn({"person": "آقای قاسمی", "amount": 100000, "account": shahin_person("آقای قاسمی").account_id},
                      log.after["person_lines"])
        with self.assertRaises(PermissionError):
            log.summary = "changed"
            log.save()
        with self.assertRaises(PermissionError):
            log.delete()
        with self.assertRaises(PermissionError):
            AuditLog.objects.all().delete()
        self.login(self.owner)
        self.assertContains(self.client.get("/owner/audit/"), "ثبت گزارش صندوق")

    # Persian / RTL markup -----------------------------------------------------
    def test_rtl_markup_on_every_page(self):
        pages = {self.mgr: ["/branch/shahin/", "/branch/shahin/expenses/", "/branch/shahin/closings/",
                            "/branch/shahin/closings/new/?shift=1", "/branch/shahin/receivables/",
                            "/branch/shahin/receivables/new/", "/branch/shahin/expenses/new/"],
                 self.owner: ["/owner/", "/owner/audit/", "/accounts/users/", "/accounts/users/new/"]}
        for user, urls in pages.items():
            self.login(user)
            for url in urls:
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200, url)
                self.assertIn('<html lang="fa" dir="rtl">', r.content.decode(), url)
                self.assertEqual(r["Content-Type"], "text/html; charset=utf-8")


class CashCalculationTests(TestCase):
    """Owner decision 1405/09/20: the three totals are calculated, never entered."""

    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.today_s = jalali.format_input(self.today)
        self.client.post(reverse("accounts:login"), {"username": "t_shahin", "password": PW})

    def post(self, shift=1, **over):
        r = self.client.post(f"/branch/shahin/closings/new/?shift={shift}", closing_post(self.today_s, shift, **over))
        self.assertEqual(r.status_code, 302, r.content.decode()[:2000] if r.status_code != 302 else "")
        return CashClosing.objects.get(location=self.shahin, business_date=self.today, shift=shift)

    def test_formulas_with_receivables(self):
        rec = Receivable.objects.create(location=self.shahin, amount=900000, created_on=self.today,
                                        origin="legacy", created_by=self.mgr)
        data = {"rc_name": [""], "rc_phone": [""], "rc_amount": ["2000000"],
                "rp_receivable": [str(rec.pk)], "rp_amount": ["700000"]}
        c = self.post(1, **data)
        a, t = services.closing_figures(c)
        # کل صندوق = 30M پوز + 4M واریزی + 3M نقدی + 2M وجه مانده − 0.7M پرداختی وجه مانده + 0.5M مرجوعی
        self.assertEqual(a["total_register"], 38800000)
        self.assertEqual(a["total_after_returns"], 38800000 - 500000)      # − فیش مرجوعی (once)
        self.assertEqual(a["over_short"], 38800000 - 36000000)  # T-037 (D-047): کل صندوق − کل فیش, مرجوعی not taken out
        self.assertEqual(t["sales"], 38300000)                              # sales = after returns
        self.assertEqual(services.day_summary(self.shahin, self.today).sales, 38300000)

    def test_returned_slips_zero_already_deducted_in_pos(self):
        c = self.post(1, f_returned_receipts="0")
        a = services.closing_amounts(c)
        self.assertEqual(a["total_register"], 37000000)
        self.assertEqual(a["total_after_returns"], 37000000)
        self.assertEqual(a["over_short"], 1000000)

    def test_returned_slips_entered_separately(self):
        c = self.post(1, f_returned_receipts="1,200,000")
        a = services.closing_amounts(c)
        self.assertEqual(a["total_register"], 38200000)     # returns added to کل صندوق
        self.assertEqual(a["total_after_returns"], 37000000)  # ... and removed exactly once
        self.assertEqual(a["over_short"], 2200000)  # T-037 (D-047): کل صندوق − کل فیش, مرجوعی not taken out
        self.assertEqual(services.closing_sales(c), 37000000)  # returns never deducted twice

    def test_over_short_sign(self):
        self.assertEqual(services.closing_amounts(self.post(1, f_total_receipts="37500000"))["over_short"], 0)  # T-037 (D-047): کل صندوق − کل فیش, مرجوعی not taken out
        self.assertEqual(services.closing_amounts(self.post(2, f_total_receipts="40000000"))["over_short"], -2500000)  # T-037 (D-047)
        page = self.client.get(f"/branch/shahin/closings/{CashClosing.objects.get(shift=2).pk}/").content.decode()
        self.assertIn("کسری", page)

    def test_calculated_fields_cannot_be_entered(self):
        c = self.post(1, f_total_register="999", f_total_after_returns="999", f_over_short="999")
        a = services.closing_amounts(c)
        self.assertEqual((a["total_register"], a["total_after_returns"], a["over_short"]), (37500000, 37000000, 1500000))  # T-037 (D-047): کل صندوق − کل فیش, مرجوعی not taken out
        self.assertFalse(c.values.filter(field__kind="computed").exists())
        form = self.client.get("/branch/shahin/closings/new/?shift=2").content.decode()
        for code in ("total_register", "total_after_returns", "over_short"):
            self.assertNotIn(f'name="f_{code}"', form)
        self.assertIn('name="f_total_receipts"', form)

    def test_formulas_use_roles_not_shahin_codes(self):
        """A branch with different field codes gets the same calculations from its role configuration."""
        from .models import CashFieldDef as F
        loc = Location.objects.create(code="testbranch", name="شعبه آزمایشی", kind="branch", branch_ops_enabled=True)
        spec = [("a", F.Role.POS, "manual"), ("b", F.Role.DEPOSIT, "manual"), ("c", F.Role.CASH, "manual"),
                ("d", F.Role.RECEIVABLE_CREATED, "receivable_created"), ("e", F.Role.RECEIVABLE_PAID, "receivable_paid"),
                ("f", F.Role.RETURNED, "manual"), ("g", F.Role.TOTAL_SLIPS, "manual"),
                ("h", F.Role.TOTAL_REGISTER, "computed"), ("i", F.Role.TOTAL_AFTER_RETURNS, "computed"),
                ("j", F.Role.OVER_SHORT, "computed")]
        fields = [F(location=loc, code=c, label=c, sort_order=i, role=r, kind=k) for i, (c, r, k) in enumerate(spec)]
        t = services.compute_totals(fields, {"a": 100, "b": 20, "c": 3, "d": 50, "e": 10, "f": 5, "g": 150})
        self.assertEqual(t, {"total_register": 168, "total_after_returns": 163, "over_short": 18, "sales": 163})  # T-037 (D-047): کل صندوق − کل فیش, مرجوعی not taken out
        self.assertIsNone(services.compute_totals(fields, {"a": 100})["sales"])   # missing input -> no figure


class BranchDashboardChangesTests(TestCase):
    """Owner request 1405/09/20: «اشخاص» rows, day total, returns display, back buttons."""

    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.today_s = jalali.format_input(self.today)
        self.client.post(reverse("accounts:login"), {"username": "t_shahin", "password": PW})

    def post(self, shift=1, url=None, **over):
        r = self.client.post(url or f"/branch/shahin/closings/new/?shift={shift}",
                             closing_post(self.today_s, shift, **over))
        return r

    def test_form_starts_with_one_person_row_and_lists_all_persons(self):
        page = self.client.get("/branch/shahin/closings/new/?shift=1").content.decode()
        self.assertEqual(page.count('name="pl_person"'), 1)
        self.assertIn('data-add-line="pl"', page)
        for name in ("آقای قاسمی", "آقای حامدی", "آقای حیرانی", "آقای آرش", "آقای توکلی"):
            self.assertIn(name, page)
        for code in ("acct_ghasemi", "acct_hamedi", "acct_heyrani", "acct_arash"):
            self.assertNotIn(f'name="f_{code}"', page)

    def test_person_rows_any_number_and_in_cash_total(self):
        t, g = shahin_person("آقای توکلی").pk, shahin_person("آقای قاسمی").pk
        r = self.post(1, pl_person=[str(g), str(t), str(g)], pl_amount=["1,000,000", "۲۰۰۰۰۰۰", "500000"])
        self.assertEqual(r.status_code, 302)
        a = services.closing_amounts(CashClosing.objects.get(shift=1))
        self.assertEqual(a["person_accounts"], 3500000)
        # 30M POS + 3M deposits + 3.5M persons + 3M cash + 0.5M returns
        self.assertEqual(a["total_register"], 40000000)
        self.assertEqual(a["over_short"], 40000000 - 36000000)  # T-037 (D-047): کل صندوق − کل فیش, مرجوعی not taken out

    def test_no_person_rows_is_zero_rows(self):
        r = self.post(1, pl_person=[""], pl_amount=[""])
        self.assertEqual(r.status_code, 302)
        a = services.closing_amounts(CashClosing.objects.get(shift=1))
        self.assertEqual((a["person_accounts"], a["total_register"]), (0, 36500000))

    def test_person_row_errors(self):
        r = self.post(1, pl_person=[""], pl_amount=["500000"])
        self.assertContains(r, "شخص را از فهرست انتخاب کنید")
        foreign = PersonAccount.objects.create(location=self.fatemi, name="غریبه")
        r = self.post(1, pl_person=[str(foreign.pk)], pl_amount=["500000"])
        self.assertContains(r, "شخص را از فهرست انتخاب کنید")
        self.assertEqual(CashClosing.objects.count(), 0)
        # a chosen person with an empty or zero amount is a zero row: saved without that row
        r = self.post(1, pl_person=[str(shahin_person("آقای آرش").pk), str(shahin_person("آقای توکلی").pk)],
                      pl_amount=["0", ""])
        self.assertEqual(r.status_code, 302)
        self.assertEqual(services.current_person_lines(CashClosing.objects.get()), [])

    def test_editing_person_rows_keeps_previous_rows_and_audit(self):
        self.post(1)
        c = CashClosing.objects.get(shift=1)
        t = shahin_person("آقای توکلی").pk
        r = self.post(1, url=f"/branch/shahin/closings/{c.pk}/edit/", pl_person=[str(t)], pl_amount=["250000"])
        self.assertEqual(r.status_code, 302)
        self.assertEqual([(l.person.name, l.amount) for l in services.current_person_lines(c)], [("آقای توکلی", 250000)])
        self.assertEqual(CashClosingPersonLine.objects.filter(closing=c, superseded_at__isnull=False).count(), 4)
        self.assertEqual(services.closing_amounts(c)["total_register"], 36750000)
        log = AuditLog.objects.get(action="closing.update", object_id=str(c.pk))
        self.assertEqual(len(log.before["person_lines"]), 4)
        self.assertEqual(log.after["person_lines"], [{"person": "آقای توکلی", "amount": 250000,
                                                      "account": shahin_person("آقای توکلی").account_id}])
        # the edit form shows the current rows
        page = self.client.get(f"/branch/shahin/closings/{c.pk}/edit/").content.decode()
        self.assertEqual(page.count('name="pl_person"'), 1)
        self.assertIn("۲۵۰٬۰۰۰", page)

    def test_register_includes_returns_and_after_returns_shown(self):
        self.post(1, f_returned_receipts="1,200,000")
        c = CashClosing.objects.get(shift=1)
        a = services.closing_amounts(c)
        self.assertEqual((a["total_register"], a["returned_receipts"], a["total_after_returns"], a["over_short"]),
                         (38200000, 1200000, 37000000, 2200000))  # T-037 (D-047)
        self.assertEqual(services.closing_sales(c), 37000000)
        page = self.client.get(f"/branch/shahin/closings/{c.pk}/").content.decode()
        self.assertIn("۳۸٬۲۰۰٬۰۰۰", page)     # کل صندوق, returns added
        self.assertIn("۱٬۲۰۰٬۰۰۰", page)      # فیش مرجوعی shown separately
        self.assertIn("۳۷٬۰۰۰٬۰۰۰", page)     # صندوق بعد از مرجوعی
        self.assertIn("صندوق بعد از مرجوعی", page)

    def test_day_total_never_assumes_zero(self):
        page = self.client.get("/branch/shahin/").content.decode()
        self.assertIn("کل فروش روز", page)
        self.assertIn("داده ثبت نشده", page)
        self.post(1)                              # sales 37,000,000
        page = self.client.get("/branch/shahin/").content.decode()
        self.assertIn("ناقص", page)
        self.assertIn("شیفت دوم هنوز ثبت نشده", page)
        self.post(2, f_returned_receipts="0")     # sales 37,000,000
        page = self.client.get("/branch/shahin/").content.decode()
        self.assertIn("۷۴٬۰۰۰٬۰۰۰", page)
        self.assertEqual(services.day_summary(self.shahin, self.today).sales, 74000000)

    def test_back_button_on_every_branch_page(self):
        self.post(1)
        c = CashClosing.objects.get(shift=1)
        rec = Receivable.objects.create(location=self.shahin, amount=1000, created_on=self.today,
                                        origin="legacy", created_by=self.mgr)
        e = Expense.objects.create(location=self.shahin, expense_date=self.today, expense_time=datetime.time(9),
                                   amount=5000, description="آزمون", created_by=self.mgr,
                                   payment_source=PaymentSource.objects.get(location=self.shahin, code="pos_eo"))
        urls = ["/branch/shahin/expenses/", "/branch/shahin/expenses/new/", f"/branch/shahin/expenses/{e.pk}/edit/",
                f"/branch/shahin/expenses/{e.pk}/void/", "/branch/shahin/closings/",
                "/branch/shahin/closings/new/?shift=2", f"/branch/shahin/closings/{c.pk}/",
                f"/branch/shahin/closings/{c.pk}/edit/", "/branch/shahin/receivables/",
                "/branch/shahin/receivables/new/", f"/branch/shahin/receivables/{rec.pk}/",
                f"/branch/shahin/receivables/{rec.pk}/void/"]
        for url in urls:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertIn("btn-back", r.content.decode(), url)
        # the owner gets a way back to the owner dashboard from a branch dashboard
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"username": "t_owner", "password": PW})
        self.assertContains(self.client.get("/branch/shahin/"), "بازگشت به داشبورد مالک")


@override_settings(BRANCH_EDIT_WINDOW_DAYS=1)
class EditWindowAndOwnerTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.src = PaymentSource.objects.get(location=self.shahin, code="pos_eo")

    def login(self, u):
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"username": u.username, "password": PW})

    def day(self, n):
        return self.today - datetime.timedelta(days=n)

    def expense_post(self, d, amount="1000"):
        return {"expense_date": jalali.format_input(d), "expense_time": "10:00", "amount": amount,
                "description": "آزمون", "payment_source": self.src.pk}

    @override_settings(BRANCH_BACKFILL_UNTIL="")   # T-006: one-day rule, backfill period off
    def test_manager_today_and_yesterday_only(self):
        self.login(self.mgr)
        for n, ok in ((0, True), (1, True), (2, False), (-1, False)):
            before = Expense.objects.count()
            self.client.post("/branch/shahin/expenses/new/", self.expense_post(self.day(n)))
            self.assertEqual(Expense.objects.count() - before, 1 if ok else 0, f"day offset {n}")
            self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(jalali.format_input(self.day(n)), 1))
            self.assertEqual(CashClosing.objects.filter(business_date=self.day(n)).exists(), ok, f"closing offset {n}")

    @override_settings(BRANCH_BACKFILL_UNTIL="")   # T-006: one-day rule, backfill period off
    def test_manager_cannot_edit_or_void_older_records(self):
        old = Expense.objects.create(location=self.shahin, expense_date=self.day(2), expense_time=datetime.time(9),
                                     amount=5000, description="قدیمی", payment_source=self.src, created_by=self.mgr)
        c = CashClosing.objects.create(location=self.shahin, business_date=self.day(2), shift=1, created_by=self.mgr)
        self.login(self.mgr)
        self.client.post(f"/branch/shahin/expenses/{old.pk}/edit/", self.expense_post(self.day(2), "9999"))
        self.client.post(f"/branch/shahin/expenses/{old.pk}/void/", {"reason": "تست"})
        old.refresh_from_db()
        self.assertEqual((old.amount, old.is_void), (5000, False))
        r = self.client.post(f"/branch/shahin/closings/{c.pk}/edit/", closing_post("", 1))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(c.values.exists())
        # moving a recent expense to an old date is also refused
        e = Expense.objects.create(location=self.shahin, expense_date=self.today, expense_time=datetime.time(9),
                                   amount=5000, description="امروز", payment_source=self.src, created_by=self.mgr)
        self.client.post(f"/branch/shahin/expenses/{e.pk}/edit/", self.expense_post(self.day(3)))
        e.refresh_from_db()
        self.assertEqual(e.expense_date, self.today)
        # edit links are hidden for old records
        page = self.client.get(f"/branch/shahin/expenses/?date={jalali.format_input(self.day(2))}").content.decode()
        self.assertNotIn(f"/expenses/{old.pk}/edit/", page)

    @override_settings(BRANCH_EDIT_WINDOW_DAYS=3)
    def test_window_is_configurable(self):
        self.login(self.mgr)
        self.client.post("/branch/shahin/expenses/new/", self.expense_post(self.day(3)))
        self.assertEqual(Expense.objects.count(), 1)

    def test_owner_edits_any_date_with_audit(self):
        old = Expense.objects.create(location=self.shahin, expense_date=self.day(30), expense_time=datetime.time(9),
                                     amount=5000, description="قدیمی", payment_source=self.src, created_by=self.mgr)
        self.login(self.owner)
        r = self.client.post(f"/branch/shahin/expenses/{old.pk}/edit/", self.expense_post(self.day(30), "7000"))
        self.assertEqual(r.status_code, 302)
        old.refresh_from_db()
        self.assertEqual(old.amount, 7000)
        self.assertEqual(old.updated_by, self.owner)
        log = AuditLog.objects.get(action="expense.update", object_id=str(old.pk))
        self.assertEqual((log.actor, log.before["amount"], log.after["amount"]), (self.owner, 5000, 7000))
        self.assertIsNotNone(log.created_at)

        # owner creates and edits a closing for an old date; audit keeps previous and new values
        d = jalali.format_input(self.day(10))
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(d, 1))
        c = CashClosing.objects.get(business_date=self.day(10))
        self.assertEqual(c.created_by, self.owner)
        self.client.post(f"/branch/shahin/closings/{c.pk}/edit/", closing_post(d, 1, f_cash_received="4000000"))
        log = AuditLog.objects.filter(action="closing.update", object_id=str(c.pk)).get()
        self.assertEqual(log.before["amounts"]["cash_received"], 3000000)
        self.assertEqual(log.after["amounts"]["cash_received"], 4000000)
        self.assertEqual(log.before["amounts"]["total_register"], 37500000)
        self.assertEqual(log.after["amounts"]["total_register"], 38500000)
        # owner can void too
        self.client.post(f"/branch/shahin/expenses/{old.pk}/void/", {"reason": "اصلاح مالک"})
        old.refresh_from_db()
        self.assertTrue(old.is_void)

    def test_other_manager_still_isolated(self):
        self.login(self.other)
        self.assertEqual(self.client.post("/branch/shahin/expenses/new/", self.expense_post(self.today)).status_code, 404)
        self.assertEqual(Expense.objects.count(), 0)


class ShahinRequest1405_09_21Tests(TestCase):
    """Owner request 1405/09/21: full shift, empty = zero, returns formula, date picker, cash source,
    «مطالبات» inside «گزارش صندوق», live clock."""

    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.today_s = jalali.format_input(self.today)
        self.client.post(reverse("accounts:login"), {"username": "t_shahin", "password": PW})

    def post(self, shift, date_s=None, **over):
        return self.client.post(f"/branch/shahin/closings/new/?shift={shift}",
                                closing_post(date_s or self.today_s, shift, **over))

    # --- «کل شیفت» -----------------------------------------------------------
    def test_full_shift_alone_is_complete_day(self):
        page = self.client.get("/branch/shahin/").content.decode()
        self.assertIn("ثبت گزارش کل شیفت", page)
        self.assertIn("?shift=3", page)
        r = self.post(3)
        self.assertEqual(r.status_code, 302)
        c = CashClosing.objects.get()
        self.assertEqual((c.shift, c.get_shift_display()), (3, "کل شیفت"))
        s = services.day_summary(self.shahin, self.today)
        self.assertTrue(s.sales_complete)
        self.assertEqual(s.missing_shift_labels, [])
        self.assertEqual(s.sales, 37000000)
        page = self.client.get("/branch/shahin/").content.decode()
        self.assertIn("کامل", page)
        # T-024: after «کل شیفت» alone, one shift may still be entered (the other is then calculated)
        self.assertIn("?shift=1", page)
        self.assertIn("?shift=2", page)
        self.assertContains(self.client.get("/branch/shahin/closings/"), "کل شیفت")

    def test_full_shift_allowed_after_split_shift_and_other_shift_is_derived(self):
        """T-024 (owner): «کل شیفت» is always available; the other shift = کل شیفت − entered shift."""
        # shift 1 without «اشخاص» rows and cash 1,000,000: sales 34,000,000
        self.assertEqual(self.post(1, f_cash_received="1000000", **NO_PL).status_code, 302)
        page = self.client.get("/branch/shahin/").content.decode()
        self.assertIn("?shift=3", page)
        self.assertEqual(self.post(3).status_code, 302)                                # full day 37,000,000
        self.assertEqual(CashClosing.objects.count(), 2)
        d = services.derived_shift(self.shahin, self.today)
        self.assertEqual((d["shift"], d["totals"]["sales"], d["amounts"]["cash_received"]), (2, 3000000, 2000000))
        s = services.day_summary(self.shahin, self.today)
        self.assertEqual((s.sales, s.sales_complete), (37000000, True))      # the full report only, never 72,000,000
        row = services.sales_rows(CashClosing.objects.filter(location=self.shahin))[0]
        self.assertEqual((row["total"], row["d2"]), (37000000, 3000000))
        page = self.client.get("/branch/shahin/").content.decode()
        self.assertIn("محاسبه‌ی خودکار", page)
        # T-024 decision (1): no blocking — the calculated shift may still be entered; then both shifts are inside
        # «کل شیفت» and the day still counts the full report once
        self.assertEqual(self.post(2).status_code, 302)
        self.assertEqual(CashClosing.objects.count(), 3)
        self.assertEqual(services.day_summary(self.shahin, self.today).sales, 37000000)

    def test_symmetric_split_after_full_and_full_refused_when_both_shifts_exist(self):
        self.assertEqual(self.post(3).status_code, 302)
        self.assertEqual(self.post(2, f_cash_received="1000000", **NO_PL).status_code, 302)
        d = services.derived_shift(self.shahin, self.today)
        self.assertEqual((d["shift"], d["totals"]["sales"]), (1, 3000000))
        y = jalali.format_input(self.today - datetime.timedelta(days=1))
        self.assertEqual(self.post(1, date_s=y).status_code, 302)
        self.assertEqual(self.post(2, date_s=y).status_code, 302)
        self.assertEqual(self.post(3, date_s=y).status_code, 302)          # T-024 (1): allowed, cumulative
        yd = self.today - datetime.timedelta(days=1)
        self.assertEqual(services.day_summary(self.shahin, yd).sales, 37000000)   # full report only
        self.assertContains(self.post(3, date_s=y), "قبلاً ثبت شده")            # the same shift twice: edit it

    def test_lines_in_both_reports_count_once(self):
        """T-024 decision (1): rows are cumulative; a receivable on the shift report and on «کل شیفت» counts once."""
        self.assertEqual(self.post(3).status_code, 302)
        req = self.client.get("/branch/shahin/").wsgi_request
        zeros = {f.code: 0 for f in services.closing_fields(self.shahin) if f.kind == "manual"}
        c1 = services.save_closing(req, location=self.shahin, closing=None, business_date=self.today, shift=1,
                                   manual_values=zeros, payments=[], note="",
                                   new_receivables=[services.NewReceivableLine("علی", "", 1000)])
        c1.refresh_from_db()
        self.assertTrue(c1.covered)
        self.assertEqual(services.open_receivables(self.shahin), [])      # inside the full report

    def test_full_shift_edit_and_invalid_shift(self):
        self.post(3)
        c = CashClosing.objects.get()
        r = self.client.post(f"/branch/shahin/closings/{c.pk}/edit/", closing_post(self.today_s, 3, f_cash_received=""))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(services.closing_amounts(c)["cash_received"], 0)
        self.assertEqual(self.client.get("/branch/shahin/closings/new/?shift=4").status_code, 302)
        self.assertEqual(CashClosing.objects.count(), 1)

    # --- empty values -------------------------------------------------------------
    def test_all_amounts_empty_saves_zero_report(self):
        data = {"business_date": self.today_s, "shift": "1", "note": "",
                "pl_person": [""], "pl_amount": [""], "rc_name": ["", ""], "rc_phone": ["", ""],
                "rc_amount": ["", ""], "rp_receivable": ["", ""], "rp_amount": ["", ""]}
        r = self.client.post("/branch/shahin/closings/new/?shift=1", data)
        self.assertEqual(r.status_code, 302)
        a, t = services.closing_figures(CashClosing.objects.get())
        self.assertEqual((a["total_register"], a["total_after_returns"], a["over_short"], t["sales"]), (0, 0, 0, 0))

    def test_payment_row_with_empty_amount_is_ignored(self):
        rec = Receivable.objects.create(location=self.shahin, amount=900000, created_on=self.today,
                                        origin="legacy", created_by=self.mgr)
        r = self.post(1, rp_receivable=[str(rec.pk)], rp_amount=[""])
        self.assertEqual(r.status_code, 302)
        self.assertEqual(ReceivablePayment.objects.count(), 0)

    # --- returns ---------------------------------------------------------------------
    def test_returns_added_then_subtracted_once(self):
        for ret in (0, 500000, 2000000):
            c = CashClosing.objects.filter(shift=1).first()
            if c:
                self.client.post(f"/branch/shahin/closings/{c.pk}/edit/",
                                 closing_post(self.today_s, 1, f_returned_receipts=str(ret)))
            else:
                self.post(1, f_returned_receipts=str(ret))
            c = CashClosing.objects.get(shift=1)
            a, t = services.closing_figures(c)
            self.assertEqual(a["total_register"], 37000000 + ret)
            self.assertEqual(a["total_after_returns"], 37000000)
            self.assertEqual(t["sales"], 37000000)
            self.assertEqual(a["over_short"], 37000000 + ret - 36000000)  # T-037 (D-047): کل صندوق − کل فیش, مرجوعی not taken out

    # --- dates -------------------------------------------------------------------------
    def test_date_inputs_are_picker_only(self):
        for url in ("/branch/shahin/closings/new/?shift=1", "/branch/shahin/expenses/new/",
                    "/branch/shahin/receivables/new/", "/branch/shahin/expenses/"):
            page = self.client.get(url).content.decode()
            self.assertIn('class="jdate', page, url)                      # T-055: the date chip adds a class
            import re
            for tag in re.findall(r"<input[^>]*jdate[^>]*>", page):
                self.assertIn("readonly", tag, url)
                self.assertNotIn('inputmode="numeric"', tag, url)

    # --- payment sources ----------------------------------------------------------------
    def test_cash_source_replaces_other(self):
        page = self.client.get("/branch/shahin/expenses/new/").content.decode()
        self.assertIn("منبع نقدی", page)
        self.assertNotIn("سایر موارد", page)
        for name in ("پوز EO", "پوز PM شاهین", "واریزی آقا امید", "واریزی آقا میثم"):
            self.assertIn(name, page)
        other = PaymentSource.objects.get(location=self.shahin, code="other")
        self.assertFalse(other.is_active)                           # kept, not deleted
        r = self.client.post("/branch/shahin/expenses/new/", {
            "expense_date": self.today_s, "expense_time": "10:00", "amount": "1000", "description": "x",
            "payment_source": other.pk, "source_note": "y"})
        self.assertEqual(Expense.objects.count(), 0)                # no new expense with a removed source
        cash = PaymentSource.objects.get(location=self.shahin, code="cash")
        r = self.client.post("/branch/shahin/expenses/new/", {
            "expense_date": self.today_s, "expense_time": "10:00", "amount": "1000", "description": "x",
            "payment_source": cash.pk})
        self.assertEqual(r.status_code, 302)
        # an older expense with «سایر موارد» can still be opened and edited
        old = Expense.objects.create(location=self.shahin, expense_date=self.today, expense_time=datetime.time(9),
                                     amount=5000, description="قدیمی", created_by=self.mgr,
                                     payment_source=other, source_note="یادداشت")
        page = self.client.get(f"/branch/shahin/expenses/{old.pk}/edit/").content.decode()
        self.assertIn("سایر موارد", page)

    # --- menu and clock ---------------------------------------------------------------------
    def test_receivables_inside_closing_report(self):
        page = self.client.get("/branch/shahin/").content.decode()
        nav = page.split('<nav class="nav"', 1)[1].split("</nav>", 1)[0]
        self.assertNotIn("مطالبات", nav)
        self.assertIn("گزارش صندوق", nav)
        page = self.client.get("/branch/shahin/closings/").content.decode()
        self.assertIn("مطالبات (وجه مانده)", page)
        self.assertIn("/branch/shahin/receivables/", page)
        self.assertEqual(self.client.get("/branch/shahin/receivables/").status_code, 200)
        page = self.client.get("/branch/shahin/receivables/").content.decode()
        nav = page.split('<nav class="nav"', 1)[1].split("</nav>", 1)[0]
        self.assertIn('class="is-active" aria-current="page">گزارش صندوق', nav)

    def test_clock_in_top_bar(self):
        # (Superseded 1405/10/01 (2026-12-22), T-072 owner: the date stays WITHOUT the year; the clock time is removed)
        page = self.client.get("/branch/shahin/").content.decode()
        self.assertIn("data-clock", page)
        self.assertNotIn("data-clock-time", page)
        today = jalali.format_date(timezone.localdate(), with_weekday=True)
        self.assertIn(f"data-clock-date>{today.rsplit(' ', 1)[0]}</span>", page)
        self.assertNotIn(today, page.split('<header class="topbar">', 1)[1].split("</header>", 1)[0])
