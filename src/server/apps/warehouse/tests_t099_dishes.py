"""T-099 (owner) part B — «آنالیز غذاها» made simple: one choice + an amount, the unit follows the choice («گرم» /
«عدد»), «سیخ» gone (same stock result), koobideh 110 / 150 / 180 = the dishes 5 / 30 / 4 (rows owner only, log «تغییر
کرد»), a dish never contains itself. Every item, name and amount here is INVENTED (no recipe, no koobideh content)."""
from decimal import Decimal as D
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps as live_apps
from django.db import connection
from django.test import override_settings

from apps.branch.services import BusinessError
from apps.core.models import AuditLog

from . import dishes
from .dish_views import _options
from .dishes import RowIn as R
from .models import Item, ItemGroup
from .models_dishes import Dish, DishRow, DishVersion, KoobidehSize
from .tests_t093a import req
from .tests_t094 import Base

MIG = import_module("apps.warehouse.migrations.0014_t099_dish_convert")


class MixTests(Base):
    """The owner's acceptance test: mix = 1 koobideh 110 + chicken in grams + 100 g rice + 1 container."""

    def setUp(self):
        super().setUp()
        dry = ItemGroup.objects.create(code="t-dry", name="خشک ساختگی", sort_order=50)
        box = ItemGroup.objects.create(code="t-box", name="ظرف ساختگی", sort_order=51)
        self.meat = Item.objects.create(key="t-meat", name="گوشت ساختگی", unit="kg", group_id="cold")
        self.spice = Item.objects.create(key="t-spice", name="ادویهٔ ساختگی", unit="kg", group=dry)
        self.rice = Item.objects.create(key="t-rice", name="برنج ساختگی", unit="kg", group=dry)
        self.cont = Item.objects.create(key="t-cont", name="ظرف ساختگی", unit="piece", group=box)
        o = req(self.owner)
        dishes.save_dish(o, "5", rows=[R(item=self.meat, unit="gram", qty=D("70")),
                                       R(item=self.spice, unit="gram", qty=D("3"))], mode="all")
        self.k110 = Dish.objects.get(code="5")
        dishes.save_dish(o, "9501", rows=[R(sub=self.k110, unit="portion", qty=D(1)),
                                          R(item=self.breast, unit="gram", qty=D("150")),
                                          R(item=self.rice, unit="gram", qty=D("100")),
                                          R(item=self.cont, unit="piece", qty=D(1))], mode="all")

    def test_mix_lowers_every_item_also_inside_the_koobideh(self):
        u = dishes.Book().on("9501", self.today)
        self.assertEqual(u.status, dishes.DONE)
        self.assertEqual(u.items, {self.meat.pk: D("0.07"), self.spice.pk: D("0.003"), self.breast.pk: D("0.15"),
                                   self.rice.pk: D("0.1"), self.cont.pk: D(1)})

    def test_changing_the_koobideh_changes_the_mix_by_itself(self):
        dishes.save_dish(req(self.owner), "5", rows=[R(item=self.meat, unit="gram", qty=D("80"))], mode="all")
        u = dishes.Book().on("9501", self.today)
        self.assertEqual(u.items[self.meat.pk], D("0.08"))
        self.assertNotIn(self.spice.pk, u.items)

    def test_a_dish_never_contains_itself(self):
        o = req(self.owner)
        with self.assertRaises(BusinessError):           # directly
            dishes.save_dish(o, "9501", rows=[R(sub=Dish.objects.get(code="9501"), unit="portion", qty=D(1))])
        with self.assertRaises(BusinessError):           # through the koobideh dish
            dishes.save_dish(o, "5", rows=[R(sub=Dish.objects.get(code="9501"), unit="portion", qty=D(1))])
        self.login(self.owner)                           # by the page, by code
        r = self.client.post("/warehouse/dishes/9501/", {"no_stock": "0", "mode": "all", "r-0-what": "c9501",
                                                          "r-0-unit": "portion", "r-0-qty": "1"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(DishVersion.objects.filter(dish__code="9501", superseded_at__isnull=True).count(), 1)
        values = {o["v"] for o in _options(exclude_code="5")}
        self.assertNotIn("c5", values)                   # not itself
        self.assertNotIn("c9501", values)                # not a dish that contains it

    def test_the_list_holds_every_active_item_and_every_dish(self):
        off = Item.objects.create(key="t-off", name="کالای خاموش ساختگی", unit="kg", group_id="cold", is_active=False)
        opts = {o["v"]: o for o in _options(exclude_code="9501")}
        for it in Item.objects.filter(is_active=True):
            self.assertIn(f"i{it.pk}", opts)
        self.assertNotIn(f"i{off.pk}", opts)
        self.assertEqual(opts[f"i{self.rice.pk}"]["w"], "گرم")
        self.assertEqual(opts[f"i{self.cont.pk}"]["w"], "عدد")
        self.assertIn("c4", opts)                        # a dish without analysis (koobideh 180, empty)
        self.assertEqual(opts["c4"]["w"], "عدد")
        self.assertFalse(any(o["v"].startswith("k") for o in opts.values()))   # no «سیخ کوبیده» entries


class PageRulesTests(Base):
    def post(self, code, **rows):
        self.login(self.owner)
        data = {"no_stock": "0", "mode": "all"}
        data.update(rows)
        return self.client.post(f"/warehouse/dishes/{code}/", data)

    @override_settings(PREWARN_ENABLED=True)
    def test_an_implausible_amount_asks_first(self):
        r = self.post("9601", **{"r-0-what": f"i{self.loin.pk}", "r-0-unit": "gram", "r-0-qty": "1"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("مقدار درست است؟", r.content.decode())                 # T-107d: the shared window
        self.assertFalse(Dish.objects.filter(code="9601", versions__isnull=False).exists())
        r = self.post("9601", **{"r-0-what": f"i{self.loin.pk}", "r-0-unit": "gram", "r-0-qty": "1",
                                 "warn_ok": r.prewarn_gate.token})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(dishes.Book().on("9601", self.today).items, {self.loin.pk: D("0.001")})

    def test_an_amount_typed_for_another_unit_is_refused(self):
        r = self.post("9602", **{"r-0-what": f"i{self.loin.pk}", "r-0-unit": "piece", "r-0-qty": "200"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("واحد عوض شد", r.content.decode())
        self.assertIsNone(dishes.Book().on("9602", self.today))

    def test_a_sales_file_dish_without_a_row_is_made_on_save(self):
        from unittest import mock
        with mock.patch.object(dishes, "file_codes", return_value={"9777": "غذای ساختگی فایل"}), \
                mock.patch("apps.warehouse.dish_views.svc.file_codes", return_value={"9777": "غذای ساختگی فایل"}):
            r = self.post("9603", **{"r-0-what": "c9777", "r-0-unit": "portion", "r-0-qty": "1",
                                     "r-1-what": f"i{self.chicken.pk}", "r-1-unit": "piece", "r-1-qty": "1"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Dish.objects.filter(code="9777").exists())
        u = dishes.Book().on("9603", self.today)
        self.assertTrue(u.sub_missing)                   # the inner dish has no analysis yet: «ناقص», never zero

    def test_the_editor_shows_units_beside_the_number_and_no_skewer(self):
        self.login(self.owner)
        page = self.client.get("/warehouse/dishes/1/").content.decode()
        self.assertIn('data-unit-word>گرم</span>', page)
        self.assertNotIn("سیخ کوبیده", page)
        self.assertNotIn("گرم آماده", page)


class ConversionTests(Base):
    """The data migration: skewers → grams with the same stock, koobideh rows → the koobideh dish, nothing lost."""

    def old_dish(self, code, rows, by=None):
        d = Dish.objects.create(code=code)
        v = DishVersion.objects.create(dish=d, created_by=by)
        for n, (item, koob, unit, qty) in enumerate(rows):
            DishRow.objects.create(version=v, item=item, koob=koob, unit=unit, qty=qty, sort_order=n)
        return v

    def run_mig(self):
        MIG.convert(live_apps, SimpleNamespace(connection=connection))

    def test_skewers_become_grams_with_the_same_stock(self):
        k110 = KoobidehSize.objects.get(code="k110")
        plain = Item.objects.create(key="t-nofactor", name="بدون ضریب ساختگی", unit="kg", group_id="cold")
        self.breast.skewers_per_kg = D("2.9")
        self.breast.save()
        self.old_dish("9701", [(self.breast, None, "skewer", D(1))])
        self.old_dish("9702", [(plain, None, "skewer", D(2))])
        self.old_dish("9703", [(self.loin, None, "skewer", D(1)), (None, k110, "skewer", D(2))])
        edited = self.old_dish("9704", [(None, k110, "skewer", D(1))], by=self.owner)
        self.run_mig()
        r1 = DishRow.objects.get(version__dish__code="9701")
        self.assertEqual((r1.unit, r1.qty, r1.was_skewers), ("gram", D("344.828"), D(1)))   # the owner's example
        r2 = DishRow.objects.get(version__dish__code="9702")
        self.assertEqual((r2.unit, r2.qty, r2.was_skewers), ("gram", None, D(2)))           # no factor: empty, kept
        rows3 = list(DishRow.objects.filter(version__dish__code="9703").order_by("sort_order"))
        self.assertEqual(len(rows3), 2)                                                    # replaced, never beside
        self.assertEqual((rows3[1].sub.code, rows3[1].qty, rows3[1].koob_id), ("5", D(2), None))
        r4 = DishRow.objects.get(version=edited)
        self.assertEqual(r4.koob_id, k110.pk)                                              # the owner's own dish: left
        self.run_mig()                                                                     # a second run changes nothing
        self.assertEqual(DishRow.objects.get(version__dish__code="9701").qty, D("344.828"))

    def test_every_converted_row_keeps_its_stock_within_a_gram(self):
        for r in DishRow.objects.filter(version__superseded_at__isnull=True, was_skewers__isnull=False,
                                        qty__isnull=False).select_related("item"):
            old_kg = r.was_skewers / r.item.skewers_per_kg
            self.assertLess(abs(r.qty / 1000 - old_kg), D("0.001"), r.version.dish.code)

    def test_koobideh_dishes_and_their_log(self):
        for code in ("5", "30", "4"):
            self.assertTrue(Dish.objects.get(code=code).secret)
        for log in AuditLog.objects.filter(action="warehouse.dish", after__code__in=("5", "30", "4")):
            self.assertNotIn("rows", log.after)
            self.assertIsNone(log.before)
