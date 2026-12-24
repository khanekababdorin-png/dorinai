"""T-071 (owner, speed — NO number may change), all three branches:
(1) the card balance chain is read ONCE per page (services.SourceLedger): day N = closing balance of day N-1 + day N's
    own movements; it never restarts at a month start; a day without movements carries the balance forward; an edit /
    void / clear + undo / reset of an earlier day shows at once on every later day (nothing is stored). Every figure
    equals the direct per-day calculation (computed_balance / card_day / card_month_to_date without a ledger).
(2) the cash report reads its days once (cash.CashWindow) with the same figures as day_total day by day.
(3) owner menu counts read once per page; WebP logo with PNG fallback; service worker cache-first for versioned files.
Invented amounts only."""
import datetime

from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.branch import cash
from apps.branch import services as bs
from apps.branch.models import CashFieldDef, ClosingOverride, Expense, PaymentSource
from apps.core import jalali
from apps.owner import restart as rs
from apps.parties.tests_t013_flow import BRANCHES, Base, req
from . import cards, services
from .models import SourceExit

K = CashFieldDef.Kind
R = CashFieldDef.Role
J = jalali.parse
OPENING = 10_000_000


class ChainBase(Base):
    def card(self, code, start="1405/09/20", amount=OPENING):
        src, _ = self.bank_source(self.locs[code])
        services.set_opening(req(self.owner), source=src, amount=amount, start_date=J(start), note="آزمون")
        return src

    def expense(self, src, day, amount, **kw):
        return Expense.objects.create(location=src.location, expense_date=J(day), expense_time=datetime.time(10),
                                      amount=amount, description="آزمون", payment_source=src,
                                      created_by=self.owner, **kw)

    def closing(self, src, day, pos_amount, shift=3):
        """A report of the day: the card's own field = pos_amount, every other amount 0 (slips = the same)."""
        loc = src.location
        manual = {f.code: 0 for f in CashFieldDef.objects.filter(location=loc, is_active=True, kind=K.MANUAL)}
        manual[CashFieldDef.objects.get(location=loc, source=src, is_active=True).code] = pos_amount
        manual[CashFieldDef.objects.filter(location=loc, is_active=True, role=R.TOTAL_SLIPS).first().code] = pos_amount
        return bs.save_closing(req(self.owner), location=loc, closing=None, business_date=J(day), shift=shift,
                               manual_values=manual, new_receivables=[], payments=[], note="", person_lines=[])

    def days(self, first, last):
        d, out = J(first), []
        while d <= J(last):
            out.append(d)
            d += datetime.timedelta(days=1)
        return out

    def assert_same_as_direct(self, src, first="1405/09/15", last="1405/10/05"):
        """Every figure from the ledger == the direct per-day calculation (the pre-T-071 path)."""
        led = services.SourceLedger(src)
        for d in self.days(first, last):
            self.assertEqual(led.computed(d), services.computed_balance(src, d), d)
            self.assertEqual(services.card_day(src, d, led), services.card_day(src, d), d)
            self.assertEqual(services.card_balance(src, d, led), services.card_balance(src, d), d)
        for d in (J("1405/09/30"), J("1405/10/01"), J("1405/10/03")):
            past = cards.past_days(src, d)
            for row in past:
                cd = services.card_day(src, row["day"])
                self.assertEqual((row["real"], row["diff"]), (cd.real, cd.diff), row["day"])
                self.assertEqual((row["amount"], row["is_real"]), services.card_balance(src, row["day"]))
        return led


class MonthChangeTests(ChainBase):
    def test_day_one_continues_from_last_day_of_previous_month_every_branch(self):
        for code in BRANCHES:
            src = self.card(code)
            self.expense(src, "1405/09/29", 1_000_000)
            self.closing(src, "1405/09/30", 4_000_000)
            self.expense(src, "1405/10/01", 500_000)
            led = self.assert_same_as_direct(src)
            # 1 Dey = 30 Azar's closing balance + 1 Dey's own entries (no restart at the month start)
            self.assertEqual(led.computed(J("1405/09/30")), OPENING - 1_000_000 + 4_000_000)
            self.assertEqual(led.computed(J("1405/10/01")), led.computed(J("1405/09/30")) - 500_000)
            fig = services.card_day(src, J("1405/10/01"))
            self.assertEqual((fig.base, fig.base_kind), (OPENING + 3_000_000, "computed"))

    def test_monthly_strip_still_restarts_on_the_first(self):
        """The surplus / shortage strip and the card alert stay MONTHLY: on 1 Dey only 1 Dey counts, allowed = 1 day."""
        for code in BRANCHES:
            src = self.card(code)
            services.save_real_balance(req(self.owner), source=src, day=J("1405/09/29"), amount=OPENING - 3_000_000)
            services.save_real_balance(req(self.owner), source=src, day=J("1405/10/01"), amount=OPENING - 3_400_000)
            led = services.SourceLedger(src)
            cell = services.card_month_to_date(src, J("1405/10/01"), led)
            self.assertEqual((cell.total, cell.counted, cell.missing), (-400_000, 1, 0), code)
            self.assertEqual(cell.allowed, bs.daily_allowance(src.location, src) * 1)
            self.assertEqual(cell, services.card_month_to_date(src, J("1405/10/01")))
            azar = services.card_month_to_date(src, J("1405/09/30"))
            self.assertEqual((azar.total, azar.counted), (-3_000_000, 1))


class OldDayChangeTests(ChainBase):
    def test_editing_an_old_day_updates_every_later_day(self):
        for code in BRANCHES:
            src = self.card(code)
            e = self.expense(src, "1405/09/22", 1_000_000)
            self.expense(src, "1405/09/27", 200_000)
            before = {r["day"]: r["amount"] for r in cards.past_days(src, J("1405/10/01"))}
            self.login(self.owner)
            r = self.client.post(f"/branch/{code}/expenses/{e.pk}/edit/", {
                "expense_date": "1405/09/22", "expense_time": "10:00", "amount": "1,300,000", "description": "آزمون",
                "payment_source": str(src.pk), "source_note": "", "salary_month": ""})
            self.assertEqual(r.status_code, 302, code)
            after = {r["day"]: r["amount"] for r in cards.past_days(src, J("1405/10/01"))}
            for d, amount in after.items():
                self.assertEqual(amount, before[d] - (300_000 if d >= J("1405/09/22") else 0), (code, d))
            self.assert_same_as_direct(src)

    def test_voiding_an_old_entry_updates_every_later_day(self):
        for code in BRANCHES:
            src = self.card(code)
            e = self.expense(src, "1405/09/23", 700_000)
            x = SourceExit.objects.create(location=src.location, source=src, exit_date=J("1405/09/24"), title="A",
                                          amount=900_000, created_by=self.owner)
            led0 = services.SourceLedger(src)
            self.login(self.owner)
            r = self.client.post(f"/branch/{code}/expenses/{e.pk}/void/", {"reason": "آزمون"})
            self.assertEqual(r.status_code, 302)
            services.void_exit(req(self.owner), x, "آزمون")
            led1 = self.assert_same_as_direct(src)
            self.assertEqual(led1.computed(J("1405/09/22")), led0.computed(J("1405/09/22")))
            self.assertEqual(led1.computed(J("1405/09/23")), led0.computed(J("1405/09/23")) + 700_000)
            self.assertEqual(led1.computed(J("1405/10/02")), led0.computed(J("1405/10/02")) + 1_600_000)

    def test_clear_day_and_undo_follow_on_every_later_day(self):
        for code in BRANCHES:
            src = self.card(code)
            loc = src.location
            self.closing(src, "1405/09/25", 2_500_000)
            full = services.SourceLedger(src).computed(J("1405/10/01"))
            bs.clear_cash_day(req(self.owner), loc, J("1405/09/25"), "آزمون")
            led = self.assert_same_as_direct(src)
            self.assertEqual(led.computed(J("1405/10/01")), full - 2_500_000, code)
            self.assertEqual(cash.past_days(loc, J("1405/10/01"))[6].has_report, False)
            bs.undo_clear_cash_day(req(self.owner), loc, J("1405/09/25"))
            led = self.assert_same_as_direct(src)
            self.assertEqual(led.computed(J("1405/10/01")), full)

    def test_card_reset_moves_the_chain_start(self):
        """«ریست کامل» = a new opening (amount 0 from the chosen day): the chain starts there; older days read 0."""
        for code in BRANCHES:
            src = self.card(code)
            self.expense(src, "1405/09/21", 1_000_000)
            self.expense(src, "1405/09/26", 400_000)
            t = rs.Target("source", src, src.location)
            rs.card_reset(req(self.owner), t, mode=rs.RESET_FULL, start_date=J("1405/09/25"), reason="آزمون",
                          confirm=rs.CONFIRM_RESET[rs.RESET_FULL])
            led = self.assert_same_as_direct(src)
            self.assertEqual(led.computed(J("1405/09/24")), 0)
            self.assertEqual(led.computed(J("1405/09/30")), -400_000, code)


class EmptyDayTests(ChainBase):
    def test_days_without_entries_carry_the_last_balance(self):
        for code in BRANCHES:
            src = self.card(code)
            self.expense(src, "1405/09/21", 1_000_000)
            self.expense(src, "1405/09/28", 100_000)
            self.expense(src, "1405/09/27", 50_000, is_void=True)          # a void entry moves nothing
            led = self.assert_same_as_direct(src)
            for d in self.days("1405/09/22", "1405/09/27"):
                self.assertEqual(led.computed(d), OPENING - 1_000_000, (code, d))
                self.assertEqual(led.day_moves(d), (0, 0, 0, 0))
            # T-089 (owner): «همه‌ی روزها» — from today down, the open day included, stops at the start
            past = cards.past_days(src, J("1405/09/24"), today=J("1405/09/26"))
            self.assertEqual([r["day"] for r in past], self.days("1405/09/20", "1405/09/26")[::-1])
            self.assertEqual(led.computed(J("1405/09/19")), 0)                  # before the opening

    def test_source_without_opening(self):
        for code in BRANCHES:
            src = PaymentSource.objects.create(location=self.locs[code], code="t071", name="پوز آزمون T071",
                                               kind=PaymentSource.Kind.POS, sort_order=98)
            self.expense(src, "1405/09/21", 300_000)
            self.assert_same_as_direct(src)
            self.assertEqual(services.SourceLedger(src).computed(J("1405/10/01")), -300_000)


class CashWindowTests(ChainBase):
    def test_window_figures_equal_day_by_day_figures(self):
        for code in BRANCHES:
            src = self.card(code)
            loc = src.location
            self.closing(src, "1405/09/26", 1_000_000, shift=1)
            self.closing(src, "1405/09/26", 2_000_000, shift=2)
            self.closing(src, "1405/09/27", 3_000_000, shift=1)                 # one shift only = incomplete
            c = self.closing(src, "1405/09/28", 4_000_000)
            f = CashFieldDef.objects.filter(location=loc, kind=K.COMPUTED, role=R.OVER_SHORT).first()
            ClosingOverride.objects.create(closing=c, field=f, amount=-123_000, created_by=self.owner)   # manual value
            w = cash.CashWindow(loc, J("1405/09/20"), J("1405/10/01"))
            for d in self.days("1405/09/20", "1405/10/01"):
                self.assertEqual(cash.day_total(loc, d, w), cash.day_total(loc, d), (code, d))
            self.assertEqual(cash.day_total(loc, J("1405/09/28"), w).over_short, -123_000)
            self.assertFalse(cash.day_total(loc, J("1405/09/27"), w).complete)
            self.assertEqual(bs.cash_month_to_date(loc, J("1405/09/30")).counted, 3)

    def test_past_days_and_month_strip_queries_do_not_grow_with_days(self):
        loc = self.locs["shahin"]
        src = self.card("shahin", start="1405/08/01")
        for d in self.days("1405/08/01", "1405/09/30"):
            self.expense(src, jalali.format_input(d), 10_000)
        with CaptureQueriesContext(connection) as q:
            cards.past_days(src, J("1405/10/01"))
        self.assertLess(len(q), 10)
        with CaptureQueriesContext(connection) as q:
            cash.past_days(loc, J("1405/10/01"))
        self.assertLess(len(q), 12)
        with CaptureQueriesContext(connection) as q:
            services.card_month_to_date(src, J("1405/09/30"))
        self.assertLess(len(q), 10)


class SmallSpeedItemsTests(ChainBase):
    def test_owner_menu_counts_read_once_per_page(self):
        from unittest import mock
        from apps.files import services as files_services     # T-087: the only count left in the owner menu
        self.login(self.owner)
        with mock.patch.object(files_services, "unread_message_count",
                               wraps=files_services.unread_message_count) as pc:
            r = self.client.get("/branch/shahin/cash/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(pc.call_count, 1)

    def test_logo_webp_with_png_fallback_and_cache_first_worker(self):
        self.login(self.owner)
        page = self.client.get("/owner/").content.decode()
        self.assertIn('type="image/webp"', page)
        self.assertIn("img/logo-nastaliq.webp", page)
        self.assertIn("img/logo-nastaliq.png", page)                     # fallback for old browsers
        sw = self.client.get("/sw.js").content.decode()
        self.assertIn("isVersioned", sw)
        self.assertIn("c.match(req)", sw)


class CheckCommandTests(ChainBase):
    def test_check_balances_is_read_only_and_reports_no_difference(self):
        from io import StringIO
        from django.core.management import call_command
        from apps.core.models import AuditLog
        for code in BRANCHES:
            src = self.card(code)
            self.expense(src, "1405/09/22", 400_000)
            self.closing(src, "1405/09/24", 900_000)
        logs, exps = AuditLog.objects.count(), Expense.objects.count()
        out = StringIO()
        call_command("check_balances", "--days", "60", stdout=out)
        self.assertIn(" 0 different.", out.getvalue())
        self.assertEqual((AuditLog.objects.count(), Expense.objects.count()), (logs, exps))
