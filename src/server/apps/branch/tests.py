"""
Acceptance tests for the owner dashboard and the Shahin manager dashboard.
They run against a temporary test database that Django creates and destroys — never real data.

    python manage.py test
"""
import datetime

from django.contrib.auth.hashers import identify_hasher
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.core.money import format_amount, parse_amount
from .models import CashClosing, CashFieldDef, Expense, PaymentSource, Receivable, ReceivablePayment
from . import services

PW = "Test-Only-Pass-9182"   # test database only


def make_users():
    shahin = Location.objects.get(code="shahin")
    fatemi = Location.objects.get(code="fatemi")
    owner = User.objects.create_user("t_owner", password=PW, role=Role.OWNER)
    mgr = User.objects.create_user("t_shahin", password=PW, role=Role.BRANCH_MANAGER, location=shahin)
    other = User.objects.create_user("t_fatemi", password=PW, role=Role.BRANCH_MANAGER, location=fatemi)
    return owner, mgr, other, shahin, fatemi


def closing_post(date_str, shift, **over):
    """The 11 entered fields of Shahin's form (the 3 totals are calculated by the software).
    POS 30,000,000 + deposits 4,000,000 (incl. the four personal accounts) + cash 3,000,000 = 37,000,000."""
    data = {"business_date": date_str, "shift": str(shift),
            "f_pos_eo": "10,000,000", "f_pos_pm": "۲۰۰۰۰۰۰۰", "f_deposit_omid": "1000000",
            "f_deposit_meysam": "2000000", "f_cash_received": "3000000", "f_acct_ghasemi": "100000",
            "f_acct_hamedi": "200000", "f_acct_heyrani": "300000", "f_acct_arash": "400000",
            "f_returned_receipts": "500000", "f_total_receipts": "36000000", "note": ""}
    data.update(over)
    return data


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
        labels = list(CashFieldDef.objects.filter(location=shahin).values_list("label", flat=True))
        self.assertEqual(labels, [
            "گزارش پوز تجمیعی EO", "گزارش پوز تجمیعی PM", "مجموع واریزی آقا امید", "مجموع واریزی آقا میثم",
            "مجموع دریافتی نقدی", "آقای قاسمی", "آقای حامدی", "آقای حیرانی", "آقای ارش", "وجه مانده",
            "پرداختی وجه مانده", "فیش مرجوعی", "کل صندوق", "کل صندوق بعد از مرجوعی", "کل فیش", "کسر و اضافه"])
        sources = list(PaymentSource.objects.filter(location=shahin).values_list("name", flat=True))
        self.assertEqual(sources, ["پوز EO", "پوز PM شاهین", "واریزی آقا امید", "واریزی آقا میثم", "سایر موارد"])
        # The four personal accounts exist only for Shahin.
        self.assertFalse(CashFieldDef.objects.filter(code="acct_ghasemi").exclude(location=shahin).exists())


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
        self.assertContains(r, "داشبورد مالک")
        self.client.logout()
        r = self.client.post(reverse("accounts:login"), {"username": "t_shahin", "password": PW}, follow=True)
        self.assertEqual(r.request["PATH_INFO"], "/branch/shahin/")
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
        cm = User.objects.create_user("t_central", password=PW, role=Role.CENTRAL_MANAGER)
        self.login(cm)
        for url in ("/branch/shahin/", "/branch/shahin/expenses/", "/branch/shahin/closings/",
                    "/branch/shahin/receivables/", "/owner/", "/owner/audit/", "/accounts/users/"):
            self.assertIn(self.client.get(url).status_code, (403, 404), url)
        self.assertNotContains(self.client.get("/", follow=True), "ریال")

    # 3. expenses ----------------------------------------------------------
    def test_03_expense_create_list_total_and_history(self):
        self.login(self.mgr)
        src = PaymentSource.objects.get(location=self.shahin, code="deposit_omid")
        for amt, desc in (("۱٬۵۰۰٬۰۰۰", "خرید نان"), ("2500000", "گاز")):
            r = self.client.post("/branch/shahin/expenses/new/", {
                "expense_date": self.today_s, "expense_time": "13:45", "amount": amt,
                "description": desc, "payment_source": src.pk, "next": "dashboard"})
            self.assertEqual(r.status_code, 302)
        page = self.client.get("/branch/shahin/").content.decode()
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
        other = PaymentSource.objects.get(location=self.shahin, code="other")
        r = self.client.post("/branch/shahin/expenses/new/", {
            "expense_date": self.today_s, "expense_time": "10:00", "amount": "1000", "description": "x",
            "payment_source": other.pk})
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
        self.assertEqual(services.closing_amounts(c1)["total_register"], 37000000)
        self.assertEqual(services.closing_amounts(c2)["total_register"], 50000000)
        self.assertEqual(services.closing_amounts(c1)["over_short"], 1000000)
        self.assertEqual(services.closing_amounts(c1)["acct_arash"], 400000)
        self.assertEqual(c1.created_by, self.mgr)
        # a second "new" for shift 1 on the same day cannot overwrite it
        r = self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.today_s, 1, f_pos_eo="1"))
        self.assertContains(r, "قبلاً ثبت شده")
        self.assertEqual(services.closing_amounts(c1)["total_register"], 37000000)

    def test_04b_closing_requires_all_fields(self):
        self.login(self.mgr)
        data = closing_post(self.today_s, 1)
        data["f_pos_eo"] = ""
        r = self.client.post("/branch/shahin/closings/new/?shift=1", data)
        self.assertContains(r, "مبلغ وارد نشده است")
        self.assertEqual(CashClosing.objects.count(), 0)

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
        # sales = 37,000,000 − 0 + 3,000,000 − 500,000
        self.assertEqual(services.closing_sales(c1), 39500000)

        # Shift 2: Ali pays 400,000 of his 1,000,000 debt (partial settlement).
        ali = Receivable.objects.get(customer_name="علی")
        data = closing_post(self.today_s, 2)
        data.update({"rp_receivable": [str(ali.pk)], "rp_amount": ["400000"]})
        self.assertEqual(self.client.post("/branch/shahin/closings/new/?shift=2", data).status_code, 302)
        c2 = CashClosing.objects.get(shift=2)
        self.assertEqual(ali.remaining, 600000)
        # sales = 37,000,000 − 400,000 + 0 − 500,000
        self.assertEqual(services.closing_sales(c2), 36100000)
        s = services.day_summary(self.shahin, self.today)
        self.assertEqual(s.sales, 39500000 + 36100000)
        self.assertTrue(s.sales_complete)

        # Overpayment is rejected and nothing is saved.
        tomorrow = jalali.format_input(self.today - datetime.timedelta(days=1))   # yesterday: inside the edit window
        data = closing_post(tomorrow, 1)
        data.update({"rp_receivable": [str(ali.pk)], "rp_amount": ["700000"]})
        r = self.client.post("/branch/shahin/closings/new/?shift=1", data)
        self.assertContains(r, "بیشتر از مانده")
        self.assertEqual(CashClosing.objects.count(), 2)
        self.assertEqual(ali.remaining, 600000)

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
        self.assertContains(self.client.get("/branch/shahin/"), "ماندگاری")

    # 6 + 7. owner dashboard ----------------------------------------------
    def test_06_owner_sees_shahin_data_and_missing_labels(self):
        self.login(self.owner)
        page = self.client.get("/owner/").content.decode()
        self.assertEqual(page.count("داده ثبت نشده"), 8)   # 3 branches × 2 + 2 totals, nothing entered
        self.assertNotIn(">۰<", page)
        for banned in ("تراز", "سود", "زیان"):
            self.assertNotIn(banned, page)

        self.login(self.mgr)
        src = PaymentSource.objects.get(location=self.shahin, code="pos_eo")
        self.client.post("/branch/shahin/expenses/new/", {
            "expense_date": self.today_s, "expense_time": "09:00", "amount": "1200000",
            "description": "x", "payment_source": src.pk})
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(self.today_s, 1))

        self.login(self.owner)
        page = self.client.get("/owner/").content.decode()
        self.assertIn("۱٬۲۰۰٬۰۰۰", page)                    # Shahin expenses
        self.assertIn(format_amount(36500000), page)         # Shahin sales (shift 1): 37M − 0 + 0 − 0.5M
        self.assertIn("فقط شیفت اول ثبت شده است", page)
        self.assertIn("فقط ۱ شعبه از ۳ شعبه", page)          # totals flagged incomplete
        self.assertEqual(page.count("داده ثبت نشده"), 4)    # Shahrara and Fatemi still empty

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
        self.assertEqual(log.after["amounts"]["acct_ghasemi"], 100000)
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
        # کل صندوق = 30M پوز + 4M واریزی + 3M نقدی + 2M وجه مانده − 0.7M پرداختی وجه مانده
        self.assertEqual(a["total_register"], 38300000)
        self.assertEqual(a["total_after_returns"], 38300000 - 500000)      # − فیش مرجوعی
        self.assertEqual(a["over_short"], 38300000 - 36000000)             # before returns; returns NOT subtracted again
        self.assertEqual(t["sales"], 37800000)                              # sales = after returns
        self.assertEqual(services.day_summary(self.shahin, self.today).sales, 37800000)

    def test_returned_slips_zero_already_deducted_in_pos(self):
        c = self.post(1, f_returned_receipts="0")
        a = services.closing_amounts(c)
        self.assertEqual(a["total_register"], 37000000)
        self.assertEqual(a["total_after_returns"], 37000000)
        self.assertEqual(a["over_short"], 1000000)

    def test_returned_slips_entered_separately(self):
        c = self.post(1, f_returned_receipts="1,200,000")
        a = services.closing_amounts(c)
        self.assertEqual(a["total_register"], 37000000)
        self.assertEqual(a["total_after_returns"], 35800000)
        self.assertEqual(a["over_short"], 1000000)          # unchanged by returns

    def test_over_short_sign(self):
        self.assertEqual(services.closing_amounts(self.post(1, f_total_receipts="37000000"))["over_short"], 0)
        self.assertEqual(services.closing_amounts(self.post(2, f_total_receipts="40000000"))["over_short"], -3000000)
        page = self.client.get(f"/branch/shahin/closings/{CashClosing.objects.get(shift=2).pk}/").content.decode()
        self.assertIn("کسری", page)

    def test_calculated_fields_cannot_be_entered(self):
        c = self.post(1, f_total_register="999", f_total_after_returns="999", f_over_short="999")
        a = services.closing_amounts(c)
        self.assertEqual((a["total_register"], a["total_after_returns"], a["over_short"]), (37000000, 36500000, 1000000))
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
        self.assertEqual(t, {"total_register": 163, "total_after_returns": 158, "over_short": 13, "sales": 158})
        self.assertIsNone(services.compute_totals(fields, {"a": 100})["sales"])   # missing input -> no figure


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

    def test_manager_today_and_yesterday_only(self):
        self.login(self.mgr)
        for n, ok in ((0, True), (1, True), (2, False), (-1, False)):
            before = Expense.objects.count()
            self.client.post("/branch/shahin/expenses/new/", self.expense_post(self.day(n)))
            self.assertEqual(Expense.objects.count() - before, 1 if ok else 0, f"day offset {n}")
            r = self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(jalali.format_input(self.day(n)), 1))
            self.assertEqual(CashClosing.objects.filter(business_date=self.day(n)).exists(), ok, f"closing offset {n}")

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
        self.assertEqual(log.before["amounts"]["total_register"], 37000000)
        self.assertEqual(log.after["amounts"]["total_register"], 38000000)
        # owner can void too
        self.client.post(f"/branch/shahin/expenses/{old.pk}/void/", {"reason": "اصلاح مالک"})
        old.refresh_from_db()
        self.assertTrue(old.is_void)

    def test_other_manager_still_isolated(self):
        self.login(self.other)
        self.assertEqual(self.client.post("/branch/shahin/expenses/new/", self.expense_post(self.today)).status_code, 404)
        self.assertEqual(Expense.objects.count(), 0)
