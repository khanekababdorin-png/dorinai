"""T-095 (owner) part B — «آنالیز غذاها» and «کوبیده» made easy. Owner only; koobideh confidential and empty; dish
inside dish (several levels, loops refused, the inner dish's change reaches every dish that contains it); shown name,
hide, add by hand; starting values only where untouched. Every name and amount of koobideh here is invented."""
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied

from apps.branch.services import BusinessError
from apps.core.models import AuditLog

from . import dishes
from .dishes import RowIn as R3
from .models import Item
from .models_dishes import Dish, DishVersion, KoobidehSize, KoobidehVersion
from .tests_t093a import req
from .tests_t094 import Base


class StartingValuesTests(Base):
    def test_starting_values_from_the_start(self):
        self.assertEqual(Item.objects.get(key="breast-marinated").skewers_per_kg, D("2.9"))
        self.assertEqual(Item.objects.get(key="thigh-boneless").skewers_per_kg, D("2.9"))
        book = dishes.Book()
        early = self.d[11]
        self.assertEqual(book.on("200", early).items, {self.plain.pk: D("0.031")})
        stew = Item.objects.get(key="stew-meat")
        self.assertEqual(book.on("24", early).items, {stew.pk: D("0.09")})
        self.assertEqual(book.on("27", early).items, {stew.pk: D("0.18")})
        self.assertEqual(book.on("125", early).items, {self.chicken.pk: D(1)})
        self.assertEqual(DishVersion.objects.filter(dish__code="200", superseded_at__isnull=True).count(), 1)
        self.assertFalse(KoobidehVersion.objects.exists())          # koobideh never filled by code

    def test_migration_never_overwrites_a_typed_value(self):
        from importlib import import_module
        from django.apps import apps as live
        mig = import_module("apps.warehouse.migrations.0010_t095_dishes")
        it = Item.objects.get(key="breast-marinated")
        dishes.save_factor(req(self.owner), it, D("3"))              # the owner typed 3 (logged)
        dishes.save_factor(req(self.owner), it, D("3.1"))
        dishes.save_factor(req(self.owner), it, D("3"))
        dishes.save_dish(req(self.owner), "24", rows=[R3(item=self.plain, unit="gram", qty=D(5))], mode="all")
        from types import SimpleNamespace
        from django.db import connection
        editor = SimpleNamespace(connection=connection)              # the migration reads only .connection.vendor
        mig.starting_values(live, editor)                            # run again: nothing typed changes
        self.assertEqual(Item.objects.get(pk=it.pk).skewers_per_kg, D("3"))
        self.assertEqual(dishes.Book().on("24", self.today).items, {self.plain.pk: D("0.005")})


class DishInDishTests(Base):
    def setUp(self):
        super().setUp()
        o = req(self.owner)
        dishes.save_dish(o, "9100", rows=[R3(item=self.plain, unit="gram", qty=D(100))])
        self.inner = Dish.objects.get(code="9100")
        dishes.save_dish(o, "9101", rows=[R3(sub=self.inner, unit="portion", qty=D("0.5")),
                                          R3(item=self.chicken, unit="piece", qty=D(1))])
        self.mid = Dish.objects.get(code="9101")
        dishes.save_dish(o, "9102", rows=[R3(sub=self.mid, unit="portion", qty=D(2))])

    def test_levels_and_fraction(self):
        b = dishes.Book()
        self.assertEqual(b.on("9101", self.today).items, {self.plain.pk: D("0.05"), self.chicken.pk: D(1)})
        self.assertEqual(b.on("9102", self.today).items, {self.plain.pk: D("0.1"), self.chicken.pk: D(2)})

    def test_changing_the_inner_dish_changes_every_outer(self):
        dishes.save_dish(req(self.owner), "9100", rows=[R3(item=self.plain, unit="gram", qty=D(300))], mode="all")
        self.assertEqual(dishes.Book().on("9102", self.today).items[self.plain.pk], D("0.3"))

    def test_loops_refused(self):
        with self.assertRaises(BusinessError):
            dishes.save_dish(req(self.owner), "9100", rows=[R3(sub=Dish.objects.get(code="9102"), qty=D(1))],
                             mode="all")
        with self.assertRaises(BusinessError):
            dishes.save_dish(req(self.owner), "9101", rows=[R3(sub=self.mid, qty=D(1))], mode="all")

    def test_inner_without_analysis_is_incomplete_not_zero(self):
        empty = Dish.objects.create(code="9199")
        dishes.save_dish(req(self.owner), "9103", rows=[R3(sub=empty, qty=D(1))])
        u = dishes.Book().on("9103", self.today)
        self.assertEqual(u.status, dishes.PARTIAL)
        self.assertTrue(u.sub_missing)

    def test_present_data_unchanged(self):
        b = dishes.Book()
        self.assertEqual(b.on("1", self.today).items, {self.loin.pk: D(1) / D("4.4")})
        self.assertEqual(b.on("6", self.today).items, {self.chicken.pk: D(1)})
        self.assertEqual(b.on("211", self.today).status, dishes.NO_STOCK)

    def test_page_posts_a_dish_row(self):
        self.login(self.owner)
        r = self.client.post("/warehouse/dishes/9104/", {"no_stock": "0", "mode": "all",
                                                         "r-0-what": f"d{self.inner.pk}", "r-0-unit": "", "r-0-qty": "۳",
                                                         "r-5-what": f"i{self.chicken.pk}", "r-5-qty": "1"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(dishes.Book().on("9104", self.today).items,
                         {self.plain.pk: D("0.3"), self.chicken.pk: D(1)})     # rows with a gap (a removed row) read


class ListAndNameTests(Base):
    def test_koobideh_only_gaps_are_one_line(self):
        self.login(self.owner)
        page = self.client.get("/warehouse/dishes/").content.decode()
        self.assertIn("کوبیده هنوز پر نشده", page)
        self.assertNotIn('href="/warehouse/dishes/5/"', page)                 # koobideh-only: folded into the line
        page = self.client.get("/warehouse/dishes/?q=5").content.decode()      # search shows it again
        self.assertIn('href="/warehouse/dishes/5/"', page)

    def test_filters(self):
        self.login(self.owner)
        page = self.client.get("/warehouse/dishes/?f=none").content.decode()
        self.assertIn('href="/warehouse/dishes/211/"', page)
        self.assertNotIn('href="/warehouse/dishes/1/"', page)
        page = self.client.get("/warehouse/dishes/?f=done").content.decode()
        self.assertIn('href="/warehouse/dishes/1/"', page)

    def test_number_name_shown_name_and_hide(self):
        self.assertEqual(dishes.shown_name("30"), "کد ۳۰، بدون نام")
        self.login(self.owner)
        self.client.post("/warehouse/dishes/30/", {"action": "name", "shown_name": "کوبیدهٔ ساختگی"})
        self.assertEqual(Dish.objects.get(code="30").shown_name, "کوبیدهٔ ساختگی")
        self.client.post("/warehouse/dishes/30/", {"action": "hide"})
        page = self.client.get("/warehouse/dishes/?q=30").content.decode()
        self.assertIn("دیگر فروخته نمی‌شود", page)
        self.assertTrue(DishVersion.objects.filter(dish__code="30").exists())   # records stay
        self.assertTrue(AuditLog.objects.filter(action="warehouse.dish.info").exists())

    def test_add_by_hand(self):
        self.login(self.owner)
        r = self.client.post("/warehouse/dishes/", {"action": "new", "code": "8800", "name": "غذای ساختگی"})
        self.assertEqual(r.status_code, 302)
        d = Dish.objects.get(code="8800")
        self.assertTrue(d.by_hand)
        self.assertIsNone(dishes.Book().on("8800", self.today))               # «بدون آنالیز» until filled
        r = self.client.post("/warehouse/dishes/", {"action": "new", "code": "8800", "name": "دوباره"})
        self.assertEqual(Dish.objects.filter(code="8800").count(), 1)

    def test_factors_compact_used_first(self):
        self.login(self.owner)
        page = self.client.get("/warehouse/dishes/").content.decode()
        self.assertIn("بقیهٔ کالاها", page)
        self.assertIn(f'id="f-{self.loin.pk}"', page.split("بقیهٔ کالاها")[0])

    def test_only_owner_new_actions(self):
        for u in (self.cm, self.partner, self.acct, self.mf):
            self.login(u)
            self.assertIn(self.client.post("/warehouse/dishes/", {"action": "new", "code": "1", "name": "x"}).status_code,
                          (403, 404))
            with self.assertRaises(PermissionDenied):
                dishes.set_dish_info(req(u), "1", hidden=True)


class KoobOnePageTests(Base):
    def test_all_sizes_one_save_grams_default_and_confidential(self):
        secret = Item.objects.create(key="t-secret-b", name="کالای ساختگی ب", unit="kg", group_id="cold")
        s110 = KoobidehSize.objects.get(code="k110")
        s150 = KoobidehSize.objects.get(code="k150")
        self.login(self.owner)
        page = self.client.get("/warehouse/dishes/koobideh/").content.decode()
        self.assertEqual(page.split("wh-koobform", 1)[1].split("</form>", 1)[0].count('type="submit"'), 1)                      # one save for every size
        r = self.client.post("/warehouse/dishes/koobideh/", {
            "mode": "all", f"s{s110.pk}-r-0-what": f"i{secret.pk}", f"s{s110.pk}-r-0-unit": "gram",
            f"s{s110.pk}-r-0-qty": "41", f"s{s150.pk}-r-0-what": f"i{secret.pk}", f"s{s150.pk}-r-0-qty": "52"})
        self.assertEqual(r.status_code, 302)
        b = dishes.Book()
        self.assertEqual(b.on("5", self.today).items, {secret.pk: D("0.041")})
        self.assertEqual(b.on("30", self.today).items, {secret.pk: D("0.052")})   # no unit sent: grams
        for log in AuditLog.objects.filter(action="warehouse.koob"):
            text = f"{log.summary} {log.before} {log.after}"
            self.assertNotIn("41", text)
            self.assertNotIn("52", text)
            self.assertNotIn("ساختگی", text)
        self.assertEqual(KoobidehVersion.objects.filter(size__code="k180").count(), 0)   # left empty
