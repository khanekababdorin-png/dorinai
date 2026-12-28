"""T-092 Part A (owner): (1) «شروع از این موجودی» — the preview writes nothing and shows ONLY the preview card (form
hidden, «هنوز ثبت نشده», «اصلاح» returns the filled form), confirm saves, the page stays at the top, the new balance is
the same on every page that shows it; (2) the home «حساب با مرکزی» tiles use TODAY at 10:00 and at 16:00 (a start dated
today shows at once), a chosen date wins; (3) check_balances reads one snapshot per branch, never writes, prints both
values of a real difference. Invented data only."""
import datetime
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.tests import PW
from apps.central import services as central
from apps.central.models import CentralOpening
from apps.core import jalali
from apps.core.models import AuditLog
from apps.core.money import format_amount
from apps.core.test_runner import real_report_hour
from apps.home import services as home
from apps.owner import restart as svc
from .tests_t089 import StartBase, req


class StartPreviewPageTests(StartBase):
    def setUp(self):
        super().setUp()
        self.central_mgr = User.objects.create_user("t_cm92", password=PW, role=Role.CENTRAL_MANAGER)
        self.url = reverse("owner:start_balance", args=["central", self.loc.pk])
        self.today = timezone.localdate()
        self.d = {"day": jalali.format_input(self.today), "amount": "7,000,000", "direction": "branch_owes"}

    def test_preview_shows_only_the_card_and_writes_nothing(self):
        self.login(self.owner)
        logs = AuditLog.objects.count()
        r = self.client.post(self.url, {**self.d, "action": "preview"})
        page = r.content.decode()
        self.assertIn("هنوز ثبت نشده", page)
        self.assertIn("تأیید شروع از این موجودی", page)
        self.assertIn('value="edit"', page)                              # «اصلاح»
        self.assertNotIn('value="preview"', page)                        # the form is hidden
        self.assertNotIn("نمایش مانده‌ی جدید", page)
        self.assertIn("data-stay-top", page)                             # app.js never scrolls this page down
        self.assertFalse(CentralOpening.objects.filter(location=self.loc).exists())
        self.assertEqual(AuditLog.objects.count(), logs)

    def test_edit_returns_the_filled_form(self):
        self.login(self.owner)
        r = self.client.post(self.url, {**self.d, "action": "edit"})
        page = r.content.decode()
        self.assertIn('value="preview"', page)
        self.assertIn("نمایش مانده‌ی جدید", page)
        self.assertIn("7,000,000", page)                                 # the typed amount is kept
        self.assertNotIn("هنوز ثبت نشده", page)
        self.assertFalse(CentralOpening.objects.filter(location=self.loc).exists())

    def test_confirm_saves_and_message_on_top(self):
        self.login(self.owner)
        r = self.client.post(self.url, {**self.d, "action": "confirm"}, follow=True)
        page = r.content.decode()
        self.assertIn("از این موجودی شروع شد", page)
        self.assertIn("data-stay-top", page)
        op = CentralOpening.objects.get(location=self.loc, superseded_at__isnull=True)
        self.assertEqual((op.amount, op.start_date), (7_000_000, self.today))

    def test_new_balance_same_on_every_page(self):
        t = svc.get_target("central", self.loc.pk)
        svc.start_from_balance(self.r, t, day=self.today, amount=7_000_000, direction="branch_owes")
        b = central.balance(self.loc)
        self.assertEqual(b.balance, 7_000_000)
        shown = format_amount(7_000_000)
        self.login(self.owner)
        self.assertContains(self.client.get(self.url), shown)                                     # start page
        self.assertContains(self.client.get(reverse("owner:dashboard")), shown)                   # home tile (today)
        self.assertContains(self.client.get(reverse("central:home", args=[self.loc.code])), shown)   # owner's view
        self.login(self.mgr)
        self.assertContains(self.client.get(reverse("central:home", args=[self.loc.code])), shown)   # branch
        self.assertContains(self.client.get(reverse("home:dashboard")), shown)                    # branch home tile
        self.login(self.central_mgr)
        self.assertContains(self.client.get(reverse("office:branch", args=[self.loc.code])), shown)  # central


class HomeDebtTodayTests(StartBase):
    """The tile must use today at 10:00 (before the 15:00 rule switches the sales day) and at 16:00."""

    def _at(self, hour):
        today = timezone.localdate()
        return timezone.make_aware(datetime.datetime.combine(today, datetime.time(hour, 0)))

    def test_start_dated_today_shows_at_10_and_16(self):
        today = timezone.localdate()
        t = svc.get_target("central", self.loc.pk)
        svc.start_from_balance(self.r, t, day=today, amount=5_000_000, direction="branch_owes")
        for hour in (10, 16):
            now = self._at(hour)
            with real_report_hour(), mock.patch("django.utils.timezone.now", return_value=now):
                ctx = home.build(self.owner, now=now)
            self.assertEqual(ctx["debt_day"], today, hour)
            row = dict((loc.pk, b) for loc, b in ctx["accounts"])[self.loc.pk]
            self.assertEqual(row.balance, 5_000_000, hour)
            self.assertEqual(row.balance, central.balance(self.loc, today).balance)
            if hour == 10:
                self.assertEqual(ctx["day"], today - datetime.timedelta(days=1))   # sales still use yesterday

    def test_chosen_date_no_longer_wins(self):
        """T-102 (D-120) replaces «a chosen date wins»: the dashboard's «حساب با مرکزی» is always as of today, also
        with «date» in the address; its link opens the central page on that same day."""
        from apps.core import jalali
        today = timezone.localdate()
        t = svc.get_target("central", self.loc.pk)
        svc.start_from_balance(self.r, t, day=today, amount=5_000_000, direction="branch_owes")
        yday = today - datetime.timedelta(days=1)
        self.login(self.owner)
        r = self.client.get(reverse("owner:dashboard") + "?date=" + jalali.format_input(yday))
        self.assertEqual(r.context["debt_day"], today)
        row = dict((loc.pk, b) for loc, b in r.context["accounts"])[self.loc.pk]
        self.assertEqual(row.balance, central.balance(self.loc, today).balance)
        self.assertContains(r, reverse("central:home", args=[self.loc.code]) + "?date=" + jalali.format_input(today))

    def test_tab_shows_today(self):
        self.login(self.owner)
        page = self.client.get(reverse("owner:dashboard")).content.decode()
        from apps.core.templatetags.fa import jshort
        self.assertIn(f"تا {jshort(timezone.localdate())}", page)


class CheckBalancesSnapshotTests(StartBase):
    def test_reads_in_a_snapshot_and_writes_nothing(self):
        from apps.finance.management.commands import check_balances as cmd
        entered = []
        real = cmd.read_only_snapshot

        def spy():
            entered.append(1)
            return real()
        logs = AuditLog.objects.count()
        out = StringIO()
        with mock.patch.object(cmd, "read_only_snapshot", spy):
            call_command("check_balances", "--days", "5", stdout=out)
        self.assertIn(" 0 different.", out.getvalue())
        self.assertGreaterEqual(len(entered), 1)                      # one snapshot per branch
        self.assertEqual(AuditLog.objects.count(), logs)

    def test_snapshot_rolls_back_any_write(self):
        from apps.finance.management.commands.check_balances import read_only_snapshot
        n = CentralOpening.objects.count()
        with read_only_snapshot():
            CentralOpening.objects.create(location=self.loc, direction="settled", amount=0,
                                          start_date=timezone.localdate(), created_by=self.owner)
        self.assertEqual(CentralOpening.objects.count(), n)

    def test_real_difference_reported_with_both_values(self):
        from apps.finance import services as finance
        from apps.finance.management.commands import check_balances as cmd
        finance.set_opening(req(self.owner), source=self.src, amount=1_000_000,
                            start_date=timezone.localdate() - datetime.timedelta(days=2), note="آزمون")
        orig = finance.computed_balance
        with mock.patch.object(cmd.services, "computed_balance", lambda s, d: orig(s, d) + 1):
            out = StringIO()
            with self.assertRaises(CommandError):
                call_command("check_balances", "--days", "3", stdout=out)
        text = out.getvalue()
        self.assertIn("DIFFERENT:", text)
        self.assertIn("fast=", text)
        self.assertIn("slow=", text)
