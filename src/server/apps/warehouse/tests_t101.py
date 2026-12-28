"""T-101 PART B (owner, D-119): the warehouse side of «one change, every place» — B6 (an old purchase request never
overwrites a newer purchase), B7 (a goods loan with an item moves stock, read live), B8 (a goods exit «بدون قیمت»
takes the price once valid; never changed after). INVENTED numbers and neutral names only."""
import datetime
from decimal import Decimal as D

from apps.core.models import AuditLog
from apps.finance import goods
from apps.loans import services as loans
from apps.loans.models import GoodsLoan, Status
from . import parts, purchases as wp, services as wsvc, stock
from .models import Item, PurchaseDraft
from .tests_t093a import req
from .tests_t093b import T1, Base as StockBase

R = wp.RowInput


class StaleDraftTests(StockBase):
    def setUp(self):
        super().setUp()
        wsvc.set_pilot_open(req(self.owner), False)          # the 25 % lock as it is without the pilot switch
        self.p = self.purchase(self.d[3], 100)               # 100 kg × 1000 = 100,000 on the supplier

    def send(self, price=2000):
        return wp.send_to_owner(req(self.cm), account=None, day=self.d[3], edit_of=self.p,
                                rows=[R(item_id=self.plain.pk, qty=D("100"), price=price)])

    def test_owner_edit_closes_the_open_request_and_it_never_overwrites(self):
        d = self.send()
        wp.save_purchase(req(self.owner), account=None, purchase=self.p, day=self.d[3],
                         rows=[R(item_id=self.plain.pk, qty=D("120"), price=1000)])      # owner: 120
        d.refresh_from_db()
        self.assertEqual(d.status, PurchaseDraft.Status.REJECTED)
        self.assertEqual(d.decision_note, wp.STALE_NOTE)
        self.assertEqual(self.invoices(), 120_000)
        with self.assertRaises(Exception):                    # already closed: nothing recorded
            wp.approve_draft(req(self.owner), d)
        self.assertEqual(self.invoices(), 120_000)
        self.assertEqual(self.total(), self.s().state(self.today).total)

    def test_void_closes_the_request(self):
        d = self.send()
        wp.void_purchase(req(self.cm), self.p, "اشتباه")
        d.refresh_from_db()
        self.assertEqual(d.status, PurchaseDraft.Status.REJECTED)

    def test_old_open_request_made_before_the_edit_is_closed_on_approve(self):
        d = self.send()
        # an old record (before T-101): the request stayed open while the purchase was edited later
        wp.save_purchase(req(self.owner), account=None, purchase=self.p, day=self.d[3],
                         rows=[R(item_id=self.plain.pk, qty=D("120"), price=1000)])
        PurchaseDraft.objects.filter(pk=d.pk).update(status=PurchaseDraft.Status.PENDING, decision_note="")
        PurchaseDraft.objects.filter(pk=d.pk).update(created_at=AuditLog.objects.filter(
            action="warehouse.purchase.update").latest("id").created_at - datetime.timedelta(minutes=5))
        d.refresh_from_db()
        self.assertTrue(wp.draft_is_stale(d))
        self.assertIsNone(wp.approve_draft(req(self.owner), d))
        d.refresh_from_db()
        self.assertEqual(d.status, PurchaseDraft.Status.REJECTED)
        self.assertEqual(self.invoices(), 120_000)            # the owner's figure stays


class LoanStockTests(StockBase):
    def setUp(self):
        super().setUp()
        self.cnt(self.d[6], 5)                               # central: 50 kg counted
        self.shahin = self.br["shahin"]
        parts.set_place_on(req(self.owner), self.shahin, True)
        stock.save_counts(req(self.mgr["shahin"]), self.shahin, self.d[6], {self.plain: T1(2)})   # branch: 20 kg

    def branch_total(self):
        return stock.load(self.shahin, [self.plain])[self.plain.pk].state(self.today).total

    def test_approved_loan_moves_both_stocks_return_back_money_untouched(self):
        money, c0 = self.money(), self.total()
        b0 = self.branch_total()
        loan = loans.record_loan(req(self.cm), place=self.kitchen, borrower=self.shahin, data={
            "loan_date": self.d[2], "stock_item": self.plain.pk, "goods": "", "quantity": "4", "unit": "", "note": ""})
        self.assertEqual((loan.goods, loan.unit), (self.plain.name, self.plain.get_unit_display()))
        self.assertEqual(self.total(), c0)                    # pending: nothing moves
        loans.approve(req(self.mgr["shahin"]), loan, self.shahin)
        self.assertEqual(self.total(), c0 - D(4))
        self.assertEqual(self.branch_total(), b0 + D(4))
        # an approved edit (two sides) changes the loan itself: the movement follows on read
        ch = loans.request_change(req(self.cm), loan, self.kitchen, "edit", data={
            "loan_date": self.d[2], "stock_item": self.plain.pk, "goods": "", "quantity": "3", "unit": "", "note": ""})
        loans.approve_change(req(self.mgr["shahin"]), ch, self.shahin)
        self.assertEqual(self.total(), c0 - D(3))
        r = loans.record_return(req(self.mgr["shahin"]), GoodsLoan.objects.get(pk=loan.pk), self.shahin,
                                {"return_date": self.d[1], "quantity": "3", "note": ""})
        self.assertEqual(self.total(), c0 - D(3))             # a pending return moves nothing
        loans.approve(req(self.cm), r, self.kitchen)
        self.assertEqual(self.total(), c0)
        self.assertEqual(self.branch_total(), b0)
        self.assertEqual(self.money(), money)                 # quantity only: no money, no debt

    def test_old_loan_without_item_moves_nothing(self):
        c0 = self.total()
        loan = loans.record_loan(req(self.cm), place=self.kitchen, borrower=self.shahin, data={
            "loan_date": self.d[2], "goods": "کالای آزاد", "quantity": "4", "unit": "کارتن", "note": ""})
        loans.approve(req(self.mgr["shahin"]), loan, self.shahin)
        self.assertEqual(self.total(), c0)
        self.assertEqual(GoodsLoan.objects.get(pk=loan.pk).status, Status.APPROVED)


class AlreadyRightTests(StockBase):
    """Kept as they were (owner: «add a test, do not rebuild»): every write of these moves stock and debt together."""

    def test_purchase_invoice_return_exit_edit_and_void_follow_everywhere(self):
        from apps.central import services as central
        from apps.parties import services as parties
        self.cnt(self.d[8], 5)                                             # central 50 kg
        c0, sup0 = self.total(), parties.account(self.acc).balance
        p = self.purchase(self.d[6], 100)                                  # +50 kg ready, supplier +100,000
        self.assertEqual(self.total(), c0 + D(50))
        self.assertEqual(parties.account(self.acc).balance, sup0 + 100_000)
        wp.save_purchase(req(self.cm), account=None, purchase=p, day=self.d[6],
                         rows=[R(item_id=self.plain.pk, qty=D("60"), price=1000)])      # edit: 30 kg
        self.assertEqual((self.total(), parties.account(self.acc).balance), (c0 + D(30), sup0 + 60_000))
        debt0 = central.balance(self.br["fatemi"]).balance
        inv = self.sell(self.d[4], 1)                                      # 10 kg to Fatemi
        self.assertEqual(self.total(), c0 + D(20))
        self.assertGreater(central.balance(self.br["fatemi"]).balance, debt0)
        central.void_invoice(req(self.owner), inv, "آزمون")
        self.assertEqual((self.total(), central.balance(self.br["fatemi"]).balance), (c0 + D(30), debt0))
        r = self.ret(self.d[3], amount=5000, item=self.plain, kg="5")      # back to the supplier: −5 kg, −5,000
        self.assertEqual((self.total(), parties.account(self.acc).balance), (c0 + D(25), sup0 + 55_000))
        parties.void_entry(req(self.cm), r, "آزمون")
        self.assertEqual(self.total(), c0 + D(30))
        self.partner.exit_letter = "A"
        self.partner.save()
        g = goods.save(req(self.partner), letter="A", item=self.plain, day=self.d[2], qty=D(2))
        self.assertEqual(self.total(), c0 + D(28))
        goods.void(req(self.partner), g, "آزمون")
        self.assertEqual(self.total(), c0 + D(30))
        wp.void_purchase(req(self.cm), p, "آزمون")
        self.assertEqual((self.total(), parties.account(self.acc).balance), (c0, sup0))


class GoodsExitPriceLaterTests(StockBase):
    def test_exit_without_price_takes_it_once_valid_and_never_changes_after(self):
        self.partner.exit_letter = "A"
        self.partner.save()
        new = wsvc.save_item(req(self.owner), None, name="کالای آزمون بی‌قیمت", unit=Item.Unit.KG,
                             group=Item.Group.COLD)
        g = goods.save(req(self.partner), letter="A", item=new, day=self.today, qty=D(2))
        self.assertIsNone(g.value)
        self.version(new, day=self.d[5], pack_kg=D("10"))     # a price valid for the exit's day
        g.refresh_from_db()
        self.assertIsNotNone(g.value)
        first = g.value
        self.assertTrue(AuditLog.objects.filter(action="goods_exit.priced", object_id=str(g.pk)).exists())
        self.version(new, day=self.d[1], pack_kg=D("10"), overhead=900)       # a later price change
        g.refresh_from_db()
        self.assertEqual(g.value, first)                      # FIXED on purpose once set
