"""T-110 part F (D-130): bags and containers of every receipt. Invented data, results by hand."""
from datetime import timedelta
from decimal import Decimal as D

from django.urls import reverse

from apps.branch.services import BusinessError
from apps.salesfiles.models import Layout, SalesFile
from apps.warehouse import dishes, packs, parts, stock
from apps.warehouse.models import Item, ItemGroup, PlaceSwitch, StockCount
from apps.warehouse.models_packs import PackRow, PackVersion
from apps.warehouse.tests_t110d import Base as Data

P = 1_000_000


class Base(Data):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        g, _ = ItemGroup.objects.get_or_create(code="packaging", defaults={"name": "بسته"})
        cold = ItemGroup.objects.get(code="cold")

        def item(key, name, unit=Item.Unit.PIECE, group=g):
            return Item.objects.create(key=key, name=name, unit=unit, group=group)
        cls.bag, cls.small, cls.big = item("f-bag", "کیسه آزمایشی", Item.Unit.KG), item("f-small", "ظرف ک"), item("f-big", "ظرف ب")
        cls.meat = item("f-meat", "گوشت آزمایشی", Item.Unit.KG, cold)
        cls.mine = [cls.bag, cls.small, cls.big, cls.meat]
        PlaceSwitch.objects.update_or_create(location=cls.fa, defaults={"stock_on": True})
        cls.base = cls.today - timedelta(days=5)
        for i in cls.mine:
            cls.count(i, cls.base, 100)

    @classmethod
    def count(cls, item, day, n, loc=None):
        return StockCount.objects.create(location=loc or cls.fa, item=item, day=day, packs=[], unit=item.unit, partial=D(n), created_by=cls.owner)

    def rule(self, part, *rows, mode="all"):
        made = {"bag": lambda i, q: PackRow(item=i, qty=D(q)), "dish": lambda c, q: PackRow(code=c, qty=D(q)),
                "box": lambda a, b, i, q: PackRow(first=a, last=b, item=i, qty=D(q))}[part]
        return packs.save(self.req(self.owner), part, [made(*r) for r in rows], mode)

    def rules(self):
        self.rule("bag", (self.bag, 10))
        self.rule("box", (1, 2, self.small, 1), (3, 5, self.big, 1))
        self.rule("dish", ("1", 1), ("2", 1))

    def used(self, day=None):
        """{item: use of the night} of Fatemi."""
        day, data = day or self.n1, stock.load(self.fa, self.mine)
        return {i.key[2:]: sum(m.loose for m in data[i.pk].moves if m.kind == "use" and m.day == day) for i in self.mine}

    def soft(self, item, day=None):
        return any(m.soft for m in stock.load(self.fa, self.mine)[item.pk].moves if m.kind == "use" and m.day == (day or self.n1))


class Steps(Base):
    def test_steps_limits_and_above_the_last(self):
        rows = [PackRow(first=1, last=2, item=self.small, qty=D(1)), PackRow(first=3, last=5, item=self.big, qty=D(1))]
        want = {1: (1, 0), 2: (1, 0), 3: (0, 1), 5: (0, 1), 6: (1, 1), 7: (1, 1), 8: (0, 2), 10: (0, 2), 11: (1, 2)}
        for n, (small, big) in want.items():
            got = packs.pack(rows, n)
            self.assertEqual((got.get(self.small, 0), got.get(self.big, 0)), (small, big), n)
        self.assertEqual((packs.pack(rows, 0), packs.pack([], 3)), ({}, {}))

    def test_notes(self):
        for text, want in {"ظرف مشتری": (True, 1), "ظرف  مشتري": (True, 1), "تقسیم بر ۲": (False, 2), "تقسیم بر 3": (False, 3),
                           "بدون پیاز، تقسیم بر۴ لطفا": (False, 4), "تقسیم بر": (False, 1), "تقسیم بر ۰": (False, 1), "": (False, 1),
                           "بدون گوجه ۲": (False, 1)}.items():
            self.assertEqual(packs.note_of(text), want, text)


class Use(Base):
    def test_empty_rules_change_nothing(self):
        self.file(self.fa, self.n1, [(1, "1", P, 3)])
        self.assertEqual(self.used(), {"bag": 0, "small": 0, "big": 0, "meat": 0})
        self.assertFalse(PackVersion.objects.exists())
        self.rule("box", (1, 2, self.small, 1))               # the steps alone: the skewers are not confirmed yet
        self.assertEqual(self.used()["small"], 0)

    def test_bag_only(self):
        self.file(self.fa, self.n1, [(1, "1", P, 3), (1, "2", P, 1), (2, "1", P, 1), (3, "1", 0, 2)])
        self.rule("bag", (self.bag, 10))
        self.assertEqual(self.used(), {"bag": D("0.020"), "small": 0, "big": 0, "meat": 0})      # two receipts, the staff one none

    def test_containers_of_receipts(self):
        self.rules()
        note = lambda t: (None, {"note": t})                                      # noqa: E731
        self.file(self.fa, self.n1, [
            (1, "1", P, 2), (1, "2", P, 1),                          # 3 together: big 1
            (2, "1", P, 6),                                          # above the last: big 1 + small 1
            (3, "1", P, 4, *note("ظرف مشتری")),                       # none
            (4, "1", P, 4, *note("تقسیم بر ۲")), (4, "2", P, 1),       # small 2, and small 1
            (5, "1", P, 1, *note("تقسیم بر")),                        # small 1
            (6, "1", 0, 5), (6, "2", P, 1),                          # the staff row is not counted: small 1
            (7, "1", 0, 5),                                          # staff only
            (8, "99", P, 5),                                         # no loose kebab: only a bag
            (9, "1", P, 2, *note("تقسیم بر 2")), (9, "1", P, 2, *note("تقسیم بر 2"))])      # each row its own: small 4
        self.assertEqual(self.used(), {"bag": D("0.080"), "small": 10, "big": 2, "meat": 0})

    def test_dish_with_its_own_container(self):
        self.rules()
        dishes.save_dish(self.req(self.owner), "1", rows=[dishes.RowIn(self.small, None, dishes.Unit3.PIECE, D(1))], mode="all")
        self.file(self.fa, self.n1, [(1, "1", P, 3), (1, "2", P, 1)])
        self.assertEqual(self.used()["small"], 4)            # 3 from its own analysis + 1 for the loose skewer
        self.assertEqual(self.used()["big"], 0)

    def test_side_container_is_not_the_kebabs_own_and_the_unit_is_locked(self):
        self.rules()
        basil = Item.objects.create(key="f-basil", name="ظرف ریحان", unit=Item.Unit.PIECE, group=self.small.group)
        dishes.save_dish(self.req(self.owner), "1", rows=[dishes.RowIn(basil, None, dishes.Unit3.PIECE, D(1))], mode="all")
        dishes.save_dish(self.req(self.owner), "2", rows=[dishes.RowIn(self.big, None, dishes.Unit3.PIECE, D(1))], mode="all")
        self.file(self.fa, self.n1, [(1, "1", P, 2)])
        self.assertEqual(self.used()["small"], 1)
        self.assertEqual(packs.skipped(dishes.Book(), packs.Rules(), self.today), ["2"])
        fresh = Item.objects.create(key="f-new", name="کیسه تازه", unit=Item.Unit.PIECE, group=self.small.group)
        self.assertFalse(stock.has_records(fresh))
        self.rule("bag", (fresh, 1))
        self.assertTrue(stock.has_records(fresh))

    def test_two_versions(self):
        self.rule("bag", (self.bag, 10))
        self.rule("bag", (self.bag, 30), mode="today")
        self.file(self.fa, self.n1, [(1, "1", P, 1)])
        self.file(self.fa, self.today, [(1, "1", P, 1)])
        self.assertEqual((self.used()["bag"], self.used(self.today)["bag"]), (D("0.010"), D("0.030")))
        self.rule("bag", (self.bag, 50))                                          # from the start: every day, the old ones stay
        self.assertEqual((self.used()["bag"], self.used(self.today)["bag"]), (D("0.050"), D("0.050")))
        self.assertEqual(PackVersion.objects.filter(part="bag").count(), 3)

    def test_replaced_and_voided_file(self):
        self.rule("bag", (self.bag, 10))
        f = self.file(self.fa, self.n1, [(1, "1", P, 1), (2, "1", P, 1)])
        self.assertEqual(self.used()["bag"], D("0.020"))
        SalesFile.objects.filter(pk=f.pk).update(is_live=False)
        self.assertEqual(self.used()["bag"], 0)
        self.file(self.fa, self.n1, [(1, "1", P, 1)])
        self.assertEqual(self.used()["bag"], D("0.010"))

    def test_night_without_receipts_is_incomplete_for_these_only(self):
        self.rules()
        dishes.save_dish(self.req(self.owner), "1", rows=[dishes.RowIn(self.meat, None, dishes.Unit3.GRAM, D(100))], mode="all")
        self.file(self.fa, self.n1, [("", "1", P, 3)], layout=Layout.ITEMS)
        self.assertEqual([self.soft(i) for i in self.mine], [True, True, True, False])
        self.assertEqual(self.used(), {"bag": 0, "small": 0, "big": 0, "meat": D("0.300")})

    def test_before_and_after_a_count_and_central(self):
        self.rule("bag", (self.bag, 1000))
        for d in (self.n1 - timedelta(days=1), self.n1):
            self.file(self.fa, d, [(1, "1", P, 1)])
        self.count(self.bag, self.n1 - timedelta(days=1), 50)
        self.assertEqual(stock.load(self.fa, self.mine)[self.bag.pk].state(self.today).qty.total, 49)
        from apps.core.models import Location
        central = Location.objects.get(kind=Location.Kind.KITCHEN)
        self.count(self.bag, self.base, 7, central)
        s = stock.load(central, self.mine)[self.bag.pk]
        self.assertEqual((s.state(self.today).qty.total, s.estimate), (7, False))

    def test_estimate_and_usual_range(self):
        self.rule("bag", (self.bag, 1000))
        StockCount.objects.filter(item=self.bag).delete()
        days = [self.today - timedelta(days=n) for n in range(5, 0, -1)]
        for d in days:
            self.file(self.fa, d, [(1, "1", P, 1)])
        for d, n in zip(days, (100, 98, 95, 93, 80)):       # expected one less each day: −1, −2, −1, −12
            self.count(self.bag, d, n)
        s = stock.load(self.fa, self.mine)[self.bag.pk]
        views = [stock.diff_view(s, s.counts[d]) for d in days[1:]]
        self.assertTrue(all(v["estimate"] for v in views))
        self.assertEqual(["usual" in v for v in views], [False, False, True, True])
        self.assertEqual((views[2]["css"], views[3]["css"], views[3]["outside"]), ("", "is-bad", True))
        self.client.force_login(self.owner)
        for url in (reverse("warehouse:diffs"), reverse("warehouse:stock_item", args=["fatemi", "f-bag"])):
            self.assertContains(self.client.get(url), "تخمینی")


class Page(Base):
    def post(self, **kw):
        return self.client.post(reverse("warehouse:packs"), kw)

    def test_owner_page(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse("warehouse:packs"))
        self.assertContains(r, "هنوز پر نشده", count=3)
        self.assertContains(r, 'value="513"')
        self.assertEqual(self.post(part="bag", item=[str(self.bag.pk), ""], qty=["۱۲", ""], mode="today").status_code, 302)
        v = PackVersion.objects.get()
        self.assertEqual((v.effective_from, v.rows.get().qty), (self.today, 12))
        for bad in ({"mode": ""}, {"qty": "0"}, {"qty": "x"}, {"item": ""}, {"qty": "nan"}):
            r = self.post(**{"part": "bag", "item": str(self.bag.pk), "qty": "5", "mode": "all", **bad})
            self.assertEqual((r.status_code, PackVersion.objects.count()), (200, 1), bad)
        r = self.post(part="box", first=["1", "4"], last=["2", "6"], item=[str(self.small.pk)] * 2, qty=["1", "1"], mode="all")
        self.assertContains(r, "پشت سر هم")
        r = self.post(part="dish", code=["1", "2"], qty=["1", ""], mode="all")
        self.assertEqual([x.code for x in PackVersion.objects.get(part="dish").rows.all()], ["1"])

    def test_others_refused(self):
        for u in (self.partner, *self.others):
            self.client.force_login(u)
            self.assertIn(self.client.get(reverse("warehouse:packs")).status_code, (403, 404), u.username)
            self.assertIn(self.post(part="bag", item=str(self.bag.pk), qty="5", mode="all").status_code, (403, 404), u.username)
        self.assertFalse(PackVersion.objects.exists())
        with self.assertRaises(Exception):
            packs.save(self.req(self.partner), "bag", [PackRow(item=self.bag, qty=D(1))], "all")
