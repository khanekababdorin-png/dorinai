"""T-012 (owner 1405/09/23): central manager dashboard + two-sided confirmation of central invoices.
Branches come from the database (never a hard-coded list). Only invented test data."""
import datetime
import importlib

from django.apps import apps as django_apps
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.models import Expense, PaymentSource
from apps.branch.tests import PW
from apps.core import jalali
from apps.core.models import AuditLog, Location
from . import services
from .models import CentralInvoice, CentralPayment
from .tests import before_t107c

S = CentralInvoice.Status


class Base(TestCase):
    def setUp(self):
        self.branches = list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))
        self.assertGreaterEqual(len(self.branches), 3)
        self.owner = User.objects.create_user("t_owner", password=PW, role=Role.OWNER)
        self.cm = User.objects.create_user("t_cm", password=PW, role=Role.CENTRAL_MANAGER)
        self.mgr = {b.code: User.objects.create_user(f"t_{b.code}", password=PW, role=Role.BRANCH_MANAGER, location=b)
                    for b in self.branches}
        self.today = timezone.localdate()
        self.d = jalali.format_input(self.today)

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW}).status_code, 302)

    def central_create(self, loc, amount="1,000,000", day=None, ref="", note=""):
        """(Superseded T-107b, D-127: the central manager's page no longer offers a plain invoice — recorded through the
        same service; these tests check what happens to such an invoice afterwards. 302 = saved, 200 = refused.)"""
        self.login(self.cm)
        ok = type("Resp", (), {"status_code": 302})()
        try:
            services.save_central_invoice(type("R", (), {"user": self.cm, "META": {}})(), location=loc, data={
                "invoice_date": day or self.today, "amount": int(amount.replace(",", "")), "external_ref": ref, "note": note})
        except services.BusinessError:
            ok.status_code = 200
        return ok


class CentralToBranchFlowTests(Base):
    def test_create_confirm_balance_up_in_every_branch(self):
        for loc in self.branches:
            self.assertEqual(self.central_create(loc, "1,000,000", ref="F-1").status_code, 302, loc.code)
            inv = CentralInvoice.objects.get(location=loc)
            self.assertEqual((inv.status, inv.created_side), (S.PENDING, "central"))
            self.assertEqual(services.balance(loc).balance, 0)                         # pending: not counted
            self.login(self.mgr[loc.code])
            page = self.client.get(f"/branch/{loc.code}/central/").content.decode()
            self.assertIn("در انتظار تأیید شما", page)
            r = self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/confirm/")
            self.assertEqual(r.status_code, 302)
            inv.refresh_from_db()
            self.assertEqual(inv.status, S.CONFIRMED)
            self.assertEqual(services.balance(loc).balance, 1_000_000)                 # debt up
            # the same number on the owner page (one service)
            self.login(self.owner)
            ov = self.client.get("/owner/central/")
            row = next(b for b in ov.context["branches"] if b["location"] == loc)
            self.assertEqual(row["balance"].balance, 1_000_000)
        for action in ("central_invoice.create", "central_invoice.confirm"):
            self.assertEqual(AuditLog.objects.filter(action=action).count(), len(self.branches))

    def test_reject_edit_confirm_again(self):
        loc = self.branches[0]
        self.central_create(loc, "2,000,000")
        inv = CentralInvoice.objects.get()
        self.login(self.mgr[loc.code])
        url = f"/branch/{loc.code}/central/invoices/{inv.pk}/reject/"
        self.assertEqual(self.client.post(url, {"reason": ""}).status_code, 200)           # reason required
        self.assertEqual(self.client.post(url, {"reason": "مبلغ اشتباه است"}).status_code, 302)
        inv.refresh_from_db()
        self.assertEqual((inv.status, inv.review_note), (S.NEEDS_CORRECTION, "مبلغ اشتباه است"))
        self.assertEqual(services.balance(loc).balance, 0)
        # central sees the reason, edits -> pending again (old values kept in the audit log)
        self.login(self.cm)
        self.assertContains(self.client.get(f"/central-office/{loc.code}/"), "مبلغ اشتباه است")
        r = self.client.post(f"/central-office/{loc.code}/invoices/{inv.pk}/edit/",
                             {"invoice_date": self.d, "amount": "1,500,000", "external_ref": "", "note": "اصلاح"})
        self.assertEqual(r.status_code, 302)
        inv.refresh_from_db()
        self.assertEqual((inv.status, inv.amount, inv.review_note), (S.PENDING, 1_500_000, ""))
        upd = AuditLog.objects.get(action="central_invoice.update")
        self.assertEqual((upd.before["amount"], upd.after["amount"]), (2_000_000, 1_500_000))
        self.assertTrue(AuditLog.objects.filter(action="central_invoice.reject").exists())
        self.login(self.mgr[loc.code])
        self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/confirm/")
        self.assertEqual(services.balance(loc).balance, 1_500_000)

    def test_payment_and_central_expense_reduce_and_cancel_keeps_record(self):
        loc = self.branches[0]
        self.central_create(loc, "3,000,000")
        inv = CentralInvoice.objects.get()
        services.confirm_invoice(type("R", (), {"user": self.mgr[loc.code], "META": {}})(), inv)
        src = PaymentSource.objects.get(location=loc, code="cash")
        e = Expense.objects.create(location=loc, expense_date=self.today, expense_time=datetime.time(10), amount=500_000,
                                   description="پرداخت", payment_source=src, created_by=self.owner)
        CentralPayment.objects.create(location=loc, paid_on=self.today, amount=500_000, source_kind="expense",
                                      expense=e, created_by=self.owner)
        self.assertEqual(services.balance(loc).balance, 2_500_000)
        # cancel (never delete) by the central manager -> out of the balance
        self.login(self.cm)
        self.client.post(f"/central-office/{loc.code}/invoices/{inv.pk}/void/", {"reason": "ثبت تکراری"})
        # (T-066, D-084 extended: a CONFIRMED invoice is voided after the branch approves the request)
        inv.refresh_from_db()
        self.assertFalse(inv.is_void)
        self.login(self.mgr[loc.code])
        ch = inv.changes.get(status="pending", kind="void")
        self.client.post(f"/branch/{loc.code}/central/invoice-changes/{ch.pk}/approve/")
        inv.refresh_from_db()
        self.assertTrue(inv.is_void)
        self.assertEqual(services.balance(loc).balance, -500_000)
        self.assertEqual(CentralInvoice.objects.count(), 1)


class BranchToCentralFlowTests(Base):
    def test_branch_invoice_needs_central_confirmation(self):
        for loc in self.branches:
            self.login(self.mgr[loc.code])
            with before_t107c():
                self.client.post(f"/branch/{loc.code}/central/invoices/new/", {
                    "invoice_date": self.d, "category": "raw", "description": "گوشت", "amount": "700,000",
                    "note": "", "external_ref": ""})
            inv = CentralInvoice.objects.get(location=loc)
            self.assertEqual((inv.status, inv.created_side), (S.PENDING, "branch"))
            self.assertEqual(services.balance(loc).balance, 0)
            # the branch cannot confirm its own invoice
            self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/confirm/")
            inv.refresh_from_db()
            self.assertEqual(inv.status, S.PENDING)
            self.login(self.cm)
            page = self.client.get(f"/central-office/{loc.code}/").content.decode()
            self.assertIn("در انتظار تأیید مرکزی", page)
            # central cannot edit the branch's invoice
            self.client.get(f"/central-office/{loc.code}/invoices/{inv.pk}/edit/")
            self.client.post(f"/central-office/{loc.code}/invoices/{inv.pk}/reject/", {"reason": "شماره ندارد"})
            inv.refresh_from_db()
            self.assertEqual(inv.status, S.NEEDS_CORRECTION)
            self.login(self.mgr[loc.code])
            self.assertContains(self.client.get(f"/branch/{loc.code}/central/"), "شماره ندارد")
            self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/edit/", {
                "invoice_date": self.d, "category": "raw", "description": "گوشت", "amount": "700,000",
                "note": "", "external_ref": "B-7"})
            inv.refresh_from_db()
            self.assertEqual(inv.status, S.PENDING)
            self.login(self.cm)
            self.client.post(f"/central-office/{loc.code}/invoices/{inv.pk}/confirm/")
            self.assertEqual(services.balance(loc).balance, 700_000)

    def test_owner_invoice_confirmed_at_once(self):
        loc = self.branches[1]
        self.login(self.owner)
        self.client.post(f"/branch/{loc.code}/central/invoices/new/", {
            "invoice_date": self.d, "category": "raw", "description": "x", "amount": "100", "note": "", "external_ref": ""})
        self.assertEqual(CentralInvoice.objects.get().status, S.CONFIRMED)
        self.assertEqual(services.balance(loc).balance, 100)

    def test_existing_invoices_migrated_as_confirmed(self):
        loc = self.branches[0]
        a = CentralInvoice.objects.create(location=loc, invoice_date=self.today, description="قدیمی", amount=10,
                                          created_by=self.owner, status=S.PENDING)
        b = CentralInvoice.objects.create(location=loc, invoice_date=self.today, description="قدیمی", amount=20,
                                          created_by=self.mgr[loc.code], status=S.PENDING)
        importlib.import_module("apps.central.migrations.0006_existing_invoices_confirmed").forwards(django_apps, None)
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual((a.status, a.created_side, b.status, b.created_side),
                         (S.CONFIRMED, "owner", S.CONFIRMED, "branch"))
        self.assertEqual(services.balance(loc).balance, 30)


class AccessAndWindowTests(Base):
    def test_central_manager_sees_only_its_dashboard_and_no_balance(self):
        loc = self.branches[0]
        CentralInvoice.objects.create(location=loc, invoice_date=self.today, description="x", amount=9_876_543,
                                      created_by=self.owner, status=S.CONFIRMED, created_side="owner")
        self.login(self.cm)
        r = self.client.get("/", follow=True)
        self.assertEqual(r.redirect_chain[-1][0], f"/central-office/{self.branches[0].code}/")
        for b in self.branches:
            page = self.client.get(f"/central-office/{b.code}/").content.decode()
            self.assertIn(f"شعبه {b.name}", page)                                   # one tab per branch
            # (Superseded 1405/09/26 (2026-12-17), T-055 / D-042: the central manager now SEES the branch's debt to
            # central — amount and status only; the ledger, its details and owner actions stay hidden.)
            # (Superseded 1405/10/02 (2026-12-23), T-076 / D-096: label «حساب کل شعبه X با مرکزی», signed from the
            # branch's side — the branch owing central is a minus.)
            self.assertIn(f"حساب کل شعبه {b.name} با مرکزی", page)
            if b == loc:
                from apps.core.templatetags.fa import signed_rial
                self.assertIn(str(signed_rial(-9_876_543)), page)
            # T-089 (owner): the central manager now sees the SAME «حساب با مرکزی» timeline as the branch and the owner
            for word in ("فاکتور (بدهکار)", "ثبت حواله‌ی مرکزی", "مانده افتتاحیه"):
                self.assertNotIn(word, page, (b.code, word))
        for url in (f"/branch/{loc.code}/", f"/branch/{loc.code}/central/", "/owner/", "/owner/central/",
                    "/owner/parties/", "/accounts/users/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.get("/central-office/unknown/").status_code, 404)

    def test_branch_manager_own_branch_only(self):
        a, b = self.branches[0], self.branches[1]
        self.central_create(b)
        inv = CentralInvoice.objects.get()
        self.login(self.mgr[a.code])
        self.assertEqual(self.client.get("/central-office/").status_code, 404)
        self.assertEqual(self.client.get(f"/central-office/{a.code}/").status_code, 404)
        self.assertEqual(self.client.post(f"/branch/{b.code}/central/invoices/{inv.pk}/confirm/").status_code, 404)
        self.assertEqual(self.client.post(f"/branch/{a.code}/central/invoices/{inv.pk}/confirm/").status_code, 404)
        # the branch never edits the central office's invoice
        self.login(self.mgr[b.code])
        self.client.post(f"/branch/{b.code}/central/invoices/{inv.pk}/edit/", {
            "invoice_date": self.d, "category": "raw", "description": "x", "amount": "1", "note": "", "external_ref": ""})
        inv.refresh_from_db()
        self.assertEqual(inv.amount, 1_000_000)

    @override_settings(BRANCH_BACKFILL_UNTIL="", BRANCH_EDIT_WINDOW_DAYS=1)
    def test_edit_window_both_sides_owner_unlimited(self):
        loc = self.branches[0]
        old = self.today - datetime.timedelta(days=2)
        self.assertEqual(self.central_create(loc, day=old).status_code, 200)                # outside window
        self.assertEqual(self.central_create(loc, day=self.today - datetime.timedelta(days=1)).status_code, 302)
        self.assertEqual(self.central_create(loc, day=self.today + datetime.timedelta(days=1)).status_code, 200)
        self.assertEqual(CentralInvoice.objects.count(), 1)
        self.login(self.mgr[loc.code])
        with before_t107c():
            self.client.post(f"/branch/{loc.code}/central/invoices/new/", {
                "invoice_date": jalali.format_input(old), "category": "raw", "description": "x", "amount": "5",
                "note": "", "external_ref": ""})
        self.assertEqual(CentralInvoice.objects.count(), 1)
        # an old central invoice can no longer be edited by the central manager; the owner can
        inv = CentralInvoice.objects.create(location=loc, invoice_date=old, description="x", amount=7,
                                            created_by=self.cm, created_side="central", status=S.PENDING)
        req = lambda u: type("R", (), {"user": u, "META": {}})()
        self.assertFalse(services.can_modify(self.cm, inv))
        self.assertTrue(services.can_modify(self.owner, inv))
        # confirming is not limited by the invoice date
        services.confirm_invoice(req(self.mgr[loc.code]), inv)
        self.assertEqual(inv.status, S.CONFIRMED)
