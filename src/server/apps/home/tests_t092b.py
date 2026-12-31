"""T-092b (owner): four corrections — (1) the home charts: amount axis in its own column outside the bars (also with very
large amounts), the three branches in ONE chart with fixed colours (owner / partners), a manager's page holds only
their own branch; (2) «آمار بازدید سایت» in the owner's «بیشتر», the comments page button, charts above the comments on
the full page, «آمار بازدید از سایت دریافت نشد.»; (3) the owner's exits window always lists A F M O H; (4) central's
debt to the counterparties the owner ticked, shown to a branch manager (name + debt only, server side), with the
neutral «more than the debt» note. Invented data only (test database)."""
import datetime

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import ExitAccess
from apps.core import jalali
from apps.core.money import format_amount
from apps.core.testing import window
from apps.finance import services as finance
from apps.home import charts as CH
from apps.home import services
from apps.parties import services as parties
from apps.parties.models import PartyAccount
from apps.parties.tests_t013_flow import BRANCHES, CROCKERY_INVOICE, D, req
from apps.home.tests import HomeBase, NAMES, at

M = 1_000_000


def loc_ns(pk, code, name):
    from types import SimpleNamespace
    return SimpleNamespace(pk=pk, code=code, name=name)


def daily(start, n, amount):
    return {start + datetime.timedelta(days=i): amount for i in range(n)}


# ------------------------------------------------------------------ 1) charts

class ChartGeometryTests(TestCase):
    """The amount labels sit in their own column right of the plot; no bar and no grid line reaches it."""

    def assert_outside(self, ch):
        self.assertTrue(ch.enough)
        for y, label in ch.ticks:
            half = len(label) * CH.CHAR / 2
            self.assertGreaterEqual(ch.axis_x - half, ch.plot_r, label)          # label left edge right of the plot
            self.assertLessEqual(ch.axis_x + half, ch.w, label)                  # and inside the drawing
        for css, x, y, w, h, title in ch.bars:
            self.assertGreaterEqual(x, ch.plot_l)
            self.assertLessEqual(x + w, ch.plot_r + 0.01, title)
            self.assertGreaterEqual(h, 0)

    def test_weekday_axis_outside_with_small_and_very_large_amounts(self):
        today = datetime.date(2026, 12, 20)
        start = today - datetime.timedelta(days=55)
        for amount in (3 * M, 900 * M, 95_000 * M, 7_500_000 * M):
            sets = [(CH.Series(n, c), daily(start, 56, amount * (i + 1)))
                    for i, (n, c) in enumerate((("شهرآرا", "b1"), ("فاطمی", "b2"), ("شاهین", "b3")))]
            ch = CH.weekday_chart(sets, today)
            self.assert_outside(ch)
            self.assertEqual(len(ch.bars), 21)                                   # three bars per day
            self.assertEqual([s.css for s in ch.series], ["b1", "b2", "b3"])

    def test_monthly_axis_outside_and_switch(self):
        months = [(1405, m) for m in range(4, 10)]
        sets = []
        for i, (n, c) in enumerate((("شهرآرا", "b1"), ("فاطمی", "b2"), ("شاهین", "b3"))):
            rows = [(jy, jm, 400_000 * M * (i + 1), 0, 90_000 * M) for jy, jm in months]
            sets.append((CH.Series(n, c), rows))
        sales, cost = CH.money_charts(sets)
        for ch in (sales, cost):
            self.assert_outside(ch)
            self.assertEqual(len(ch.bars), 18)                                   # three bars per month
            self.assertEqual(ch.switch, "money")
        self.assertEqual((sales.switch_label, cost.switch_label), ("فروش", "هزینه"))
        self.assertEqual(sales.ticks, cost.ticks)                                # one scale: switching never rescales
        self.assertGreater(sales.h, CH.H - 1)                                    # six long month names: second row

    def test_fixed_colour_per_branch(self):
        locs = [loc_ns(3, "shahin", "شاهین"), loc_ns(1, "shahrara", "شهرآرا"), loc_ns(2, "fatemi", "فاطمی")]
        self.assertEqual(CH.branch_css(locs), {1: "b1", 2: "b2", 3: "b3"})
        self.assertEqual(CH.branch_css(locs[:1]), {3: "b3"})                     # same colour when alone
        self.assertEqual(CH.branch_css([loc_ns(9, "new", "تازه"), locs[1]]), {9: "b2", 1: "b1"})

    def test_missing_branch_has_no_bars_never_zero(self):
        today = datetime.date(2026, 12, 20)
        start = today - datetime.timedelta(days=55)
        ch = CH.weekday_chart([(CH.Series("شهرآرا", "b1"), daily(start, 56, 5 * M)),
                               (CH.Series("فاطمی", "b2"), daily(start, 3, 5 * M))], today)
        self.assertEqual({b[0] for b in ch.bars}, {"b1"})
        self.assertIn("داده کافی نیست", ch.series[1].label)
        self.assertEqual(ch.table[0][2], "داده ثبت نشده")


class CombinedChartPageTests(HomeBase):
    def test_owner_and_partner_one_combined_set_manager_only_own(self):
        for code in BRANCHES:
            self.save_cash(code, str((BRANCHES.index(code) + 1) * 13_131_000))
        for u in (self.owner, self.partner):
            ctx = services.build(u, now=at(D, 12))
            self.assertEqual(len(ctx["chart_sets"]), 1)
            cs = ctx["chart_sets"][0]
            self.assertEqual(cs.key, "all")
            self.assertEqual([c.key for c in cs.charts], ["weekday", "money-sales", "money-cost"])
            self.assertEqual(sorted(s.css for s in cs.charts[1].series), ["b1", "b2", "b3"])
            html = self.page(u)
            self.assertIn('data-switch="sw-all-money"', html)
            self.assertIn("chart__bar--b", html)
            self.assertNotIn('text-anchor="end"', html)                         # the old in-plot axis labels
        for code, m in self.mgr.items():
            ctx = services.build(m, now=at(D, 12))
            self.assertEqual(len(ctx["chart_sets"]), 1)
            cs = ctx["chart_sets"][0]
            self.assertEqual(cs.location, self.locs[code])
            self.assertEqual([c.key for c in cs.charts], ["weekday"])           # no monthly sales / expenses
            for ch in cs.charts:
                self.assertLessEqual(len(ch.series), 1)
                flat = " ".join(str(v) for row in ch.table for v in row) + " ".join(b[5] for b in ch.bars)
                for other in set(BRANCHES) - {code}:
                    self.assertNotIn(NAMES[other], flat)
            html = self.page(m)
            charts = html[html.index('id="h-charts"'):]
            charts = charts[:charts.index("</section>")]
            for other in set(BRANCHES) - {code}:
                self.assertNotIn(NAMES[other], charts, code)
                self.assertNotIn(format_amount((BRANCHES.index(other) + 1) * 13_131_000), html, code)


# ------------------------------------------------------------------ 2) site visits

KEY = "k" * 40
CONF = override_settings(SITE_FEED_URL="https://feed.example.invalid/site-feed.php", SITE_FEED_KEY=KEY)


class SiteStatsTests(HomeBase):
    def fresh(self, stats):
        """A fetch succeeded just now (no new fetch in this test: the 10-minute claim is taken)."""
        from apps.sitefeed import services as sf
        from apps.sitefeed.models import SiteFeedState
        sf.state()
        now = timezone.now()
        SiteFeedState.objects.filter(pk=1).update(last_attempt_at=now, last_success_at=now, last_error="", stats=stats)

    def good_stats(self):
        today = timezone.localdate()
        return {"first_event": (today - datetime.timedelta(days=10)).isoformat(),
                "from": (today - datetime.timedelta(days=365)).isoformat(), "to": today.isoformat(),
                "days": [{"date": (today - datetime.timedelta(days=2)).isoformat(), "visits": 41,
                          "clicks": {"shahin": 3, "shahrara": 2, "fatemi": 1}}]}

    def test_both_links_for_the_owner_and_the_active_tab(self):
        self.login(self.owner)
        more = self.client.get(reverse("owner:more")).content.decode()
        self.assertIn(reverse("sitefeed:comments"), more)
        self.assertIn(reverse("sitefeed:page"), more)
        self.assertIn("آمار بازدید سایت", more)
        for name, label in (("sitefeed:comments", "نظرات مشتریان"), ("sitefeed:page", "آمار بازدید سایت")):
            with CONF:
                self.fresh(self.good_stats())
                r = self.client.get(reverse(name))
            tabs = r.context["owner_tabs"]
            active = [t["label"] for t in tabs if t["active"]]
            self.assertEqual(len(active), 1, name)
            self.assertTrue(active[0].startswith(label), (name, active))
            self.assertIn({"label": "آمار بازدید سایت", "url": reverse("sitefeed:page"),
                           "active": name == "sitefeed:page"}, tabs)
            nav = [n for n in r.context["nav_items"] if n["active"]]
            self.assertEqual([n["url"] for n in nav], [reverse("owner:more")])

    def test_comments_page_button(self):
        self.login(self.owner)
        html = self.client.get(reverse("sitefeed:comments")).content.decode()
        self.assertIn("نمودار بازدید سایت", html)
        self.assertIn(f'href="{reverse("sitefeed:page")}"', html)

    def test_managers_partner_still_refused(self):
        for u in [self.partner, self.cm, self.accountant] + list(self.mgr.values()):
            self.login(u)
            for name in ("sitefeed:page", "sitefeed:comments", "sitefeed:panel"):
                self.assertIn(self.client.get(reverse(name)).status_code, (302, 403, 404), (u.username, name))

    @CONF
    def test_missing_or_invalid_stats_message(self):
        self.login(self.owner)
        for bad in ({}, {"to": "not a date"}, {"days": "x"}):
            self.fresh(bad)
            for name in ("sitefeed:page", "sitefeed:panel"):
                html = self.client.get(reverse(name)).content.decode()
                self.assertIn("آمار بازدید از سایت دریافت نشد.", html, (bad, name))
        self.fresh(self.good_stats())
        html = self.client.get(reverse("sitefeed:page")).content.decode()
        self.assertNotIn("آمار بازدید از سایت دریافت نشد.", html)

    @CONF
    def test_charts_before_comments_on_the_full_page_panel_order_kept(self):
        from apps.sitefeed.models import SiteComment
        SiteComment.objects.create(remote_id=1, message="غذا عالی بود")
        self.fresh(self.good_stats())
        self.login(self.owner)
        page = self.client.get(reverse("sitefeed:page")).content.decode()
        self.assertLess(page.index('class="site-chart"'), page.index('class="site-panel__comments"'))
        panel = self.client.get(reverse("sitefeed:panel")).content.decode()
        self.assertLess(panel.index('class="site-panel__comments"'), panel.index('class="site-chart"'))


# ------------------------------------------------------------------ 3) exits window

class ExitPeopleTests(HomeBase):
    def test_owner_always_five_in_order_with_zero(self):
        self.add_exit("shahin", "A", 4 * M)
        ex = services.build(self.owner, now=at(D, 12))["exits"]
        self.assertEqual([p[0] for p in ex.people], ["A", "F", "M", "O", "H"])
        self.assertEqual({p[0]: p[2] for p in ex.people}, {"A": 4 * M, "F": 0, "M": 0, "O": 0, "H": 0})
        html = self.page(self.owner)
        for code in "AFMOH":
            self.assertIn(f'data-sheet="exits-{code}"', html)
            self.assertIn(f'id="exits-{code}"', html)
        sheet = html[html.index('id="exits-F"'):]
        sheet = sheet[:sheet.index("</section>")]
        self.assertIn("در این ماه خروجی ثبت نشده است.", sheet)               # a zero person = an empty list

    def test_no_exit_at_all_still_five(self):
        ex = services.build(self.owner, now=at(D, 12))["exits"]
        self.assertEqual([(p[0], p[2], p[3]) for p in ex.people], [(c, 0, []) for c in "AFMOH"])
        self.assertIn('id="exits-H"', self.page(self.owner))

    def test_every_role_sees_only_its_access(self):
        self.add_exit("shahin", "A", 4 * M)
        self.add_exit("shahin", "O", 2 * M)
        self.add_exit("fatemi", "H", 3 * M)
        # partner: own letter + the A F M total, no per-person rows
        ex = services.build(self.partner, now=at(D, 12))["exits"]
        self.assertEqual((ex.mode, ex.people), ("partner", []))
        # Shahin «فقط خودش» O: only O itself, the rest as one total
        ex = services.build(self.mgr["shahin"], now=at(D, 12))["exits"]
        self.assertEqual((ex.mode, ex.total, ex.people), ("own", round(2 * M / 25), []))     # T-104: ÷ the share
        self.assertEqual({x.title for x in ex.rows}, {"O"})
        # Fatemi «فقط خودش» H
        ex = services.build(self.mgr["fatemi"], now=at(D, 12))["exits"]
        self.assertEqual((ex.mode, ex.total), ("own", round(3 * M / 15)))
        self.assertEqual({x.location for x in ex.rows}, {self.locs["fatemi"]})
        # Shahrara «هیچ»: no window
        self.assertIsNone(services.build(self.mgr["shahrara"], now=at(D, 12))["exits"])
        # a manager with «همه» sees every exit of their own branch, no per-person rows
        m = self.mgr["shahin"]
        m.exit_access, m.exit_letter = ExitAccess.FULL, ""
        m.save()
        ex = services.build(m, now=at(D, 12))["exits"]
        # T-104 (D-123): all of Shahin (O 25 + Dorin 75) ÷ 100
        self.assertEqual((ex.mode, ex.total, ex.people), ("all", round(6 * M / 100), []))
        # central manager / accountant: no home
        for u in (self.cm, self.accountant):
            self.assertIsNone(finance.home_exits(u, D, services.home_locations(self.owner)))


# ------------------------------------------------------------------ 4) central debt for branch managers

class CentralDebtForManagersTests(HomeBase):
    def form_data(self, user, ticks):
        return {"display_name": user.display_name, "role": user.role, "location": str(user.location_id or ""),
                "exit_access": user.exit_access, "exit_letter": user.exit_letter,
                "central_debt_accounts": [str(a.pk) for a in ticks]}

    def tick(self, code, *accs):
        self.login(self.owner)
        m = self.mgr[code]
        r = self.client.post(reverse("accounts:user_edit", args=[m.pk]), self.form_data(m, accs))
        self.assertEqual(r.status_code, 302, r.content.decode()[:800])

    def test_default_none_and_form_lists_active_central_accounts(self):
        for code in BRANCHES:
            self.assertEqual(parties.manager_central_debts(self.mgr[code], self.locs[code]), {})
        self.login(self.owner)
        html = self.client.get(reverse("accounts:user_edit", args=[self.mgr["shahin"].pk])).content.decode()
        self.assertIn("هیچ‌کدام", html)
        self.assertIn("data-ticks-all", html)
        self.assertIn(f'value="{self.crockery.pk}"', html)
        self.assertNotIn(f'value="{self.branch_acc["shahin"].pk}"', html.split("data-ticks data-role-only")[1].split("</fieldset>")[0])
        self.assertNotIn("checked", html.split("data-ticks data-role-only")[1].split("</fieldset>")[0])   # default none

    def test_save_and_reopen_shows_the_saved_choice(self):
        self.tick("fatemi", self.crockery)
        m = self.mgr["fatemi"]
        self.assertEqual(list(m.central_debt_accounts.all()), [self.crockery])
        html = self.client.get(reverse("accounts:user_edit", args=[m.pk])).content.decode()
        box = html.split("data-ticks data-role-only")[1].split("</fieldset>")[0]
        self.assertRegex(box, rf'value="{self.crockery.pk}"[^>]*checked')
        self.assertNotRegex(box, rf'value="{self.gc.pk}"[^>]*checked')
        self.tick("fatemi")                                                   # «هیچ‌کدام»
        self.assertEqual(list(m.central_debt_accounts.all()), [])
        from apps.core.models import AuditLog
        self.assertTrue(AuditLog.objects.filter(action="user.update", after__central_debt_accounts=[]).exists())

    def test_only_the_owner_can_change_it(self):
        for u in [self.partner, self.cm, self.mgr["shahin"]]:
            self.login(u)
            r = self.client.post(reverse("accounts:user_edit", args=[self.mgr["fatemi"].pk]),
                                 self.form_data(self.mgr["fatemi"], [self.crockery]))
            self.assertIn(r.status_code, (302, 403, 404))
        self.assertEqual(list(self.mgr["fatemi"].central_debt_accounts.all()), [])

    def test_other_roles_never_keep_ticks(self):
        self.login(self.owner)
        p = self.partner
        data = self.form_data(p, [self.crockery])
        data["exit_letter"] = "F"
        self.assertEqual(self.client.post(reverse("accounts:user_edit", args=[p.pk]), data).status_code, 302)
        self.assertEqual(list(p.central_debt_accounts.all()), [])

    def test_ticked_shown_unticked_not_sent_every_branch_same_amount_as_owner(self):
        today = timezone.localdate()
        owner_rows = {a.acc.pk: a.balance for a in parties.central_supplier_debts(today).rows}
        self.assertEqual(owner_rows[self.crockery.pk], CROCKERY_INVOICE)
        owner_home = next(pl for pl in services.build(self.owner, now=at(D, 12))["party_lists"] if pl.key == "central")
        self.assertEqual({a.acc.pk: a.balance for a in owner_home.rows}[self.crockery.pk], CROCKERY_INVOICE)
        shown = format_amount(CROCKERY_INVOICE)
        for code in BRANCHES:
            m, loc = self.mgr[code], self.locs[code]
            src, _ = self.bank_source(loc)
            card = f"/branch/{code}/cards/{src.pk}/?date={jalali.format_input(D)}"
            # not ticked: the amount is not on the card page, the home page or anywhere for this manager
            self.login(m)
            page = self.client.get(card).content.decode()
            self.assertNotIn("data-debt", page)
            self.assertNotIn(shown, page)
            self.assertNotIn(shown, self.page(m))
            self.assertFalse([pl for pl in services.build(m, now=at(D, 12))["party_lists"] if pl.key == "central"])
            # ticked: beside the name in the payment form + the home list, the SAME figure as the owner's
            self.tick(code, self.crockery)
            debts = parties.manager_central_debts(m, loc)
            self.assertEqual(list(debts), [self.crockery.counterparty_id])
            self.assertEqual(debts[self.crockery.counterparty_id].balance, owner_rows[self.crockery.pk])
            self.login(m)
            page = self.client.get(card).content.decode()
            self.assertIn(f'value="{self.crockery.counterparty_id}" data-acc="central" '
                          f'data-debt-text="بدهی مرکزی: {shown} ریال" data-debt="{CROCKERY_INVOICE}"', page)
            self.assertNotIn(f'value="{self.ghasemi.pk}" data-acc="central" data-debt', page)   # not ticked
            pl = next(pl for pl in services.build(m, now=at(D, 12))["party_lists"] if pl.key == "central")
            self.assertTrue(pl.limited)
            self.assertEqual([(a.counterparty.name, a.balance) for a in pl.rows], [("ظروف X", CROCKERY_INVOICE)])
            home = self.page(m)
            self.assertIn('id="pl-central"', home)
            self.assertNotIn(reverse("office:purchases"), home)                # no invoices, no history page
            # another branch's manager still sees nothing (own ticks only, own branch only)
            for other in set(BRANCHES) - {code}:
                self.assertEqual(parties.manager_central_debts(m, self.locs[other]), {})
            self.tick(code)

    def test_direct_address_and_roles(self):
        self.tick("shahin", self.crockery)
        m = self.mgr["shahin"]
        self.login(m)
        for url in (reverse("owner:party_account", args=[self.crockery.pk]), reverse("office:purchases"),
                    reverse("owner:parties")):
            self.assertIn(self.client.get(url).status_code, (302, 403, 404), url)
        src, _ = self.bank_source(self.locs["fatemi"])
        self.assertEqual(self.client.get(f"/branch/fatemi/cards/{src.pk}/").status_code, 404)
        for u in (self.owner, self.partner, self.cm, self.accountant):
            self.assertEqual(parties.manager_central_debts(u, self.locs["shahin"]), {})
        m.is_active = False
        m.save()
        self.assertEqual(parties.manager_central_debts(m, self.locs["shahin"]), {})

    def test_overpay_warning_only_for_ticked_saving_allowed(self):
        loc = self.locs["shahin"]
        src, _ = self.bank_source(loc)
        finance.set_opening(req(self.owner), source=src, amount=900 * M, start_date=D, note="شمارش")
        too_much = format_amount(CROCKERY_INVOICE + 5 * M)

        def pay(token):
            return self.client.post(f"/branch/shahin/cards/{src.pk}/save/", {
                "action": "supplier", "date": jalali.format_input(D), "day": jalali.format_input(D), "note": "",
                "target": "central", "counterparty": str(self.crockery.counterparty_id), "amount": too_much,
                "client_token": token})

        name = self.crockery.counterparty.name
        with override_settings(PREWARN_ENABLED=True):            # T-107d: before saving, never blocking
            self.login(self.mgr["shahin"])
            r = pay("not-ticked")
            self.assertFalse(any(name in x for x in window(r)), window(r))                      # would reveal the debt
            self.assertNotIn(format_amount(CROCKERY_INVOICE), r.content.decode())
            self.tick("shahin", self.crockery)
            self.login(self.mgr["shahin"])
            r = pay("ticked")
            said = [x for x in window(r) if name in x]
            self.assertEqual(len(said), 1)
            self.assertIn(format_amount(CROCKERY_INVOICE), said[0])
            self.assertEqual(parties.account(self.crockery).balance, CROCKERY_INVOICE)           # nothing saved yet
            r = self.client.post(f"/branch/shahin/cards/{src.pk}/save/", {
                **{k: v[0] for k, v in r.wsgi_request.POST.lists()}, "warn_ok": r.prewarn_gate.token})
            self.assertEqual(r.status_code, 302)
        self.assertEqual(parties.account(self.crockery).balance, -5 * M)

    def test_inactive_tick_kept_on_unrelated_save(self):
        self.tick("shahrara", self.crockery)
        PartyAccount.objects.filter(pk=self.crockery.pk).update(is_active=False)
        m = self.mgr["shahrara"]
        self.assertEqual(parties.manager_central_debts(m, self.locs["shahrara"]), {})   # inactive: not shown
        self.tick("shahrara")                                                   # form no longer offers it
        self.assertEqual(list(m.central_debt_accounts.all()), [self.crockery])


class CentralDebtOnCashReportTests(HomeBase):
    form_data = CentralDebtForManagersTests.form_data
    tick = CentralDebtForManagersTests.tick

    def test_cash_report_row_and_warning_only_when_ticked(self):
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.test import RequestFactory
        from apps.branch import views as branch_views
        for code in BRANCHES:
            loc, m = self.locs[code], self.mgr[code]
            self.save_closing(loc, self.ghasemi_pos(loc))          # «پوز قاسمی» (central account) pays on the report
            url = f"/branch/{code}/cash/?date={jalali.format_input(D)}"

            def warnings():
                r = RequestFactory().get("/")
                r.user, r.session = m, {}
                r._messages = FallbackStorage(r)
                branch_views._central_debt_warnings(r, loc, D)
                return [str(x) for x in r._messages]

            self.login(m)
            self.assertNotIn("debt-inline", self.client.get(url).content.decode())
            self.assertEqual(warnings(), [])                          # not ticked: nothing (would reveal the debt)
            self.tick(code, self.gc)
            self.login(m)
            bal = parties.account(self.gc, timezone.localdate()).balance
            self.assertLess(bal, 0)                                  # settled 0, then paid → central is owed
            page = self.client.get(url).content.decode()
            self.assertIn(f'<span class="debt-inline">طلب مرکزی از او: {format_amount(-bal)} ریال</span>', page)
            w = warnings()
            self.assertEqual(len(w), 1)
            self.assertIn(format_amount(-bal), w[0])
            self.tick(code)
