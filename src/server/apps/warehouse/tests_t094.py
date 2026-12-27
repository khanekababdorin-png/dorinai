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

    def test_empty_bain_marie_is_none(self):
        # T-099 (owner): an empty bain-marie / skewer box = «نداریم» (it was «ناقص» in T-094)
        it = self.plain
        t = T1(2, "0")
        t.extras = True
        stock.save_counts(req(self.mf), self.f, self.d[2], {it: t})
        c = StockCount.objects.get(location=self.f, item=it, day=self.d[2])
        self.assertFalse(stock.open_fields(c))
        self.assertEqual(self.btotal(), stock.qty_of(c).total)
        self.assertIsNone(c.bain_kg)                              # stored as typed (empty), read as none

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


# ------------------------------------------------------------------ part B: «آنالیز غذاها» (owner only)

from . import dishes  # noqa: E402
from .models import Dish, DishVersion, KoobidehSize  # noqa: E402

R3 = dishes.RowIn


class DishTests(Base):
    def test_seed_data(self):
        self.assertEqual(Item.objects.get(key="breast-plain").name, "سینه مجاز")
        self.assertEqual(Item.objects.get(key="loin").skewers_per_kg, D("4.4"))
        self.assertEqual(Item.objects.get(key="wing").skewers_per_kg, D("3.5"))
        book = dishes.Book()
        day = self.today
        # T-099 (owner): skewer rows are grams now — skewers × 1000 ÷ the factor, 3 decimals (same stock ± 0.001 kg)
        self.assertEqual(book.on("1", day).items, {self.loin.pk: D("227.273") / 1000})
        self.assertEqual(book.on("36", day).items, {self.breast.pk: D("275.862") / 1000})   # T-095: 2.9 (owner)
        self.assertEqual(book.on("6", day).items, {self.chicken.pk: D(1)})
        self.assertEqual(book.on("25", day).items, {Item.objects.get(key="stew-meat").pk: D("0.18")})
        self.assertEqual(book.on("211", day).status, dishes.NO_STOCK)
        u200 = book.on("200", day)                       # T-095 (owner): 31 g from the start
        self.assertEqual(u200.status, dishes.DONE)
        self.assertEqual(u200.items[self.plain.pk], D("0.031"))
        u100 = book.on("100", day)                       # sirloin + koobideh: koobideh empty, not deducted
        self.assertTrue(u100.koob_missing)
        self.assertEqual(u100.items, {self.loin.pk: D("227.273") / 1000})
        self.assertTrue(dishes.Dish.objects.get(code="5").secret)     # T-099: koobideh 110 = dish 5
        self.assertIsNone(book.on("9024", day))          # a code nobody gave: «بدون آنالیز» (24 filled in T-095)
        self.assertFalse(dishes.KoobidehVersion.objects.exists())   # koobideh stays EMPTY

    def test_only_the_owner(self):
        for u in (self.cm, self.partner, self.acct, self.mf):
            self.login(u)
            for url in ("/warehouse/dishes/", "/warehouse/dishes/1/", "/warehouse/dishes/new/?code=9",
                        "/warehouse/dishes/koobideh/", "/warehouse/dishes/5/", "/warehouse/dishes/?f=koob"):
                self.assertEqual(self.client.get(url).status_code, 404, (u.username, url))
                self.assertIn(self.client.post(url, {"x": "1"}).status_code, (403, 404))
            with self.assertRaises(PermissionDenied):
                dishes.save_dish(req(u), "999", rows=[R3(item=self.loin, unit="gram", qty=D(100))])
            with self.assertRaises(PermissionDenied):
                dishes.save_koob(req(u), KoobidehSize.objects.first(), rows=[])
        self.login(self.owner)
        for url in ("/warehouse/dishes/", "/warehouse/dishes/1/", "/warehouse/dishes/5/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get("/warehouse/dishes/koobideh/").status_code, 302)   # T-099: = the dish list

    def test_versions_today_or_from_start(self):
        v1 = dishes.save_dish(req(self.owner), "900", rows=[R3(item=self.loin, unit="gram", qty=D(100))], mode="today")
        self.assertIsNone(v1.effective_from)              # a new dish always counts back
        dishes.save_dish(req(self.owner), "900", rows=[R3(item=self.loin, unit="gram", qty=D(200))], mode="today")
        book = dishes.Book()
        self.assertEqual(book.on("900", self.d[3]).items[self.loin.pk], D("0.1"))
        self.assertEqual(book.on("900", self.today).items[self.loin.pk], D("0.2"))
        dishes.save_dish(req(self.owner), "900", rows=[R3(item=self.loin, unit="gram", qty=D(300))], mode="all")
        book = dishes.Book()
        self.assertEqual(book.on("900", self.d[3]).items[self.loin.pk], D("0.3"))
        self.assertEqual(DishVersion.objects.filter(dish__code="900", superseded_at__isnull=True).count(), 1)

    def test_owner_page_saves_and_new_codes_appear(self):
        self.login(self.owner)
        r = self.client.post("/warehouse/dishes/new/?code=777", {
            "r-0-what": f"i{self.chicken.pk}", "r-0-unit": "piece", "r-0-qty": "۲", "r-1-what": "", "r-1-unit": "", "r-1-qty": ""})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(dishes.Book().on("777", self.today).items, {self.chicken.pk: D(2)})
        r = self.client.post("/warehouse/dishes/", {"action": "factors", f"f-{self.loin.pk}": "5"})
        self.assertEqual(Item.objects.get(pk=self.loin.pk).skewers_per_kg, D(5))

    def test_wrong_units_are_refused(self):
        with self.assertRaises(BusinessError):
            dishes.save_dish(req(self.owner), "901", rows=[R3(item=self.chicken, unit="gram", qty=D(100))])
        with self.assertRaises(BusinessError):
            dishes.save_dish(req(self.owner), "901", rows=[R3(item=self.loin, unit="piece", qty=D(1))])
        with self.assertRaises(BusinessError):          # T-099: «سیخ» is no unit any more
            dishes.save_dish(req(self.owner), "901", rows=[R3(item=self.loin, unit="skewer", qty=D(1))])


class KoobTests(Base):
    def test_confidential_rows_and_log(self):
        # T-099 (owner): koobideh 110 = dish 5, written on the dish page; the log never holds its rows
        secret = Item.objects.create(key="t-secret-a", name="کالای ساختگی الف", unit="kg", group_id="cold")
        dishes.save_dish(req(self.owner), "5", rows=[R3(item=secret, unit="gram", qty=D("47"))], mode="today")
        log = AuditLog.objects.filter(action="warehouse.dish", after__code="5", actor=self.owner).get()
        text = f"{log.summary} {log.before} {log.after}"
        self.assertNotIn("47", text)
        self.assertNotIn("کالای ساختگی الف", text)
        self.assertEqual(set(log.after), {"code", "from", "dish"})   # no rows, no item
        u = dishes.Book().on("5", self.today)            # one koobideh 110
        self.assertEqual(u.items, {secret.pk: D("0.047")})
        u = dishes.Book().on("105", self.today)          # two
        self.assertEqual(u.items, {secret.pk: D("0.094")})
        self.login(self.owner)
        self.assertIn("کالای ساختگی الف", self.client.get("/warehouse/dishes/5/").content.decode())
        listing = self.client.get("/warehouse/dishes/?f=koob").content.decode()
        self.assertNotIn("کالای ساختگی الف", listing.split('id="wh-factors"')[0])   # a list never shows koobideh rows


# ------------------------------------------------------------------ part C: automatic deduction from the night files

import shutil  # noqa: E402
import tempfile  # noqa: E402
from unittest import mock  # noqa: E402

from django.test import override_settings  # noqa: E402

from apps.salesfiles import sepidz, services as sales  # noqa: E402
from apps.salesfiles.models import Kind, Layout  # noqa: E402
from apps.salesfiles.tests import book, inv, invoice_book, items_book, up  # noqa: E402
from . import use  # noqa: E402

SHORT_HEAD = ["کد", "کالا", "تعداد"]


class SalesBase(Base):
    def setUp(self):
        super().setUp()
        root = tempfile.mkdtemp(prefix="dorin-t094-")
        self.addCleanup(shutil.rmtree, root, True)
        s = override_settings(MEDIA_ROOT=root)
        s.enable()
        self.addCleanup(s.disable)
        p = mock.patch("apps.salesfiles.services.START", self.d[11])
        p.start()
        self.addCleanup(p.stop)
        self.loin.refresh_from_db()           # factor 4.4 (migration 0008)
        # an invented dish: one sold = 1 kg of «سینه مجاز» (gram row), so the numbers stay simple
        dishes.save_dish(req(self.owner), "9001", rows=[R3(item=self.plain, unit="gram", qty=D(1000))])

    def night(self, day, *rows, code="fatemi", kind=Kind.DAY, data=None):
        data = data or invoice_book(*[inv(c, n, "غذای آزمون", price, q) for n, (c, q, price) in enumerate(rows, 1)])
        with self.captureOnCommitCallbacks(execute=True):
            d = sales.add_draft(req(self.owner), location=self.br[code], f=up(data))
            return sales.confirm(req(self.owner), location=self.br[code], choices=[(d.pk, kind, day)])[0]

    def all_nights(self, first, last, skip=(), code="fatemi"):
        d = first
        while d <= last:
            if d not in skip:
                self.night(d, ("211", 1, 1000), code=code)         # «از سردخانه کم نمی‌کند»: deducts nothing
            d += datetime.timedelta(days=1)


class DeductionTests(SalesBase):
    def test_only_nights_after_the_count(self):
        self.bcnt(self.d[6], 5)                                   # 50 kg at the end of d6
        for n in (9, 8, 7, 6):
            self.night(self.d[n], ("9001", 3, 1000))             # the count day and before: nothing
        self.assertEqual(self.btotal(), D("50"))
        self.night(self.d[5], ("9001", 4, 1000))
        self.assertEqual(self.btotal(), D("46"))

    def test_replaced_deleted_late_and_month_files(self):
        self.bcnt(self.d[6], 5)
        f = self.night(self.d[4], ("9001", 4, 1000))
        self.assertEqual(self.btotal(), D("46"))
        f2 = self.night(self.d[4], ("9001", 1, 1000))            # the same night again: replaces
        self.assertEqual(self.btotal(), D("49"))
        sales.void(req(self.owner), f2, "روز اشتباه")              # deleted
        self.assertEqual(self.btotal(), D("50"))
        self.night(self.d[5], ("9001", 2, 1000))                 # late file: its own day
        self.assertEqual(self.btotal(), D("48"))
        self.night(self.d[3], ("9001", 9, 1000), kind=Kind.MONTH)   # a month file never deducts
        self.assertEqual(self.btotal(), D("48"))
        self.assertFalse(f.is_live is None)

    def test_staff_meals_and_two_prices_count(self):
        self.bcnt(self.d[6], 5)
        self.night(self.d[5], ("9001", 2, 1000), ("9001", 1, 1500), ("9001", 1, 0))
        self.assertEqual(self.btotal(), D("46"))

    def test_three_layouts(self):
        self.bcnt(self.d[6], 5)
        self.night(self.d[5], data=invoice_book(inv("9001", 1, "غذای آزمون", 1000, 1)))
        self.night(self.d[4], data=items_book(("9001", "غذای آزمون", 1000, 2)))
        self.night(self.d[3], data=book([SHORT_HEAD, ["9001", "غذای آزمون", 3]]))
        self.assertEqual(self.btotal(), D("44"))
        f = sales.night_file(self.f, self.d[3])
        self.assertEqual(f.layout, Layout.SHORT)
        self.assertFalse(sepidz.has_money(f.layout))
        self.assertFalse(f.rows.filter(is_free=True).exists())

    def test_one_branchs_sales_never_touch_another(self):
        parts.set_place_on(req(self.owner), self.br["shahin"], True)
        self.bcnt(self.d[6], 5)
        self.night(self.d[5], ("9001", 4, 1000), code="shahin")
        self.assertEqual(self.btotal(), D("50"))

    def test_mixed_dish_and_empty_koobideh(self):
        self.bcnt(self.d[6], 5, item=self.loin)                   # loin packs of 10 kg? the base version: pack 3
        before = self.btotal(item=self.loin)
        self.night(self.d[5], ("100", 11, 1000))                 # 1 loin skewer + 1 koobideh each
        self.assertEqual(self.btotal(item=self.loin), before - (D(11) / D("4.4")).quantize(stock.Q3))

    def test_missing_analysis_and_missing_nights_are_incomplete_not_short(self):
        self.bcnt(self.d[6], 5)
        self.all_nights(self.d[5], self.d[2], skip=(self.d[4],))
        c = self.bcnt(self.d[2], 1)                               # a «shortage» of 40, but a night is missing
        self.assertIsNone(self.bs().diff(c))
        self.night(self.d[4], ("9001", 40, 1000))
        self.assertEqual(self.bs().diff(c), D("0"))
        # a dish with an empty amount for the item → «ناقص»
        dishes.save_dish(req(self.owner), "9002", rows=[R3(item=self.plain, unit="gram", qty=None)])
        self.all_nights(self.d[1], self.d[1])
        self.night(self.d[0], ("9002", 1, 1000))
        c2 = self.bcnt(self.d[0], 1)
        self.assertIsNone(self.bs().diff(c2))
        self.assertTrue(self.bs().expected(c2.day).soft)

    def test_unanalysed_dish_or_empty_koobideh_makes_the_difference_incomplete(self):
        self.bcnt(self.d[6], 5)
        self.night(self.d[5], ("8888", 1, 1000))                 # no analysis: nothing deducted, but «ناقص»
        c = self.bcnt(self.d[5], 1)
        self.assertIsNone(self.bs().diff(c))
        self.night(self.d[4], ("5", 3, 1000))                    # koobideh not filled yet: «ناقص» for every item
        c2 = self.bcnt(self.d[4], 1)
        self.assertIsNone(self.bs().diff(c2))
        self.assertEqual(self.bs().expected(c2.day).total, D("10"))     # nothing invented
        self.login(self.mf)
        page = self.client.get(f"/warehouse/fatemi/stock/{self.plain.key}/").content.decode()
        self.assertNotIn("مصرف فروش", page)                      # a soft night with nothing deducted has no row

    def test_notes_neutral_for_manager_and_owner(self):
        self.bcnt(self.d[6], 5)
        self.night(self.d[5], ("8888", 1, 1000))
        rows = stock.overview(self.f, group=Item.Group.COLD)
        n = use.notes(self.f, rows, self.mf)
        self.assertEqual(n["unanalysed"], 1)
        self.assertFalse(n["owner"])
        self.login(self.mf)
        page = self.client.get("/warehouse/fatemi/stock/?g=cold").content.decode()
        self.assertIn("بعضی غذاهای فروخته‌شده", page)
        self.assertNotIn("آنالیز غذاها", page.split("<main", 1)[1])

    def test_no_staff_meal_reminder(self):
        f = self.night(self.d[2], ("9001", 1, 1000))
        self.assertTrue(sales.no_staff_meal(f))
        f = self.night(self.d[1], ("9001", 1, 1000), ("9001", 1, 0))
        self.assertFalse(sales.no_staff_meal(f))
        f = self.night(self.d[3], data=book([SHORT_HEAD, ["9001", "غذای آزمون", 3]]))
        self.assertFalse(sales.no_staff_meal(f))

    def test_branch_pages_never_show_a_per_dish_use(self):
        self.bcnt(self.d[6], 5)
        self.night(self.d[5], ("9001", 4, 1000))
        self.login(self.mf)
        page = self.client.get(f"/warehouse/fatemi/stock/{self.plain.key}/").content.decode()
        self.assertIn("مصرف فروش", page)
        self.assertNotIn("9001", page)
        self.assertNotIn("۹۰۰۱", page)


# ------------------------------------------------------------------ part D: «دسترسی باز پایلوت» (owner switch)

from . import purchases as wp, services as wsvc  # noqa: E402
from .models import ItemVersion, PurchaseDraft, PurchaseLine  # noqa: E402
from .tests_t093a import R  # noqa: E402


class PilotTests(Base):
    def setUp(self):
        super().setUp()
        self.buy([R(item_id=self.plain.pk, qty=D("10"), price=1000)], day=self.d[5])     # reference 1000

    def test_switch_is_on_and_owner_only(self):
        self.assertTrue(wp.pilot_open())
        with self.assertRaises(PermissionDenied):
            wsvc.set_pilot_open(req(self.cm), False)
        self.login(self.cm)
        self.assertEqual(self.client.post(reverse("warehouse:items"), {"pilot": "0"}).status_code, 404)
        self.assertTrue(wp.pilot_open())

    def test_beyond_25_percent_warns_and_saves(self):
        drafts = PurchaseDraft.objects.count()
        before = self.invoices()
        p = self.buy([R(item_id=self.plain.pk, qty=D("10"), price=2000)], day=self.d[2])
        self.assertEqual(self.invoices(), before + 20000)                 # saved normally, in the debt
        line = p.current_lines().get()
        self.assertTrue(line.lock_warned)
        self.assertFalse(line.special_price)
        self.assertEqual(PurchaseDraft.objects.count(), drafts)           # nothing waits
        self.assertIn(line, list(wp.lock_warnings()))
        wp.mark_lock_seen(req(self.owner), line)
        self.assertNotIn(line, list(wp.lock_warnings()))

    def test_switch_off_refuses_again(self):
        wsvc.set_pilot_open(req(self.owner), False)
        with self.assertRaises(wp.PriceLocked):
            self.buy([R(item_id=self.plain.pk, qty=D("10"), price=2000)], day=self.d[2])
        self.login(self.cm)
        self.assertEqual(self.client.get(reverse("warehouse:cm_items")).status_code, 404)

    def test_central_manager_fixed_price_pack_and_new_item(self):
        loin_v = self.version(self.loin, price_type="fixed", purchase_price=5000, yield_kg=D("70"), overhead=321)
        self.assertIsNotNone(loin_v)
        v = wsvc.pilot_version(req(self.cm), self.loin, pack=D("4"), purchase_price=6000)
        self.assertEqual((v.purchase_price, v.pack_kg, v.yield_kg, v.overhead, v.effective_date),
                         (6000, D("4"), D("70"), 321, self.today))          # every other field copied, from today
        with self.assertRaises(BusinessError):                              # «روز»: price typed on each purchase
            wsvc.pilot_version(req(self.cm), self.plain, purchase_price=1)
        self.login(self.cm)
        page = self.client.get(reverse("warehouse:cm_items")).content.decode().split("<main", 1)[1]
        for secret in ("بازده", "افزودنی", "سهم هزینه", "پیچ", "321", "۳۲۱"):
            self.assertNotIn(secret, page)
        r = self.client.post(reverse("warehouse:cm_items"), {"act": "new", "name": "کالای آزمون تازه", "group": "cold",
                                                            "unit": "kg", "buy_unit": "kg", "price_type": "fixed",
                                                            "price": "7000", "pack": "2.5"})
        self.assertEqual(r.status_code, 302)
        it = Item.objects.get(name="کالای آزمون تازه")
        nv = ItemVersion.objects.get(item=it)
        self.assertEqual((nv.price_type, nv.purchase_price, nv.pack_kg, nv.yield_kg), ("fixed", 7000, D("2.5"), None))
        self.login(self.owner)
        self.assertIn("کالای آزمون تازه", self.client.get(reverse("warehouse:pending")).content.decode())

    def test_central_manager_never_touches_owner_fields_or_additives(self):
        with self.assertRaises(PermissionDenied):
            wsvc.add_version(req(self.cm), self.loin, effective_date=self.today, data={"yield_kg": D("1")})
        with self.assertRaises(PermissionDenied):
            wsvc.save_item(req(self.cm), self.loin, name="x", unit="kg", pilot=True)
        with self.assertRaises(PermissionDenied):
            wsvc.save_item(req(self.cm), None, name="x", unit="kg", group="additive", pilot=True)
        for u in (self.mf, self.partner, self.acct):
            self.login(u)
            self.assertIn(self.client.get(reverse("warehouse:cm_items")).status_code, (403, 404))
        self.login(self.cm)
        for url in (reverse("warehouse:items"), reverse("warehouse:item", args=[self.loin.pk]),
                    reverse("warehouse:dishes"), reverse("warehouse:koobideh"), reverse("warehouse:groups")):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_official_start_untouched(self):
        self.assertFalse(wsvc.official_start())
        wsvc.set_pilot_open(req(self.owner), False)
        wsvc.set_pilot_open(req(self.owner), True)
        self.assertFalse(wsvc.official_start())


# ------------------------------------------------------------------ part E: central waste — one choice

from apps.parties import services as party_svc  # noqa: E402


class CentralWasteChoiceTests(Base):
    def test_partial_waste_lowers_stock_only(self):
        self.cnt(self.d[5], 5)
        before = self.money()
        self.login(self.cm)
        url = f"/warehouse/{self.kitchen.code}/waste/?g=cold"
        r = self.client.post(url, {"kind": "waste", "item": self.plain.pk, "qty": "2", "reason": "آزمون",
                                   "day": jalali.format_input(self.today), "client_token": "t-e-1"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.total(), D("48"))
        self.assertEqual(self.money(), before)

    def test_return_to_supplier_lowers_stock_and_account(self):
        self.cnt(self.d[5], 5)
        acc_before = party_svc.account(self.acc).balance
        self.login(self.cm)
        url = f"/warehouse/{self.kitchen.code}/waste/?g=cold&kind=return"
        r0 = self.client.get(url)                       # T-099: the choice opens the ONE return page; the POST path stays
        self.assertEqual(r0.url, "/central-office/purchases/return/")
        r = self.client.post(url, {"kind": "return", "ret-account": self.acc.pk, "ret-entry_date": jalali.format_input(self.today),
                                   "ret-stock_item": self.plain.pk, "ret-weight_kg": "3", "ret-amount": "900",
                                   "ret-client_token": "t-e-2"})
        self.assertEqual(r.status_code, 302, r.content.decode()[:3000] if r.status_code != 302 else "")
        self.assertEqual(self.total(), D("47"))
        self.assertNotEqual(party_svc.account(self.acc).balance, acc_before)
        # an item is required in this form
        r = self.client.post(url, {"kind": "return", "ret-account": self.acc.pk, "ret-entry_date": jalali.format_input(self.today),
                                   "ret-amount": "900", "ret-client_token": "t-e-3"})
        self.assertEqual(r.status_code, 200)

    def test_branch_has_no_supplier_choice(self):
        self.login(self.mf)
        page = self.client.get("/warehouse/fatemi/waste/?g=cold&kind=return").content.decode()
        self.assertNotIn("برگشت به تأمین‌کننده", page)
