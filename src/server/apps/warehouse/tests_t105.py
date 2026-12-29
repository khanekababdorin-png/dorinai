"""T-105 (owner, D-122) part B: the owner's dry goods / disposables / drinks list, buying packages whose content may
change per purchase line, price per item unit, liter items in dish analysis, unit lock, quick-fill list, charcoal.
INVENTED prices only."""
import datetime
import importlib
from decimal import Decimal

from django.apps import apps as django_apps
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.models import CharcoalUsage
from apps.branch.services import BusinessError
from apps.branch.tests import PW
from apps.core.models import Location
from apps.parties import services as parties
from apps.parties.models import CounterpartyEntry
from . import dishes, pricing, purchases as wp, services, stock
from .models import Item, ItemGroup, PurchaseLine
from .models_dishes import Unit3
from .tests_t093a import Base, req

MIG = importlib.import_module("apps.warehouse.migrations.0016_t105_load_items")


def load():
    MIG.load(django_apps, None)


class LoadTests(Base):
    def test_every_item_once_in_its_group_with_unit_and_package(self):
        load()
        n = len(MIG.ITEMS)
        self.assertEqual(Item.objects.filter(name__in=[i[1] for i in MIG.ITEMS]).count(), n)
        for code, name, unit, pack, content, todo, grams in MIG.ITEMS:
            it = Item.objects.get(name=name)
            self.assertEqual((it.group.code, it.unit, it.buy_unit, it.pack_name), (code, unit, unit, pack), name)
            self.assertEqual(it.pack_content, None if content is None else Decimal(content), name)
            self.assertEqual(bool(it.todo), bool(todo), name)
            self.assertFalse(it.versions.exists(), name)                     # no price, never a guess
        self.assertEqual(Item.objects.get(name="روغن مایع").grams_per_unit, Decimal(920))
        self.assertEqual(Item.objects.get(name="رب").pack_content, Decimal(9))
        self.assertEqual(Item.objects.get(name="پک VIP").pack_content, None)
        self.assertFalse(PurchaseLine.objects.exists() or CounterpartyEntry.objects.filter(goods__isnull=False).exists())

    def test_twice_and_other_spellings_add_and_overwrite_nothing(self):
        g = ItemGroup.objects.create(code="my-rice", name="برنج")                # the owner's own group
        own = services.save_item(req(self.owner), None, name="ظرف 105", unit=Item.Unit.PIECE, group=g.code,
                                 buy_unit=Item.Unit.PIECE)
        services.save_package(req(self.owner), own, pack_name="باکس", pack_content=Decimal(600), grams_per_unit=None)
        oil = services.save_item(req(self.owner), None, name="روغن  مايع", unit=Item.Unit.KG, group=g.code)
        load()
        load()
        self.assertEqual(Item.objects.filter(name__in=[i[1] for i in MIG.ITEMS]).count() + 2, len(MIG.ITEMS))
        own.refresh_from_db(), oil.refresh_from_db()
        self.assertEqual((own.pack_name, own.pack_content, own.group_id), ("باکس", Decimal(600), "my-rice"))
        self.assertEqual((oil.unit, oil.group_id, oil.grams_per_unit), (Item.Unit.KG, "my-rice", None))
        self.assertEqual(Item.objects.get(name="برنج").group_id, "my-rice")       # «برنج» kept in its own group
        self.assertEqual(ItemGroup.objects.filter(name="برنج").count(), 1)


class PackageTests(Base):
    def setUp(self):
        super().setUp()
        load()
        self.cup = Item.objects.get(name="ظرف ۱۰۵")                           # کارتون 500
        self.yog = Item.objects.get(name="ماست همزده پرچرب")                  # سطل 2 kg

    def row(self, item, packs=None, content=None, loose=None, price=None, qty=None):
        return wp.RowInput(item_id=item.pk, packs=packs, content=None if content is None else Decimal(content),
                           loose=None if loose is None else Decimal(loose), price=price, qty=qty)

    def test_500_then_1000_per_carton_one_stock_and_the_unit_price(self):
        a = self.buy([self.row(self.cup, packs=2, content=500, price=1_000_000)], day=self.yday)
        b = self.buy([self.row(self.cup, packs=1, content=1000, price=2_100_000)])   # +5 % per piece: no lock
        la, lb = (p.current_lines()[0] for p in (a, b))
        self.assertEqual((la.qty, la.amount, la.pack_content, la.packs), (Decimal(1000), 2_000_000, Decimal(500), 2))
        self.assertEqual((lb.qty, lb.amount, lb.pack_content), (Decimal(1000), 2_100_000, Decimal(1000)))
        self.assertEqual(pricing.latest_purchase_price(self.cup, self.today), 2100)        # per piece
        moves = [m for _i, m in stock._purchase_moves([self.cup.pk])]
        self.assertEqual(sorted((tuple(m.packs.items()), m.loose) for m in moves),
                         [(((Decimal(500), 2),), Decimal(0)), (((Decimal(1000), 1),), Decimal(0))])
        self.assertEqual(Item.objects.filter(name="ظرف ۱۰۵").count(), 1)            # one item, one stock

    def test_changed_content_on_one_line_changes_nothing_else_and_loose_units(self):
        self.buy([self.row(self.cup, packs=2, content=500, price=1_000_000)], day=self.yday)
        p = self.buy([self.row(self.cup, packs=1, content=750, loose=25, price=1_500_000)])
        line = p.current_lines()[0]
        self.assertEqual((line.qty, line.loose, line.amount), (Decimal(775), Decimal(25), 1_550_000))
        self.cup.refresh_from_db()
        self.assertEqual(self.cup.pack_content, Decimal(500))                      # the usual size is unchanged
        first = PurchaseLine.objects.filter(pack_content=500).get()
        self.assertEqual((first.qty, first.amount), (Decimal(1000), 2_000_000))     # the earlier line too

    def test_empty_size_never_blocks(self):
        glass = Item.objects.get(name="لیوان")                                      # کارتون ؟
        p = self.buy([self.row(glass, packs=3, content=None, qty=Decimal(1200), price=900)])
        line = p.current_lines()[0]
        self.assertEqual((line.qty, line.amount, line.pack_content), (Decimal(1200), 1_080_000, None))

    def test_purchase_total_equals_the_supplier_debt_exactly(self):
        p = self.buy([self.row(self.cup, packs=1, content=750, loose=1, price=1_000_000),     # 1/750 of a carton
                      self.row(self.yog, packs=3, content=2, price=333_333)])
        lines = list(p.current_lines())
        self.assertEqual(lines[0].amount, 1_001_333)                                # rounded once, half up
        self.assertEqual(p.entry.amount, sum(l.amount for l in lines))

    def test_yogurt_2_and_10_kg_buckets(self):
        self.buy([self.row(self.yog, packs=5, content=2, price=400_000)], day=self.yday)
        p = self.buy([self.row(self.yog, packs=1, content=10, price=2_000_000)])     # same price per kg
        self.assertFalse(p.current_lines()[0].lock_warned)
        self.assertEqual(pricing.latest_purchase_price(self.yog, self.today), 200_000)

    def test_price_lock_per_unit(self):
        self.buy([self.row(self.cup, packs=1, content=500, price=1_000_000)], day=self.yday)   # 2000 a piece
        with self.settings(PILOT_SOFT_RULES=False):
            services.set_pilot_open(req(self.owner), False)
            with self.assertRaises(wp.PriceLocked):                                  # 3000 a piece: +50 %
                self.buy([self.row(self.cup, packs=1, content=500, price=1_500_000)])
            p = self.buy([self.row(self.cup, packs=1, content=1000, price=2_000_000)])     # 2000 a piece: fine
            self.assertFalse(p.current_lines()[0].special_price)

    def test_editing_after_the_package_was_cleared_keeps_the_amount(self):
        """finance review: a saved package line stays one — never qty × package price in the supplier debt."""
        from apps.central.office_views import _goods_rows_from_purchase
        from .forms import parse_purchase_post
        from django.http import QueryDict
        p = self.buy([self.row(self.cup, packs=2, content=500, price=1_000_000)])
        services.save_package(req(self.owner), self.cup, pack_name="", pack_content=None, grams_per_unit=None)
        r = _goods_rows_from_purchase(p)[0]
        self.assertEqual(r["qty"], "")
        post = QueryDict(mutable=True)
        post["purchase_date"] = "1405/10/01"
        for k in ("item", "name", "qty", "price", "second", "rfull", "rpart", "srfull", "srpart", "packs", "content", "loose"):
            post.setlist(f"g_{k}", [r[k]])
        _d, _a, rows, _r, _m = parse_purchase_post(post, need_account=False)
        p2 = self.buy(rows, user=self.owner, purchase=p)
        self.assertEqual(p2.entry.amount, 2_000_000)
        self.assertEqual(p2.current_lines()[0].qty, Decimal(1000))

    def test_charcoal_of_a_deleted_cash_day_is_not_used(self):
        from apps.branch.models import CashClosing
        coal = Item.objects.get(name="زغال")
        loc = Location.objects.get(code="shahin")
        CharcoalUsage.objects.create(location=loc, business_date=self.yday, total_kg=Decimal(5), created_by=self.owner)
        CashClosing.objects.create(location=loc, business_date=self.yday, shift=3, is_void=True, created_by=self.owner)
        self.assertEqual(list(stock._charcoal_moves(loc, [coal.pk])), [])

    def test_edit_keeps_the_line_content(self):
        from apps.central.office_views import _goods_rows_from_purchase
        p = self.buy([self.row(self.cup, packs=1, content=750, price=1_500_000)])
        r = _goods_rows_from_purchase(p)[0]                                         # the edit form's prefill
        self.assertEqual((r["packs"], r["content"], r["price"]), ("1", "750", "1500000"))


class LiterAndUnitTests(Base):
    def setUp(self):
        super().setUp()
        load()
        self.oil = Item.objects.get(name="روغن مایع")
        self.soap = Item.objects.get(name="مایع ظرفشویی")

    def test_liter_item_in_dish_analysis_with_and_without_grams(self):
        self.assertEqual(dishes.unit_of(self.oil), Unit3.GRAM)
        self.assertEqual(dishes.amount_in_unit(self.oil, Unit3.GRAM, Decimal(92)), Decimal("0.1"))   # 920 g / liter
        self.assertIsNone(dishes.amount_in_unit(self.soap, Unit3.GRAM, Decimal(50)))      # not known, never a guess
        self.assertTrue(dishes.needs_grams(self.soap))
        v = dishes.save_dish(req(self.owner), "77", name="آزمون", rows=[dishes.RowIn(item=self.soap, qty=Decimal(50))])
        self.assertIn("نیاز به تکمیل", dishes.describe_rows(list(v.rows.all())))
        self.assertEqual(stock.amount_text(Decimal("2.5"), stock.unit_flag(self.oil)), "۲٫۵ لیتر")

    def test_unit_locked_after_the_first_record(self):
        sumac = Item.objects.get(name="سماق")
        services.save_item(req(self.owner), sumac, name=sumac.name, unit=Item.Unit.PIECE, group=sumac.group_id,
                           buy_unit=Item.Unit.PIECE)                                 # nothing yet: allowed
        sumac.refresh_from_db()
        self.assertEqual(sumac.unit, Item.Unit.PIECE)
        dishes.save_dish(req(self.owner), "78", name="آزمون", rows=[dishes.RowIn(item=sumac, unit=Unit3.PIECE, qty=Decimal(1))])
        with self.assertRaises(BusinessError):                                      # an analysis row locks it
            services.save_item(req(self.owner), sumac, name=sumac.name, unit=Item.Unit.KG, group=sumac.group_id,
                               buy_unit=Item.Unit.KG)

    def test_quick_fill_one_save_all_or_nothing(self):
        glass, sauce = Item.objects.get(name="لیوان"), Item.objects.get(name="سس مایونز")
        rows = [services.FillRow(item=glass, pack_name="کارتون", pack_content=Decimal(1000), price=800),
                services.FillRow(item=sauce, pack_name="سطل", pack_content=Decimal(-1))]
        with self.assertRaises(BusinessError):
            services.quick_fill(req(self.owner), rows)
        glass.refresh_from_db()
        self.assertIsNone(glass.pack_content)                                       # nothing saved
        rows[1] = services.FillRow(item=sauce, pack_name="سطل", pack_content=Decimal(8), done=True)
        self.assertEqual(services.quick_fill(req(self.owner), rows), 2)
        glass.refresh_from_db(), sauce.refresh_from_db()
        self.assertEqual((glass.pack_content, pricing.reference_price(glass, self.today)), (Decimal(1000), 800))
        self.assertEqual(sauce.todo, "")
        self.assertIn("قیمت ثبت نشده", services.needs(sauce))                      # price still empty

    def test_complete_page_owner_only_and_typed_values_stay(self):
        self.login(self.owner)
        page = self.client.get("/warehouse/items/complete/").content.decode()
        self.assertIn("ظرف ۱۰۵", page)
        self.assertIn("نیاز به تکمیل", self.client.get("/warehouse/items/").content.decode())
        cup = Item.objects.get(name="ظرف ۱۰۵")
        r = self.client.post("/warehouse/items/complete/", {"item": [cup.pk], f"unit-{cup.pk}": "piece",
                                                             f"pack-{cup.pk}": "کارتون", f"content-{cup.pk}": "-5",
                                                             f"price-{cup.pk}": "1234"})
        self.assertContains(r, "msg--error")
        self.assertContains(r, 'value="-5"')                                        # nothing typed is lost
        for u in (self.cm, self.partner, self.mgr["fatemi"], self.acct):
            self.login(u)
            self.assertIn(self.client.get("/warehouse/items/complete/").status_code, (403, 404))

    def test_managers_never_see_purchase_prices_in_the_catalog(self):
        cat = wp.form_catalog(self.today)
        cup = next(c for c in cat if c["name"] == "ظرف ۱۰۵")
        self.assertEqual((cup["pack"], cup["content"], cup["base"]), ("کارتون", "500", "عدد"))
        self.login(self.mgr["fatemi"])
        self.assertIn(self.client.get("/warehouse/items/").status_code, (403, 404))


class CharcoalTests(Base):
    def test_branch_charcoal_use_is_read_from_the_cash_report(self):
        load()
        coal = Item.objects.get(name="زغال")
        loc = Location.objects.get(code="shahin")
        CharcoalUsage.objects.create(location=loc, business_date=self.yday, lunch_kg=Decimal(3), dinner_kg=Decimal(4),
                                     created_by=self.owner)
        CharcoalUsage.objects.create(location=loc, business_date=self.today, total_kg=Decimal(9), created_by=self.owner)
        moves = [m for _i, m in stock._charcoal_moves(loc, [coal.pk])]
        self.assertEqual(sorted((m.day, m.loose, m.sign) for m in moves),
                         [(self.yday, Decimal(7), -1), (self.today, Decimal(9), -1)])
        self.assertEqual(CharcoalUsage.objects.count(), 2)                          # no second record
        self.assertEqual(list(stock._charcoal_moves(loc, [Item.objects.get(name="سماق").pk])), [])
