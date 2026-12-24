"""T-089 Part C (owner, D-105): bulk clear of UNCONFIRMED central invoices — owner only; branch + date range; voided with
a log and undo; gone from the lists / notices of branch and central; confirmed invoices and debts untouched.
Invented data only."""
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.tests import PW
from apps.central import services
from apps.central.models import CentralInvoice
from apps.core import jalali
from apps.core.models import AuditLog, Location

S = CentralInvoice.Status
D1, D5, D9 = jalali.parse("1405/09/01"), jalali.parse("1405/09/05"), jalali.parse("1405/09/09")


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class BulkClearTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("t_owner89c", password=PW, role=Role.OWNER)
        self.central = User.objects.create_user("t_central89c", password=PW, role=Role.CENTRAL_MANAGER)
        self.loc = Location.objects.get(code="shahin")
        self.other = Location.objects.get(code="fatemi")
        self.mgr = User.objects.create_user("t_mgr89c", password=PW, role=Role.BRANCH_MANAGER, location=self.loc)

        def inv(loc, day, amount, status):
            return CentralInvoice.objects.create(location=loc, invoice_date=day, description="بار آزمون", amount=amount,
                                                 status=status, created_side="central", created_by=self.central)
        self.p1 = inv(self.loc, D1, 1_000_000, S.PENDING)
        self.p5 = inv(self.loc, D5, 2_000_000, S.NEEDS_CORRECTION)
        self.p9 = inv(self.loc, D9, 4_000_000, S.PENDING)
        self.conf = inv(self.loc, D5, 8_000_000, S.CONFIRMED)
        self.other_p = inv(self.other, D5, 16_000_000, S.PENDING)

    def test_range_list_and_clear_keep_confirmed_and_debt(self):
        rows = list(services.unconfirmed_invoices(self.loc, D1, D5))
        self.assertEqual(rows, [self.p1, self.p5])
        debt = services.balance(self.loc).balance
        log, done = services.bulk_clear(req(self.owner), location=self.loc, ids=[self.p1.pk, self.p5.pk], start=D1,
                                        end=D5)
        self.assertEqual(len(done), 2)
        for x in (self.p1, self.p5):
            x.refresh_from_db()
            self.assertTrue(x.is_void)
            self.assertTrue(x.void_reason.startswith(services.BULK_CLEAR_REASON))
        self.conf.refresh_from_db()
        self.p9.refresh_from_db()
        self.assertFalse(self.conf.is_void or self.p9.is_void)
        self.assertEqual(services.balance(self.loc).balance, debt)             # debts never change
        self.assertNotIn(self.p1, services.pending_invoices())
        self.assertEqual(services.awaiting(self.mgr, self.loc), [self.p9])     # gone from the branch's list
        self.assertEqual(AuditLog.objects.filter(action="central_invoice.void").count(), 2)
        # undo restores exactly that batch, once
        restored = services.undo_bulk_clear(req(self.owner), log.pk)
        self.assertEqual({i.pk for i in restored}, {self.p1.pk, self.p5.pk})
        self.p5.refresh_from_db()
        self.assertEqual((self.p5.is_void, self.p5.status), (False, S.NEEDS_CORRECTION))
        with self.assertRaises(services.BusinessError):
            services.undo_bulk_clear(req(self.owner), log.pk)

    def test_confirmed_or_other_branch_refused(self):
        for ids in ([self.conf.pk], [self.other_p.pk]):
            with self.assertRaises(services.BusinessError):
                services.bulk_clear(req(self.owner), location=self.loc, ids=ids)
        self.conf.refresh_from_db()
        self.assertFalse(self.conf.is_void)

    def test_owner_only(self):
        log, _ = services.bulk_clear(req(self.owner), location=self.loc, ids=[self.p1.pk])
        for u in (self.mgr, self.central):
            with self.assertRaises(services.BusinessError):
                services.undo_bulk_clear(req(u), log.pk)
        self.client.force_login(self.owner)
        r = self.client.post(reverse("owner:invoice_clear"), {"action": "undo", "batch": "x"})
        self.assertEqual(r.status_code, 302)                                  # a bad batch id: a message, never 500
        for u in (self.mgr, self.central):
            with self.assertRaises(services.BusinessError):
                services.bulk_clear(req(u), location=self.loc, ids=[self.p1.pk])
            self.client.force_login(u)
            self.assertIn(self.client.get(reverse("owner:invoice_clear")).status_code, (302, 403, 404))

    def test_page_review_then_one_confirm(self):
        self.client.force_login(self.owner)
        url = reverse("owner:invoice_clear")
        page = self.client.get(url, {"branch": "shahin"})
        self.assertContains(page, "بار آزمون")
        self.assertNotContains(page, "16,000,000")                            # another branch
        r = self.client.post(url, {"action": "review", "branch": "shahin", "ids": [self.p1.pk, self.p9.pk]})
        self.assertContains(r, "تأیید پاک کردن")
        self.p1.refresh_from_db()
        self.assertFalse(self.p1.is_void)                                     # nothing before the confirm
        r = self.client.post(url, {"action": "clear", "branch": "shahin", "ids": [self.p1.pk, self.p9.pk]})
        self.assertEqual(r.status_code, 302)
        self.p1.refresh_from_db()
        self.assertTrue(self.p1.is_void)
