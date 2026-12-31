"""T-107c part 5 (owner, D-128): a NEW invoice without goods («فاکتور بدون کالا») on «حساب با مرکزی» = the owner only — button, form
and direct address, every branch. What is already recorded works as before. Invented data only."""
from unittest import mock

from apps.accounts.models import Role, User
from apps.branch.tests import PW
from apps.core.models import AuditLog

from . import services
from .models import CentralInvoice
from .tests import before_t107c
from .tests_t012 import Base

S = CentralInvoice.Status


class PlainInvoiceTests(Base):
    def setUp(self):
        super().setUp()
        self.partner = User.objects.create_user("t107c_partner", password=PW, role=Role.PARTNER)
        self.data = {"invoice_date": self.d, "category": "raw", "description": "اقلام آزمون", "amount": "700,000",
                     "note": "", "external_ref": ""}

    def url(self, loc, tail="invoices/new/"):
        return f"/branch/{loc.code}/central/{tail}"

    def old(self, loc):
        """One recorded by the branch manager before the rule, still waiting for central."""
        self.login(self.mgr[loc.code])
        with before_t107c():
            self.assertEqual(self.client.post(self.url(loc), self.data).status_code, 302)
        return CentralInvoice.objects.get(location=loc)

    def test_refused_for_everyone_but_the_owner(self):
        for loc in self.branches:
            for user in (self.mgr[loc.code], self.partner):
                self.login(user)
                self.assertEqual(self.client.get(self.url(loc)).status_code, 403, user)
                self.assertEqual(self.client.post(self.url(loc), self.data).status_code, 403, user)
                self.assertNotContains(self.client.get(self.url(loc, "")), "invoices/new/")
            self.login(self.cm)
            self.assertIn(self.client.post(self.url(loc), self.data).status_code, (403, 404))
        self.assertFalse(CentralInvoice.objects.exists())

    def test_the_central_page_too(self):
        for on in (True, False):
            with mock.patch("apps.central.office_views.sale_on", return_value=on):
                for loc in self.branches:
                    self.login(self.partner)
                    r = self.client.post(f"/central-office/{loc.code}/", {"invoice_date": self.d, "amount": "5,000"})
                    self.assertEqual(r.status_code, 403)
                    self.assertNotContains(self.client.get(f"/central-office/{loc.code}/"), "plain-invoice")
        self.assertFalse(CentralInvoice.objects.exists())

    def test_the_central_manager_with_item_forms_on_and_off(self):
        """T-107d (owner, D-129): refused in both, with one sentence on what to do instead."""
        for on in (True, False):
            with mock.patch("apps.central.office_views.sale_on", return_value=on):
                for loc in self.branches:
                    self.login(self.cm)
                    url = f"/central-office/{loc.code}/"
                    page = self.client.get(url).content.decode()
                    self.assertNotIn('name="amount"', page)
                    self.assertEqual("فقط مالک ثبت می‌کند" in page, not on)
                    r = self.client.post(url, {"invoice_date": self.d, "amount": "5,000"})
                    self.assertContains(r, "فاکتور بدون کالا را فقط مالک ثبت می‌کند", status_code=403)
                    self.login(self.owner)
                    self.assertContains(self.client.get(url), 'name="amount"')
        self.assertFalse(CentralInvoice.objects.exists())

    def test_owner_records_it_as_before(self):
        for loc in self.branches:
            self.login(self.owner)
            self.assertContains(self.client.get(self.url(loc, "")), self.url(loc))
            self.assertEqual(self.client.post(self.url(loc), self.data).status_code, 302)
            self.assertEqual(CentralInvoice.objects.get(location=loc).status, S.CONFIRMED)
            self.assertEqual(services.balance(loc).balance, 700_000)

    def test_no_invoice_without_its_audit_row(self):
        """The save and its audit row are one transaction, on the central page too."""
        self.login(self.owner)
        self.client.raise_request_exception = False
        with mock.patch.object(services.audit, "log", side_effect=RuntimeError("x")):
            for loc in self.branches:
                r = self.client.post(f"/central-office/{loc.code}/", {"invoice_date": self.d, "amount": "5,000"})
                self.assertEqual(r.status_code, 500)
        self.assertFalse(CentralInvoice.objects.exists())

    def test_the_way_to_an_invoice_with_goods(self):
        loc = self.branches[0]
        for on in (True, False):
            with mock.patch("apps.central.office_views.sale_on", return_value=on):
                self.login(self.partner)
                r = self.client.get(self.url(loc, ""))
                self.assertEqual(f"/central-office/{loc.code}/#sale" in r.content.decode(), on)
                self.assertEqual("مرکزی با کالاهایش ثبت می‌کند" in r.content.decode(), not on)
                self.assertEqual(self.client.get(f"/central-office/{loc.code}/").status_code, 200)     # a right they had
                self.login(self.mgr[loc.code])
                r = self.client.get(self.url(loc, ""))
                self.assertContains(r, "مرکزی با کالاهایش ثبت می‌کند")
                self.assertNotContains(r, "/central-office/")

    def test_old_ones_work_as_before(self):
        a, b, c = self.branches[:3]
        inv = self.old(a)                                                         # still waiting: approve
        self.assertContains(self.client.get(self.url(a, f"invoices/{inv.pk}/")), "اقلام آزمون")
        self.login(self.cm)
        self.client.post(f"/central-office/{a.code}/invoices/{inv.pk}/confirm/")
        self.assertEqual(services.balance(a).balance, 700_000)
        self.login(self.mgr[a.code])                                               # confirmed: propose a correction
        self.assertEqual(self.client.get(self.url(a, f"invoices/{inv.pk}/edit/")).status_code, 200)
        self.assertEqual(self.client.post(self.url(a, f"invoices/{inv.pk}/edit/"), {**self.data, "amount": "800,000"}).status_code, 302)
        self.assertIsNotNone(services.open_change(inv))
        inv = self.old(b)                                                         # waiting: refuse, edit, void
        self.login(self.cm)
        self.client.post(f"/central-office/{b.code}/invoices/{inv.pk}/reject/", {"reason": "اشتباه", "note": "اشتباه"})
        inv.refresh_from_db()
        self.assertNotEqual(inv.status, S.CONFIRMED)
        self.login(self.mgr[b.code])
        self.assertEqual(self.client.post(self.url(b, f"invoices/{inv.pk}/edit/"), {**self.data, "amount": "650,000"}).status_code, 302)
        inv.refresh_from_db()
        self.assertEqual((inv.amount, inv.status), (650_000, S.PENDING))
        inv = self.old(c)
        self.client.post(self.url(c, f"invoices/{inv.pk}/void/"), {"reason": "اشتباه"})
        inv.refresh_from_db()
        self.assertTrue(inv.is_void)
        self.assertTrue(AuditLog.objects.filter(action="central_invoice.void").exists())
