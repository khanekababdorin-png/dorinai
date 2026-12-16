"""T-020 (owner-approved 1405/09/22): A) reset_test_data command; B) owner «شروع از صفر» per account.
Temporary test database, invented amounts only."""
import datetime
import os
import tempfile
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from apps.accounts.models import User
from apps.branch.models import CashClosing, Expense, PaymentSource, PersonAccount
from apps.central import services as central
from apps.central.models import CentralInvoice, CentralPayment
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.finance import services as finance
from apps.finance.models import SourceExit
from apps.owner import restart as svc
from apps.parties import services as parties
from apps.parties.models import Barat, Counterparty, CounterpartyEntry, PartyAccount
from apps.parties import tests_t013_flow as t013
from apps.parties.tests_t013_flow import BRANCHES, D, Base, req

R = D + datetime.timedelta(days=1)          # restart date (1405/09/22)


TMP_MEDIA = tempfile.mkdtemp(prefix="dorin-t020-")


@override_settings(TESTING_RESET_ALLOW=True, MEDIA_ROOT=TMP_MEDIA)       # never the real data/dev/uploads
class ResetCommandTests(Base):
    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)
        super().tearDownClass()

    def test_dry_run_then_confirm_keeps_setup_and_zeroes_balances(self):
        t013.FlowTests.run_flow(self, "shahrara")                 # closings, expenses, exits, barats, invoices, ...
        before = {m: m.objects.count() for m in (CashClosing, Expense, SourceExit, Barat, CentralInvoice,
                                                 CentralPayment, CounterpartyEntry)}
        self.assertTrue(all(before.values()), before)
        setup = (User.objects.count(), Location.objects.count(), PaymentSource.objects.count(),
                 PersonAccount.objects.count(), Counterparty.objects.count(), PartyAccount.objects.count())
        audits = AuditLog.objects.count()
        out = StringIO()
        call_command("reset_test_data", stdout=out)                       # dry run
        self.assertIn("DRY RUN", out.getvalue())
        self.assertEqual({m: m.objects.count() for m in before}, before)
        call_command("reset_test_data", "--confirm", stdout=StringIO())
        self.assertEqual({m: m.objects.count() for m in before}, {m: 0 for m in before})
        self.assertEqual((User.objects.count(), Location.objects.count(), PaymentSource.objects.count(),
                          PersonAccount.objects.count(), Counterparty.objects.count(), PartyAccount.objects.count()),
                         setup)
        self.assertEqual(AuditLog.objects.count(), audits + 1)          # audit kept, one entry added
        self.assertTrue(AuditLog.objects.filter(action="system.reset_test_data").exists())
        for code in BRANCHES:
            loc = self.locs[code]
            self.assertEqual(central.balance(loc).balance, 0)
            for s in PaymentSource.objects.filter(location=loc):
                self.assertEqual(finance.computed_balance(s, D), 0)
        for a in PartyAccount.objects.all():
            self.assertEqual(parties.account(a).balance, 0)

    def test_only_attachment_files_are_removed(self):
        from django.core.files.base import ContentFile
        from apps.files.models import Attachment
        keep = os.path.join(TMP_MEDIA, "website", "keep.jpg")
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        open(keep, "wb").write(b"x")
        a = Attachment(location=self.locs["shahin"], created_by=self.mgr["shahin"], original_name="f.txt",
                       content_type="text/plain", size=1)
        a.file.save("f.txt", ContentFile(b"y"), save=True)
        path = a.file.path
        call_command("reset_test_data", "--confirm", stdout=StringIO())
        self.assertFalse(os.path.exists(path))
        self.assertTrue(os.path.exists(keep))                   # website image (and anything else) untouched

    @override_settings(DORIN_ENV="production")
    def test_refused_in_production(self):
        with self.assertRaises(CommandError):
            call_command("reset_test_data", "--confirm", stdout=StringIO())

    @override_settings(TESTING_RESET_ALLOW=False)
    def test_refused_outside_dev_database_or_uploads(self):
        with self.assertRaises(CommandError):
            call_command("reset_test_data", stdout=StringIO())

    def test_refused_when_uploads_folder_is_outside_data_dev(self):
        from django.conf import settings
        dev_db = os.path.join(str(settings.BASE_DIR), "..", "..", "data", "dev", "never-opened.sqlite3")
        db = dict(settings.DATABASES["default"], NAME=dev_db)
        with override_settings(TESTING_RESET_ALLOW=False, DATABASES={"default": db}, MEDIA_ROOT=TMP_MEDIA):
            with self.assertRaisesMessage(CommandError, "uploads folder"):
                call_command("reset_test_data", stdout=StringIO())

    def test_refused_for_postgresql(self):
        from django.conf import settings
        db = dict(settings.DATABASES["default"], ENGINE="django.db.backends.postgresql")
        with override_settings(DATABASES={"default": db}):
            with self.assertRaises(CommandError):
                call_command("reset_test_data", stdout=StringIO())


class RestartTests(Base):
    def setUp(self):
        super().setUp()
        self.o = req(self.owner)

    def page(self, t, data=None):
        url = f"/owner/restart/{t.kind}/{t.obj.pk}/"
        return self.client.post(url, data) if data is not None else self.client.get(url)

    def restart_post(self, t, confirm=svc.CONFIRM_RESTART, **extra):
        return self.page(t, {"action": "restart", "start_date": jalali.format_input(R), "direction": "settled",
                             "amount": "", "reason": "شروع دوره‌ی جدید", "confirm": confirm, **extra})

    def test_source_central_and_supplier_accounts_every_branch(self):
        self.login(self.owner)
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            finance.set_opening(self.o, source=src, amount=10_000_000, start_date=D, note="شمارش")
            self.expense(loc, src, 2_000_000, "خرید قدیمی")
            central.save_invoice(self.o, location=loc, invoice=None, data={
                "invoice_date": D, "amount": 7_000_000, "category": CentralInvoice.Category.OTHER,
                "description": "فاکتور قدیمی", "external_ref": "", "note": ""})
            for t, before in ((svc.Target("source", src, loc), 8_000_000), (svc.Target("central", loc, loc), 7_000_000)):
                self.assertEqual(t.balance(), before)
                self.assertContains(self.page(t), "سوابق قبلی")
                r = self.restart_post(t, confirm="اشتباه")                      # typed confirmation required
                self.assertContains(r, svc.CONFIRM_RESTART)
                self.assertEqual(t.balance(), before)
                self.assertEqual(self.restart_post(t).status_code, 302)
                self.assertEqual(t.balance(), 0)                                 # restarted from 0
                page = self.page(t).content.decode()
                self.assertIn("قدیمی", page)                                   # archived, still visible
                self.assertTrue(svc.can_undo(t))
                self.assertEqual(self.page(t, {"action": "undo", "reason": "اشتباه بود", "confirm": svc.CONFIRM_UNDO})
                                 .status_code, 302)
                self.assertEqual(t.balance(), before)                            # undone
                self.assertFalse(svc.can_undo(t))
        self.assertEqual(Expense.objects.count(), 3)                            # nothing deleted
        self.assertEqual(AuditLog.objects.filter(action="account.restart").count(), 6)
        self.assertEqual(AuditLog.objects.filter(action="account.restart_undo").count(), 6)

    def test_supplier_central_account_with_owner_opening_and_undo_without_previous(self):
        parties.save_entry(self.o, acc=self.gc, kind="invoice", entry_date=D, amount=5_000_000, description="قدیمی")
        t = svc.Target("party", self.gc, None)
        self.assertEqual(t.balance(), 5_000_000)               # opening settled at D from Base
        svc.restart(self.o, t, start_date=R, amount=3_000_000, direction="we_owe", reason="مانده‌ی شمارش", confirm=svc.CONFIRM_RESTART)
        self.assertEqual(t.balance(), 3_000_000)
        self.assertEqual([r["description"] for r in svc.archived_records(t)], ["قدیمی"])
        svc.undo_restart(self.o, t, reason="برگشت", confirm=svc.CONFIRM_UNDO)
        self.assertEqual(t.balance(), 5_000_000)
        # an account with NO opening before the restart: undo leaves it without an opening again
        acc = PartyAccount.objects.filter(location=self.locs["fatemi"]).exclude(openings__isnull=False).first()
        t2 = svc.Target("party", acc, acc.location)
        self.assertIsNone(t2.balance())
        svc.restart(self.o, t2, start_date=R, reason="شروع", confirm=svc.CONFIRM_RESTART)
        self.assertEqual(t2.balance(), 0)
        svc.undo_restart(self.o, t2, reason="برگشت", confirm=svc.CONFIRM_UNDO)
        self.assertIsNone(t2.balance())

    def test_owner_only_and_no_future_date(self):
        src, _ = self.bank_source(self.locs["shahin"])
        t = svc.Target("source", src, src.location)
        for user in (self.mgr["shahin"], self.cm):
            self.login(user)
            self.assertIn(self.page(t).status_code, (403, 404))
            self.assertIn(self.client.get("/owner/restart/").status_code, (403, 404))
            with self.assertRaises(svc.BusinessError):
                svc.restart(req(user), t, start_date=R, reason="x", confirm=svc.CONFIRM_RESTART)
        # T-040 (owner, D-050): a future date is never a block for the owner (a warning only)
        svc.restart(self.o, t, start_date=datetime.date.today() + datetime.timedelta(days=2), reason="x",
                    confirm=svc.CONFIRM_RESTART)
        self.login(self.owner)
        page = self.client.get("/owner/restart/").content.decode()
        self.assertIn("شروع از صفر حساب‌ها", page)
        for code in BRANCHES:
            self.assertIn(f"حساب شعبه {self.locs[code].name} با مرکزی", page)
