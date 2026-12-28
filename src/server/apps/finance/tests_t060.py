"""T-060 (owner, D-072 / D-073 / D-074), all three branches + owner (manager, partner, owner):
(1) month-to-date strip: cumulative «کسر / اضافه» of each card and of the cash report from the 1st of the Jalali month
    to the selected day; days without a real figure skipped (never 0) and counted as missing; on the card page, the cash
    page and (one row per branch) the owner dashboard; read only.
(2) card alert on the month-to-date shortage: allowed = daily allowance × day of the month; above = red cell + manager
    warning + owner dashboard alert; surplus never; the daily card alert of D-066 is gone (cash keeps its daily rule).
(3) «سقف کسری روزانه»: owner only, toman on screen, rial stored, default CASH_SHORTAGE_ALERT_RIAL, audited old / new.
Invented amounts only."""
from django.contrib.messages import get_messages

from apps.accounts.models import Role, User
from apps.branch import services as bs
from apps.branch.models import CashFieldDef, CashShortageAlert, PaymentSource, ShortageAllowance
from apps.core import jalali
from apps.core.models import AuditLog
from apps.parties.tests_t013_flow import BRANCHES, PW, D, Base, req
from . import services
from .tests_t037 import field_code, grid_post

R = CashFieldDef.Role
M1 = jalali.parse("1405/09/01")
M3 = jalali.parse("1405/09/03")
OPENING = 10_000_000


class MtdBase(Base):
    def setUp(self):
        super().setUp()
        self.partner = User.objects.create_user("t_partner", password=PW, role=Role.PARTNER)

    def dashboard_on(self, day):
        """T-102 (D-120): the owner's dashboard of `day` = the clock standing on that day (a «date» is ignored)."""
        from apps.home.tests import on_day
        with on_day(day):
            return self.client.get("/owner/").content.decode()

    def bank_card(self, code):
        """T-061 (D-077): the card-shortage rule never covers the cash source («کارت نقدی»), so these tests use a bank
        card (POS / deposit) — the branch's first one, or an invented test POS when the branch has none."""
        from .cards import card_sources
        loc = self.locs[code]
        src = next((s for s in card_sources(loc) if s.kind != PaymentSource.Kind.CASH and s.is_active), None)
        return src or PaymentSource.objects.create(location=loc, code="t_pos", name="پوز آزمون",
                                                   kind=PaymentSource.Kind.POS, sort_order=99)

    def card(self, code):
        src = self.bank_card(code)
        services.set_opening(req(self.owner), source=src, amount=OPENING, start_date=M1, note="آزمون")
        return src

    def real(self, code, src, day, amount, user=None):
        self.login(user or self.mgr[code])
        r = self.client.post(f"/branch/{code}/cards/{src.pk}/save/",
                             {"action": "real", "date": jalali.format_input(day), "amount": str(amount)})
        self.assertEqual(r.status_code, 302)
        return [str(m) for m in get_messages(r.wsgi_request)]


class CardMonthToDateTests(MtdBase):
    def test_cumulative_skips_missing_days_and_counts_money_once(self):
        """Day 1: −1,000,000; day 2 no real balance (skipped, missing); day 3: −1,000,000 more = −2,000,000. The card
        page on day 3 compares with the pure system balance (D-063) and shows −2,000,000 itself — a plain sum would say
        −3,000,000 (double counting); the strip says −2,000,000."""
        for code in BRANCHES:
            src = self.card(code)
            services.save_real_balance(req(self.mgr[code]), source=src, day=M1, amount=OPENING - 1_000_000, note="")
            services.save_real_balance(req(self.mgr[code]), source=src, day=M3, amount=OPENING - 2_000_000, note="")
            # T-089 (owner, D-105; replaces D-063): day 3 continues from day 1's real balance, so the card page shows
            # only day 3's NEW shortage (−1,000,000) — the same figure the strip adds; total −2,000,000 counted once
            self.assertEqual(services.card_day(src, M3).diff, -1_000_000)
            self.assertEqual(services.card_day(src, M3).base_kind, "carried")
            c = services.card_month_to_date(src, M3)
            self.assertEqual((c.total, c.counted, c.missing), (-2_000_000, 2, 1), code)
            self.assertEqual(c.allowed, 3 * 1_500_000)                       # default allowance × day 3
            self.assertFalse(c.over)
            # day 2 alone: nothing entered from day 2 on -> only day 1 counted
            day2 = services.card_month_to_date(src, jalali.parse("1405/09/02"))
            self.assertEqual((day2.total, day2.counted, day2.missing), (-1_000_000, 1, 1))

    def test_no_real_balance_is_missing_not_zero(self):
        src = self.card("shahin")
        c = services.card_month_to_date(src, M3)
        self.assertEqual((c.total, c.counted, c.missing), (None, 0, 3))
        self.assertFalse(c.over)

    def test_over_allowance_red_warning_and_owner_alert_every_branch(self):
        for code in BRANCHES:
            src = self.card(code)
            ShortageAllowance.objects.create(location=self.locs[code], source=src, amount=500_000)   # × 3 = 1,500,000
            self.real(code, src, M1, OPENING - 1_000_000)
            msgs = self.real(code, src, M3, OPENING - 2_000_000)               # cumulative 2,000,000 > 1,500,000
            # T-066 (D-085): the manager sees neither the warning nor the red cell; a partner sees both
            self.assertFalse(any("هشدار کسری کارت" in m for m in msgs), msgs)
            page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={jalali.format_input(M3)}").content.decode()
            self.assertNotIn("mtd__cell--bad", page)
            msgs = self.real(code, src, M3, OPENING - 2_000_000, user=self.partner)
            self.assertTrue(any("هشدار کسری کارت" in m and "تجمعی" in m for m in msgs), msgs)
            page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={jalali.format_input(M3)}").content.decode()
            self.assertNotIn("mtd__cell", page)       # T-089 (owner): no month strip on the card page any more
        self.assertFalse(CashShortageAlert.objects.filter(source__isnull=False).exists())   # daily card alert gone
        self.login(self.owner)
        page = self.dashboard_on(M3)      # T-102: the dashboard ignores «date»; the clock stands on M3
        self.assertIn('id="h-alarm"', page)                  # T-084: the home card-warning window
        self.assertEqual(page.count("mtd__cell--bad"), len(BRANCHES))

    def test_within_limit_no_alert_and_surplus_never_alerts(self):
        src = self.card("fatemi")
        msgs = self.real("fatemi", src, M3, OPENING - 4_500_000, user=self.partner)   # exactly 1,500,000 × 3: allowed
        self.assertFalse(any("هشدار کسری کارت" in m for m in msgs), msgs)
        page = self.client.get(f"/branch/fatemi/cards/{src.pk}/?date={jalali.format_input(M3)}").content.decode()
        self.assertNotIn("mtd__cell", page)              # T-089 (owner): strip only on the owner / partner home
        self.assertFalse(services.card_month_to_date(src, M3).over)          # within the alert limit: no alert (but red: tests_t093c)
        msgs = self.real("fatemi", src, M3, OPENING + 50_000_000, user=self.partner)   # surplus
        self.assertFalse(any("هشدار کسری کارت" in m for m in msgs), msgs)
        self.assertFalse(services.card_month_to_date(src, M3).over)
        self.assertEqual(services.card_mtd_alerts([(self.locs["fatemi"], services.month_to_date(self.locs["fatemi"], M3))]), [])

    def test_owner_allowance_change_applies_at_once(self):
        src = self.card("shahrara")
        services.save_real_balance(req(self.mgr["shahrara"]), source=src, day=M3, amount=OPENING - 2_000_000, note="")
        self.assertFalse(services.card_month_to_date(src, M3).over)            # 2,000,000 ≤ 4,500,000
        bs.set_allowance(req(self.owner), self.locs["shahrara"], src, 600_000)  # × 3 = 1,800,000
        self.assertTrue(services.card_month_to_date(src, M3).over)


class CashMonthToDateTests(MtdBase):
    def save(self, code, day, pos, slips, user=None):
        loc = self.locs[code]
        self.login(user or self.mgr[code])
        typed = {f"c3_f_{field_code(loc, R.POS)}": pos}
        if slips is not None:
            typed[f"c3_f_{field_code(loc, R.TOTAL_SLIPS)}"] = slips
        r = self.client.post(f"/branch/{code}/cash/save/", grid_post(loc, day, **typed))
        self.assertEqual(r.status_code, 302)
        return [str(m) for m in get_messages(r.wsgi_request)]

    def test_cash_cumulative_skips_days_without_receipt(self):
        for code in BRANCHES:
            self.save(code, M1, "1,000,000", "1,400,000")       # −400,000
            self.save(code, jalali.parse("1405/09/02"), "5,000,000", None)   # no «کل فیش»: not a real figure, missing
            self.save(code, M3, "2,000,000", "1,900,000")       # +100,000
            c = bs.cash_month_to_date(self.locs[code], M3)
            self.assertEqual((c.total, c.counted, c.missing), (-300_000, 2, 1), code)
            page = self.client.get(f"/branch/{code}/cash/?date={jalali.format_input(M3)}").content.decode()
            self.assertNotIn("کسر / اضافه‌ی تجمعی از اول ماه", page)   # T-089 (owner): strip removed from this page

    def test_cash_daily_alert_uses_the_branch_allowance(self):
        bs.set_allowance(req(self.owner), self.locs["shahin"], None, 100_000)
        msgs = self.save("shahin", M3, "1,000,000", "1,200,000")              # 200,000 > 100,000 (shahin only)
        self.assertFalse(any("هشدار کسری صندوق" in m for m in msgs), msgs)   # T-066 (D-085): not for the manager
        msgs = self.save("shahin", M3, "1,000,000", "1,200,000", user=self.partner)
        self.assertTrue(any("هشدار کسری صندوق" in m for m in msgs), msgs)
        msgs = self.save("fatemi", M3, "1,000,000", "1,200,000", user=self.partner)   # default 1,500,000
        self.assertFalse(any("هشدار کسری صندوق" in m for m in msgs), msgs)
        alerts = bs.open_shortage_alerts()
        self.assertEqual([(a.location.code, a.allowed) for a in alerts], [("shahin", 100_000)])

    def test_strip_is_read_only_and_seen_by_partner(self):
        self.save("shahin", M1, "1,000,000", "1,400,000")
        before = (AuditLog.objects.count(), CashShortageAlert.objects.count())
        self.login(self.partner)
        for code in BRANCHES:
            r = self.client.get(f"/branch/{code}/cash/?date={jalali.format_input(M3)}")
            self.assertEqual(r.status_code, 200)
            self.assertNotContains(r, "mtd__table")      # T-089 (owner): only on the owner / partner home now
        self.login(self.owner)
        page = self.dashboard_on(M3)      # T-102: the dashboard ignores «date»; the clock stands on M3
        for loc in self.locs.values():
            self.assertIn(f"شعبه {loc.name}</th>", page)
        self.assertEqual((AuditLog.objects.filter(action__startswith="shortage").count(), CashShortageAlert.objects.count()),
                         (0, before[1]))


class AllowancePageTests(MtdBase):
    def test_owner_edits_in_toman_stored_in_rial_and_logged(self):
        src = self.bank_card("fatemi")
        self.login(self.owner)
        r = self.client.get("/owner/allowances/")
        self.assertContains(r, "۱۵۰٬۰۰۰")                                     # default 1,500,000 rial = 150,000 toman
        from .cards import card_sources
        data = {}
        for code in BRANCHES:                                                  # the page posts every row
            data[f"cash-{self.locs[code].pk}"] = "150,000"
            for s in card_sources(self.locs[code]):
                data[f"src-{s.pk}"] = "150,000"
        data[f"src-{src.pk}"] = "۲۰۰٬۰۰۰"
        data[f"cash-{self.locs['shahin'].pk}"] = "50000"
        r = self.client.post("/owner/allowances/", data)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(bs.daily_allowance(self.locs["fatemi"], src), 2_000_000)
        self.assertEqual(bs.daily_allowance(self.locs["shahin"]), 500_000)
        self.assertEqual(ShortageAllowance.objects.count(), 2)                 # unchanged values: no row
        log = AuditLog.objects.filter(action="allowance.set").order_by("id")
        self.assertEqual(log.count(), 2)
        self.assertEqual(log[0].actor, self.owner)
        self.assertEqual({(l.before.get("amount"), l.before.get("default"), l.after["amount"]) for l in log},
                         {(None, 1_500_000, 2_000_000), (None, 1_500_000, 500_000)})
        # a second change keeps one row and logs old / new
        bs.set_allowance(req(self.owner), self.locs["shahin"], None, 700_000)
        self.assertEqual(ShortageAllowance.objects.filter(location=self.locs["shahin"], source__isnull=True).count(), 1)
        last = AuditLog.objects.filter(action="allowance.set").latest("id")
        self.assertEqual((last.before["amount"], last.after["amount"]), (500_000, 700_000))

    def test_bad_value_saves_nothing(self):
        self.login(self.owner)
        r = self.client.post("/owner/allowances/", {f"cash-{self.locs['shahin'].pk}": "abc"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(ShortageAllowance.objects.count(), 0)

    def test_managers_partner_central_cannot_edit(self):
        for u, status in ((self.mgr["shahin"], 403), (self.partner, 403), (self.cm, 404)):
            self.login(u)
            self.assertEqual(self.client.get("/owner/allowances/").status_code, status, u.username)
            self.assertEqual(self.client.post("/owner/allowances/",
                                              {f"cash-{self.locs['shahin'].pk}": "1"}).status_code, status)
        self.assertEqual(ShortageAllowance.objects.count(), 0)
        with self.assertRaises(bs.BusinessError):                              # the service refuses too
            bs.set_allowance(req(self.partner), self.locs["shahin"], None, 1)
        self.assertEqual(ShortageAllowance.objects.count(), 0)
