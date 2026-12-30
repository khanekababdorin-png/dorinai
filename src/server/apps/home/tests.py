"""T-084 (owner): the new home page — who sees which window (every role, all three branches), no other branch's data in a
manager's HTML, the 15:00 rule (before, after, after midnight), counterparty order, missing report, and every number
equal to the existing functions / pages. Invented data only (test database)."""
import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.messages import get_messages  # noqa: F401  (kept for debugging failures)
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import ExitAccess, Role, User
from apps.branch import services as branch_services
from apps.branch.cash import day_total
from apps.branch.models import CashFieldDef, PaymentSource
from apps.branch.tests import PW
from apps.central import services as central
from apps.core import jalali
from apps.core.templatetags.fa import abs_rial, rial
from apps.finance import services as finance
from apps.finance.models import ExitReview
from apps.finance.tests_t037 import field_code, grid_post
from apps.home import services
from apps.parties import services as parties
from apps.parties.tests_t013_flow import BRANCHES, D, Base, req

R = CashFieldDef.Role
TEHRAN = ZoneInfo("Asia/Tehran")
NAMES = {"shahin": "شاهین", "shahrara": "شهرآرا", "fatemi": "فاطمی"}


def at(day, hour, minute=0):
    return datetime.datetime.combine(day, datetime.time(hour, minute), tzinfo=TEHRAN)


def dq(day):
    return "?date=" + jalali.format_input(day)


def on_day(day, hour=12):
    """T-102 (D-120): the dashboard never reads a chosen day — a test that needs the dashboard of day D lets the clock
    stand on D instead («date» in the address is ignored)."""
    return mock.patch("django.utils.timezone.now", return_value=at(day, hour))


def is_dashboard(url):
    return url in (reverse("owner:dashboard"), reverse("home:dashboard"))


class HomeBase(Base):
    def setUp(self):
        super().setUp()
        self.partner = User.objects.create_user("t_partner84", password=PW, role=Role.PARTNER, exit_letter="F")
        self.accountant = User.objects.create_user("t_acc84", password=PW, role=Role.ACCOUNTANT)
        # T-074 access as in production: Fatemi «فقط خودش» H, Shahin «فقط خودش» O, Shahrara «هیچ»
        self.mgr["fatemi"].exit_access, self.mgr["fatemi"].exit_letter = ExitAccess.OWN, "H"
        self.mgr["shahin"].exit_access, self.mgr["shahin"].exit_letter = ExitAccess.OWN, "O"
        self.mgr["shahrara"].exit_access, self.mgr["shahrara"].exit_letter = ExitAccess.NONE, ""
        for u in self.mgr.values():
            u.save()
        # one branch counterparty per branch with a distinctive name and a known balance
        o = req(self.owner)
        self.branch_acc = {}
        for i, (code, loc) in enumerate(self.locs.items()):
            cp = parties.create_counterparty(o, name=f"تأمین‌کننده‌ی ویژه {NAMES[code]}", scope="branch", location=loc)
            acc = parties.branch_accounts(loc).get(counterparty=cp)
            parties.set_opening(o, acc=acc, direction="we_owe", amount=(i + 1) * 7_000_000, start_date=D, note="آزمون")
            self.branch_acc[code] = acc

    def page(self, user, url=None, day=D):
        self.login(user)
        url = url or (reverse("owner:dashboard") if user.is_owner else reverse("home:dashboard"))
        if day and is_dashboard(url):            # T-102: the clock stands on `day` (the dashboard ignores «date»)
            with on_day(day):
                r = self.client.get(url)
        else:
            r = self.client.get(url + (dq(day) if day else ""))
        self.assertEqual(r.status_code, 200, user.username)
        return r.content.decode()

    def save_cash(self, code, pos, slips=None, day=D, returned=None):
        loc = self.locs[code]
        self.login(self.mgr[code])
        typed = {f"c3_f_{field_code(loc, R.POS)}": pos}
        if slips is not None:
            typed[f"c3_f_{field_code(loc, R.TOTAL_SLIPS)}"] = slips
        if returned is not None:
            typed[f"c3_f_{field_code(loc, R.RETURNED)}"] = returned
        r = self.client.post(f"/branch/{code}/cash/save/", grid_post(loc, day, **typed))
        self.assertEqual(r.status_code, 302)

    def exit_source(self, code):
        loc = self.locs[code]
        return (PaymentSource.objects.filter(location=loc, is_active=True).exclude(exit_titles="")
                .exclude(kind=PaymentSource.Kind.OTHER).order_by("sort_order", "id").first())

    def add_exit(self, code, title, amount, by=None, day=D):
        return finance.save_exit(req(by or self.owner), location=self.locs[code], source=self.exit_source(code),
                                 day=day, title=title, amount=amount)


class ReportDayRuleTests(TestCase):
    def test_before_and_after_15_and_after_midnight(self):
        # T-083: the real rule (the test runner uses hour 0 for all other tests)
        from apps.core.test_runner import real_report_hour
        with real_report_hour():
            self.assertEqual(services.REPORT_HOUR, 15)                    # the app's own value
            self._rule()

    def _rule(self):
        d = datetime.date(2026, 12, 23)
        self.assertEqual(services.report_day(at(d, 14, 59)), d - datetime.timedelta(days=1))
        self.assertEqual(services.report_day(at(d, 15, 0)), d)
        self.assertEqual(services.report_day(at(d, 23, 50)), d)
        self.assertEqual(services.report_day(at(d, 0, 30)), d - datetime.timedelta(days=1))    # after midnight


class AccessTests(HomeBase):
    def test_home_redirects(self):
        for code in BRANCHES:
            self.login(self.mgr[code])
            self.assertRedirects(self.client.get("/"), reverse("home:dashboard"), fetch_redirect_response=False)
        self.login(self.partner)
        self.assertRedirects(self.client.get("/"), reverse("home:dashboard"), fetch_redirect_response=False)
        self.login(self.owner)
        self.assertRedirects(self.client.get("/"), reverse("owner:dashboard"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("home:dashboard")), reverse("owner:dashboard"),
                             fetch_redirect_response=False)

    def test_central_manager_and_accountant_keep_their_pages(self):
        for u in (self.cm, self.accountant):
            self.login(u)
            self.assertEqual(self.client.get(reverse("home:dashboard")).status_code, 404, u.username)
        self.login(self.cm)
        self.assertEqual(self.client.get(reverse("owner:dashboard")).status_code, 404)
        self.login(self.mgr["fatemi"])
        self.assertIn(self.client.get(reverse("owner:dashboard")).status_code, (403, 404))

    def test_owner_and_partner_see_all_three_branches_and_central(self):
        for u in (self.owner, self.partner):
            html = self.page(u)
            for code in BRANCHES:
                self.assertIn(f'id="sale-{code}"', html)
                self.assertIn(reverse("central:home", args=[code]), html)
                self.assertIn(f"تأمین‌کننده‌ی ویژه {NAMES[code]}", html)
            self.assertIn('id="pl-central"', html)
            self.assertIn("آقای قاسمی", html)
            self.assertNotIn("مجموع سه شعبه", html)          # no total of the three branches
        owner = self.page(self.owner)
        partner = self.page(self.partner)
        self.assertIn("منتظر شما", owner)
        self.assertNotIn("منتظر شما", partner)
        self.assertIn('id="more"', owner)
        self.assertNotIn('id="more"', partner)
        # partner: central rows have no statement (owner-only page)
        self.assertIn(reverse("owner:party_account", args=[self.gc.pk]), owner)
        self.assertNotIn(reverse("owner:party_account", args=[self.gc.pk]), partner)

    def test_manager_sees_only_own_branch(self):
        for code in BRANCHES:
            html = self.page(self.mgr[code])
            self.assertIn(f'id="sale-{code}"', html)
            self.assertIn(f"تأمین‌کننده‌ی ویژه {NAMES[code]}", html)
            for other in BRANCHES:
                if other == code:
                    continue
                self.assertNotIn(f'id="sale-{other}"', html)
                self.assertNotIn(NAMES[other], html, f"{code} manager sees {other}")
                self.assertNotIn(f"/branch/{other}/", html)
            self.assertNotIn("آقای قاسمی", html)              # central counterparties: owner / partner only
            self.assertNotIn('id="pl-central"', html)
            self.assertNotIn("منتظر شما", html)
            self.assertNotIn('id="h-alarm"', html)            # card warnings never for managers (D-084a)

    def test_manager_menu_has_dashboard(self):
        self.login(self.mgr["fatemi"])
        html = self.client.get(reverse("branch:cash", args=["fatemi"])).content.decode()
        self.assertIn(f'href="{reverse("home:dashboard")}"', html)


class SalesWindowTests(HomeBase):
    def test_missing_report_says_not_recorded_never_zero(self):
        html = self.page(self.mgr["shahin"])
        self.assertIn("داده ثبت نشده", html)

    def test_amount_and_shortage_word_equal_cash_report(self):
        self.save_cash("shahin", "5,000,000", "5,400,000", returned="100,000")     # a shortage (with a return)
        self.save_cash("fatemi", "3,000,000", "2,750,000")                        # a surplus
        self.save_cash("shahrara", "2,000,000", "2,000,000")                      # even
        html = self.page(self.owner)
        for code in BRANCHES:
            loc = self.locs[code]
            t = day_total(loc, D)
            self.assertEqual(t.sales, branch_services.day_summary(loc, D).sales)      # = the former «فروش»
            self.assertIn(str(rial(t.sales)), html)
        short = day_total(self.locs["shahin"], D).over_short
        self.assertLess(short, 0)
        self.assertIn(f"کسر {abs_rial(short)}", html)                    # the cash report's «کسر و اضافه»
        self.assertEqual(day_total(self.locs["fatemi"], D).over_short, 250_000)
        self.assertIn(f"اضافه {abs_rial(250_000)}", html)
        self.assertIn("بدون کسر و اضافه", html)
        # the history behind a tap: date + amount, each day opens that day's cash report
        self.assertIn(reverse("branch:cash", args=["shahin"]) + "?date=" + jalali.format_input(D) + "#cash", html)

    def test_15_00_rule_on_the_page(self):
        from apps.core.test_runner import real_report_hour       # T-083: the real rule for this test
        with real_report_hour():
            self._rule_on_page()

    def _rule_on_page(self):
        self.save_cash("fatemi", "3,000,000", day=D - datetime.timedelta(days=1))   # yesterday's report only
        yesterday_amount = str(rial(day_total(self.locs["fatemi"], D - datetime.timedelta(days=1)).sales))
        with mock.patch("django.utils.timezone.now", return_value=at(D, 14, 0)):
            html = self.page(self.mgr["fatemi"], day=None)
            self.assertIn("فروش دیشب", html)
            self.assertIn(yesterday_amount, html)
        with mock.patch("django.utils.timezone.now", return_value=at(D, 0, 20)):
            self.assertIn(yesterday_amount, self.page(self.mgr["fatemi"], day=None))
        with mock.patch("django.utils.timezone.now", return_value=at(D, 15, 0)):
            html = self.page(self.mgr["fatemi"], day=None)
            self.assertIn("فروش امروز", html)
            tile = html.split('id="sale-fatemi"')[1].split("</article>")[0]
            self.assertIn("داده ثبت نشده", tile)


class AccountsAndPartiesTests(HomeBase):
    def test_central_balance_equals_the_one_balance(self):
        o = req(self.owner)
        central.record_transfer_invoice(o, location=self.locs["fatemi"], invoice_date=D, amount=12_000_000,
                                        description="ارسال آزمون", external_ref="H-84")
        html = self.page(self.owner)
        b = central.balance(self.locs["fatemi"], D)
        self.assertIn(str(rial(b.amount_abs)), html)
        if b.balance > 0:
            self.assertIn("بدهکار به مرکزی", html)

    def test_largest_debt_first(self):
        o = req(self.owner)
        loc = self.locs["shahin"]
        small = parties.create_counterparty(o, name="طرف کوچک", scope="branch", location=loc)
        acc = parties.branch_accounts(loc).get(counterparty=small)
        parties.set_opening(o, acc=acc, direction="we_owe", amount=1_000_000, start_date=D, note="آزمون")
        big = parties.create_counterparty(o, name="طرف بزرگ", scope="branch", location=loc)
        acc = parties.branch_accounts(loc).get(counterparty=big)
        parties.set_opening(o, acc=acc, direction="we_owe", amount=90_000_000, start_date=D, note="آزمون")
        owed = parties.create_counterparty(o, name="طرف طلبکار ما", scope="branch", location=loc)
        acc = parties.branch_accounts(loc).get(counterparty=owed)
        parties.set_opening(o, acc=acc, direction="party_owes", amount=5_000_000, start_date=D, note="آزمون")
        html = self.page(self.mgr["shahin"])
        panel = html.split('id="pl-shahin"')[1]
        order = [panel.index(n) for n in ("طرف بزرگ", "تأمین‌کننده‌ی ویژه شاهین", "طرف کوچک", "طرف طلبکار ما")]
        self.assertEqual(order, sorted(order))
        rows = parties.largest_debt_first(parties.branch_supplier_debts(loc).rows)
        self.assertEqual([a.balance for a in rows if a.balance is not None],
                         sorted([a.balance for a in rows if a.balance is not None], reverse=True))
        # same figure as the account calculation behind the branch's «طرف‌حساب‌ها» page
        self.assertIn(str(abs_rial(parties.account(acc).balance)), html)


class ExitsWindowTests(HomeBase):
    def test_rules_per_role(self):
        f_exits = {t: self.add_exit("fatemi", t, amt) for t, amt in (("H", 1_100_000), ("A", 2_200_000),
                                                                      ("F", 3_300_000), ("M", 4_400_000))
                   if t in self.exit_source("fatemi").exit_titles}
        self.assertIn("H", f_exits)
        # Fatemi manager «فقط خودش» H: own figure + «خروج درین» total, never another letter's amount
        html = self.page(self.mgr["fatemi"])
        self.assertIn("خروج شما (H)", html)
        # T-104 (owner, D-123): everyone but the owner sees exits ÷ the share (H 15, Dorin 85 in Fatemi), never real
        self.assertNotIn(str(rial(1_100_000)), html)
        self.assertIn(str(rial(round(1_100_000 / 15))), html)
        hidden = sum(x.amount for t, x in f_exits.items() if t != "H")
        self.assertIn("خروج درین", html)
        self.assertNotIn(str(rial(hidden)), html)
        self.assertIn(str(rial(round(hidden / 85))), html)
        for t, x in f_exits.items():
            if t != "H":
                self.assertNotIn(str(rial(x.amount)), html)
        self.assertIn(reverse("finance:cards", args=["fatemi"]), html)           # «ثبت خروج» (right exists)
        # Shahrara «هیچ»: no window at all
        self.assertNotIn('id="h-exits"', self.page(self.mgr["shahrara"]))
        # owner: everything with the month total = partner_exits; approve buttons (owner right)
        html = self.page(self.owner)
        _, boxes, combined = finance.partner_exits(D, list(self.locs.values()))
        self.assertIn(str(rial(sum(b.total for b in boxes))), html)
        # T-089 (owner): one row per person (A F M O H) with the same figures; a tap opens only that person's records
        rows = html.split('<ul class="person-rows">')[1].split("</ul>")[0]
        for t, x in f_exits.items():
            self.assertIn(f'href="#exits-{t}"', rows)
            self.assertIn(str(rial(x.amount)), rows)
            self.assertIn(f'id="exits-{t}"', html)
        self.assertNotIn("exit_review_decide", html)                          # T-087 (D-102): no approval step
        # partner (letter F): every own live exit at once (T-087); A + F + M total from the combined box
        if "F" in f_exits:
            html = self.page(self.partner)
            self.assertIn("خروج شما (F)", html)
            body = html.split('id="h-exits"')[1].split("</article>")[0]
            # T-104 (D-123): the partner sees ÷ the share (F 2, A + F + M 6), never the real amounts
            self.assertIn(str(rial(round(3_300_000 / 2))), body)    # counted as soon as recorded
            from fractions import Fraction
            from apps.finance.exitshare import rial as half_up
            self.assertIn(str(rial(half_up(Fraction(combined.total, 6)))), body)
            self.assertNotIn(str(rial(3_300_000)), body)
            # an OLD exit the owner had rejected is left out of the partner's total (T-087), never out of the card
            ExitReview.objects.create(exit=f_exits["F"], location=f_exits["F"].location,
                                      status=ExitReview.Status.REJECTED)
            body = self.page(self.partner).split('id="h-exits"')[1].split("</article>")[0]
            self.assertNotIn(str(rial(round(3_300_000 / 2))), body)

    def test_partner_letter_in_user_form(self):
        self.login(self.owner)
        p = User.objects.create_user("t_partner84b", password=PW, role=Role.PARTNER)
        url = reverse("accounts:user_edit", args=[p.pk])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        data = {k: v for k, v in page.context["form"].initial.items() if v is not None}
        data.update({"role": Role.PARTNER, "exit_letter": "M", "exit_access": "", "is_active": "on"})
        data["location"] = ""
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        p.refresh_from_db()
        # T-089 (owner): a partner is stored as «همه‌ی خروج‌ها» — what they really have (the form used to store «هیچ»)
        self.assertEqual((p.exit_letter, p.exit_access), ("M", ExitAccess.FULL))
        self.assertIsNone(finance.exit_scope(p))                  # access unchanged: every exit
        data["exit_letter"] = "O"
        self.assertEqual(self.client.post(url, data).status_code, 200)     # refused: not a partner letter


class CardAlertTests(HomeBase):
    def test_owner_and_partner_only_hidden_when_none(self):
        self.assertNotIn('id="h-alarm"', self.page(self.owner))
        src = self.exit_source("fatemi")
        fake = type("C", (), {"label": "کارت آزمون", "shortage": 19_400_000, "allowed": 12_000_000, "missing": 0,
                              "source": src})()
        with mock.patch("apps.finance.services.card_mtd_alerts", return_value=[(self.locs["fatemi"], fake)]):
            for u in (self.owner, self.partner):
                html = self.page(u)
                self.assertIn('id="h-alarm"', html)
                self.assertIn(str(rial(19_400_000)), html)
            self.assertNotIn('id="h-alarm"', self.page(self.mgr["fatemi"]))


class CashTableCssTests(TestCase):
    def test_plus_buttons_in_one_fixed_column(self):
        from django.contrib.staticfiles import finders
        css = open(finders.find("css/app.css"), encoding="utf-8").read()
        self.assertIn("tr:not(.dg--new) > th .dg-plus { position: absolute; inset-inline-end: 6px", css)
