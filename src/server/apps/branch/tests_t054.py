"""T-054 (owner, D-064, D-065): empty cash-report fields never block saving; a cash shortage (after «کل فیش») above
settings.CASH_SHORTAGE_ALERT_RIAL (T-055 / D-066: 1,500,000 rial; was 200,000) = a Persian warning to the manager on save (saved anyway) and an owner
dashboard alert until «دیدم»; up to the threshold and any surplus: no alert. All 3 branches. Invented amounts only."""
from django.contrib.messages import get_messages
from django.test import override_settings

from apps.branch import services
from apps.branch.models import CashClosing, CashFieldDef, CashShortageAlert
from apps.finance.tests_t037 import field_code, grid_post
from apps.parties.tests_t013_flow import BRANCHES, D, Base

R = CashFieldDef.Role


class ShortageTests(Base):
    def save(self, code, pos, slips, user=None):
        loc = self.locs[code]
        self.login(user or self.mgr[code])
        typed = {f"c3_f_{field_code(loc, R.POS)}": pos}
        if slips is not None:
            typed[f"c3_f_{field_code(loc, R.TOTAL_SLIPS)}"] = slips
        r = self.client.post(f"/branch/{code}/cash/save/", grid_post(loc, D, **typed))
        self.assertEqual(r.status_code, 302, code)
        return [str(m) for m in get_messages(r.wsgi_request)]

    def test_empty_fields_never_block_saving(self):
        for code in BRANCHES:
            self.save(code, "1,000,000", None)                    # only one field typed, everything else empty
            self.assertTrue(CashClosing.objects.filter(location=self.locs[code], business_date=D, shift=3).exists())

    def test_shortage_above_threshold_warns_manager_and_alerts_owner_until_seen(self):
        for code in BRANCHES:
            loc = self.locs[code]
            msgs = self.save(code, "1,000,000", "4,000,000")       # کسری 3,000,000 > 1,500,000
            self.assertTrue(any("هشدار کسری صندوق" in m and ("۳٬۰۰۰٬۰۰۰" in m or "3,000,000" in m) for m in msgs), msgs)
            self.assertEqual(services.day_shortage(loc, D), 3_000_000)
            a = CashShortageAlert.objects.get(location=loc, business_date=D)
            self.assertEqual(a.amount, 3_000_000)
        self.login(self.owner)
        page = self.client.get("/owner/").content.decode()
        self.assertIn("کسری صندوق", page)
        for code in BRANCHES:
            self.assertIn(f"شعبه {self.locs[code].name}", page)
        a = CashShortageAlert.objects.get(location=self.locs["shahin"], business_date=D)
        self.assertEqual(self.client.post(f"/owner/shortage/{a.pk}/seen/").status_code, 302)
        a.refresh_from_db()
        self.assertEqual((a.seen_amount, a.seen_by), (3_000_000, self.owner))
        self.assertNotIn(a, services.open_shortage_alerts())
        # a manager cannot mark it seen
        self.login(self.mgr["shahin"])
        self.assertIn(self.client.post(f"/owner/shortage/{a.pk}/seen/").status_code, (302, 403, 404))
        # the amount changes -> the alert comes back
        self.save("shahin", "1,000,000", "4,500,000")
        a.refresh_from_db()
        self.assertEqual(a.amount, 3_500_000)
        self.assertIn(a, services.open_shortage_alerts())
        # fixed (surplus) -> no alert
        self.save("shahin", "1,000,000", "900,000")
        a.refresh_from_db()
        self.assertEqual(a.amount, 0)
        self.assertNotIn(a, services.open_shortage_alerts())

    def test_small_shortage_surplus_and_no_receipt_no_alert(self):
        for code, pos, slips in (("shahin", "1,000,000", "2,500,000"),     # exactly 1,500,000: acceptable (D-066)
                                 ("shahrara", "1,000,000", "1,300,000"),   # 300,000: acceptable now (was an alert)
                                 ("fatemi", "1,000,000", None)):           # «کل فیش» not entered
            msgs = self.save(code, pos, slips)
            self.assertFalse(any("هشدار کسری صندوق" in m for m in msgs), (code, msgs))
            self.assertFalse(CashShortageAlert.objects.filter(location=self.locs[code]).exists())

    @override_settings(CASH_SHORTAGE_ALERT_RIAL=50_000)
    def test_threshold_is_one_setting(self):
        self.save("shahin", "1,000,000", "1,100,000")                    # 100,000 > 50,000
        self.assertTrue(CashShortageAlert.objects.filter(location=self.locs["shahin"], amount=100_000).exists())

    def test_override_void_and_restore_keep_the_alert_in_step(self):
        """finance-reviewer W4: other write paths that change the day's figures update the alert."""
        from apps.parties.tests_t013_flow import req
        loc = self.locs["fatemi"]
        self.save("fatemi", "1,000,000", "4,000,000")
        a = CashShortageAlert.objects.get(location=loc, business_date=D)
        c = CashClosing.objects.get(location=loc, business_date=D, shift=3)
        over = CashFieldDef.objects.get(location=loc, is_active=True, role=R.OVER_SHORT)
        services.set_override(req(self.owner), c, over, -5_000_000, "آزمون")
        a.refresh_from_db()
        self.assertEqual(a.amount, 5_000_000)
        services.set_override(req(self.owner), c, over, None)
        services.void_closing(req(self.owner), c, "آزمون")
        a.refresh_from_db()
        self.assertEqual(a.amount, 0)
        services.restore_closing(req(self.owner), c)
        a.refresh_from_db()
        self.assertEqual(a.amount, 3_000_000)
        # a day with one shift only is shown «ناقص» on the owner dashboard
        self.assertTrue(services.open_shortage_alerts()[0].incomplete is False)

    def test_default_threshold_is_1_500_000_rial(self):
        """T-055 (owner, D-066): 150,000 toman."""
        from django.conf import settings
        self.assertEqual(services.shortage_threshold(), 1_500_000)
        self.assertEqual(settings.CASH_SHORTAGE_ALERT_RIAL, 1_500_000)



class CardShortageTests(Base):
    """T-055 (owner, D-066): the same rule for cards — shortage (real − system balance) above the ONE setting =
    warning on save (never blocks) + owner alert labelled with the card; up to it / surplus: none."""

    def card(self, code):
        from apps.branch.models import PaymentSource
        from apps.finance import services as finance
        from apps.parties.tests_t013_flow import req
        src = PaymentSource.objects.get(location=self.locs[code], code="cash")
        finance.set_opening(req(self.owner), source=src, amount=10_000_000, start_date=D, note="آزمون")
        return src

    def real(self, code, src, amount):
        from apps.core import jalali
        self.login(self.mgr[code])
        r = self.client.post(f"/branch/{code}/cards/{src.pk}/save/",
                             {"action": "real", "date": jalali.format_input(D), "amount": amount})
        self.assertEqual(r.status_code, 302)
        return [str(m) for m in get_messages(r.wsgi_request)]

    def test_card_shortage_alert_every_branch(self):
        from apps.finance import services as finance
        for code in BRANCHES:
            src = self.card(code)
            computed = finance.card_day(src, D).computed
            msgs = self.real(code, src, str(computed - 2_000_000))          # کسری 2,000,000 > 1,500,000
            self.assertTrue(any("هشدار کسری کارت" in m for m in msgs), msgs)
            a = CashShortageAlert.objects.get(source=src, business_date=D)
            self.assertEqual(a.amount, 2_000_000)
        self.login(self.owner)
        page = self.client.get("/owner/").content.decode()
        self.assertIn("کارت «", page)
        self.assertEqual(len([a for a in services.open_shortage_alerts() if a.source_id]), len(BRANCHES))
        a = CashShortageAlert.objects.filter(source__isnull=False).first()
        self.client.post(f"/owner/shortage/{a.pk}/seen/")
        self.assertNotIn(a, services.open_shortage_alerts())

    def test_card_small_shortage_and_surplus_no_alert(self):
        from apps.finance import services as finance
        src = self.card("shahin")
        computed = finance.card_day(src, D).computed
        for amount in (computed - 1_500_000, computed + 3_000_000):          # exactly the limit / surplus
            msgs = self.real("shahin", src, str(amount))
            self.assertFalse(any("هشدار کسری کارت" in m for m in msgs), msgs)
        self.assertFalse(CashShortageAlert.objects.filter(source=src, amount__gt=0).exists())
