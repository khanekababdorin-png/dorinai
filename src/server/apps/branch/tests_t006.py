"""
T-006 (owner decision 1405/09/22, D-024). Temporary test database only.

1-2. Backfill period inside THE ONE edit-window rule: until BRANCH_BACKFILL_UNTIL (inclusive) a branch manager may
     create/edit records dated from BRANCH_BACKFILL_FROM to today; afterwards today + 1 day again, automatically.
3-4. Counterparty balances: manager = own branch accounts only; owner = every account on one page with a filter;
     correction only through a new (versioned, audited) opening.
"""
import datetime

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch import services as bs
from apps.branch.models import CashClosing, Expense, PaymentSource
from apps.branch.tests import PW, closing_post, make_users
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.finance import services as fs
from apps.parties import services as ps
from apps.parties.models import Counterparty, CounterpartyEntry

D = datetime.timedelta
TODAY = timezone.localdate()
OPEN = dict(BRANCH_BACKFILL_FROM=(TODAY - D(days=20)).isoformat(), BRANCH_BACKFILL_UNTIL=(TODAY + D(days=3)).isoformat())
CLOSED = dict(BRANCH_BACKFILL_FROM=(TODAY - D(days=20)).isoformat(), BRANCH_BACKFILL_UNTIL=(TODAY - D(days=1)).isoformat())


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class Base(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.fatemi_mgr, self.shahin, self.fatemi = make_users()
        self.shahrara = Location.objects.get(code="shahrara")
        self.today = timezone.localdate()
        self.cash = PaymentSource.objects.get(location=self.shahin, code="cash")

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW}).status_code, 302)

    def expense(self, day):
        self.client.post("/branch/shahin/expenses/new/", {
            "expense_date": jalali.format_input(day), "expense_time": "10:00", "amount": "1000",
            "description": "تکمیل سوابق", "payment_source": self.cash.pk})
        return Expense.objects.filter(expense_date=day).exists()


class BackfillTests(Base):
    def test_default_dates(self):
        with override_settings(BRANCH_BACKFILL_FROM="1405/09/01", BRANCH_BACKFILL_UNTIL="1405/09/27"):
            self.assertEqual(bs.backfill_period(datetime.date(2026, 12, 18)),
                             (datetime.date(2026, 11, 22), datetime.date(2026, 12, 18)))     # inclusive
            self.assertIsNone(bs.backfill_period(datetime.date(2026, 12, 19)))               # closes by itself
        with override_settings(BRANCH_BACKFILL_UNTIL=""):
            self.assertIsNone(bs.backfill_period())

    def test_open_without_end_date_until_owner_closes(self):
        """D-079 (owner 1405/09/28, T-063): default "open" = no end date; managers keep recording past days (from
        BRANCH_BACKFILL_FROM); an end date or an empty value (owner's choice) closes it again; future stays forbidden."""
        from django.conf import settings
        self.assertEqual(settings.BRANCH_BACKFILL_UNTIL, "open")                          # the default
        far = datetime.date(2030, 1, 1)
        with override_settings(BRANCH_BACKFILL_FROM="1405/09/01", BRANCH_BACKFILL_UNTIL="open"):
            self.assertEqual(bs.backfill_period(far), (datetime.date(2026, 11, 22), None))
            self.assertEqual(bs.edit_window_start(self.mgr, self.shahin), datetime.date(2026, 11, 22))
            self.assertIn("تا وقتی مالک آن را ببندد", bs.edit_window_message())
        with override_settings(BRANCH_BACKFILL_FROM="1405/09/01", BRANCH_BACKFILL_UNTIL=" OPEN "):
            self.assertIsNotNone(bs.backfill_period(far))
        with override_settings(BRANCH_BACKFILL_FROM=(TODAY - D(days=20)).isoformat(), BRANCH_BACKFILL_UNTIL="open"):
            self.login(self.mgr)
            self.assertTrue(self.expense(self.today - D(days=15)))                        # past day: allowed
            self.assertFalse(self.expense(self.today + D(days=1)))                        # future: still owner only
        with override_settings(**CLOSED):
            self.assertIsNone(bs.backfill_period())                                       # owner closed it

    @override_settings(**OPEN)
    def test_manager_backfills_every_record_type_while_open(self):
        old = self.today - D(days=15)
        first = self.today - D(days=20)
        self.login(self.mgr)
        self.assertTrue(self.expense(old))
        self.assertTrue(self.expense(first))                                       # first day of the period
        self.assertFalse(self.expense(first - D(days=1)))                          # before it: no
        self.assertFalse(self.expense(self.today + D(days=1)))                     # future: never
        r = self.client.post("/branch/shahin/closings/new/?shift=3", closing_post(jalali.format_input(old), 3))
        self.assertEqual(r.status_code, 302)
        c = CashClosing.objects.get(location=self.shahin, business_date=old)
        self.assertEqual(self.client.get(f"/branch/shahin/closings/{c.pk}/edit/").status_code, 200)
        # supplier invoice / payment and exit through the same rule
        veg = Counterparty.objects.create(name="تره‌بار بک‌فیل")
        acc = ps.open_branch_account(req(self.owner), location=self.shahin, counterparty=veg)
        ps.save_entry(req(self.mgr), acc=acc, kind="invoice", entry_date=old, amount=5000)
        fs.set_opening(req(self.owner), source=self.cash, amount=10_000_000, start_date=first - D(days=5), note="شمارش")
        ps.save_entry(req(self.mgr), acc=acc, kind="payment", entry_date=old, amount=2000, payment_source=self.cash)
        fs.save_exit(req(self.mgr), location=self.shahin, source=self.cash, day=old, title="A", amount=1000)
        self.assertEqual(CounterpartyEntry.objects.filter(account=acc, entry_date=old).count(), 2)
        with self.assertRaises(bs.BusinessError):
            ps.save_entry(req(self.mgr), acc=acc, kind="invoice", entry_date=self.today + D(days=1), amount=1)

    @override_settings(**CLOSED)
    def test_after_end_date_one_day_rule_again(self):
        self.login(self.mgr)
        self.assertFalse(self.expense(self.today - D(days=15)))
        self.assertFalse(self.expense(self.today - D(days=2)))
        self.assertTrue(self.expense(self.today - D(days=1)))
        self.assertTrue(self.expense(self.today))
        with self.assertRaises(bs.BusinessError):
            fs.save_exit(req(self.mgr), location=self.shahin, source=self.cash, day=self.today - D(days=5),
                         title="A", amount=1)

    @override_settings(**CLOSED)
    def test_owner_unchanged_any_date(self):
        self.login(self.owner)
        self.assertTrue(self.expense(self.today - D(days=200)))
        self.assertIsNone(bs.edit_window_start(self.owner, self.shahin))


class BalanceTests(Base):
    def setUp(self):
        super().setUp()
        self.cp = Counterparty.objects.create(name="قصابی مانده")
        self.sh = ps.open_branch_account(req(self.owner), location=self.shahin, counterparty=self.cp)
        self.fa = ps.open_branch_account(req(self.owner), location=self.fatemi, counterparty=self.cp)
        self.ce = ps.ensure_central_account(req(self.owner), self.cp)
        for acc, amount in ((self.sh, 1_111_000), (self.fa, 2_222_000), (self.ce, 3_333_000)):
            ps.set_opening(req(self.owner), acc=acc, direction="we_owe", amount=amount, start_date=self.today, note="دفتر")

    def test_manager_sees_only_own_branch_balances(self):
        self.login(self.mgr)
        page = self.client.get("/branch/shahin/suppliers/").content.decode()
        self.assertIn(f'/branch/shahin/suppliers/{self.sh.pk}/"', page)     # T-047: names only, balance on the account page
        self.assertNotIn(f'/suppliers/{self.fa.pk}/"', page)
        self.assertNotIn("۲٬۲۲۲٬۰۰۰", page)
        self.assertNotIn("۳٬۳۳۳٬۰۰۰", page)
        self.assertContains(self.client.get(f"/branch/shahin/suppliers/{self.sh.pk}/"), "۱٬۱۱۱٬۰۰۰")
        for pk in (self.fa.pk, self.ce.pk):
            self.assertEqual(self.client.get(f"/branch/shahin/suppliers/{pk}/").status_code, 404)
        self.assertEqual(self.client.get("/owner/parties/balances/").status_code, 403)

    def test_owner_sees_all_with_filter(self):
        self.login(self.owner)
        page = self.client.get("/owner/parties/balances/").content.decode()
        for amount in ("۱٬۱۱۱٬۰۰۰", "۲٬۲۲۲٬۰۰۰", "۳٬۳۳۳٬۰۰۰"):
            self.assertIn(amount, page)
        page = self.client.get("/owner/parties/balances/?branch=fatemi").content.decode()
        self.assertIn("۲٬۲۲۲٬۰۰۰", page)
        self.assertNotIn("۱٬۱۱۱٬۰۰۰", page)
        self.assertNotIn("۳٬۳۳۳٬۰۰۰", page)
        page = self.client.get("/owner/parties/balances/?branch=central").content.decode()
        self.assertIn("۳٬۳۳۳٬۰۰۰", page)
        self.assertNotIn("۲٬۲۲۲٬۰۰۰", page)

    def test_owner_corrects_balance_through_opening_audited(self):
        self.login(self.owner)
        url = f"/owner/parties/account/{self.sh.pk}/opening/"
        d = jalali.format_input(self.today)
        r = self.client.post(url, {"direction": "we_owe", "amount": "1500000", "start_date": d, "note": ""})
        self.assertEqual(r.status_code, 200)                                     # reason required
        self.assertEqual(ps.account(self.sh).balance, 1_111_000)
        self.assertEqual(self.client.post(url, {"direction": "we_owe", "amount": "1500000", "start_date": d,
                                                "note": "اصلاح با دفتر"}).status_code, 302)
        self.assertEqual(ps.account(self.sh).balance, 1_500_000)
        self.assertEqual(self.sh.openings.count(), 2)                             # earlier version kept
        log = AuditLog.objects.filter(action="counterparty_opening.update").latest("pk")
        self.assertEqual((log.actor, log.before["amount"], log.after["amount"]), (self.owner, 1_111_000, 1_500_000))
        self.login(self.mgr)                                                      # manager: no correction (T-005)
        self.assertEqual(self.client.post(f"/branch/shahin/suppliers/{self.sh.pk}/opening/", {
            "direction": "settled", "start_date": d, "note": "x"}).status_code, 403)
