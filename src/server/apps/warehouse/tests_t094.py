"""T-094 (owner) — branch cold storage connected to nightly sales.
Part A: branch stock / count / waste on the same engine as Central, the owner's switch per place, the three-part count,
returns to central with an item. Every amount here is invented (no real data)."""
import datetime
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied
from django.urls import reverse

from apps.branch.services import BusinessError
from apps.central import services as central
from apps.core import jalali
from apps.core.models import AuditLog
from apps.owner import delete as od

from . import parts, stock
from .models import Item, PlaceSwitch, StockCount, StockWaste
from .tests_t093b import T1, Base as Base93b
from .tests_t093a import req

T = stock.Typed


class Base(Base93b):
    def setUp(self):
        super().setUp()
        self.f = self.br["fatemi"]
        self.mf = self.mgr["fatemi"]

    def bs(self, item=None, place=None):
        item = item or self.plain
        return stock.load(place or self.f, [item])[item.pk]

    def btotal(self, day=None, item=None, place=None):
        return self.bs(item, place).state(day or self.today).total

    def bcnt(self, day, full, partial="0", item=None, user=None, place=None, **extra):
        t = T1(full, partial)
        for k, v in extra.items():
            setattr(t, k, v)
        stock.save_counts(req(user or self.mf), place or self.f, day, {item or self.plain: t})
        return StockCount.objects.get(location=place or self.f, item=item or self.plain, day=day, is_void=False)

    def back(self, day, qty=None, item=None, amount=500, user=None, ret=None, loc=None):
        return central.save_return(req(user or self.mf), location=loc or self.f, ret=ret, data={
            "return_date": day, "category": "cold", "description": "برگشت آزمون", "amount": amount, "external_ref": "",
            "note": "", "stock_item": item, "stock_qty": None if qty is None else D(qty)})


class SwitchTests(Base):
    def test_central_and_fatemi_on_others_preview(self):
        self.assertTrue(parts.place_on(self.kitchen))
        self.assertTrue(parts.place_on(self.f))
        self.assertFalse(parts.place_on(self.br["shahin"]))
        self.assertFalse(parts.place_on(self.br["shahrara"]))

    def test_owner_switches_a_place_others_404(self):
        url = reverse("warehouse:switches")
        for u in (self.cm, self.partner, self.acct, self.mf, self.mgr["shahin"]):
            self.login(u)
            self.assertIn(self.client.post(url, {"place": "shahin", "on": "1"}).status_code, (403, 404))
        self.assertFalse(parts.place_on(self.br["shahin"]))
        self.login(self.owner)
        self.assertEqual(self.client.post(url, {"place": "shahin", "on": "1"}).status_code, 302)
        self.assertTrue(parts.place_on(self.br["shahin"]))
        self.assertTrue(AuditLog.objects.filter(action="warehouse.place_switch").exists())
        with self.assertRaises(PermissionDenied):
            parts.set_place_on(req(self.cm), self.br["shahin"], False)

    def test_switch_off_keeps_records_and_refuses_entries(self):
        c = self.bcnt(self.d[2], 3)
        parts.set_place_on(req(self.owner), self.f, False)
        self.login(self.mf)
        self.assertIn("به‌زودی", self.client.get("/warehouse/fatemi/stock/").content.decode())
        self.assertEqual(self.client.post("/warehouse/fatemi/count/", {"x": "1"}).status_code, 403)
        with self.assertRaises(BusinessError):
            stock.save_counts(req(self.mf), self.f, self.today, {self.plain: T1(1)})
        parts.set_place_on(req(self.owner), self.f, True)
        self.assertTrue(StockCount.objects.filter(pk=c.pk, is_void=False).exists())
        self.assertEqual(self.btotal(), D("30"))


class BranchStockTests(Base):
    def test_no_number_before_the_first_count(self):
        self.sell(self.d[4], 2)
        st = self.bs().state(self.today)
        self.assertIsNone(st.total)
        self.assertEqual(st.missing, stock.NOT_RECORDED)

    def test_first_count_needs_no_approval_and_creates_no_debt(self):
        before = self.money()
        c = self.bcnt(self.d[3], 2, "4")
        self.assertEqual(self.btotal(), D("24"))
        self.assertEqual(self.money(), before)
        self.assertIsNone(self.bs().diff(c))

    def test_confirmed_invoice_in_pending_in_transit(self):
        self.bcnt(self.d[5], 1)
        inv = self.sell(self.d[3], 2, confirm=False)
        s = self.bs()
        self.assertEqual(s.state(self.today).total, D("10"))           # pending: not in the branch's stock
        self.assertIsNotNone(s.transit)
        self.assertEqual(s.transit["qty"].total, D("20"))
        central.confirm_invoice(req(self.mf), inv)
        s = self.bs()
        self.assertEqual(s.state(self.today).total, D("30"))
        self.assertIsNone(s.transit)

    def test_amount_only_invoice_changes_no_stock(self):
        self.bcnt(self.d[5], 1)
        inv = central.save_invoice(req(self.owner), location=self.f, invoice=None, data={
            "invoice_date": self.d[2], "category": "cold", "description": "دستی", "amount": 9000, "note": "",
            "external_ref": ""})
        self.assertFalse(inv.lines.exists())
        self.assertEqual(self.btotal(), D("10"))

    def test_waste_and_return_to_central(self):
        self.cnt(self.d[6], 5)                         # central 50
        self.bcnt(self.d[6], 3)                        # fatemi 30
        before = central.balance(self.f).balance
        stock.save_waste(req(self.mf), self.f, item=self.plain, day=self.d[4], qty=D("2"), reason="آزمون")
        r = self.back(self.d[3], "4", self.plain)
        self.assertEqual(self.btotal(), D("24"))
        self.assertEqual(self.total(), D("54"))        # central + 4
        self.assertEqual(central.balance(self.f).balance, before - 500)    # the money rule of returns is unchanged
        r2 = self.back(self.d[3], amount=500)          # without an item: the same debt effect, no stock move
        self.assertEqual(central.balance(self.f).balance, before - 1000)
        self.assertEqual(self.btotal(), D("24"))
        self.assertIsNone(r2.stock_item_id)
        central.void_return(req(self.mf), r, "آزمون")
        self.assertEqual(self.btotal(), D("28"))
        self.assertEqual(self.total(), D("50"))

    def test_return_item_rules(self):
        with self.assertRaises(BusinessError):
            self.back(self.d[1], None, self.plain)
        with self.assertRaises(BusinessError):
            self.back(self.d[1], "1.5", self.chicken)              # pieces are whole

    def test_one_branchs_records_never_touch_another(self):
        shahin = self.br["shahin"]
        parts.set_place_on(req(self.owner), shahin, True)
        self.bcnt(self.d[5], 1)
        self.bcnt(self.d[5], 1, user=self.mgr["shahin"], place=shahin)
        self.sell(self.d[3], 2, code="shahin")
        stock.save_waste(req(self.mgr["shahin"]), shahin, item=self.plain, day=self.d[2], qty=D("1"), reason="آزمون")
        self.assertEqual(self.btotal(), D("10"))
        self.assertEqual(self.btotal(place=shahin), D("29"))


class CountTests(Base):
    def test_three_part_count(self):
        self.plain.skewers_per_kg = D("4")
        self.plain.save()
        it = Item.objects.get(pk=self.plain.pk)
        t = T1(2, "1.5")
        t.extras, t.bain, t.skewers, t.factor = True, D("2"), D("6"), D("4")
        stock.save_counts(req(self.mf), self.f, self.d[2], {it: t})
        c = StockCount.objects.get(location=self.f, item=it, day=self.d[2])
        self.assertEqual((c.bain_kg, c.skewers, c.skewer_factor), (D("2"), D("6"), D("4")))     # raw, as typed
        self.assertEqual(self.btotal(item=it), D("25"))           # 20 + 1.5 + 2 + 6 ÷ 4
        it.skewers_per_kg = D("3")
        it.save()
        self.assertEqual(self.btotal(item=Item.objects.get(pk=it.pk)), D("25"))      # a typed count never changes

    def test_empty_bain_marie_is_incomplete(self):
        it = self.plain
        t = T1(2, "0")
        t.extras = True
        stock.save_counts(req(self.mf), self.f, self.d[2], {it: t})
        c = StockCount.objects.get(location=self.f, item=it, day=self.d[2])
        self.assertTrue(stock.open_fields(c))
        self.assertIsNone(self.btotal())

    def test_count_page_has_three_inputs_for_cold_kg_items_at_a_branch(self):
        self.plain.skewers_per_kg = D("3")
        self.plain.save()
        self.login(self.mf)
        page = self.client.get("/warehouse/fatemi/count/?g=cold").content.decode()
        self.assertIn(f'name="b-{self.plain.pk}"', page)
        self.assertIn(f'name="k-{self.plain.pk}"', page)
        self.assertNotIn(f'name="k-{self.chicken.pk}"', page)     # a piece item: no bain-marie, no skewers
        self.assertNotIn(f'name="b-{self.chicken.pk}"', page)
        r = self.client.post(f"/warehouse/fatemi/count/?g=cold", {
            "day": jalali.format_input(self.today),
            f"p-{self.plain.pk}-0": "1", f"s-{self.plain.pk}-0": "10.000", f"q-{self.plain.pk}": "0",
            f"b-{self.plain.pk}": "1", f"k-{self.plain.pk}": "3"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.btotal(), D("12"))                  # 10 + 0 + 1 + 3 ÷ 3
        self.login(self.owner)
        central_page = self.client.get(f"/warehouse/{self.kitchen.code}/count/?g=cold").content.decode()
        self.assertNotIn(f'name="b-{self.plain.pk}"', central_page)

    def test_late_entry_corrects_the_expected_stock_not_the_count(self):
        self.bcnt(self.d[6], 1)
        c = self.bcnt(self.d[3], 2)
        self.assertEqual(self.bs().expected(c.day).total, D("10"))      # 20 typed − 10 expected
        self.assertIsNone(self.bs().diff(c))                      # no night files: «ناقص», never a shortage
        self.sell(self.d[4], 1)                                   # entered later, dated before the count
        self.assertEqual(self.bs().expected(c.day).total, D("20"))
        self.assertEqual(self.btotal(), D("20"))                  # the count stays the base

    def test_count_is_for_the_end_of_the_day(self):
        self.bcnt(self.d[3], 1)
        self.sell(self.d[3], 2)                                   # the same day: inside the count
        self.assertEqual(self.btotal(), D("10"))


class AccessTests(Base):
    def test_who_writes_where(self):
        self.assertTrue(stock.can_write(self.owner, self.f))
        self.assertTrue(stock.can_write(self.mf, self.f))
        for u in (self.cm, self.partner, self.acct, self.mgr["shahin"]):
            self.assertFalse(stock.can_write(u, self.f), u.username)
        self.assertFalse(stock.can_write(self.mf, self.kitchen))
        with self.assertRaises(BusinessError):
            stock.save_counts(req(self.cm), self.f, self.today, {self.plain: T1(1)})

    def test_direct_addresses(self):
        w = stock.save_waste(req(self.mf), self.f, item=self.plain, day=self.d[1], qty=D("1"), reason="آزمون")
        pages = ["/warehouse/fatemi/", "/warehouse/fatemi/stock/", f"/warehouse/fatemi/stock/{self.plain.key}/",
                 "/warehouse/fatemi/count/", "/warehouse/fatemi/waste/", f"/warehouse/fatemi/waste/{w.pk}/"]
        for u in (self.cm, self.mgr["shahin"], self.mgr["shahrara"]):
            self.login(u)
            for p in pages + ["/warehouse/fatemi/start/"]:
                self.assertEqual(self.client.get(p).status_code, 404, (u.username, p))
        self.login(self.mf)
        for p in pages:
            self.assertEqual(self.client.get(p).status_code, 200, p)
        self.assertEqual(self.client.get("/warehouse/fatemi/start/").status_code, 404)        # owner only
        self.login(self.owner)
        self.assertEqual(self.client.get("/warehouse/fatemi/start/?g=cold").status_code, 200)
        self.login(self.acct)
        self.assertEqual(self.client.get("/warehouse/fatemi/stock/").status_code, 200)
        self.assertEqual(self.client.get("/warehouse/fatemi/count/").status_code, 404)

    def test_branch_manager_sees_no_price_and_no_edit_log(self):
        w = stock.save_waste(req(self.mf), self.f, item=self.plain, day=self.d[1], qty=D("1"), reason="آزمون")
        stock.save_waste(req(self.mf), self.f, waste=w, item=self.plain, day=self.d[1], qty=D("2"), reason="آزمون")
        self.login(self.mf)
        page = self.client.get(f"/warehouse/fatemi/waste/{w.pk}/").content.decode()
        self.assertNotIn("stock.waste.update", page)
        for url in ("/warehouse/fatemi/stock/", f"/warehouse/fatemi/stock/{self.plain.key}/", "/warehouse/fatemi/count/?g=cold"):
            main = self.client.get(url).content.decode().split("<main", 1)[1]
            self.assertNotIn("ریال", main, url)

    def test_owner_start_delete_restore(self):
        self.bcnt(self.d[5], 1)
        stock.start_from(req(self.owner), self.f, self.d[4], {self.plain: T1(4)})
        self.assertEqual(self.btotal(), D("40"))
        with self.assertRaises(PermissionDenied):
            stock.start_from(req(self.mf), self.f, self.d[4], {self.plain: T1(4)})
        c = self.bcnt(self.d[2], 3)
        batch = od.delete_record(req(self.owner), c)
        self.assertEqual(self.btotal(), D("40"))
        od.restore(req(self.owner), batch)
        self.assertEqual(self.btotal(), D("30"))
        w = stock.save_waste(req(self.mf), self.f, item=self.plain, day=self.d[1], qty=D("1"), reason="آزمون")
        batch = od.delete_record(req(self.owner), w)
        self.assertTrue(StockWaste.objects.get(pk=w.pk).is_void)
        od.restore(req(self.owner), batch)
        self.assertEqual(self.btotal(), D("29"))

    def test_migration_switches(self):
        self.assertTrue(PlaceSwitch.objects.get(location=self.f).stock_on)
        self.assertFalse(PlaceSwitch.objects.get(location=self.br["shahin"]).stock_on)
        self.assertTrue(PlaceSwitch.objects.get(location=self.kitchen).stock_on)
