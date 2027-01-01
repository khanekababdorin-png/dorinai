"""T-110 part G (D-130): «مقایسهٔ شعبه‌ها». Invented data, results by hand: 40 used, 10 waste, 4 short → 10 %, 20 %, 74.1 %."""
from datetime import timedelta
from decimal import Decimal as D
from unittest import mock

from django.urls import reverse

from apps.warehouse import compare, dishes, packs, stock, swap
from apps.warehouse.models import Item, ItemGroup, PlaceSwitch, StockCount, StockWaste
from apps.warehouse.models_bought import BranchInvoiceSetting
from apps.warehouse.models_packs import PackRow
from apps.warehouse.tests_t110d import Base as Data

P, PRICE = 1_000_000, 1000


class Base(Data):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.cold = ItemGroup.objects.get(code="cold")
        cls.meat, cls.fish = (Item.objects.create(key=k, name=n, unit=Item.Unit.KG, group=cls.cold) for k, n in (("g-meat", "گوشت آ"), ("g-fish", "ماهی آ")))
        cls.start = cls.today - timedelta(days=5)
        for code, item in (("1", cls.meat), ("2", cls.fish)):
            dishes.save_dish(cls.req(cls.owner), code, rows=[dishes.RowIn(item, None, dishes.Unit3.GRAM, D(1000))], mode="all")

    def setUp(self):
        p = mock.patch("apps.finance.goods.unit_prices", side_effect=lambda items, day: {i.pk: D(PRICE) for i in items})
        p.start()
        self.addCleanup(p.stop)
        PlaceSwitch.objects.all().delete()
        for loc in self.locs.values():                               # the accountant has all papers of these days
            BranchInvoiceSetting.objects.update_or_create(location=loc, defaults={"complete_upto": self.today})

    def count(self, loc, item, day, n):
        return StockCount.objects.update_or_create(location=loc, item=item, day=day, is_void=False, defaults={
            "packs": [], "unit": item.unit, "partial": None if n is None else D(n), "created_by": self.owner})[0]

    def branch(self, loc, *, meat=46, fish=None, waste=10, skip=None, rows=None):
        """A branch with four nights of 10 dishes «1» between two counts."""
        PlaceSwitch.objects.update_or_create(location=loc, defaults={"stock_on": True})
        self.count(loc, self.meat, self.start, 100)
        if waste:
            StockWaste.objects.create(location=loc, item=self.meat, day=self.start + timedelta(days=1), qty=D(waste), unit="kg", reason="x", created_by=self.owner)
        for n in range(1, 5):
            if n != skip:
                self.file(loc, self.start + timedelta(days=n), rows or [(1, "1", P, 10)])
        self.count(loc, self.meat, self.n1, meat)
        if fish is not None:
            self.count(loc, self.fish, self.start, 20)
            self.count(loc, self.fish, self.n1, fish)

    def build(self, mode=compare.LAST):
        return compare.build(self.cold, mode)

    def get(self, **q):
        self.client.force_login(self.owner)
        r = self.client.get(reverse("warehouse:compare"), q)
        self.assertEqual(r.status_code, 200)
        return r


class Figures(Base):
    def test_no_running_branch(self):
        branches, others, gaps = self.build()
        self.assertEqual((branches, len(others), gaps), ([], 3, []))
        self.assertContains(self.get(), "هنوز راه نیفتاده")

    def test_one_branch_by_hand(self):
        self.branch(self.fa)
        (b,), others, gaps = self.build()
        self.assertEqual(b.rates, {"short": D("10.0"), "waste": D("20.0"), "yield": D("74.1")})
        self.assertEqual(b.values, {"use": 40_000, "waste": 10_000, "short": 4_000, "over": 0})
        self.assertEqual((len(others), gaps), (2, []))
        r = self.get()
        self.assertContains(r, "با راه افتادن شعبهٔ دوم مقایسه می‌شود")
        self.assertContains(r, "۱۰٪")
        self.assertContains(r, "۷۴٫۱٪")

    def test_two_and_three_branches(self):
        self.branch(self.fa)
        self.branch(self.sh, meat=50)
        branches, others, gaps = self.build()
        self.assertEqual([b.rates["short"] for b in branches], [D("10.0"), D("0.0")] if branches[0].place == self.fa else [D("0.0"), D("10.0")])
        self.assertEqual([(g["name"], g["gap"]) for g in gaps], [("گوشت آ", D("10.0"))])
        self.branch(self.locs["shahrara"], meat=42)
        branches, others, gaps = self.build()
        self.assertEqual((len(branches), others, gaps[0]["gap"]), (3, [], D("20.0")))
        self.assertNotContains(self.get(), "هنوز راه نیفتاده")

    def test_surplus_never_lowers_another_shortage_and_use_zero(self):
        self.branch(self.fa, fish=25)                                  # fish: 5 more than before, nothing sold
        (b,), _, _ = self.build()
        self.assertEqual((b.values["short"], b.values["over"], b.rates["short"]), (4_000, 5_000, D("10.0")))
        fish = next(x for x in b.lines if x.name == "ماهی آ")
        self.assertEqual((fish.net, fish.short, fish.rates), (5, 0, {"short": None, "waste": None, "yield": None}))
        self.assertEqual(compare.rates(D(0), D(3), D(2)), {"short": None, "waste": None, "yield": None})

    def test_missing_night_is_incomplete_and_not_compared(self):
        self.branch(self.fa, skip=2)
        self.branch(self.sh, meat=50)
        branches, _, gaps = self.build()
        b = next(b for b in branches if b.place == self.fa)
        self.assertEqual((b.rates, b.values, len(b.incomplete), gaps), ({}, {}, 1, []))
        self.assertContains(self.get(), "ناقص")

    def test_dish_without_analysis_open_count_and_not_final(self):
        self.branch(self.fa, rows=[(1, "1", P, 10), (2, "77", P, 1)])
        self.assertEqual(len(self.build()[0][0].incomplete), 1)
        self.branch(self.sh)
        c = self.count(self.sh, self.meat, self.n1, None)
        self.assertTrue(stock.open_fields(c))
        b = next(b for b in self.build()[0] if b.place == self.sh)
        self.assertEqual([x.why for x in b.lines], ["شمارش کامل نیست"])
        self.count(self.sh, self.meat, self.n1, 46)
        BranchInvoiceSetting.objects.filter(location=self.sh).update(complete_upto=None)
        b = next(b for b in self.build()[0] if b.place == self.sh)
        self.assertEqual([x.why for x in b.lines], ["هنوز نهایی نیست"])

    def test_count_edited_later_and_branch_switched_off(self):
        self.branch(self.fa)
        self.count(self.fa, self.meat, self.n1, 42)
        self.assertEqual(self.build()[0][0].rates["short"], D("20.0"))
        PlaceSwitch.objects.filter(location=self.fa).update(stock_on=False)
        self.assertEqual((self.build()[0], len(self.build()[1])), ([], 3))

    def test_one_count_is_not_running(self):
        PlaceSwitch.objects.update_or_create(location=self.fa, defaults={"stock_on": True})
        self.count(self.fa, self.meat, self.n1, 5)
        self.assertEqual(self.build()[0], [])

    def test_three_shortages_in_a_row(self):
        self.branch(self.fa, waste=0, meat=59)                         # expected 60
        self.assertEqual(self.build()[0][0].streaks, [])
        self.count(self.fa, self.meat, self.start + timedelta(days=2), 79)       # 80
        self.count(self.fa, self.meat, self.start + timedelta(days=3), 68)       # 69
        self.count(self.fa, self.meat, self.n1, 57)                              # 58
        self.assertEqual([x.name for x in self.build()[0][0].streaks], ["گوشت آ"])

    def test_month_keeps_its_complete_periods(self):
        self.branch(self.fa, waste=0, meat=57)
        middle = self.start + timedelta(days=2)
        self.count(self.fa, self.meat, middle, 78)                      # 2 short of 80 after two nights; then 58 expected, 57 counted
        BranchInvoiceSetting.objects.filter(location=self.fa).update(complete_upto=middle)
        days = {middle, self.n1}
        if len({compare.jalali.month_start(d) for d in (*days, self.today)}) == 1:
            x = self.build(compare.MONTH)[0][0].lines[0]
            self.assertEqual((x.net, x.use, x.gap, x.why), (-2, 20, "هنوز نهایی نیست", ""))
            self.assertContains(self.get(m="month"), "بعضی شمارش‌های این ماه")
        self.assertEqual(self.build()[0][0].lines[0].why, "هنوز نهایی نیست")

    def test_bags_are_marked_as_an_estimate(self):
        self.branch(self.fa)
        packs.save(self.req(self.owner), "bag", [PackRow(item=self.fish, qty=D(1000))], "all")
        self.count(self.fa, self.fish, self.start, 20)
        self.count(self.fa, self.fish, self.n1, 15)                     # four receipts: 16 expected
        (b,), _, _ = self.build()
        fish = next(x for x in b.lines if x.name == "ماهی آ")
        self.assertEqual((fish.net, fish.use, fish.estimate, b.estimate), (-1, 4, True, True))
        self.assertContains(self.get(), "تخمینی")

    def test_interchangeable_group_is_one_line(self):
        g = swap.save_group(self.req(self.owner), name="گروه آ", members=[(self.meat, D(50)), (self.fish, D(50))])
        self.branch(self.fa, waste=0, meat=75, fish=1)                  # sold 40 of the group: 20 and 20; 120 − 40 − 76 = 4 short
        (b,), _, _ = self.build()
        self.assertEqual([(x.name, x.net, x.use) for x in b.lines], [("گروه آ", D("-4.000"), D(40))])
        self.assertEqual(b.rates["short"], D("10.0"))
        self.assertEqual(swap.group_report(self.fa, g).diff, D("-4.000"))


class SameAsDiffs(Base):
    def test_equal_to_the_shortage_page(self):
        self.branch(self.fa, fish=18)
        self.client.force_login(self.owner)
        for mode in (compare.LAST, compare.MONTH):
            box = next(b for b in self.client.get(reverse("warehouse:diffs"), {"m": mode, "p": "fatemi"}).context["boxes"])
            (b,), _, _ = self.build(mode)
            mine = {x.name: (stock.amount_text(abs(x.net), x.piece), abs(x.value["net"])) for x in b.lines if x.net}
            self.assertEqual(mine, {r["item"].name: (r["text"], r["value"]) for r in box["rows"] if r.get("word")})
            self.assertEqual(box["value"], b.values["over"] - b.values["short"])
            self.assertEqual(self.get(m=mode).status_code, 200)

    def test_only_the_owner(self):
        self.branch(self.fa)
        for u in (self.partner, *self.others):
            self.client.force_login(u)
            self.assertIn(self.client.get(reverse("warehouse:compare")).status_code, (403, 404), u.username)
