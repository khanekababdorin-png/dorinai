"""T-095 (owner) part C — warehouse groups in the analysis: a dish uses items of every group; additives get stock and
count at central and the branches with their own count rhythm; central processing does not deduct additives; an item
without a first count is never deducted and never negative. Invented names and amounts only."""
from decimal import Decimal as D

from apps.core.models import AuditLog

from . import dishes, groups, stock
from .dishes import RowIn as R3
from .models import Item, ItemGroup
from .tests_t093a import R, req
from .tests_t094 import SalesBase


class AdditiveStockTests(SalesBase):
    def setUp(self):
        super().setUp()
        self.add = self.additive("افزودنی ساختگی", 200)

    def test_additives_are_stock_groups_not_sale_groups(self):
        codes = [g.code for g in groups.stock_groups()]
        self.assertIn(ItemGroup.ADDITIVE, codes)
        self.assertNotIn(ItemGroup.ADDITIVE, [g.code for g in groups.goods_groups()])
        self.assertIn(self.add, list(stock.stock_items(ItemGroup.ADDITIVE)))

    def test_central_purchase_adds_after_the_first_count(self):
        self.assertIsNone(self.total(item=self.add))                         # no first count: nothing, never negative
        self.cnt(self.d[5], 0, "4", item=self.add)
        self.buy([R(item_id=self.add.pk, qty=D("3"), price=200)], day=self.d[3])
        self.assertEqual(self.total(item=self.add), D("7"))

    def test_central_processing_does_not_deduct_additives(self):
        self.cnt(self.d[5], 0, "4", item=self.add)
        self.version(self.breast, rows=[(self.add, D("2"))])
        self.purchase(self.d[3], "100", item=self.breast)
        self.assertEqual(self.total(item=self.add), D("4"))

    def test_dish_with_an_additive_deducts_at_the_branch_after_its_first_count(self):
        dishes.save_dish(req(self.owner), "9300", rows=[R3(item=self.add, unit="gram", qty=D(50))])
        self.night(self.d[6], ("9300", 2, 1000))                              # before any count: nothing
        self.assertIsNone(self.btotal(item=self.add))
        self.bcnt(self.d[5], 0, "1", item=self.add)
        self.night(self.d[4], ("9300", 4, 1000))
        self.assertEqual(self.btotal(item=self.add), D("0.8"))

    def test_staff_count_additives_and_owner_sets_their_rhythm(self):
        self.login(self.mf)
        page = self.client.get("/warehouse/fatemi/count/?g=additive").content.decode()
        self.assertIn("افزودنی ساختگی", page)
        self.login(self.owner)
        g = ItemGroup.objects.get(code=ItemGroup.ADDITIVE)
        groups.save_group(req(self.owner), g, name=g.name, count_rhythm=ItemGroup.Rhythm.MONTH_END)
        g.refresh_from_db()
        self.assertEqual(g.count_rhythm, ItemGroup.Rhythm.MONTH_END)

    def test_additives_list_amounts_stay_owner_only(self):
        self.version(self.breast, rows=[(self.add, D("2"))])
        for u in (self.cm, self.mf, self.partner, self.acct):
            self.login(u)
            self.assertEqual(self.client.get(f"/warehouse/items/{self.breast.pk}/").status_code, 404)

    def test_every_group_in_the_dish_choice(self):
        g = groups.save_group(req(self.owner), None, name="ظروف ساختگی")
        box = Item.objects.create(key="t-box", name="ظرف ساختگی", unit="piece", group=g)
        dishes.save_dish(req(self.owner), "9301", rows=[R3(item=box, unit="piece", qty=D(1))])
        self.assertEqual(dishes.Book().on("9301", self.today).items, {box.pk: D(1)})
        self.login(self.owner)
        opts = self.client.get("/warehouse/dishes/9302/").context["options"]
        self.assertIn("ظرف ساختگی", [o["l"] for o in opts])
        self.assertFalse(AuditLog.objects.filter(action="warehouse.koob").exists())
