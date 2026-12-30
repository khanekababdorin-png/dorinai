"""T-102 part 4 (owner, D-120): the main dashboard ALWAYS shows the current state — it neither reads nor changes the
day chosen on other pages (also with «date» in its address); exits, «حساب با مرکزی» and «هزینه‌های مرکزی» run up to
today, sales and the rest follow the 15:00 rule; every card link opens on the card's day. Invented data only; the clock
stands on D (= «today») with on_day."""
import datetime

from django.urls import reverse

from apps.core import dayselect, jalali
from apps.core.templatetags.fa import jshort
from apps.core.test_runner import real_report_hour
from apps.finance import shares
from apps.finance.models import ShareGroup
from apps.home import services
from apps.home.tests import HomeBase, at, on_day
from apps.parties.tests_t013_flow import D, req

OLD = D - datetime.timedelta(days=5)                   # an old day of the same month
OLDER = D - datetime.timedelta(days=40)                # a day of another month
DI = jalali.format_input(D)


def fingerprint(ctx):
    ex = ctx["exits"]
    return {
        "day": ctx["day"], "debt_day": ctx["debt_day"],
        "accounts": [(loc.pk, b.balance) for loc, b in ctx["accounts"]],
        "sales": [(s.location.pk, s.total.sales) for s in ctx["sales"]],
        "exits": None if ex is None else (ex.start, ex.day, ex.total, [(c, a) for c, _, a, _ in (ex.people or [])]),
        "costs": [(c.location.pk, c.total) for c in ctx.get("central_costs") or []],
        "parties": [(pl.key, [a.balance for a in pl.rows]) for pl in ctx["party_lists"]],
    }


class DashboardIgnoresChosenDayTests(HomeBase):
    def setUp(self):
        super().setUp()
        self.save_cash("fatemi", "3,000,000", day=D)
        self.save_cash("fatemi", "2,000,000", day=OLD)
        self.add_exit("fatemi", "H", 400_000, day=D)
        self.add_exit("shahin", "O", 300_000, day=OLD)
        self.add_exit("shahin", "A", 200_000, day=OLDER)

    def users(self):
        return [(self.owner, "fatemi"), (self.partner, "fatemi"), (self.mgr["shahin"], "shahin"),
                (self.mgr["shahrara"], "shahrara"), (self.mgr["fatemi"], "fatemi")]

    def dash(self, user, query=""):
        url = reverse("owner:dashboard") if user.is_owner else reverse("home:dashboard")
        r = self.client.get(url + query)
        self.assertEqual(r.status_code, 200)
        return r

    def test_chosen_day_never_reaches_the_dashboard_and_stays_for_other_pages(self):
        for user, code in self.users():
            for old in (OLD, OLDER):
                with self.subTest(user=user.username, old=old):
                    self.login(user)
                    with on_day(D):
                        plain = fingerprint(self.dash(user).context)
                        self.client.get(reverse("branch:cash", args=[code]) + "?date=" + jalali.format_input(old))
                        r = self.dash(user)
                        self.assertEqual(fingerprint(r.context), plain)
                        self.assertEqual(dayselect.remembered(r.wsgi_request), old)       # not changed by the dashboard
                        r = self.dash(user, "?date=" + jalali.format_input(OLDER))          # «date» in the address
                        self.assertEqual(fingerprint(r.context), plain)
                        self.assertEqual(dayselect.remembered(r.wsgi_request), old)
                        back = self.client.get(reverse("branch:cash", args=[code]))
                        self.assertEqual(back.wsgi_request.GET.get("date"), jalali.format_input(old))
                    self.assertEqual(plain["debt_day"], D)
                    if plain["exits"] is not None:
                        self.assertEqual(plain["exits"][1], D)

    def test_date_in_address_alone_remembers_nothing(self):
        self.login(self.owner)
        with on_day(D):
            r = self.dash(self.owner, "?date=" + jalali.format_input(OLD))
            self.assertIsNone(dayselect.remembered(r.wsgi_request))
            self.assertEqual(r.context["day"], D)

    def test_card_links_open_on_the_cards_day_and_count_as_a_choice(self):
        self.login(self.owner)
        with on_day(D):
            html = self.dash(self.owner).content.decode()
            for url in (reverse("central:home", args=["fatemi"]), reverse("exits:shares"), reverse("owner:central")):
                self.assertIn(f"{url}?date={DI}", html, url)
            r = self.dash(self.owner)
            if r.context["exits"].goods_record:
                self.assertIn(f'{reverse("exits:goods")}?date={DI}', html)
            r = self.client.get(reverse("central:home", args=["fatemi"]) + f"?date={DI}")
            self.assertEqual(dayselect.remembered(r.wsgi_request), D)                  # the tap = choosing that day
        m = self.mgr["fatemi"]
        self.login(m)
        with on_day(D):
            r = self.dash(m)
            html = r.content.decode()
            self.assertIn(f'{reverse("central:home", args=["fatemi"])}?date={DI}', html)
            if r.context["exits"] is not None and r.context["exits"].can_record:
                self.assertIn(f'{reverse("finance:cards", args=["fatemi"])}?date={DI}', html)

    def test_menu_links_keep_the_chosen_day(self):
        self.login(self.owner)
        with on_day(D):
            self.client.get(reverse("branch:cash", args=["shahin"]) + "?date=" + jalali.format_input(OLD))
            self.dash(self.owner)
            r = self.client.get(reverse("branch:cash", args=["fatemi"]))
            self.assertEqual(r.wsgi_request.GET.get("date"), jalali.format_input(OLD))


class TodayAndFifteenRuleTests(HomeBase):
    def test_10_and_16_exits_today_sales_by_15_rule(self):
        self.add_exit("fatemi", "H", 400_000, day=D)
        self.save_cash("fatemi", "3,000,000", day=D - datetime.timedelta(days=1))
        for hour in (10, 16):
            with self.subTest(hour=hour), real_report_hour(), on_day(D, hour):
                for u in (self.owner, self.partner, self.mgr["fatemi"]):
                    ctx = services.build(u, now=at(D, hour))
                    self.assertEqual(ctx["day"], D if hour >= 15 else D - datetime.timedelta(days=1))
                    self.assertEqual((ctx["debt_day"], ctx["today"]), (D, D))
                    self.assertEqual((ctx["exits"].start, ctx["exits"].day), (jalali.month_start(D), D))
                    if u.is_owner:
                        self.assertEqual(dict((c, a) for c, _, a, _ in ctx["exits"].people)["H"], 400_000)
                        from apps.branch.services import day_summary              # «سایر»: the 15:00 day
                        self.assertEqual([s.expenses for _, s in ctx["expenses"]],
                                         [day_summary(loc, ctx["day"]).expenses for loc, _ in ctx["expenses"]])
                    if u == self.mgr["fatemi"]:
                        self.assertEqual(ctx["exits"].total, round(400_000 / 15))     # T-104: ÷ H's share

    def test_first_of_month_at_10(self):
        first = jalali.month_start(D)
        self.add_exit("fatemi", "H", 250_000, day=first)
        self.add_exit("fatemi", "H", 90_000, day=first - datetime.timedelta(days=1))          # last month
        with real_report_hour(), on_day(first, 10):
            ctx = services.build(self.owner, now=at(first, 10))
        self.assertEqual(ctx["day"], first - datetime.timedelta(days=1))                     # sales: last night
        self.assertEqual((ctx["exits"].start, ctx["exits"].day), (first, first))             # exits: this month
        self.assertEqual(dict((c, a) for c, _, a, _ in ctx["exits"].people)["H"], 250_000)
        self.assertEqual([c.total for c in ctx["central_costs"]], [c.total for c in services.central_costs(first, self.home_locs())])

    def home_locs(self):
        return services.home_locations(self.owner)

    def test_party_debts_use_today(self):
        self.login(self.owner)
        with real_report_hour(), on_day(D, 10):
            html = self.client.get(reverse("owner:dashboard")).content.decode()
        self.assertIn(f"مانده تا {jshort(D)}", html)


class ExitsEqualShareMonthTests(HomeBase):
    def test_afm_on_dashboard_equals_this_months_withdrawals(self):
        g1 = ShareGroup.objects.get(code="dorin")
        shares.set_opening(req(self.owner), g1, start_date=jalali.month_start(D),
                           amounts={s.pk: 0 for s in g1.sides.all()})
        self.add_exit("shahin", "A", 110_000, day=D)
        self.add_exit("fatemi", "M", 330_000, day=OLD)
        self.add_exit("shahrara", "F", 70_000, day=D - datetime.timedelta(days=1))
        self.add_exit("shahin", "M", 999_000, day=OLDER)                                     # another month
        self.login(self.owner)
        with on_day(D):
            ctx = self.client.get(reverse("owner:dashboard")).context
            month = {r.side.letters: r.month for r in shares.view(g1, D).rows}
        people = {c: a for c, _, a, _ in ctx["exits"].people}
        self.assertEqual({c: people[c] for c in "AFM"}, month)
        self.assertEqual(month, {"A": 110_000, "F": 70_000, "M": 330_000})
