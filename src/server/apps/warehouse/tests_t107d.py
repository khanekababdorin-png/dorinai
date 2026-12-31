"""T-107d parts 1b and 1c (owner, D-129): the warnings before saving of the warehouse forms — definitions and entries —
at / below / above each limit, confirm, double tap, what staff may not see. Every figure is invented."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from apps.core import jalali
from apps.core.models import AuditLog
from apps.core.prewarn import ACCEPTED, LIMITS
from apps.core.testing import ask_then_confirm, window
from apps.parties.models import CounterpartyEntry

from . import parts, prechecks, services, stock
from .models import Item, ItemGroup, StockCount, StockWaste
from .models_swap import BackWaste
from .tests_t093a import req
from .tests_t094 import Base


class LimitTests(SimpleTestCase):
    def test_names(self):
        near = lambda n, *o: prechecks.similar_name(n, o) is not None                  # noqa: E731
        self.assertTrue(near("سینه مرغ", "سینه‌مرغ"))                        # the space written differently
        self.assertTrue(near("نوشابه قوطی", "نوشابه قوطى"))                  # one letter
        self.assertFalse(near("گوشت گوساله", "گوشت گوسفند"))                # one shared word is no warning
        self.assertFalse(near("برنج", "ماست", "دوغ"))

    def test_sizes(self):
        t = LIMITS["size_times"]
        self.assertIsNone(prechecks._size(10 * t - 1, 10, "x", "f"))
        self.assertIsNotNone(prechecks._size(10 * t, 10, "x", "f"))
        self.assertIsNotNone(prechecks._size(10 * t + 1, 10, "x", "f"))
        self.assertIsNone(prechecks._size(10, None, "x", "f"))
        self.assertIsNone(prechecks._size(D("10.000"), 10, "x", "f"))

    def test_quantity(self):
        it = Item(name="آزمون", unit="kg")
        t, hist = LIMITS["qty_times"], [D(10)] * LIMITS["min_history"]
        far = lambda q, h=hist: prechecks.qty_far(it, D(q), h)                        # noqa: E731
        self.assertIsNone(far(10 * t - 1))
        self.assertIsNotNone(far(10 * t))
        self.assertIsNotNone(far(10 * t + 1))
        self.assertIsNotNone(far("1.25"))
        self.assertIsNone(far("1.26"))
        self.assertIsNone(far(1000, hist[1:]))                                         # too little history

    def test_dish_rows(self):
        item = NS(name="آزمون", is_piece=False)
        piece = NS(name="آزمون", is_piece=True)
        odd = lambda i, q: len(prechecks.dish_rows([NS(item=i, sub=None, qty=D(q))]))   # noqa: E731
        self.assertEqual([odd(item, q) for q in ("1", "4.999", "5", "5000", "5000.001")], [1, 1, 0, 0, 1])
        self.assertEqual([odd(piece, q) for q in ("30", "31")], [0, 1])


@override_settings(PREWARN_ENABLED=True)
class DefinitionTests(Base):
    def item_post(self, name, **over):
        self.login(self.owner)
        return {"name": name, "unit": "kg", "is_active": "on", "group": "cold", "buy_unit": "kg",
                "effective_date": jalali.format_input(self.today), "price_type": "daily", "purchase_price": "1000",
                "yield_kg": "50", "overhead": "100", "screw_percent": "10", "pack_kg": "10", **over}

    def test_new_item_similar_name_asks_then_saves_once(self):
        url, n = reverse("warehouse:item_new"), Item.objects.count()
        data = self.item_post(self.plain.name + " ")
        said, r = ask_then_confirm(self.client, url, {**data, "name": self.plain.name.replace(" ", "") + "ا"})
        self.assertTrue(any(self.plain.name in x for x in said), said)
        self.assertEqual((r.status_code, Item.objects.count()), (302, n + 1))
        self.assertTrue(AuditLog.objects.filter(action=ACCEPTED, object_type="Item").exists())

    def test_price_size_and_records(self):
        it = services.save_item(req(self.owner), None, name="کالای آزمون تازه", unit="kg", group="cold", buy_unit="kg")
        self.version(it, pack_kg=D("10"))
        before = prechecks.item_state(it)
        v = lambda **k: self.version(it, day=self.today, **k)                          # noqa: E731
        codes = lambda ver: [w.code for w in prechecks.item(self.owner, it, before, ver)]      # noqa: E731
        self.assertEqual(codes(v(purchase_price=2999)), [])
        self.assertEqual(codes(v(purchase_price=3000)), ["price_far"])
        self.assertEqual(codes(v(pack_kg=D("30"))), ["size_far"])
        self.assertEqual(codes(v(pack_kg=D("12"))), [])                                 # no record yet: nothing to say
        self.cnt(self.d[2], 1, item=it)
        self.assertEqual(codes(v(pack_kg=D("13"))), ["size_far"])                       # a changed package, with records
        self.assertEqual(codes(v()), [])

    def test_sale_below_purchase(self):
        before = prechecks.item_state(self.plain)
        low = self.version(self.plain, day=self.today, yield_kg=D("120"), additives_cost=0, overhead=0, screw_percent=D(0))
        w = [x for x in prechecks.item(self.owner, self.plain, before, low) if x.code == "below_cost"]
        self.assertEqual(len(w), 1)
        self.assertRegex(w[0].text, "[۰-۹]")
        w = [x for x in prechecks.item(self.cm, self.plain, before, low) if x.code == "below_cost"]
        self.assertNotRegex(w[0].text, "[0-9۰-۹]")                                     # no figure for anyone else
        even = self.version(self.plain, day=self.today, yield_kg=D("100"), additives_cost=0, overhead=0, screw_percent=D(0))
        self.assertFalse([x for x in prechecks.item(self.owner, self.plain, before, even) if x.code == "below_cost"])

    def test_group_and_dish_names(self):
        g = ItemGroup.objects.exclude(code="cold").first()
        self.assertTrue(prechecks.group(ItemGroup(name=g.name + " ", code="x-1")))
        self.assertEqual(prechecks.group(ItemGroup(name="چیز کاملا تازه", code="x-2")), [])

    def test_factor_form(self):
        Item.objects.filter(pk=self.plain.pk).update(skewers_per_kg=D(8))
        self.login(self.owner)
        url = reverse("warehouse:dishes")
        r = self.client.post(url, {"action": "factors", f"f-{self.plain.pk}": "9"})
        self.assertEqual((r.status_code, window(r)), (302, []))
        said, r = ask_then_confirm(self.client, url, {"action": "factors", f"f-{self.plain.pk}": "90"})
        self.assertEqual(len(said), 1)
        self.assertEqual(Item.objects.get(pk=self.plain.pk).skewers_per_kg, 90)


@override_settings(PREWARN_ENABLED=True)
class EntryTests(Base):
    def buy_post(self, price="1000", qty="50", token="p-1", day=None):
        return {"form": "goods", "action": "save", "purchase_date": jalali.format_input(day or self.today),
                "account": str(self.acc.pk), "external_ref": "", "client_token": token, "g_item": [str(self.plain.pk)],
                "g_name": [""], "g_qty": [qty], "g_price": [price], "g_second": [""], "g_rfull": [""], "g_rpart": [""],
                "g_srfull": [""], "g_srpart": [""], "g_packs": [""], "g_loose": [""], "g_content": [""]}

    def test_purchase_price_25_percent_same_document_and_double_tap(self):
        from .services import set_pilot_open
        set_pilot_open(req(self.owner), True)
        self.purchase(self.d[3], "50")
        self.login(self.cm)
        url = reverse("office:purchases")
        r = self.client.post(url, self.buy_post(price="1250"))                           # exactly 25 %: nothing
        self.assertEqual((r.status_code, window(r)), (302, []), r.content.decode()[:200])
        said, r = ask_then_confirm(self.client, url, self.buy_post(price="1600", token="p-2"))
        self.assertTrue(any("بیش از ۲۵٪" in x for x in said), said)
        self.assertNotIn("بیش از ۲۵٪", " ".join(str(m) for m in r.wsgi_request._messages))         # not a second time
        n = CounterpartyEntry.objects.count()
        r = self.client.post(url, self.buy_post(price="1600", token="p-2"))              # tapped again
        self.assertEqual((r.status_code, window(r), CounterpartyEntry.objects.count()), (302, [], n))
        said = window(self.client.post(url, self.buy_post(price="1600", token="p-3")))    # the same document again
        self.assertTrue(any("قبلاً فاکتور" in x for x in said), said)
        self.assertEqual(CounterpartyEntry.objects.count(), n)

    def test_sale_packs_as_units_and_central_stock(self):
        self.cnt(self.d[11], 100)
        for k in range(LIMITS["min_history"]):
            self.sell(self.d[k + 3], 1)
        self.login(self.cm)
        url = "/central-office/fatemi/"
        data = {"form": "items", "invoice_date": jalali.format_input(self.today), "item": [str(self.plain.pk)], "partial": [""]}
        r = self.client.post(url, {**data, "packs": ["7"]})
        self.assertEqual((r.status_code, window(r)), (302, []), r.content.decode()[:300])
        said, r = ask_then_confirm(self.client, url, {**data, "packs": ["90"]})
        self.assertTrue(any("خیلی بیشتر از همیشه" in x for x in said), said)
        self.assertTrue(any("منفی می‌شود" in x for x in said), said)

    def test_count_far_from_the_stock_never_tells_it_to_staff(self):
        self.cnt(self.d[3], 10)                                                           # 100 kg
        url = f"/warehouse/{self.kitchen.code}/count/?g=cold"
        field = {"day": jalali.format_input(self.today), f"p-{self.plain.pk}-0": "", f"s-{self.plain.pk}-0": "10.000"}
        self.login(self.cm)
        for full, warned in (("9", False), ("6", False), ("5", True), ("0", True), ("14", False), ("15", True)):
            StockCount.objects.filter(day=self.today).delete()
            r = self.client.post(url, {**field, f"p-{self.plain.pk}-0": full, f"q-{self.plain.pk}": "0"})
            self.assertEqual(bool(window(r)), warned, (full, window(r), r.status_code))
            for x in window(r):
                self.assertNotIn("۱۰۰", x)                                                # an honest count
        StockCount.objects.filter(day=self.today).delete()
        self.login(self.owner)
        r = self.client.post(url, {**field, f"p-{self.plain.pk}-0": "2", f"q-{self.plain.pk}": "0"})
        self.assertTrue(any("۱۰۰" in x for x in window(r)), window(r))

    def test_the_branch_never_reads_the_central_stock_in_the_history(self):
        from apps.central.models import CentralInvoice
        self.cnt(self.d[3], 1)                                                              # central: 10 kg
        self.login(self.cm)
        said, r = ask_then_confirm(self.client, "/central-office/fatemi/", {
            "form": "items", "invoice_date": jalali.format_input(self.today), "item": [str(self.plain.pk)], "packs": ["3"], "partial": [""]})
        self.assertTrue(any("موجودی ۱۰" in x for x in said), said)
        inv = CentralInvoice.objects.get()
        self.login(self.mf)
        page = self.client.get(f"/branch/fatemi/central/invoices/{inv.pk}/")
        self.assertContains(page, "ثبت با وجود هشدار")
        self.assertNotContains(page, "موجودی ۱۰")

    def test_additive_and_recipe_texts_stay_out_of_the_log(self):
        a = self.additive(name="افزودنی ۷۷")
        self.login(self.owner)
        ask_then_confirm(self.client, reverse("warehouse:item", args=[a.pk]), {
            "name": a.name, "buy_unit": a.buy_unit, "is_active": "on", "effective_date": jalali.format_input(self.today), "purchase_price": "9000"})
        for log in AuditLog.objects.filter(action=ACCEPTED):
            self.assertNotIn("۷۷", log.summary + str(log.after))
            self.assertNotIn("9,000", str(log.after))
        self.assertTrue(AuditLog.objects.filter(action=ACCEPTED).exists())

    def test_waste_more_than_the_stock_and_double_tap(self):
        self.bcnt(self.d[3], 2)                                                           # 20 kg
        self.login(self.mf)
        url = "/warehouse/fatemi/waste/?g=cold"
        data = {"item": str(self.plain.pk), "day": jalali.format_input(self.today), "reason": "خراب شد"}
        r = self.client.post(url, {**data, "qty": "20", "client_token": "w-1"})
        self.assertEqual((r.status_code, window(r)), (302, []), r.content.decode()[:200])
        said, r = ask_then_confirm(self.client, url, {**data, "qty": "0.5", "client_token": "w-2"})
        self.assertTrue(any("منفی می‌شود" in x for x in said), said)
        r = self.client.post(url, {**data, "qty": "0.5", "client_token": "w-2"})
        self.assertEqual((r.status_code, StockWaste.objects.count()), (302, 2))

    def test_back_waste(self):
        for k in range(LIMITS["min_history"]):
            BackWaste.objects.create(location=self.f, day=self.d[k + 1], kg=D(2), created_by=self.mf)
        mk = lambda kg, day=None: BackWaste.objects.create(location=self.f, day=day or self.today, kg=D(kg), created_by=self.mf)  # noqa: E731
        self.assertEqual(prechecks.back_waste(mk("15.9")), [])
        self.assertEqual([w.code for w in prechecks.back_waste(mk(16))], ["qty_far"])
        self.assertEqual([w.code for w in prechecks.back_waste(mk(2, self.d[1]))], ["duplicate"])

    def test_stock_named_only_to_who_may_open_the_stock_page(self):
        self.cnt(self.d[3], 1)                                                             # central: 10 kg
        for user, sees in ((self.owner, True), (self.cm, True), (self.mf, False)):
            w = prechecks.leaves_stock(user, self.kitchen, self.plain, self.today, D(11), "خروج", counted=False)
            self.assertEqual(len(w), 1)
            self.assertEqual("موجودی ۱۰" in w[0].text, sees, (user, w[0].text))
        self.assertEqual(prechecks.leaves_stock(self.owner, self.kitchen, self.plain, self.today, D(10), "خ", counted=False), [])
        parts.set_place_on(req(self.owner), self.f, False)
        self.assertEqual(prechecks.leaves_stock(self.owner, self.f, self.plain, self.today, D(11), "خ", counted=False), [])

    def test_money_is_the_same_with_and_without_a_warning(self):
        self.purchase(self.d[3], "50")
        self.login(self.owner)
        base = self.money()
        said, r = ask_then_confirm(self.client, reverse("office:purchases"), self.buy_post(price="5000"))
        self.assertEqual(self.money()[0], base[0] + 50 * 5000)
        self.assertEqual(self.money()[1:], base[1:])
        self.assertEqual(stock.load(self.kitchen, [self.plain])[self.plain.pk].state(self.today).total, None)
