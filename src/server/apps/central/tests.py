"""
Tests for «حساب با مرکزی», branch files and own-password change (owner request 1405/09/21).
They run against a temporary test database and a temporary upload folder — never real data.
"""
import datetime
from unittest import mock
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.models import CashClosing, Expense, PaymentSource
from apps.branch.tests import PW, closing_post, legacy_closings, make_users, shahin_person
from apps.core import jalali
from apps.core.models import AuditLog
from apps.core.testing import REAL_HASH
from apps.files.models import Attachment
from . import services
from .models import CentralInvoice, CentralPayment

TMP_MEDIA = tempfile.mkdtemp(prefix="dorin-test-uploads-")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n%test only\n"


def tearDownModule():
    shutil.rmtree(TMP_MEDIA, ignore_errors=True)


def confirm_all_by_central(qs):
    """T-012: the central manager confirms invoices recorded by a branch."""
    cm = User.objects.filter(role=Role.CENTRAL_MANAGER).first() or User.objects.create_user(
        "t_cm_confirm", password=PW, role=Role.CENTRAL_MANAGER)
    req = type("R", (), {"user": cm, "META": {}})()
    for inv in qs.filter(status=CentralInvoice.Status.PENDING):
        services.confirm_invoice(req, inv)


def before_t107c():
    """T-107c (D-128): a NEW invoice without goods is the owner's only. The older tests need one a branch manager recorded
    BEFORE that rule: inside this block the page works as it did then (same form, same save)."""
    return mock.patch.object(services, "can_record_plain", lambda user: True)


class Base(TestCase):
    def setUp(self):
        legacy_closings(self)            # these tests cover the pre-T-014 (historic) path
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.today = timezone.localdate()
        self.today_s = jalali.format_input(self.today)
        self.login(self.mgr)

    def login(self, user):
        self.client.logout()
        r = self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW})
        self.assertEqual(r.status_code, 302)

    def closing(self, shift=1, date_s=None, **over):
        """Default closing: «پوز X» rows قاسمی 100,000 / حامدی 200,000 / حیرانی 300,000 / ارش 400,000."""
        r = self.client.post(f"/branch/shahin/closings/new/?shift={shift}", closing_post(date_s or self.today_s, shift, **over))
        self.assertEqual(r.status_code, 302, r.content.decode()[:1500] if r.status_code != 302 else "")
        return CashClosing.objects.get(location=self.shahin, business_date=jalali.parse(date_s or self.today_s), shift=shift)

    def expense(self, amount=500000, day=None, description="خرید یخ"):
        src = PaymentSource.objects.get(location=self.shahin, code="cash")
        return Expense.objects.create(location=self.shahin, expense_date=day or self.today, expense_time=datetime.time(10),
                                      amount=amount, description=description, payment_source=src, created_by=self.mgr)

    def invoice(self, amount="10,000,000", date_s=None, confirm=True, **extra):
        """Branch records an invoice; since T-012 it counts only after the central manager confirms it."""
        data = {"invoice_date": date_s or self.today_s, "category": "raw", "description": "گوشت و مرغ",
                "amount": amount, "note": "", "external_ref": ""}
        data.update(extra)
        before = set(CentralInvoice.objects.values_list("pk", flat=True))
        with before_t107c():
            r = self.client.post("/branch/shahin/central/invoices/new/", data)
        if confirm:
            confirm_all_by_central(CentralInvoice.objects.exclude(pk__in=before))
        return r

    def barat(self, closing, person, amount, date_s=None, token=None):
        """Since 1405/09/23 money in a «پوز X» reaches central ONLY through a barat (apps/parties)."""
        from apps.parties import services as party_services
        day = jalali.parse(date_s) if date_s else self.today
        r = type("R", (), {"user": self.mgr, "META": {}})()
        return party_services.create_barat(r, location=self.shahin, day=day, source_key=f"p:{closing.pk}:{person.pk}",
                                           amount=amount, client_token=token or f"t{closing.pk}-{person.pk}-{amount}")[0]

    def pay(self, rows, date_s=None):
        data = {"date": date_s or self.today_s, "pay_source": [r[0] for r in rows],
                "pay_amount": [r[1] for r in rows], "pay_note": [r[2] if len(r) > 2 else "" for r in rows]}
        return self.client.post(f"/branch/shahin/central/payments/new/?date={date_s or self.today_s}", data)


class CentralAccountTests(Base):
    def test_menu_has_central_account_instead_of_receivables(self):
        page = self.client.get("/branch/shahin/").content.decode()
        nav = page.split('<nav class="nav"', 1)[1].split("</nav>", 1)[0]
        self.assertIn("حساب با مرکزی", nav)      # T-028: menu item 3 «حساب با مرکزی» (same label for every branch)
        self.assertNotIn("مطالبات", nav)
        self.assertEqual(self.client.get("/branch/shahin/central/").status_code, 200)

    def test_invoices_increase_debt_and_balance_status(self):
        b = services.balance(self.shahin)
        self.assertEqual((b.balance, b.status), (0, "settled"))
        self.assertEqual(self.invoice("10,000,000").status_code, 302)
        self.assertEqual(self.invoice("۲٬۵۰۰٬۰۰۰", category="cold").status_code, 302)
        b = services.balance(self.shahin)
        self.assertEqual((b.invoices, b.payments, b.balance, b.status), (12500000, 0, 12500000, "branch_owes"))
        page = self.client.get("/branch/shahin/central/").content.decode()
        # (Superseded 1405/10/02 (2026-12-23), T-076 / D-096: the sentence «شعبه به مرکزی بدهکار است» is removed and
        # the title is «مانده حساب کل»; the branch owing central is shown as a red minus.)
        self.assertNotIn("شعبه به مرکزی بدهکار است", page)
        self.assertIn("-۱۲٬۵۰۰٬۰۰۰", page.replace("−", "-"))
        self.assertIn("مانده حساب کل", page)
        self.assertIn("acct-total--neg", page)
        self.assertEqual(AuditLog.objects.filter(action="central_invoice.create").count(), 2)

    def test_payment_sources_only_person_pos_and_expenses_of_that_day(self):
        self.closing(1)
        self.expense(500000)
        self.expense(700000, day=self.today - datetime.timedelta(days=1), description="دیروز")
        keys = [s.key for s in services.sources_for_day(self.shahin, self.today)]
        labels = [s.label for s in services.sources_for_day(self.shahin, self.today)]
        # «پوزهای X» first (the four «اشخاص» rows), then the day's expense; nothing else. (Used by barats.)
        self.assertEqual(len(keys), 5)
        self.assertTrue(all(k.startswith("p:") for k in keys[:4]))
        self.assertTrue(keys[4].startswith("e:"))
        self.assertTrue(labels[0].startswith("پوز آقای قاسمی"))
        for banned in ("EO", "PM", "نقدی", "واریزی"):
            self.assertFalse(any(banned in l.split("(")[0] for l in labels), banned)
        # owner decision 1405/09/23: the ordinary payment form offers only the day's expenses (POS X -> barat only)
        ordinary = services.sources_for_day(self.shahin, self.today, include_person_pos=False)
        self.assertEqual([s.key[:2] for s in ordinary], ["e:"])
        page = self.client.get(f"/branch/shahin/central/payments/new/?date={self.today_s}").content.decode()
        self.assertIn("هزینه: خرید یخ", page)
        self.assertNotIn("پوز آقای قاسمی", page)
        self.assertNotIn("دیروز", page)
        self.assertNotIn("گزارش پوز تجمیعی", page)

    def test_payment_reduces_debt_and_source_cannot_be_used_twice(self):
        self.invoice("10,000,000")
        c = self.closing(1)
        ghasemi = shahin_person("آقای قاسمی")
        key = f"p:{c.pk}:{ghasemi.pk}"                     # 100,000 recorded
        e = self.expense(500000)
        # a «پوز X» row in the ordinary form is refused (owner 1405/09/23: barat only); nothing is saved
        self.assertContains(self.pay([(key, "60,000")]), "برای این روز ثبت نشده")
        self.assertEqual(CentralPayment.objects.count(), 0)
        self.barat(c, ghasemi, 60_000)
        r = self.pay([(f"e:{e.pk}", "300000"), (f"e:{e.pk}", "200000")])
        self.assertEqual(r.status_code, 302, r.content.decode()[:1500] if r.status_code != 302 else "")
        b = services.balance(self.shahin)
        self.assertEqual((b.payments, b.balance), (560000, 9440000))
        # two rows of the same source in one form are added together before the check; the used expense is refused
        self.assertNotIn(f"e:{e.pk}", [s.key for s in services.sources_for_day(self.shahin, self.today)])
        r = self.pay([(f"e:{e.pk}", "1")])
        self.assertContains(r, "از مانده‌ی قابل استفاده")
        e2 = self.expense(100000, description="دوم")
        self.assertContains(self.pay([(f"e:{e2.pk}", "60,000"), (f"e:{e2.pk}", "50,000")]), "از مانده‌ی قابل استفاده")
        self.assertEqual(CentralPayment.objects.count(), 3)
        # the rest of پوز قاسمی (40,000) is still usable, by barat
        self.barat(c, ghasemi, 40_000)
        self.assertNotIn(key, [s.key for s in services.sources_for_day(self.shahin, self.today)])

    def test_unrecorded_or_other_day_sources_rejected(self):
        c = self.closing(1)
        key = f"p:{c.pk}:{shahin_person('آقای قاسمی').pk}"
        y = jalali.format_input(self.today - datetime.timedelta(days=1))
        self.assertContains(self.pay([(key, "1000")], date_s=y), "برای این روز ثبت نشده")
        self.assertContains(self.pay([("p:999:999", "1000")]), "برای این روز ثبت نشده")
        foreign = Expense.objects.create(location=self.fatemi, expense_date=self.today, expense_time=datetime.time(9),
                                         amount=900, description="x", created_by=self.other,
                                         payment_source=PaymentSource.objects.get(location=self.shahin, code="cash"))
        self.assertContains(self.pay([(f"e:{foreign.pk}", "100")]), "برای این روز ثبت نشده")
        self.assertContains(self.pay([("", "1000")]), "منبع پرداخت را انتخاب کنید")
        self.assertEqual(CentralPayment.objects.count(), 0)

    def test_warnings_when_day_incomplete_but_not_blocking(self):
        page = self.client.get(f"/branch/shahin/central/payments/new/?date={self.today_s}").content.decode()
        self.assertIn("گزارش صندوق این روز هنوز ثبت نشده", page)
        self.assertIn("هیچ هزینه‌ای برای این روز ثبت نشده", page)
        c = self.closing(1)
        page = self.client.get(f"/branch/shahin/central/payments/new/?date={self.today_s}").content.decode()
        self.assertIn("شیفت دوم هنوز ثبت نشده", page)
        self.barat(c, shahin_person("آقای آرش"), 400_000)                 # warned, still allowed

    def test_void_payment_frees_source_and_restores_debt(self):
        self.invoice("1,000,000")
        self.closing(1)
        e = self.expense(400000)
        key = f"e:{e.pk}"
        self.pay([(key, "400000")])
        p = CentralPayment.objects.get()
        self.assertEqual(services.balance(self.shahin).balance, 600000)
        self.client.post(f"/branch/shahin/central/payments/{p.pk}/void/", {"reason": "اشتباه در مبلغ"})
        p.refresh_from_db()
        self.assertTrue(p.is_void)
        self.assertEqual(services.balance(self.shahin).balance, 1000000)
        self.assertIn(key, [s.key for s in services.sources_for_day(self.shahin, self.today)])
        self.assertTrue(AuditLog.objects.filter(action="central_payment.void", object_id=str(p.pk)).exists())
        self.assertContains(self.client.get(f"/branch/shahin/central/payments/{p.pk}/"), "باطل‌شده")

    def test_used_sources_are_protected_in_closing_and_expenses(self):
        c = self.closing(1)
        arash = shahin_person("آقای آرش")
        e = self.expense(500000)
        self.barat(c, arash, 300_000)
        self.pay([(f"e:{e.pk}", "200000")])
        # closing edit that drops ارش's row below 300,000 is refused; the closing stays as it was
        r = self.client.post(f"/branch/shahin/closings/{c.pk}/edit/",
                             closing_post(self.today_s, 1, pl_person=[str(arash.pk)], pl_amount=["100000"]))
        self.assertContains(r, "نمی‌توان کمتر از این عدد کرد")
        self.assertEqual(sum(l.amount for l in c.person_lines.filter(superseded_at__isnull=True)), 1000000)
        # an edit that keeps enough is fine
        r = self.client.post(f"/branch/shahin/closings/{c.pk}/edit/",
                             closing_post(self.today_s, 1, pl_person=[str(arash.pk)], pl_amount=["300000"]))
        self.assertEqual(r.status_code, 302)
        # the used expense cannot be voided or reduced below 200,000
        self.client.post(f"/branch/shahin/expenses/{e.pk}/void/", {"reason": "آزمون ابطال"})
        e.refresh_from_db()
        self.assertFalse(e.is_void)
        r = self.client.post(f"/branch/shahin/expenses/{e.pk}/edit/", {
            "expense_date": self.today_s, "expense_time": "10:00", "amount": "100000", "description": "خرید یخ",
            "payment_source": e.payment_source_id})
        self.assertContains(r, "نمی‌تواند کمتر از این عدد باشد")

    def test_balance_as_of_date_and_ledger(self):
        y = jalali.format_input(self.today - datetime.timedelta(days=1))
        self.invoice("3,000,000", date_s=y)
        self.invoice("2,000,000")
        c = self.closing(1, date_s=y)
        self.barat(c, shahin_person("آقای آرش"), 400_000, date_s=y)
        self.assertEqual(services.balance(self.shahin, self.today - datetime.timedelta(days=1)).balance, 2600000)
        self.assertEqual(services.balance(self.shahin).balance, 4600000)
        rows = services.ledger(self.shahin)
        self.assertEqual([r["running"] for r in rows], [3000000, 2600000, 4600000])
        page = self.client.get(f"/branch/shahin/central/?date={y}").content.decode()
        self.assertIn("۲٬۶۰۰٬۰۰۰", page)
        self.assertNotIn("۴٬۶۰۰٬۰۰۰", page)

    def test_central_owes_branch_status(self):
        self.invoice("100,000")
        c = self.closing(1)
        self.barat(c, shahin_person("آقای آرش"), 400_000)
        b = services.balance(self.shahin)
        self.assertEqual((b.balance, b.status, b.amount_abs), (-300000, "central_owes", 300000))
        # (Superseded 1405/10/02 (2026-12-23), T-076 / D-096: central owing the branch = a green plus, no sentence.)
        page = self.client.get("/branch/shahin/central/").content.decode()
        self.assertIn("+۳۰۰٬۰۰۰", page)
        self.assertIn("acct-total--pos", page)

    @override_settings(BRANCH_BACKFILL_UNTIL="")   # T-006: one-day rule, backfill period off
    def test_invoice_edit_void_history_and_window(self):
        self.invoice("1,000,000")
        inv = CentralInvoice.objects.get()
        r = self.client.post(f"/branch/shahin/central/invoices/{inv.pk}/edit/", {
            "invoice_date": self.today_s, "category": "store", "description": "انبار", "amount": "1,200,000",
            "note": "اصلاح", "external_ref": "INV-7"})
        self.assertEqual(r.status_code, 302)
        # (Superseded 1405/09/29 (2026-12-20), T-066 / D-084: an edit of a CONFIRMED invoice is a proposal; the invoice
        # keeps counting 1,000,000 until the other side approves, then the new values apply — audited before / after.)
        self.assertEqual(services.balance(self.shahin).balance, 1_000_000)
        ch = inv.changes.get(status="pending")
        from apps.parties.tests_t013_flow import req
        services.approve_change(req(self.owner), ch)
        log = AuditLog.objects.get(action="central_invoice.change_approve")
        self.assertEqual((log.before["amount"], log.after["amount"]), (1000000, 1200000))
        self.assertEqual(services.balance(self.shahin).balance, 1_200_000)
        self.client.post(f"/branch/shahin/central/invoices/{inv.pk}/void/", {"reason": "تکراری بود"})
        # (T-066, D-084 extended: the void of a CONFIRMED invoice is a request too; counted until approved)
        inv.refresh_from_db()
        self.assertFalse(inv.is_void)
        services.approve_change(req(self.owner), inv.changes.get(status="pending", kind="void"))
        inv.refresh_from_db()
        self.assertTrue(inv.is_void)
        self.assertEqual(services.balance(self.shahin).balance, 0)
        old = jalali.format_input(self.today - datetime.timedelta(days=5))
        self.assertContains(self.invoice("5000", date_s=old), "فقط برای امروز و دیروز")

    def test_access_owner_sees_all_others_isolated(self):
        self.invoice("1,000,000")
        # another branch's manager: 404 on every Shahin central page, no write
        self.login(self.other)
        for url in ("/branch/shahin/central/", "/branch/shahin/central/payments/new/",
                    f"/branch/shahin/central/invoices/{CentralInvoice.objects.get().pk}/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.invoice("5").status_code, 404)
        self.assertEqual(self.client.get("/owner/central/").status_code, 403)
        # central manager (T-012): its own dashboard only; branch and owner pages -> 404
        cm = User.objects.create_user("t_central", password=PW, role=Role.CENTRAL_MANAGER)
        self.login(cm)
        self.assertEqual(self.client.get("/branch/shahin/central/").status_code, 404)
        self.assertEqual(self.client.get("/owner/central/").status_code, 404)
        # owner: overview of all branches + full access
        self.login(self.owner)
        page = self.client.get("/owner/central/").content.decode()
        self.assertIn("شعبه شاهین", page)
        self.assertIn("۱٬۰۰۰٬۰۰۰", page)
        self.assertEqual(self.client.get("/branch/shahin/central/").status_code, 200)
        old = jalali.format_input(self.today - datetime.timedelta(days=30))
        self.assertEqual(self.invoice("700", date_s=old).status_code, 302)   # owner has no date limit


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class FileTests(Base):
    def upload(self, name="factor.png", content=PNG, link="", title="فاکتور"):
        data = {"file": SimpleUploadedFile(name, content), "title": title}
        if link:
            data["link"] = link
        return self.client.post("/branch/shahin/files/", data)

    def test_upload_records_user_branch_time_and_owner_can_download(self):
        r = self.upload()
        self.assertEqual(r.status_code, 302)
        a = Attachment.objects.get()
        self.assertEqual((a.location, a.created_by, a.original_name, a.content_type), (self.shahin, self.mgr, "factor.png", "image/png"))
        self.assertTrue(a.created_at)
        self.assertNotIn("factor", a.file.name)            # random stored name
        self.assertTrue(AuditLog.objects.filter(action="file.upload", object_id=str(a.pk)).exists())
        self.login(self.owner)
        page = self.client.get("/owner/files/").content.decode()
        self.assertIn("factor.png", page)
        self.assertIn("شعبه شاهین", page)
        r = self.client.get(f"/branch/shahin/files/{a.pk}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b"".join(r.streaming_content), PNG)
        self.assertIn("attachment", r["Content-Disposition"])
        r = self.client.get(f"/branch/shahin/files/{a.pk}/?inline=1")
        self.assertIn("sandbox", r["Content-Security-Policy"])

    def test_access_control(self):
        self.upload()
        a = Attachment.objects.get()
        self.login(self.other)
        self.assertEqual(self.client.get(f"/branch/shahin/files/{a.pk}/").status_code, 404)
        self.assertEqual(self.client.get("/branch/shahin/files/").status_code, 404)
        self.assertEqual(self.client.get("/owner/files/").status_code, 403)
        self.client.logout()
        r = self.client.get(f"/branch/shahin/files/{a.pk}/")
        self.assertEqual(r.status_code, 302)                 # login required
        # no public media URL exists
        self.assertEqual(self.client.get("/media/" + a.file.name).status_code, 404)

    def test_type_size_and_content_checks(self):
        self.assertContains(self.upload("x.exe", b"MZ..."), "نوع فایل مجاز نیست")
        self.assertContains(self.upload("x.svg", b"<svg/>"), "نوع فایل مجاز نیست")
        self.assertContains(self.upload("fake.pdf", b"<html>"), "هم‌خوانی ندارد")
        with self.settings(UPLOAD_MAX_MB=0):
            self.assertContains(self.upload("big.pdf", PDF), "مگابایت")
        self.assertEqual(Attachment.objects.count(), 0)
        self.assertEqual(self.upload("ok.pdf", PDF).status_code, 302)

    def test_link_to_records_and_invoice_upload(self):
        self.invoice("2,000,000", file=SimpleUploadedFile("inv.pdf", PDF))
        inv = CentralInvoice.objects.get()
        a = Attachment.objects.get()
        self.assertEqual(a.linked, inv)
        self.assertContains(self.client.get(f"/branch/shahin/central/invoices/{inv.pk}/"), "inv.pdf")
        c = self.closing(1)
        r = self.upload("slip.jpg", b"\xff\xd8\xff\xe0" + b"0" * 20, link=f"closing:{c.pk}")
        self.assertRedirects(r, f"/branch/shahin/closings/{c.pk}/", fetch_redirect_response=False)
        self.assertContains(self.client.get(f"/branch/shahin/closings/{c.pk}/"), "slip.jpg")
        # another branch's record can never be linked
        foreign = CentralInvoice.objects.create(location=self.fatemi, invoice_date=self.today, description="x",
                                                amount=5, created_by=self.owner)
        self.upload("y.png", link=f"invoice:{foreign.pk}")
        self.assertIsNone(Attachment.objects.order_by("-id").first().linked)

    def test_void_keeps_record(self):
        self.upload()
        a = Attachment.objects.get()
        self.client.post(f"/branch/shahin/files/{a.pk}/void/", {"reason": "اشتباه بارگذاری شد"})
        a.refresh_from_db()
        self.assertTrue(a.is_void)
        self.assertEqual(self.client.get(f"/branch/shahin/files/{a.pk}/").status_code, 404)   # manager
        self.login(self.owner)
        self.assertEqual(self.client.get(f"/branch/shahin/files/{a.pk}/").status_code, 200)  # owner keeps access


@override_settings(PASSWORD_HASHERS=REAL_HASH)
class PasswordChangeTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.cm = User.objects.create_user("t_central", password=PW, role=Role.CENTRAL_MANAGER)

    def test_every_role_changes_own_password(self):
        new = "Brand-New-Pass-7731"
        for u in (self.owner, self.mgr, self.cm):
            self.client.logout()
            self.client.post(reverse("accounts:login"), {"username": u.username, "password": PW})
            self.assertEqual(self.client.get("/accounts/password/").status_code, 200)
            r = self.client.post("/accounts/password/", {"current_password": PW, "password1": new, "password2": new})
            self.assertEqual(r.status_code, 302)
            u.refresh_from_db()
            self.assertTrue(u.check_password(new))
            self.assertTrue(u.password.startswith("pbkdf2_sha256$"))
            self.assertNotIn(new, u.password)
            self.assertContains(self.client.get("/", follow=True), "رمز عبور شما با موفقیت تغییر کرد")
            self.assertTrue(AuditLog.objects.filter(action="user.password_change", object_id=str(u.pk)).exists())
            self.assertFalse(AuditLog.objects.filter(summary__contains=new).exists())

    def test_wrong_current_mismatch_and_weak_password(self):
        self.client.post(reverse("accounts:login"), {"username": self.mgr.username, "password": PW})
        r = self.client.post("/accounts/password/", {"current_password": "wrong", "password1": "Brand-New-Pass-7731",
                                                     "password2": "Brand-New-Pass-7731"})
        self.assertContains(r, "رمز عبور فعلی درست نیست")
        r = self.client.post("/accounts/password/", {"current_password": PW, "password1": "Brand-New-Pass-7731",
                                                     "password2": "Other-Pass-0000"})
        self.assertContains(r, "یکسان نیستند")
        r = self.client.post("/accounts/password/", {"current_password": PW, "password1": "12345", "password2": "12345"})
        self.assertEqual(r.status_code, 200)
        self.mgr.refresh_from_db()
        self.assertTrue(self.mgr.check_password(PW))
        self.assertTrue(AuditLog.objects.filter(action="user.password_change_failed").exists())

    def test_only_own_account_and_link_on_every_dashboard(self):
        self.client.post(reverse("accounts:login"), {"username": self.mgr.username, "password": PW})
        self.assertContains(self.client.get("/branch/shahin/"), "/accounts/password/")
        self.assertContains(self.client.get("/branch/shahin/"), "به نام خدا")
        # the owner-only reset page for another user stays closed to a manager
        self.assertEqual(self.client.get(f"/accounts/users/{self.other.pk}/password/").status_code, 403)
        self.client.post("/accounts/password/", {"current_password": PW, "password1": "Brand-New-Pass-7731",
                                                 "password2": "Brand-New-Pass-7731"})
        self.other.refresh_from_db()
        self.assertTrue(self.other.check_password(PW))          # nobody else's password changed

    def test_too_many_wrong_current_passwords_locks(self):
        self.client.post(reverse("accounts:login"), {"username": self.mgr.username, "password": PW})
        with self.settings(LOGIN_MAX_FAILURES=2):
            for _ in range(2):
                self.client.post("/accounts/password/", {"current_password": "bad", "password1": "x", "password2": "x"})
            r = self.client.post("/accounts/password/", {"current_password": PW, "password1": "Brand-New-Pass-7731",
                                                         "password2": "Brand-New-Pass-7731"})
            self.assertContains(r, "تلاش‌های ناموفق زیاد بود")
        self.mgr.refresh_from_db()
        self.assertTrue(self.mgr.check_password(PW))


class SettlementNotAnExpenseTests(Base):
    """Owner decision 1405/09/21: a payment to central is a settlement; it is not counted again as an expense."""

    def test_expense_used_for_central_payment_left_out_of_expense_totals(self):
        e = self.expense(500000)
        self.expense(300000, description="نان")
        self.assertEqual(services.balance(self.shahin).balance, 0)
        from apps.branch import services as bs
        self.assertEqual(bs.day_summary(self.shahin, self.today).expenses, 800000)
        self.pay([(f"e:{e.pk}", "200000")])
        s = bs.day_summary(self.shahin, self.today)
        self.assertEqual((s.expenses, s.central_settlement, s.expense_count), (600000, 200000, 2))
        page = self.client.get(f"/branch/shahin/expenses/?date={self.today_s}").content.decode()
        self.assertIn("۶۰۰٬۰۰۰", page)
        self.assertIn("پرداخت به مرکزی: <span class=\"num\" dir=\"ltr\">۲۰۰٬۰۰۰</span>", page)
        self.assertIn("در این جمع حساب نشده است", page)
        # owner dashboard uses the same figure
        self.login(self.owner)
        self.assertContains(self.client.get("/owner/"), "۶۰۰٬۰۰۰")
        # voiding the payment brings the expense back into the totals
        self.login(self.mgr)
        p = CentralPayment.objects.get()
        self.client.post(f"/branch/shahin/central/payments/{p.pk}/void/", {"reason": "آزمون ابطال"})
        self.assertEqual(bs.day_summary(self.shahin, self.today).expenses, 800000)

    def test_person_pos_payment_never_touches_expenses(self):
        """T-014a (D-033): the «اشخاص» rows (1,000,000) are supplier payments and count as expenses ONCE; the barat
        on a row adds nothing more."""
        self.expense(500000)
        c = self.closing(1)
        from apps.branch import services as bs
        self.barat(c, shahin_person("آقای آرش"), 400_000)
        self.assertEqual(bs.day_summary(self.shahin, self.today).expenses, 500_000)   # T-024: central rows are not expenses
