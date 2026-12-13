"""T-020 (owner-approved 1405/09/22): ONE-TIME clean start of the DEVELOPMENT database.

Removes every TEST transaction and keeps the structure and setup:
  removed  cash closings (+ values, «اشخاص» rows), receivables and their payments, expenses (incl. personnel advances /
           settlements) and their reviews, standing approvals, partner exits and exit reviews, real balances,
           source / supplier / central openings, supplier invoices and payments, barats, central invoices, payments
           and returns, attendance, branch messages, uploaded branch files (rows AND their files on disk; website
           images and every other file stay)
  kept     users, branches, payment sources, cash-closing fields, «پوز X», counterparties and their accounts (central
           and branch), exit titles, personnel records and employment periods, website content, the audit log
           (append-only; one `system.reset_test_data` entry is added)
Afterwards every balance is 0: zero (settled) openings are created for every source, every supplier account and every
branch's central account, from --start-date (default BRANCH_BACKFILL_FROM, 1405/09/01), so backfilled records count.

Safety: without --confirm it only prints the summary (dry run). Refuses in production (DORIN_ENV=production) and for
any database outside data/dev/. Never runs automatically (no signal, no migration calls it).
Usage: python manage.py reset_test_data            # summary only
       python manage.py reset_test_data --confirm  # summary, then the reset
"""
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Role, User
from apps.branch.models import (CashClosing, CashClosingPersonLine, CashClosingValue, Expense, ExpenseReview,
                                PaymentSource, Receivable, ReceivablePayment, StandingApproval)
from apps.branch.services import _setting_date
from apps.central.models import CentralInvoice, CentralOpening, CentralPayment, CentralReturn
from apps.core.models import AuditLog, Location
from apps.files.models import Attachment, BranchMessage
from apps.finance.models import ExitReview, SourceExit, SourceOpening, SourceRealBalance
from apps.parties.models import Barat, CounterpartyEntry, CounterpartyOpening, PartyAccount
from apps.personnel.models import Attendance

# Deletion order respects the PROTECT foreign keys (children first).
REMOVE = [
    ("برات", Barat), ("پرداخت به مرکزی", CentralPayment), ("پیام شعبه", BranchMessage), ("فایل", Attachment),
    ("ردیف اشخاص", CashClosingPersonLine), ("مبلغ گزارش صندوق", CashClosingValue),
    ("پرداخت وجه مانده", ReceivablePayment), ("وجه مانده", Receivable), ("گزارش صندوق", CashClosing),
    ("بررسی هزینه", ExpenseReview), ("هزینه", Expense), ("تأیید دائمی", StandingApproval),
    ("بررسی خروج", ExitReview), ("خروج", SourceExit), ("موجودی واقعی", SourceRealBalance),
    ("افتتاحیه منبع", SourceOpening), ("فاکتور/پرداخت طرف‌حساب", CounterpartyEntry),
    ("افتتاحیه طرف‌حساب", CounterpartyOpening), ("برگشت کالا", CentralReturn), ("فاکتور مرکزی", CentralInvoice),
    ("افتتاحیه حساب با مرکزی", CentralOpening), ("حضور و غیاب", Attendance),
]
NOTE = "T-020: شروع تمیز پایگاه داده‌ی توسعه — موجودی صفر"


class Command(BaseCommand):
    help = "T-020: one-time removal of all TEST transactions of the development database (dry run unless --confirm)."

    def add_arguments(self, parser):
        parser.add_argument("--confirm", action="store_true", help="really remove (otherwise only the summary)")
        parser.add_argument("--start-date", default="", help="start of the zero openings (Jalali or ISO); "
                                                             "default BRANCH_BACKFILL_FROM")

    def _check_safe(self):
        """Development SQLite database AND uploads folder, both inside <project>/data/dev/ (tests may allow a temporary
        database and a temporary uploads folder with TESTING_RESET_ALLOW). Anything else is refused."""
        if getattr(settings, "IS_PRODUCTION", False) or settings.DORIN_ENV == "production":
            raise CommandError("REFUSED: production environment. This command is for the development database only.")
        if not settings.DATABASES["default"]["ENGINE"].endswith("sqlite3"):
            raise CommandError("REFUSED: only the development SQLite database can be reset.")
        dev = os.path.normcase(os.path.abspath(os.path.join(str(settings.BASE_DIR), "..", "..", "data", "dev")))

        def inside(path):
            p = os.path.normcase(os.path.abspath(str(path)))
            try:
                return os.path.commonpath([p, dev]) == dev
            except ValueError:            # different drives
                return False
        db, media = str(settings.DATABASES["default"]["NAME"]), str(settings.MEDIA_ROOT)
        if not getattr(settings, "TESTING_RESET_ALLOW", False):
            if not inside(db):
                raise CommandError(f"REFUSED: {db} is not the development database under data/dev/.")
            if not inside(media):
                raise CommandError(f"REFUSED: uploads folder {media} is not under data/dev/.")
        return os.path.normcase(os.path.abspath(db))

    def handle(self, *args, confirm=False, start_date="", **opts):
        db = self._check_safe()
        start = _setting_date(start_date or settings.BRANCH_BACKFILL_FROM)
        counts = [(label, model._base_manager.count()) for label, model in REMOVE]
        media = str(settings.MEDIA_ROOT)
        # Only the files of the Attachment rows removed here (website images and anything else stay).
        att_files = [a.file.path for a in Attachment.objects.all() if a.file]
        files_on_disk = sum(1 for f in att_files if os.path.isfile(f))
        owner = User.objects.filter(role=Role.OWNER, is_active=True).order_by("id").first()
        w = self.stdout.write
        w(f"Database: {db}")
        w("Will REMOVE (test transactions):")
        for label, n in counts:
            w(f"  {n:6d}  {label}")
        w(f"  {files_on_disk:6d}  uploaded branch files on disk (only those of the removed attachments; {media})")
        w("Will KEEP: users, branches, sources, cash-closing fields, «پوز X», counterparties and accounts, exit titles, "
          "personnel records, website content, audit log.")
        n_src, n_acc, n_loc = (PaymentSource.objects.count(), PartyAccount.objects.count(),
                               Location.objects.filter(branch_ops_enabled=True).count())
        if owner:
            w(f"Then: zero openings from {start.isoformat()} for {n_src} sources, {n_acc} supplier accounts, "
              f"{n_loc} branch-central accounts (created by owner «{owner.username}»).")
        else:
            w("Then: NO owner user found — zero openings are skipped (balances without an opening stay «ناقص»).")
        if not confirm:
            w(self.style.WARNING("DRY RUN — nothing changed. Run again with --confirm to reset."))
            return
        with transaction.atomic():
            removed = {}
            for label, model in REMOVE:
                removed[label] = model._base_manager.all().delete()[0]
            if owner:
                for s in PaymentSource.objects.all():
                    SourceOpening.objects.create(source=s, amount=0, start_date=start, note=NOTE, created_by=owner)
                for a in PartyAccount.objects.select_related("counterparty"):
                    CounterpartyOpening.objects.create(counterparty=a.counterparty, account=a, direction="settled",
                                                       amount=0, start_date=start, note=NOTE, created_by=owner)
                for loc in Location.objects.filter(branch_ops_enabled=True):
                    CentralOpening.objects.create(location=loc, direction="settled", amount=0, start_date=start,
                                                  note=NOTE, created_by=owner)
            AuditLog.objects.create(action="system.reset_test_data", object_type="Database", object_id="dev",
                                    actor_username="manage.py reset_test_data", summary=NOTE,
                                    after={"removed": removed, "start_date": start.isoformat(),
                                           "zero_openings": bool(owner), "files_on_disk": files_on_disk})
        for f in att_files:                     # after the database commit
            if os.path.isfile(f):
                os.remove(f)
        w(self.style.SUCCESS(f"RESET DONE: {sum(removed.values())} rows removed, {files_on_disk} files removed."))
