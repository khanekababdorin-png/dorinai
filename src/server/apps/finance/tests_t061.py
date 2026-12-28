"""T-061 (owner, D-077), all three branches + central: the cash source «کارت نقدی» is physical cash, not a bank card.
It has no cell in the month-to-date card strip, no card-shortage warning / owner alert and no card allowance; its
shortage is covered only by the cash report. Its balance and expenses stay as they are. Invented amounts only."""
from apps.branch import services as bs
from apps.branch.models import PaymentSource, ShortageAllowance
from apps.core import jalali
from apps.core.models import Location

from . import services
from .tests_t060 import M1, M3, OPENING, MtdBase, BRANCHES, req


class CashCardExcludedTests(MtdBase):
    def cash_card(self, code):
        src = PaymentSource.objects.get(location=self.locs[code], code="cash")
        services.set_opening(req(self.owner), source=src, amount=OPENING, start_date=M1, note="آزمون")
        return src

    def test_no_strip_cell_no_warning_no_owner_alert_every_branch(self):
        for code in BRANCHES:
            src = self.cash_card(code)
            ShortageAllowance.objects.create(location=self.locs[code], source=src, amount=1)   # old row: ignored
            msgs = self.real(code, src, M3, OPENING - 3_000_000)                # a big shortage on the cash card
            self.assertFalse(any("هشدار کسری کارت" in m for m in msgs), msgs)
            self.assertEqual(services.card_mtd_warning(src, M3), "")
            cells = services.month_to_date(self.locs[code], M3)
            self.assertNotIn(src, [c.source for c in cells], code)
            self.assertIsNone(cells[0].source)                                   # the cash report cell stays first
            page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={jalali.format_input(M3)}").content.decode()
            self.assertNotIn("mtd__cell--bad", page)
            # balance unchanged: the card page still shows its own «کسر / اضافه» and real balance
            day = services.card_day(src, M3)
            self.assertEqual((day.real, day.diff), (OPENING - 3_000_000, -3_000_000))
        self.login(self.owner)
        page = self.dashboard_on(M3)      # T-102: the dashboard ignores «date»; the clock stands on M3
        self.assertNotIn("mtd__cell--bad", page)
        strips = [(l, services.month_to_date(l, M3)) for l in self.locs.values()]
        self.assertEqual(services.card_mtd_alerts(strips), [])

    def test_bank_card_still_alerts_beside_cash_card(self):
        cash = self.cash_card("fatemi")
        card = self.card("fatemi")
        ShortageAllowance.objects.create(location=self.locs["fatemi"], source=card, amount=100_000)
        self.real("fatemi", cash, M3, OPENING - 3_000_000)
        msgs = self.real("fatemi", card, M3, OPENING - 1_000_000, user=self.owner)   # T-066 (D-085): owner sees it
        self.assertTrue(any("هشدار کسری کارت" in m for m in msgs), msgs)
        alerts = services.card_mtd_alerts([(self.locs["fatemi"], services.month_to_date(self.locs["fatemi"], M3))])
        self.assertEqual([c.source for _, c in alerts], [card])

    def test_no_cash_card_allowance(self):
        self.login(self.owner)
        page = self.client.get("/owner/allowances/").content.decode()
        for code in BRANCHES:
            cash = PaymentSource.objects.get(location=self.locs[code], code="cash")
            self.assertNotIn(f'name="src-{cash.pk}"', page)
            self.assertIn(f'name="cash-{self.locs[code].pk}"', page)             # the cash report's allowance stays
            with self.assertRaises(bs.BusinessError):
                bs.set_allowance(req(self.owner), self.locs[code], cash, 2_000_000)
        self.assertEqual(ShortageAllowance.objects.count(), 0)

    def test_central_cash_source_excluded_too(self):
        central = Location.objects.filter(kind=Location.Kind.KITCHEN).first()
        self.assertIsNotNone(central)
        src = PaymentSource.objects.filter(location=central, kind=PaymentSource.Kind.CASH).first() or \
            PaymentSource.objects.create(location=central, code="t_cash", name="نقدی", kind=PaymentSource.Kind.CASH)
        self.assertFalse(services.card_shortage_applies(src))
        self.assertEqual(services.card_mtd_warning(src, M3), "")
        pos = PaymentSource(location=central, code="t_pos", name="پوز آزمون", kind=PaymentSource.Kind.POS)
        self.assertTrue(services.card_shortage_applies(pos))
