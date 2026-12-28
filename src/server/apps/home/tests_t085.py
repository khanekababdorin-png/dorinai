"""T-085 (owner, D-100): contest growth and manager targets with worked examples (months of 29 / 30 / 31 days, missing
reports, the 10% limit, reset, announcement), and that a manager's page holds no percentage and no other branch.
Invented data only (test database)."""
import datetime
from fractions import Fraction
from types import SimpleNamespace as NS
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from apps.core.models import AuditLog
from apps.home import contest as C
from apps.home.models import ContestAnnouncement, ContestMonthSales, ContestPeriod
from apps.home.tests import HomeBase, NAMES
from apps.parties.tests_t013_flow import req

M = 1_000_000
DEY = (1405, 10)                 # 30 days
ESF_1404 = (1404, 12)            # 29 days (1404 is not a leap year)
FAR_1405 = (1405, 1)             # 31 days


def jd(jy, jm, d):
    return C.month_bounds(jy, jm)[0] + datetime.timedelta(days=d - 1)


def fill(jy, jm, days, amount):
    """{date: amount} for the given day numbers of a month."""
    return {jd(jy, jm, d): amount for d in days}


class MonthLengthTests(TestCase):
    def test_29_30_31(self):
        self.assertEqual(C.month_days(*ESF_1404), 29)
        self.assertEqual(C.month_days(1403, 12), 30)       # leap Esfand
        self.assertEqual(C.month_days(*DEY), 30)
        self.assertEqual(C.month_days(*FAR_1405), 31)


class GrowthTests(TestCase):
    """Worked examples of the owner's rule."""

    def test_base_of_owner_numbers_mehr_aban_azar(self):
        # Mehr 300M, Aban 330M, Azar 360M (30 days each) → (990M) ÷ 90 days = 11M a day
        bms = [C.base_month(1405, m, v, {}) for m, v in ((7, 300 * M), (8, 330 * M), (9, 360 * M))]
        self.assertEqual(C.base_average(bms), 11 * M)

    def test_base_of_months_with_different_lengths(self):
        # Shahrivar (31 days) 310M + Mehr (30 days) 300M = 610M ÷ 61 days = 10M a day
        bms = [C.base_month(1405, 6, 310 * M, {}), C.base_month(1405, 7, 300 * M, {})]
        self.assertEqual(C.base_average(bms), 10 * M)

    def test_owner_number_wins_over_app_data(self):
        daily = fill(1405, 9, range(1, 31), 5 * M)                       # the app says 150M
        self.assertEqual(C.base_month(1405, 9, 360 * M, daily).avg, 12 * M)
        app = C.base_month(1405, 9, None, daily)
        self.assertEqual((app.source, app.avg, app.missing), ("app", 5 * M, 0))

    def test_app_month_with_missing_days_and_month_without_data(self):
        app = C.base_month(1405, 9, None, fill(1405, 9, range(1, 21), 6 * M))      # 20 complete days of 30
        self.assertEqual((app.avg, app.counted, app.missing), (6 * M, 20, 10))
        none = C.base_month(1405, 8, None, {})
        self.assertEqual(none.source, "none")
        self.assertIsNone(C.base_average([app, none]))                   # the owner must enter Aban

    def test_live_counts_only_complete_days_and_reports_missing(self):
        # Dey 1..8, day 7 missing; 12M a day; base 11M → avg 12M, growth 1/11 = 9.1%
        daily = fill(*DEY, [1, 2, 3, 4, 5, 6, 8], 12 * M)
        s = C.live_standing(NS(pk=1, name="x"), daily, *DEY, jd(*DEY, 8), Fraction(11 * M), [])
        self.assertEqual((s.avg, s.counted, s.missing, s.elapsed), (12 * M, 7, 1, 8))
        self.assertEqual(s.growth, Fraction(1, 11))
        self.assertEqual(s.percent, 9.1)
        self.assertEqual(s.percent_fa, "۹٫۱٪ رشد")

    def test_final_whole_month_total_over_days_30(self):
        daily = fill(*DEY, range(1, 31), 13_200_000)                     # 396M ÷ 30 = 13.2M
        s = C.final_standing(NS(pk=1), daily, *DEY, Fraction(11 * M), [])
        self.assertEqual(s.avg, Fraction(13_200_000))
        self.assertEqual(s.percent, 20.0)

    def test_final_29_and_31_days(self):
        esf = C.final_standing(NS(pk=1), fill(*ESF_1404, range(1, 30), 10 * M), *ESF_1404, Fraction(10 * M), [])
        self.assertEqual((esf.avg, esf.growth), (10 * M, 0))
        self.assertEqual(esf.percent_fa, "بدون تغییر")
        far = C.final_standing(NS(pk=1), fill(*FAR_1405, range(1, 32), 9 * M), *FAR_1405, Fraction(10 * M), [])
        self.assertEqual(far.avg, 9 * M)
        self.assertEqual(far.percent_fa, "۱۰٪ افت")

    def test_final_waits_for_every_day(self):
        s = C.final_standing(NS(pk=1), fill(*DEY, range(1, 30), 13 * M), *DEY, Fraction(11 * M), [])
        self.assertIsNone(s.avg)
        self.assertEqual(s.missing, 1)
        self.assertFalse(C.can_announce([s]))

    def test_ranking_and_tie(self):
        a = C.live_standing(NS(pk=1), fill(*DEY, [1], 12 * M), *DEY, jd(*DEY, 1), Fraction(10 * M), [])
        b = C.live_standing(NS(pk=2), fill(*DEY, [1], 12 * M), *DEY, jd(*DEY, 1), Fraction(10 * M), [])
        c = C.live_standing(NS(pk=3), {}, *DEY, jd(*DEY, 1), Fraction(10 * M), [])
        self.assertEqual([s.location.pk for s in C.ranked([c, a, b])][-1], 3)
        self.assertEqual(C.winners([a, b]), [a, b])                      # a tie: both win
        self.assertEqual(C.winners([a, b, c]), [])                       # a missing figure: nobody yet


class TargetTests(TestCase):
    """Worked examples of the target rule (Dey 1405 = 30 days; tonight = day 11)."""
    T0 = jd(*DEY, 11)
    TEN_DAYS = fill(*DEY, range(1, 11), 10 * M)              # 100M in days 1–10, base 10M a day

    def plan(self, rival, leader=False, daily=None, base=Fraction(10 * M)):
        return C.plan_targets(self.TEN_DAYS if daily is None else daily, base, rival, leader, *DEY, self.T0)

    def test_win_target_spread_evenly_without_pattern(self):
        # rival +4% → 10.4M × 30 = 312M needed; 312 − 100 = 212M over 20 nights = 10.6M (≤ 11M limit)
        p = self.plan(Fraction(4, 100))
        self.assertTrue(p.even)                            # fewer than 2 days of some weekdays
        self.assertEqual(len(p.nights), 20)
        self.assertEqual(p.nights[0].amount, 10_600_000)
        self.assertEqual(p.title, "برای اول شدن")
        self.assertFalse(p.nights[0].capped)

    def test_10_percent_limit_makes_it_tonights_target(self):
        # rival +10% → 330M needed; 230M / 20 = 11.5M > 1.1 × 10M → 11M, «هدف امشب»
        p = self.plan(Fraction(1, 10))
        self.assertEqual(p.nights[0].amount, 11 * M)
        self.assertTrue(all(n.capped for n in p.nights))
        self.assertEqual(p.title, "هدف امشب")

    def test_leader_target_never_shows_the_lead(self):
        # runner-up −20% → only 8M × 30 = 240M needed; 140M / 20 = 7M; shown = the usual 10M («برای اول ماندن»)
        p = self.plan(Fraction(-20, 100), leader=True)
        self.assertEqual(p.nights[0].amount, 10 * M)
        self.assertEqual(p.title, "برای اول ماندن")

    def test_missing_day_counted_at_own_average(self):
        # day 5 missing: 9 days × 10M known + 1 day estimated at 10M → same as test_win_target…
        daily = {d: v for d, v in self.TEN_DAYS.items() if d != jd(*DEY, 5)}
        self.assertEqual(self.plan(Fraction(4, 100), daily=daily).nights[0].amount, 10_600_000)

    def test_weekday_pattern(self):
        # 8 weeks of history before Dey: Fridays 20M, other days 10M; Dey 1–10 the same pattern.
        start = jd(*DEY, 11) - datetime.timedelta(days=56)
        daily = {}
        for i in range(66):
            d = start + datetime.timedelta(days=i)
            if d < self.T0:
                daily[d] = 20 * M if d.weekday() == 4 else 10 * M
        p = C.plan_targets(daily, Fraction(11 * M), Fraction(2, 100), False, *DEY, self.T0)
        self.assertFalse(p.even)
        fri = [n for n in p.nights if n.day.weekday() == 4]
        other = [n for n in p.nights if n.day.weekday() != 4]
        self.assertEqual(fri[0].usual, 20 * M)
        self.assertEqual(other[0].usual, 10 * M)
        k = Fraction(fri[0].amount, fri[0].usual)
        self.assertTrue(1 <= k <= Fraction(11, 10))
        self.assertAlmostEqual(fri[0].amount / other[0].amount, 2, places=4)     # spread by the branch's own pattern
        self.assertTrue(all(n.amount <= n.usual * 1.1 + 1 for n in p.nights))

    def test_no_rival_yet_and_no_data(self):
        p = self.plan(None)
        self.assertEqual((p.kind, p.title, p.nights[0].amount), ("plain", "هدف امشب", 10 * M))
        empty = C.plan_targets({}, Fraction(10 * M), Fraction(0), False, *DEY, self.T0)
        self.assertEqual(empty.nights, [])
        self.assertTrue(empty.reason)

    def test_month_end(self):
        p = C.plan_targets(self.TEN_DAYS, Fraction(10 * M), Fraction(0), False, *DEY, jd(*DEY, 30))
        self.assertEqual(len(p.nights), 1)


class PlanForTests(TestCase):
    """plan_for / night_result / streak with three branches (stubs, no database)."""

    def setUp(self):
        self.period = NS(first_jy=1405, first_jm=7, start_jy=1405, start_jm=10)
        self.locs = [NS(pk=1, name="a"), NS(pk=2, name="b"), NS(pk=3, name="c")]
        self.entered = {(l.pk, 1405, m): 300 * M for l in self.locs for m in (7, 8, 9)}      # base 10M a day

    def test_rival_is_the_best_other_branch(self):
        dailies = {1: fill(*DEY, range(1, 11), 10 * M), 2: fill(*DEY, range(1, 11), 10_400_000),
                   3: fill(*DEY, range(1, 11), 9 * M)}
        p = C.plan_for(self.locs[0], self.period, self.locs, dailies, self.entered, jd(*DEY, 11))
        self.assertEqual((p.kind, p.nights[0].amount), ("win", 10_600_000))       # = TargetTests example
        lead = C.plan_for(self.locs[1], self.period, self.locs, dailies, self.entered, jd(*DEY, 11))
        self.assertEqual(lead.title, "برای اول ماندن")

    def test_only_reports_before_the_night_count_and_streak(self):
        # a: 11M every night (≥ its targets of 10.x M); b: steady 10.2M → a meets its target every night
        dailies = {1: fill(*DEY, range(1, 13), 11 * M), 2: fill(*DEY, range(1, 13), 10_200_000),
                   3: fill(*DEY, range(1, 13), 9 * M)}
        target, sales, met = C.night_result(self.locs[2], self.period, self.locs, dailies, self.entered, jd(*DEY, 12))
        self.assertEqual((sales, met), (9 * M, False))
        self.assertEqual(C.streak(self.locs[2], self.period, self.locs, dailies, self.entered, jd(*DEY, 12)), 0)
        n = C.streak(self.locs[0], self.period, self.locs, dailies, self.entered, jd(*DEY, 12))
        self.assertGreaterEqual(n, 11)
        # a missing night = unknown, not «missed»
        dailies[3].pop(jd(*DEY, 12))
        self.assertIsNone(C.night_result(self.locs[2], self.period, self.locs, dailies, self.entered,
                                         jd(*DEY, 12))[2])

    def test_before_the_first_contest_month(self):
        p = C.plan_for(self.locs[0], self.period, self.locs, {1: {}, 2: {}, 3: {}}, self.entered, jd(1405, 9, 5))
        self.assertEqual(p.nights, [])


class ContestPageTests(HomeBase):
    def start(self, first="1405-7", start="1405-10"):
        self.login(self.owner)
        return self.client.post(reverse("home:contest_period"), {"first": first, "start": start, "confirm": "yes"})

    def test_owner_only(self):
        for u in (self.partner, self.mgr["fatemi"], self.cm, self.accountant):
            self.login(u)
            self.assertIn(self.client.get(reverse("home:contest")).status_code, (403, 404), u.username)
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse("home:contest")).status_code, 200)

    def test_period_needs_confirmation_and_reset_keeps_history(self):
        self.login(self.owner)
        self.client.post(reverse("home:contest_period"), {"first": "1405-7", "start": "1405-10"})
        self.assertFalse(ContestPeriod.objects.exists())
        self.start()
        first = C.open_period()
        self.assertEqual((first.first_jm, first.start_jm), (7, 10))
        ContestMonthSales.objects.create(period=first, location=self.locs["fatemi"], jy=1405, jm=7, amount=5,
                                         created_by=self.owner)
        self.start("1405-8", "1405-11")                                  # reset: a new period
        self.assertEqual(ContestPeriod.objects.count(), 2)
        first.refresh_from_db()
        self.assertIsNotNone(first.ended_at)
        self.assertEqual(C.open_period().first_jm, 8)
        self.assertEqual(C.entered_sales(C.open_period()), {})           # the new period starts empty
        self.assertTrue(ContestMonthSales.objects.filter(period=first).exists())    # old numbers kept
        self.assertEqual(AuditLog.objects.filter(action="contest.period_start").count(), 2)

    def test_month_sales_editable_with_log(self):
        self.start()
        loc = self.locs["shahin"]
        key = f"s-{loc.pk}-1405-7"
        self.client.post(reverse("home:contest_sales"), {key: "300,000,000"})
        self.client.post(reverse("home:contest_sales"), {key: "۳۱۰٬۰۰۰٬۰۰۰"})
        rows = ContestMonthSales.objects.filter(location=loc, jy=1405, jm=7)
        self.assertEqual(rows.count(), 2)
        self.assertEqual(rows.get(superseded_at__isnull=True).amount, 310 * M)
        log = AuditLog.objects.filter(action="contest.month_sales").first()
        self.assertEqual((log.before, log.after["amount"]), ({"amount": 300 * M}, 310 * M))
        self.assertContains(self.client.get(reverse("home:contest")), "۳۱۰٬۰۰۰٬۰۰۰")

    def test_current_month_cannot_be_entered(self):
        self.start()
        cur = C.month_of(datetime.date.today())
        loc = self.locs["shahin"]
        self.client.post(reverse("home:contest_sales"), {f"s-{loc.pk}-{cur[0]}-{cur[1]}": "5"})
        self.assertFalse(ContestMonthSales.objects.exists())

    def test_announcement_only_when_every_report_is_in(self):
        today = datetime.date(2027, 1, 25)                               # 5 Bahman 1405: Dey is over
        self.start("1405-7", "1405-10")
        period = C.open_period()
        for loc in self.locs.values():
            for m in (7, 8, 9):
                ContestMonthSales.objects.create(period=period, location=loc, jy=1405, jm=m, amount=300 * M,
                                                 created_by=self.owner)
        amounts = {"shahin": 11 * M, "shahrara": 12 * M, "fatemi": 10 * M}
        code_of = {loc.pk: code for code, loc in self.locs.items()}

        def fake(missing):
            def daily(loc, first, last, window=None):
                days = range(1, 31 if not missing else 30)
                return fill(*DEY, days, amounts[code_of[loc.pk]])
            return daily

        with mock.patch("django.utils.timezone.localdate", return_value=today):
            with mock.patch.object(C, "daily_sales", fake(True)):
                r = self.client.post(reverse("home:contest_announce"), {"month": "1405-10", "confirm": "yes"})
                self.assertFalse(ContestAnnouncement.objects.exists())
            with mock.patch.object(C, "daily_sales", fake(False)):
                self.client.post(reverse("home:contest_announce"), {"month": "1405-10"})       # no confirmation
                self.assertFalse(ContestAnnouncement.objects.exists())
                self.client.post(reverse("home:contest_announce"), {"month": "1405-10", "confirm": "yes"})
                ann = ContestAnnouncement.objects.get()
                self.assertEqual(ann.result["winners"], [self.locs["shahrara"].pk])          # +20%
                self.assertEqual(sorted(r["growth"] for r in ann.result["rows"]), [0.0, 10.0, 20.0])
                again = self.client.post(reverse("home:contest_announce"), {"month": "1405-10", "confirm": "yes"})
                self.assertEqual(ContestAnnouncement.objects.count(), 1)
                # after the announcement everyone (also a manager) sees the winner and all three percentages
                with mock.patch("apps.home.services.report_day", return_value=today):
                    for u in (self.mgr["fatemi"], self.partner):
                        self.login(u)
                        html = self.client.get(reverse("home:dashboard")).content.decode()
                        self.assertIn("شعبه شهرآرا برنده‌ی دی ۱۴۰۵ شد", html)
                        for p in ("۲۰٪ رشد", "۱۰٪ رشد", "بدون تغییر"):
                            self.assertIn(p, html)
        self.assertTrue(AuditLog.objects.filter(action="contest.announce").exists())
        del r, again


class HomeContestTests(HomeBase):
    """The home page: owner / partners see the percentages; a manager only own amounts."""

    def setUp(self):
        super().setUp()
        self.period = ContestPeriod.objects.create(first_jy=1405, first_jm=7, start_jy=1405, start_jm=9,
                                                   created_by=self.owner)
        for loc in self.locs.values():                    # D = 21 Azar 1405 → Azar is the contest month
            for m in (7, 8):
                ContestMonthSales.objects.create(period=self.period, location=loc, jy=1405, jm=m, amount=300 * M,
                                                 created_by=self.owner)
        self.save_cash("shahin", "12000000")
        self.save_cash("shahrara", "9000000")
        self.save_cash("fatemi", "10500000")

    def test_owner_and_partner_see_three_percentages(self):
        for u in (self.owner, self.partner):
            html = self.page(u)
            self.assertIn("مسابقه‌ی رشد فروش آذر ۱۴۰۵", html)
            for name in NAMES.values():
                self.assertIn(f"شعبه {name}", html)
            self.assertIn("٪ رشد", html)
            self.assertIn("٪ افت", html)
            self.assertIn("موقت", html)

    def test_manager_page_has_no_percentage_rank_or_other_branch(self):
        with mock.patch("django.utils.timezone.localdate", return_value=self.D_next()):
            for code in NAMES:
                html = self.page(self.mgr[code])
                self.assertNotIn("٪", html, code)
                self.assertNotIn("%", html.replace("100%", ""), code)
                self.assertNotIn("مسابقه‌ی رشد فروش", html)
                self.assertNotIn("رتبه", html)
                for other, name in NAMES.items():
                    if other != code:
                        self.assertNotIn(name, html, f"{code} sees {other}")
                r = self.client.get(reverse("home:dashboard") + "?date=1405/09/21")
                self.assertIsNone(r.context["contest"])
                self.assertIsNotNone(r.context["target"])
                self.assertIn("هدف", html)

    def D_next(self):
        from apps.parties.tests_t013_flow import D
        return D + datetime.timedelta(days=1)


class CentralCostsTests(HomeBase):
    def test_owner_partner_only_learning_then_warning(self):
        from apps.finance.models import SourceExit
        from apps.parties.tests_t013_flow import D
        fat = self.locs["fatemi"]
        src = self.exit_source("fatemi")
        SourceExit.objects.create(location=fat, source=src, exit_date=D, title="C", amount=700_000,
                                  created_by=self.owner)
        html = self.page(self.owner)
        self.assertIn("هزینه‌های مرکزی از فاطمی", html)
        self.assertIn("در حال یادگیری الگو", html)
        self.assertNotIn("هزینه‌های مرکزی از منابع شعبه", html)       # moved out of «سایر»
        self.assertIn("هزینه‌های مرکزی از فاطمی", self.page(self.partner))
        self.assertNotIn("هزینه‌های مرکزی", self.page(self.mgr["fatemi"]))
        # one full month seen (a cash report from the 1st of Aban), Aban 1–21 cost 500k → Azar 700k is > 120%
        aban1 = jd(1405, 8, 1)
        from apps.branch.models import CashClosing
        CashClosing.objects.create(location=fat, business_date=aban1, shift=3, created_by=self.owner)
        SourceExit.objects.create(location=fat, source=src, exit_date=jd(1405, 8, 10), title="C", amount=500_000,
                                  created_by=self.owner)
        cc = {c.location.code: c for c in self.client_ctx()["central_costs"]}["fatemi"]
        self.assertFalse(cc.learning)
        self.assertEqual((cc.total, cc.usual, cc.warn, cc.above_percent), (700_000, 500_000, True, 40))
        self.assertIn("۴۰٪ بیشتر از معمول", self.page(self.owner))

    def test_t093e_full_months_without_such_exits_give_no_comparison(self):
        """Owner's screenshot: «بیشتر از معمول» while the usual amount was 0 — no history, so no comparison or warning."""
        from apps.branch.models import CashClosing
        from apps.finance.models import SourceExit
        from apps.parties.tests_t013_flow import D
        fat = self.locs["fatemi"]
        CashClosing.objects.create(location=fat, business_date=jd(1405, 7, 1), shift=3, created_by=self.owner)
        SourceExit.objects.create(location=fat, source=self.exit_source("fatemi"), exit_date=D, title="C", amount=700_000,
                                  created_by=self.owner)
        cc = {c.location.code: c for c in self.client_ctx()["central_costs"]}["fatemi"]
        self.assertEqual((cc.total, cc.learning, cc.usual, cc.warn, cc.above_percent), (700_000, True, None, False, None))
        html = self.page(self.owner)
        self.assertNotIn("بیشتر از معمول", html)
        self.assertNotIn("معمول تا همین روز ماه", html)

    def client_ctx(self):
        from apps.home.tests import on_day
        from apps.parties.tests_t013_flow import D
        self.login(self.owner)
        with on_day(D):                       # T-102: the dashboard ignores «date»; the clock stands on D
            return self.client.get(reverse("owner:dashboard")).context


class DailyExpensesTests(HomeBase):
    def test_range_equals_day_summary(self):
        from apps.branch import services as bs
        from apps.parties.tests_t013_flow import D
        loc = self.locs["shahin"]
        src, _ = self.bank_source(loc)
        self.expense(loc, src, 3_000_000, "آزمون خرج")
        self.save_closing(loc, self.ghasemi_pos(loc))          # «اشخاص» on a CENTRAL account: not an expense
        self.assertEqual(bs.day_summary(loc, D).expenses, 3_000_000)
        got = bs.daily_expenses(loc, D - datetime.timedelta(days=3), D)
        for i in range(4):
            d = D - datetime.timedelta(days=i)
            self.assertEqual(got.get(d), bs.day_summary(loc, d).expenses, d)
