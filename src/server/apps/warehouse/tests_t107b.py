"""T-107b parts 6, 7, 8 (owner, D-127): rows inside the history, returns by weight × unit price, the central manager's
pages. Invented names and amounts only."""
import uuid

from django.urls import reverse

from apps.branch.services import BusinessError
from apps.central import services as central
from apps.central.models import CentralInvoice, CentralReturn
from apps.core import jalali
from apps.parties import services as parties
from apps.parties.models import CounterpartyEntry
from . import returns, stock
from .models import Item
from .tests_t093a import R, req
from .tests_t093b import Base as StockBase, D


class Base(StockBase):
    def buy_at(self, day, price, acc=None, item=None, qty="10"):
        return self.buy([R(item_id=(item or self.plain).pk, qty=D(qty), price=price)], day=day, acc=acc, user=self.owner)

    def counted(self, buy_unit="piece"):
        """A counted item of an ordinary goods group (not cold storage)."""
        from . import groups, services
        g = groups.save_group(req(self.owner), None, name="گروه آزمون")
        return services.save_item(req(self.owner), None, name="کالای شمارشی", unit=Item.Unit.PIECE, group=g.code, buy_unit=buy_unit)

    def form(self, **over):
        d = {"form": "return", "ret-account": self.acc.pk, "ret-entry_date": jalali.format_input(self.today),
             "ret-stock_item": self.plain.pk, "ret-weight_kg": "2.5", "ret-client_token": uuid.uuid4().hex}
        d.update({f"ret-{k}": v for k, v in over.items()})
        return d

    def quote(self, **q):
        q = {"item": self.plain.pk, "account": self.acc.pk, "date": jalali.format_input(self.today), **q}
        r = self.client.get(reverse("office:return_price"), q)
        self.assertEqual(r.status_code, 200)
        return r.json()


class SupplierReturnTests(Base):
    def test_price_of_the_right_supplier_and_date(self):
        self.login(self.cm)
        self.assertIsNone(self.quote()["price"])                                      # no earlier price: empty, never zero
        self.buy_at(self.d[9], 1_000)
        self.buy_at(self.d[5], 1_100)
        self.buy_at(self.d[3], 900, acc=self.acc2)
        void = self.buy_at(self.d[2], 1_200)
        from . import purchases
        purchases.void_purchase(req(self.owner), void, "آزمون")
        q = self.quote()
        self.assertEqual(q["price"], 1_100)
        self.assertEqual(self.quote(date=jalali.format_input(self.d[7]))["price"], 1_000)     # on or before that date
        self.assertEqual(self.quote(account=self.acc2.pk)["price"], 900)
        gc = parties.central_account(parties.create_counterparty(req(self.owner), name="تأمین‌کننده ۳", scope="central"))
        q = self.quote(account=gc.pk)                                                  # never sold it: the last of anyone
        self.assertEqual(q["price"], 900)
        self.assertIn("تأمین‌کننده ۲", q["from"])
        self.assertEqual(self.quote(qty="2.5", price="1100")["total"], 2_750)
        for user in (self.mgr["fatemi"], self.acct):
            self.login(user)
            self.assertIn(self.client.get(reverse("office:return_price"), {"item": self.plain.pk}).status_code, (403, 404))

    def test_weight_times_price_saved_once_debt_and_stock(self):
        self.buy_at(self.d[5], 1_100)
        self.cnt(self.d[4], 10)
        self.login(self.cm)
        debt, before = parties.account(self.acc).balance, self.total()
        post = self.form(unit_price="1,101")
        for _ in range(2):
            self.assertEqual(self.client.post(reverse("office:purchase_return"), post).status_code, 302)
        e = CounterpartyEntry.objects.get(kind="supplier_return")
        self.assertEqual((e.weight_kg, e.unit_price, e.amount), (D("2.50"), 1_101, 2_753))        # 2752.5 half up, once
        self.assertEqual(parties.account(self.acc).balance, debt - 2_753)
        self.assertEqual(self.total(), before - D("2.5"))
        # the typed (agreed) total wins; the unit price stays on the record
        url = reverse("office:purchase_edit", args=[e.pk])
        initial = self.client.get(url).context["form"].initial
        self.assertEqual((initial["unit_price"], initial["amount"]), (1_101, None))
        self.assertEqual(self.client.post(url, self.form(unit_price="1101", amount="2,500")).status_code, 302)
        e.refresh_from_db()
        self.assertEqual((e.amount, e.unit_price), (2_500, 1_101))
        self.assertEqual(self.client.post(url, self.form(unit_price="1000", weight_kg="3")).status_code, 302)
        e.refresh_from_db()
        self.assertEqual((e.amount, e.unit_price, self.total()), (3_000, 1_000, before - 3))
        self.assertEqual(self.client.post(url, self.form()).status_code, 200)                 # neither price nor total
        parties.void_entry(req(self.owner), e, "آزمون")
        self.assertEqual((parties.account(self.acc).balance, self.total()), (debt, before))

    def test_old_return_keeps_its_amount(self):
        e = self.ret(self.d[2], amount=700, item=self.plain, kg="4")
        self.assertIsNone(e.unit_price)
        self.login(self.cm)
        page = self.client.get(reverse("office:purchase_edit", args=[e.pk]))
        self.assertEqual(page.context["form"].initial["amount"], 700)
        self.assertEqual(self.client.post(reverse("office:purchase_edit", args=[e.pk]),
                                          self.form(weight_kg="4", amount="700", description="شرح")).status_code, 302)
        e.refresh_from_db()
        self.assertEqual((e.amount, e.unit_price), (700, None))

    def test_counted_item(self):
        it = self.counted()
        self.buy_at(self.d[3], 250, item=it, qty="40")
        self.login(self.cm)
        q = self.quote(item=it.pk, qty="6", price="250")
        self.assertEqual((q["counted"], q["price"], q["total"]), (True, 250, 1_500))
        r = self.client.post(reverse("office:purchase_return"), self.form(stock_item=it.pk, weight_kg="", count="6", unit_price="250"))
        self.assertEqual(r.status_code, 302)
        e = CounterpartyEntry.objects.get(kind="supplier_return")
        self.assertEqual((e.stock_qty, e.weight_kg, e.unit_price, e.amount), (6, None, 250, 1_500))
        r = self.client.post(reverse("office:purchase_return"), self.form(stock_item=it.pk, weight_kg="2", unit_price="250"))
        self.assertEqual(r.status_code, 200)                                                # pieces × price, never kg × price
        self.assertEqual(CounterpartyEntry.objects.filter(kind="supplier_return").count(), 1)


    def test_count_only_for_items_bought_by_count(self):
        weighed = self.counted(buy_unit="kg")
        kw = dict(acc=self.acc, kind="supplier_return", entry_date=self.today, amount=None, unit_price=250)
        with self.assertRaises(BusinessError):
            parties.save_entry(req(self.cm), stock_item=weighed, count=5, **kw)
        piece = Item.objects.get(pk=weighed.pk)
        Item.objects.filter(pk=piece.pk).update(buy_unit="piece")
        piece.refresh_from_db()
        with self.assertRaises(BusinessError):
            parties.save_entry(req(self.cm), stock_item=piece, count=5, weight_kg=D("2"), **kw)
        e = parties.save_entry(req(self.cm), stock_item=piece, weight_kg=D("2"), **{**kw, "amount": 900})
        self.assertEqual((e.amount, e.unit_price), (900, None))          # a price per piece is never stored beside kg


class BranchReturnTests(Base):
    def post(self, code, **over):
        return self.client.post(reverse("central:return_new", args=[code]), {
            "return_date": jalali.format_input(self.today), "category": "raw", "description": "آزمون", "amount": "",
            "stock_item": self.plain.pk, "stock_qty": "2", "external_ref": "", "note": "", **over})

    def test_every_branch_last_confirmed_invoice_and_no_unit_price_for_the_manager(self):
        for code, loc in self.br.items():
            inv = self.sell(self.d[4], 1, code=code)
            self.sell(self.d[1], 1, code=code, confirm=False)                             # not confirmed: not a price
            unit = inv.current_lines().get().unit_price
            self.assertEqual(returns.branch_price(self.plain, loc, self.today), unit)
            debt = central.balance(loc).balance
            self.login(self.mgr[code])
            page = self.client.get(reverse("central:return_new", args=[code]))
            self.assertNotContains(page, "unit_price")
            q = self.client.get(reverse("central:return_price", args=[code]), {"item": self.plain.pk, "qty": "2", "price": "5"})
            self.assertEqual(q.json()["total"], unit * 2)
            self.assertNotIn("price", q.json())
            self.assertEqual(self.post(code, unit_price="5").status_code, 302)            # a typed unit price is ignored
            ret = CentralReturn.objects.get(location=loc)
            self.assertEqual((ret.amount, ret.unit_price, ret.stock_qty), (unit * 2, unit, 2))
            self.assertEqual(central.balance(loc).balance, debt - unit * 2)
            shown = self.client.get(reverse("central:return_detail", args=[code, ret.pk]))
            self.assertNotContains(shown, "فی ")
            self.assertNotContains(self.client.get(f"/record/central_return/{ret.pk}/"), "unit_price") \
                if self.client.get(f"/record/central_return/{ret.pk}/").status_code == 200 else None
            self.login(self.owner)
            self.assertContains(self.client.get(reverse("central:return_detail", args=[code, ret.pk])), "فی ")
            self.assertContains(self.client.get(reverse("central:return_edit", args=[code, ret.pk])), "unit_price")
            other = next(c for c in self.br if c != code)
            self.login(self.mgr[other])
            self.assertEqual(self.client.get(reverse("central:return_price", args=[code]), {"item": self.plain.pk}).status_code, 404)

    def test_no_earlier_price_typed_total_and_old_way(self):
        self.login(self.mgr["fatemi"])
        r = self.post("fatemi")
        self.assertEqual((r.status_code, CentralReturn.objects.count()), (200, 0))          # never zero
        self.assertEqual(self.post("fatemi", amount="900").status_code, 302)
        ret = CentralReturn.objects.get()
        self.assertEqual((ret.amount, ret.unit_price), (900, None))
        self.assertEqual(self.post("fatemi", amount="800", stock_item="", stock_qty="").status_code, 302)
        self.assertEqual(self.post("fatemi", stock_item="", stock_qty="").status_code, 200)

    def test_pencil_never_separates_quantity_and_total(self):
        ret = central.save_return(req(self.owner), location=self.loc, ret=None, data={
            "return_date": self.today, "category": "raw", "description": "x", "amount": None, "external_ref": "", "note": "",
            "stock_item": self.plain, "stock_qty": D("10"), "unit_price": 100})
        from types import SimpleNamespace
        from apps.owner import record_edit
        changed = CentralReturn.objects.get(pk=ret.pk)
        changed.stock_qty = D("5")
        with self.assertRaises(BusinessError):
            record_edit.save_edit(req(self.owner), changed, SimpleNamespace(save=lambda commit=True: changed))
        ret.refresh_from_db()
        self.assertEqual((ret.stock_qty, ret.amount), (10, 1_000))

    def test_managers_edit_keeps_the_price_of_the_record(self):
        self.sell(self.d[4], 1)
        ret = central.save_return(req(self.owner), location=self.loc, ret=None, data={
            "return_date": self.today, "category": "raw", "description": "x", "amount": None, "external_ref": "", "note": "",
            "stock_item": self.plain, "stock_qty": D("2"), "unit_price": 700})
        self.assertEqual((ret.amount, ret.unit_price), (1_400, 700))
        self.login(self.mgr["fatemi"])
        r = self.client.post(reverse("central:return_edit", args=["fatemi", ret.pk]), {
            "return_date": jalali.format_input(self.today), "category": "raw", "description": "x", "amount": "",
            "stock_item": self.plain.pk, "stock_qty": "3"})
        self.assertEqual(r.status_code, 302)
        ret.refresh_from_db()
        self.assertEqual((ret.amount, ret.unit_price), (2_100, 700))


class HistoryRowsTests(Base):
    def test_rows_only_for_who_may_see_prices(self):
        it = self.counted()
        p = self.buy([R(item_id=self.plain.pk, qty=D("12.5"), price=1_234), R(item_id=it.pk, qty=D("7"), price=4_321)], user=self.owner)
        e = parties.save_entry(req(self.cm), acc=self.acc, kind="supplier_return", entry_date=self.today, amount=None,
                               weight_kg=D("1.5"), unit_price=2_222, stock_item=self.plain)
        self.login(self.owner)
        page = self.client.get(f"/owner/parties/account/{self.acc.pk}/")
        for text in ("۱٬۲۳۴", "۴٬۳۲۱", "۱۲٫۵ کیلو", "۷ عدد", "۲٬۲۲۲", "۱٫۵ کیلو", "۳٬۳۳۳"):
            self.assertContains(page, text)
        rows = returns.history_rows([p.entry, e], self.owner)
        self.assertEqual([r["amount"] for r in rows[p.entry_id]], [15_425, 30_247])
        self.assertEqual(rows[e.pk][0]["amount"], 3_333)
        for user in (self.acct, self.mgr["fatemi"], self.partner):
            self.assertEqual(returns.history_rows([p.entry, e], user), {})
            self.login(user)
            self.assertIn(self.client.get(f"/owner/parties/account/{self.acc.pk}/").status_code, (403, 404))
        self.login(self.acct)
        r = self.client.get(reverse("accountant:central_debts"))
        for text in ("۱٬۲۳۴", "۴٬۳۲۱", "۲٬۲۲۲"):
            self.assertNotContains(r, text)


class CentralManagerPagesTests(Base):
    def test_plain_invoice_refused_owner_allowed_old_ones_unchanged(self):
        old = central.save_central_invoice(req(self.cm), location=self.loc, data={
            "invoice_date": self.today, "amount": 5_000, "external_ref": "", "note": ""})
        branch, plain = reverse("office:branch", args=["fatemi"]), reverse("office:purchase_amount")
        post = {"invoice_date": jalali.format_input(self.today), "amount": "6000"}
        buy = {"account": self.acc.pk, "entry_date": jalali.format_input(self.today), "amount": "7000", "client_token": "x1"}
        for user in (self.cm, self.partner):
            self.login(user)
            page = self.client.get(branch)
            self.assertNotContains(page, 'id="plain-invoice"')
            self.assertContains(page, reverse("office:invoice_edit", args=["fatemi", old.pk]))
            self.assertNotContains(self.client.get(reverse("office:purchases")), plain)
            self.assertEqual(self.client.get(plain).status_code, 403)
            for url, data in ((branch, post), (plain, buy), (reverse("office:purchases"), buy)):
                self.assertEqual(self.client.post(url, data).status_code, 403)
        self.assertEqual(CentralInvoice.objects.count(), 1)
        self.login(self.cm)
        r = self.client.post(reverse("office:invoice_edit", args=["fatemi", old.pk]), {**post, "amount": "5500"})
        self.assertEqual(r.status_code, 302)
        old.refresh_from_db()
        self.assertEqual(old.amount, 5_500)
        self.login(self.owner)
        self.assertEqual(self.client.post(branch, post).status_code, 302)
        self.assertEqual(self.client.post(plain, buy).status_code, 302)
        self.assertEqual(CentralInvoice.objects.count(), 2)

    def test_prices_side_by_side(self):
        self.buy_at(self.d[9], 800)
        self.buy_at(self.d[5], 1_100)
        self.buy_at(self.d[7], 1_000, acc=self.acc2)
        rows = returns.compare(self.plain, self.today)
        self.assertEqual([(r["supplier"], r["price"], r["day"], r["diff"]) for r in rows],
                         [("تأمین‌کننده ۲", 1_000, self.d[7], 0), ("تأمین‌کننده ۱", 1_100, self.d[5], 100)])
        for user in (self.owner, self.cm):
            self.login(user)
            self.assertContains(self.client.get(reverse("office:purchase_prices"), {"item": self.plain.pk}), "ارزان‌ترین")
        for user in (self.mgr["fatemi"], self.acct):
            self.login(user)
            self.assertIn(self.client.get(reverse("office:purchase_prices")).status_code, (403, 404))
