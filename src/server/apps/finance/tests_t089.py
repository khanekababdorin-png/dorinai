"""T-089 Part B (owner, D-105): a recorded real balance is the new base of the following days; a day's «کسر / اضافه» =
its real balance − (last real balance before it + entries since then); the month total = Σ of these; an entry on a past
day corrects the days it affects, also across a month boundary; a real balance typed by a person is never changed.
The owner's case reproduced with numbers (exits dated 30 Azar recorded on 3 Dey, real balance of 1 Dey entered).
Invented data only."""
from django.test import TestCase

from apps.accounts.models import Role, User
from apps.branch.models import PaymentSource
from apps.branch.tests import PW
from apps.core import jalali
from apps.core.models import Location
from apps.finance import services
from apps.finance.models import SourceRealBalance

AZ20, AZ28, AZ30 = jalali.parse("1405/09/20"), jalali.parse("1405/09/28"), jalali.parse("1405/09/30")
DEY1, DEY3 = jalali.parse("1405/10/01"), jalali.parse("1405/10/03")
OPENING = 10_000_000


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class ChainBase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("t_owner89", password=PW, role=Role.OWNER)
        self.loc = Location.objects.get(code="fatemi")
        self.src = (PaymentSource.objects.filter(location=self.loc, is_active=True).exclude(exit_titles="")
                    .order_by("sort_order", "id").first())
        self.title = next(t for t in self.src.exit_titles if t in (self.loc.exit_titles or "") and t != "C")
        services.set_opening(req(self.owner), source=self.src, amount=OPENING, start_date=AZ20, note="آزمون")

    def real(self, day, amount):
        return services.save_real_balance(req(self.owner), source=self.src, day=day, amount=amount)

    def exit(self, day, amount):
        return services.save_exit(req(self.owner), location=self.loc, source=self.src, day=day, title=self.title,
                                  amount=amount)

    def diff(self, day):
        return services.card_day(self.src, day).diff

    def month(self, day):
        return services.card_month_to_date(self.src, day).total


class OwnerCaseTests(ChainBase):
    """28 Azar real 9,000,000 (shortage 1,000,000); 1 Dey real 6,000,000; on 3 Dey exits of 3,000,000 dated 30 Azar."""

    def test_without_real_balance_on_30_azar(self):
        self.real(AZ28, 9_000_000)
        self.real(DEY1, 6_000_000)
        self.assertEqual(self.diff(AZ28), -1_000_000)
        # before the exits: 1 Dey continues from 28 Azar's real balance (9,000,000) -> shortage 3,000,000
        # (the replaced D-063 rule compared with the pure system balance 10,000,000 and showed −4,000,000)
        self.assertEqual(self.diff(DEY1), -3_000_000)
        self.assertEqual(services.card_day(self.src, DEY1).base_kind, "carried")
        self.exit(AZ30, 3_000_000)                       # recorded later (on 3 Dey), dated 30 Azar
        # after: 1 Dey is corrected at once -> 0 (D-063 would have kept −1,000,000: the 28 Azar shortage repeated)
        self.assertEqual(self.diff(DEY1), 0)
        self.assertEqual(self.month(DEY3), 0)            # Dey month: nothing left
        self.assertEqual(self.month(AZ30), -1_000_000)   # Azar month: only 28 Azar, counted once
        self.assertEqual(services.card_balance(self.src, AZ30), (6_000_000, False))   # 9,000,000 − 3,000,000

    def test_with_real_balance_on_30_azar(self):
        self.real(AZ28, 9_000_000)
        r30 = self.real(AZ30, 6_000_000)
        self.real(DEY1, 6_000_000)
        self.assertEqual(self.diff(AZ30), -3_000_000)    # the missing exits showed on 30 Azar
        self.assertEqual(self.diff(DEY1), 0)
        self.exit(AZ30, 3_000_000)
        self.assertEqual(self.diff(AZ30), 0)             # corrected on the day the exits belong to
        self.assertEqual(self.diff(DEY1), 0)             # 1 Dey starts from 30 Azar's typed real balance
        self.assertEqual(self.month(AZ30), -1_000_000)
        self.assertEqual(self.month(DEY3), 0)
        r30.refresh_from_db()
        self.assertEqual((r30.amount, r30.superseded_at), (6_000_000, None))     # a typed real balance never changes
        self.assertEqual(SourceRealBalance.objects.filter(source=self.src, superseded_at__isnull=True).count(), 3)

    def test_void_and_edit_on_past_day_correct_later_days(self):
        self.real(AZ28, 9_000_000)
        self.real(DEY1, 6_000_000)
        x = self.exit(AZ30, 3_000_000)
        self.assertEqual(self.diff(DEY1), 0)
        services.save_exit(req(self.owner), location=self.loc, source=self.src, exit_obj=x, day=AZ30,
                           title=self.title, amount=2_000_000)
        self.assertEqual(self.diff(DEY1), -1_000_000)
        services.void_exit(req(self.owner), x, "آزمون")
        self.assertEqual(self.diff(DEY1), -3_000_000)


class ChainRuleTests(ChainBase):
    def test_days_without_real_continue_from_last_real(self):
        self.real(AZ28, 9_000_000)
        self.assertEqual(services.card_balance(self.src, AZ30), (9_000_000, False))
        self.assertEqual(services.expected_balance(self.src, DEY1), 9_000_000)
        self.assertEqual(services.computed_balance(self.src, DEY1), OPENING)      # the pure system figure is kept

    def test_month_total_is_sum_of_day_differences(self):
        self.real(AZ28, 9_000_000)                       # −1,000,000
        self.real(AZ30, 9_500_000)                       # +500,000
        self.assertEqual(self.diff(AZ30), 500_000)
        self.assertEqual(self.month(AZ30), -500_000)

    def test_fast_and_direct_reading_agree(self):
        self.real(AZ28, 9_000_000)
        self.exit(AZ30, 1_000_000)
        self.real(DEY1, 7_500_000)
        led = services.SourceLedger(self.src)
        for d in (AZ28, AZ30, DEY1, DEY3):
            self.assertEqual(services.card_day(self.src, d, led), services.card_day(self.src, d))
            self.assertEqual(services.card_balance(self.src, d, led), services.card_balance(self.src, d))
            self.assertEqual(led.expected(d), services.expected_balance(self.src, d))


class ChangesCommandTests(ChainBase):
    def test_lists_only_days_after_a_gap(self):
        from io import StringIO
        from django.core.management import call_command
        self.real(AZ28, 9_000_000)
        self.real(DEY1, 6_000_000)
        out = StringIO()
        call_command("check_balances", "--changes", stdout=out)
        text = out.getvalue()
        self.assertIn("0 unexpected", text)
        self.assertIn("-4000000 -> -3000000", text)        # 1 Dey: D-063 −4,000,000, D-105 −3,000,000
        self.assertNotIn("1405/09/28", text.replace("۱۴۰۵", "1405"))   # a day after a real balance never changes
