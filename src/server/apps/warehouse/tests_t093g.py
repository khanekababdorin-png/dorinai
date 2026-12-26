"""T-093g (owner): warehouse groups managed by the owner — every role and direct address, create / rename / order /
switch off / delete, the two existing groups kept, moving an item (history kept, stopped when it would be meaningless),
the three count methods, both rhythms, one invoice with several groups, separate counts per group, additives never
sent to other roles, and the simple-group price (the same formula). INVENTED numbers and NEUTRAL names only."""
import datetime
from decimal import Decimal as D

from django.urls import reverse

from apps.branch.services import BusinessError
from apps.central import services as central
from apps.central.models import CentralInvoice
from apps.core import jalali
from apps.core.models import AuditLog
from apps.parties.models import CounterpartyEntry

from . import groups, pricing, services, stock
from .models import Item, ItemGroup, ItemVersion, StockCount
from .tests_t093a import L, R, req
from .tests_t093b import Base as Base93b, T1

T = stock.Typed
SIMPLE = {"price_type": "daily", "purchase_price": 1000, "yield_kg": None, "additives_cost": None, "overhead": 100,
          "screw_percent": D("10"), "pack_kg": None, "pack_pieces": 50, "piece_kg": None}


class Base(Base93b):
    def setUp(self):
        super().setUp()
        self.cold = ItemGroup.objects.get(code="cold")
        self.addg = ItemGroup.objects.get(code="additive")

    def group(self, name="گروه ۱", **kw):
        return groups.save_group(req(self.owner), None, name=name, **kw)

    def simple_item(self, g, name="کالای ساده ۱", unit="piece", buy_unit="piece", **over):
        it = services.save_item(req(self.owner), None, name=name, unit=unit, group=g, buy_unit=buy_unit)
        services.add_version(req(self.owner), it, effective_date=self.d[11], data={**SIMPLE, **over}, additive_rows=[])
        return it


class GroupRulesTests(Base):
    def test_only_the_two_existing_groups_and_items_unchanged(self):
        self.assertEqual(sorted(ItemGroup.objects.values_list("code", "is_active")), [("additive", True), ("cold", True)])
        self.assertEqual(Item.objects.filter(group="cold").count(), 12)
        self.assertTrue(all(i.is_cold for i in Item.objects.all()))

    def test_create_rename_order_switch_off_and_delete_empty(self):
        g = self.group("گروه ۱", count_method="number", count_rhythm="month_end")
        self.assertEqual((g.code, g.count_method, g.count_rhythm, g.is_active), ("g3", "number", "month_end", True))
        with self.assertRaises(BusinessError):
            self.group("گروه ۱")                                     # same name twice
        g = groups.save_group(req(self.owner), g, name="گروه یک", sort_order=5, is_active=False)
        self.assertEqual((g.name, g.sort_order, g.is_active), ("گروه یک", 5, False))
        self.assertTrue(AuditLog.objects.filter(action="warehouse.group.update", object_id=str(g.pk)).exists())
        groups.delete_group(req(self.owner), g)
        self.assertFalse(ItemGroup.objects.filter(pk=g.pk).exists())

    def test_system_groups_renamed_never_switched_off_or_deleted(self):
        groups.save_group(req(self.owner), self.cold, name="سردخانهٔ مرکزی")
        self.cold.refresh_from_db()
        self.assertEqual(self.cold.name, "سردخانهٔ مرکزی")
        for g in (self.cold, self.addg):
            with self.assertRaises(BusinessError):
                groups.save_group(req(self.owner), g, name=g.name, is_active=False)
            with self.assertRaises(BusinessError):
                groups.delete_group(req(self.owner), g)
        self.assertEqual(Item.objects.filter(group="cold").count(), 12)

    def test_group_with_items_is_not_deleted_and_switched_off_hides_from_forms(self):
        g = self.group()
        it = self.simple_item(g)
        services.save_item(req(self.owner), it, name=it.name, unit="piece", is_active=False)
        with self.assertRaises(BusinessError):
            groups.delete_group(req(self.owner), g)              # an inactive item is still an item
        services.save_item(req(self.owner), it, name=it.name, unit="piece", is_active=True)
        self.assertIn(it.pk, [c["id"] for c in pricing.catalog(self.today)])
        groups.save_group(req(self.owner), g, name=g.name, is_active=False)
        self.assertNotIn(it.pk, [c["id"] for c in pricing.catalog(self.today)])
        self.assertNotIn(it.pk, [i.pk for i in stock.stock_items()])
        self.assertIn(it.pk, [i.pk for i in stock.stock_items(g, include_inactive=True)])     # old records visible
        with self.assertRaises(BusinessError):
            central.save_item_invoice(req(self.cm), location=self.loc, invoice_date=self.today, typed_amount=None,
                                      lines=[L(it.pk, 1, None)])
        with self.assertRaises(BusinessError):
            services.save_item(req(self.owner), None, name="کالای تازه", unit="kg", group=g)

    def test_count_method_with_a_fixed_unit_refused_for_items_of_the_other_unit(self):
        g = self.group(count_method="packs")
        self.simple_item(g, unit="kg", buy_unit="kg", pack_kg=D("5"), pack_pieces=None)
        with self.assertRaises(BusinessError):
            groups.save_group(req(self.owner), g, name=g.name, count_method="number")
        groups.save_group(req(self.owner), g, name=g.name, count_method="weight")


class AccessTests(Base):
    def test_only_the_owner_opens_and_changes_groups_by_direct_address(self):
        g = self.group()
        urls = [reverse("warehouse:groups"), reverse("warehouse:group", args=[g.pk])]
        for u in [self.cm, self.partner, self.acct] + list(self.mgr.values()):
            self.login(u)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 404, (u.username, url))
                self.assertIn(self.client.post(url, {"name": "x", "count_method": "packs", "count_rhythm": "weekly",
                                                     "action": "delete"}).status_code, (403, 404), (u.username, url))
            self.assertEqual(self.client.get(reverse("warehouse:item_new") + f"?group={g.code}").status_code, 404)
        g.refresh_from_db()
        self.assertEqual(g.name, "گروه ۱")
        self.login(self.owner)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        r = self.client.post(urls[0], {"name": "گروه ۲", "count_method": "weight", "count_rhythm": "weekly"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(ItemGroup.objects.filter(name="گروه ۲", count_method="weight").exists())
        r = self.client.post(urls[1], {"name": "گروه اول", "sort_order": "3", "count_method": "packs",
                                       "count_rhythm": "month_end"})
        g.refresh_from_db()
        self.assertEqual((g.name, g.sort_order, g.is_active, g.count_rhythm), ("گروه اول", 3, False, "month_end"))
        self.client.post(urls[1], {"action": "delete"})
        self.assertFalse(ItemGroup.objects.filter(pk=g.pk).exists())

    def test_owner_hub_and_items_page_show_the_groups_button(self):
        self.login(self.owner)
        hub = self.client.get(reverse("warehouse:home")).content.decode()
        self.assertIn(reverse("warehouse:groups"), hub)
        items = self.client.get(reverse("warehouse:items")).content.decode()
        self.assertIn(reverse("warehouse:groups"), items)
        self.assertIn("?g=cold", items)


class ItemFormTests(Base):
    def post_item(self, url, **over):
        data = {"name": "کالای ساده ۹", "unit": "piece", "is_active": "on", "buy_unit": "piece",
                "effective_date": jalali.format_input(self.today), "price_type": "daily", "purchase_price": "1000",
                "overhead": "100", "screw_percent": "10", "pack_pieces": "20", "yield_kg": "50", "additives_cost": "777",
                "piece_kg": "0.2"}
        data.update(over)
        return self.client.post(url, data)

    def test_new_group_typed_in_the_item_form_and_simple_fields_only(self):
        self.login(self.owner)
        r = self.post_item(reverse("warehouse:item_new"), group="__new", new_group="گروه تازه")
        self.assertEqual(r.status_code, 302)
        it = Item.objects.get(name="کالای ساده ۹")
        self.assertEqual((it.group.name, it.unit, it.is_goods, it.is_cold), ("گروه تازه", "piece", True, False))
        v = pricing.version_for(it, self.today)
        self.assertEqual((v.yield_kg, v.additives_cost, v.piece_kg, v.pack_pieces), (None, None, None, 20))
        # the same formula, an empty yield / additives cost without effect: (100 × 1000 ÷ 100 + 100) × 1.1 per piece
        p, _inp = pricing.priced(it, v, self.today)
        self.assertEqual((p.per_piece, p.per_kg, p.missing), (1210, None, []))

    def test_error_keeps_what_was_typed_and_creates_no_group(self):
        self.login(self.owner)
        r = self.post_item(reverse("warehouse:item_new"), group="__new", new_group="گروه تازه", name="")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(ItemGroup.objects.filter(name="گروه تازه").exists())
        self.assertContains(r, 'value="گروه تازه"')
        self.assertContains(r, 'value="1000"')

    def test_group_is_the_first_field_and_lists_only_switched_on_groups(self):
        off = self.group("گروه خاموش")
        groups.save_group(req(self.owner), off, name=off.name, is_active=False)
        self.login(self.owner)
        page = self.client.get(reverse("warehouse:item_new")).content.decode()
        main = page.split("<main", 1)[1]
        self.assertLess(main.index('name="group"'), main.index('name="name"'))
        self.assertIn("+ گروه تازه", main)
        self.assertNotIn("گروه خاموش", main)

    def test_move_cold_item_to_a_simple_group_keeps_everything(self):
        g = self.group()
        self.cnt(self.d[6], 10)
        self.purchase(self.d[5], "40")
        inv = self.sell(self.d[4], 2)
        before = (self.money(), self.total(), inv.amount,
                  list(inv.current_lines().values_list("computed_amount", "unit_price", "version")))
        self.login(self.owner)
        r = self.post_item(reverse("warehouse:item", args=[self.plain.pk]), group=g.code, name=self.plain.name,
                           unit="kg", buy_unit="kg", pack_kg="10", pack_pieces="")
        self.assertEqual(r.status_code, 302, r.content.decode()[:3000] if r.status_code == 200 else "")
        self.plain.refresh_from_db()
        inv.refresh_from_db()
        self.assertEqual(self.plain.group_id, g.code)
        self.assertEqual(before, (self.money(), self.total(), inv.amount,
                                  list(inv.current_lines().values_list("computed_amount", "unit_price", "version"))))
        self.assertEqual(StockCount.objects.filter(item=self.plain).count(), 1)

    def test_old_invoice_and_purchase_edited_after_a_move_keep_their_figures(self):
        """Finance review: the price / count rule stays on the version, so editing an old record never re-prices it."""
        g = self.group()
        p = self.purchase(self.d[6], "40")
        inv = self.sell(self.d[5], 1, "2.5", confirm=False)
        lines = lambda: sorted(inv.current_lines().values_list("item", "computed_amount", "unit_price", "pack_amount"))  # noqa: E731
        plines = lambda: sorted(p.current_lines().values_list("item", "real_full_packs", "real_partial", "amount"))   # noqa: E731
        before = (lines(), inv.amount, plines(), self.total())
        for target in (g, self.cold):                            # cold → simple, then back
            self.login(self.owner)
            r = self.client.post(reverse("warehouse:item", args=[self.plain.pk]), {
                "group": target.code, "name": self.plain.name, "unit": "kg", "is_active": "on", "buy_unit": "kg",
                "effective_date": jalali.format_input(self.today), "price_type": "daily", "purchase_price": "1000",
                "overhead": "100", "screw_percent": "10", "pack_kg": "10", "yield_kg": "50", "additives_cost": "5000"})
            self.assertEqual(r.status_code, 302)
            self.plain.refresh_from_db()
            self.assertEqual(self.plain.group_id, target.code)
            inv = central.save_item_invoice(req(self.cm), location=self.loc, invoice=inv, invoice_date=self.d[5],
                                            typed_amount=None, lines=[L(self.plain.pk, 1, D("2.5"))])
            p = self.buy([R(item_id=self.plain.pk, qty=D("40"), price=1000)], day=self.d[6], purchase=p)
            self.assertEqual(before, (lines(), inv.amount, plines(), self.total()), target.code)
        self.assertEqual([v.simple for v in ItemVersion.objects.filter(item=self.plain).order_by("id")][-2:], [True, False])

    def test_buying_unit_stays_while_purchases_exist(self):
        self.purchase(self.d[3], "10")
        with self.assertRaises(BusinessError):
            services.save_item(req(self.owner), self.plain, name=self.plain.name, unit="kg", buy_unit="pack")

    def test_move_stopped_when_it_would_be_meaningless(self):
        g = self.group()
        a = self.additive()
        self.version(self.breast, rows=[(a, D("2"))])
        with self.assertRaises(BusinessError) as e:                  # additives list in force
            services.save_item(req(self.owner), self.breast, name=self.breast.name, unit="kg", group=g)
        self.assertIn("افزودنی", str(e.exception))
        self.sell(self.d[3], 1)
        with self.assertRaises(BusinessError):                        # sold to a branch → never an additive
            services.save_item(req(self.owner), self.plain, name=self.plain.name, unit="kg", group="additive")
        with self.assertRaises(BusinessError):                        # used in an additives list
            services.save_item(req(self.owner), a, name=a.name, unit="kg", group=g)
        num = self.group("گروه عددی", count_method="number")
        self.cnt(self.d[2], 1)
        with self.assertRaises(BusinessError):                        # kg stock would be read as pieces
            services.save_item(req(self.owner), self.plain, name=self.plain.name, unit="kg", group=num)
        self.plain.refresh_from_db()
        self.breast.refresh_from_db()
        self.assertEqual((self.plain.group_id, self.breast.group_id), ("cold", "cold"))


class CountMethodTests(Base):
    def test_three_count_methods_and_a_later_change_keeps_old_counts(self):
        num = self.group("گروه عددی", count_method="number")
        wt = self.group("گروه وزنی", count_method="weight")
        cup = self.simple_item(num, "کالای عددی")
        oil = self.simple_item(wt, "کالای وزنی", unit="piece", buy_unit="kg", pack_pieces=None)
        self.assertEqual(oil.unit, "kg")                              # the group's method sets the unit
        # packs (cold storage, unchanged)
        c = self.cnt(self.d[6], 3, "2")
        self.assertEqual((c.method, stock.qty_of(c).total), ("packs", D("32")))
        # number only: one number, no packs
        s = stock.load(self.kitchen, [cup])[cup.pk]
        self.assertEqual(stock.sizes_for(s, self.d[5]), [])
        stock.save_counts(req(self.cm), self.kitchen, self.d[5], {cup: T([], D("120"))})
        with self.assertRaises(BusinessError):
            stock.save_counts(req(self.cm), self.kitchen, self.d[4], {cup: T([(D("50.000"), 2)], D("1"))})
        with self.assertRaises(BusinessError):
            stock.save_counts(req(self.cm), self.kitchen, self.d[4], {cup: T([], D("1.5"))})       # whole pieces
        # weight only
        stock.save_counts(req(self.cm), self.kitchen, self.d[5], {oil: T([], D("7.25"))})
        cc, oc = StockCount.objects.get(item=cup), StockCount.objects.get(item=oil)
        self.assertEqual((cc.method, cc.unit, cc.packs, oc.method, oc.unit), ("number", "piece", [], "weight", "kg"))
        # a later change of the method: the old count keeps its meaning
        groups.save_group(req(self.owner), num, name=num.name, count_method="packs")
        cup = Item.objects.get(pk=cup.pk)
        self.assertEqual(stock.load(self.kitchen, [cup])[cup.pk].state(self.today).total, D("120"))
        cc.refresh_from_db()
        self.assertEqual(cc.method, "number")
        stock.save_counts(req(self.cm), self.kitchen, self.d[3], {cup: T([(D("50.000"), 2)], D("15"))})
        self.assertEqual(StockCount.objects.get(item=cup, day=self.d[3]).method, "packs")

    def test_simple_purchase_moves_the_stock_and_shortage_is_measured(self):
        g = self.group(count_method="number")
        cup = self.simple_item(g, buy_unit="pack")
        stock.save_counts(req(self.cm), self.kitchen, self.d[6], {cup: T([], D("10"))})
        # the 25 % lock compares a pack price with the owner's price per unit × the pack size (1000 × 50)
        from . import services as wsvc
        wsvc.set_pilot_open(req(self.owner), False)        # T-094: the lock as it is with «دسترسی باز پایلوت» off
        with self.assertRaises(BusinessError):
            self.buy([R(item_id=cup.pk, qty=D("2"), price=5000)], day=self.d[5])
        wsvc.set_pilot_open(req(self.owner), True)
        self.buy([R(item_id=cup.pk, qty=D("2"), price=55000)], day=self.d[5])         # 2 packs × 50
        self.assertEqual(stock.load(self.kitchen, [cup])[cup.pk].state(self.today).total, D("110"))
        stock.save_counts(req(self.cm), self.kitchen, self.d[3], {cup: T([], D("104"))})
        s = stock.load(self.kitchen, [cup])[cup.pk]
        self.assertEqual(s.diff(StockCount.objects.get(item=cup, day=self.d[3])), D("-6"))
        # bought per pack, priced per unit: 55000 ÷ 50 = 1100 per piece (the same formula: (1100 + 100) × 1.1)
        p, inp = pricing.priced(cup, pricing.version_for(cup, self.today), self.today)
        self.assertEqual((inp.purchase, p.per_piece), (1100, 1320))


class RhythmTests(Base):
    def test_weekly_and_month_end(self):
        g = self.group("گروه ماهانه", count_rhythm="month_end")
        it = self.simple_item(g)
        today = self.today
        end = groups.last_month_end(today)
        self.assertEqual(jalali.to_jalali(end + datetime.timedelta(days=1))[2], 1)
        stock.save_counts(req(self.owner), self.kitchen, end - datetime.timedelta(days=3), {it: T([], D("5"))})
        r = groups.reminder(self.kitchen, g, today)
        self.assertTrue(r["late"])
        stock.save_counts(req(self.owner), self.kitchen, end, {it: T([], D("5"))})
        self.assertFalse(groups.reminder(self.kitchen, g, today)["late"])
        # weekly (cold): 8 days ago = late; the other group's count does not count for it
        self.cnt(today - datetime.timedelta(days=8), 1)
        self.assertTrue(groups.reminder(self.kitchen, self.cold, today)["late"])
        stock.save_counts(req(self.cm), self.kitchen, today, {it: T([], D("5"))})
        self.assertTrue(groups.reminder(self.kitchen, self.cold, today)["late"])


class SeveralGroupsTests(Base):
    def test_one_purchase_and_one_invoice_with_several_groups(self):
        g = self.group()
        cup = self.simple_item(g)
        a = self.additive()
        n_entries = CounterpartyEntry.objects.count()
        before = self.money()
        p = self.buy([R(item_id=self.plain.pk, qty=D("20"), price=1000), R(item_id=cup.pk, qty=D("100"), price=1000),
                      R(item_id=a.pk, qty=D("2"), price=200)])
        self.assertEqual(CounterpartyEntry.objects.count(), n_entries + 1)
        self.assertEqual(p.entry.amount, 20000 + 100000 + 400)
        self.assertNotIn(a.name, p.entry.description)
        self.assertEqual(abs(self.money()[0] - before[0]), 120400)            # ONE debt, the sum of all groups
        inv = central.save_item_invoice(req(self.cm), location=self.loc, invoice_date=self.today, typed_amount=None,
                                        lines=[L(self.plain.pk, 1, None), L(cup.pk, 0, D("10"))])
        self.assertEqual(CentralInvoice.objects.filter(location=self.loc).count(), 1)
        self.assertEqual(inv.current_lines().count(), 2)
        # the simple item: latest purchase 1000 per piece → (100 × 1000 ÷ 100 + 100) × 1.1 = 1210 per piece, 10 pieces
        self.assertEqual(inv.current_lines().get(item=cup).computed_amount, 12100)
        self.assertEqual(inv.amount, sum(l.computed_amount for l in inv.current_lines()))

    def test_counts_are_separate_per_group_on_the_page(self):
        g = self.group()
        cup = self.simple_item(g)
        self.login(self.cm)
        url = reverse("warehouse:count", args=[self.kitchen.code])
        page = self.client.get(url).content.decode()
        self.assertIn("یک گروه را بزنید", page)                       # two groups: choose first
        page = self.client.get(url + f"?g={g.code}").content.decode()
        self.assertIn(cup.name, page)
        self.assertNotIn(self.plain.name, page.split("<main", 1)[1])
        day = jalali.format_input(self.today)
        r = self.client.post(url + f"?g={g.code}", {"day": day, f"q-{cup.pk}": "40", f"q-{self.plain.pk}": "3"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(StockCount.objects.filter(item=cup, day=self.today).exists())
        self.assertFalse(StockCount.objects.filter(item=self.plain).exists())      # cold storage untouched
        # the choice is remembered for the next page
        self.assertEqual(self.client.cookies["wh_g"].value, g.code)
        page = self.client.get(reverse("warehouse:waste", args=[self.kitchen.code])).content.decode()
        self.assertIn(cup.name, page)


class AdditivesStayOwnerOnlyTests(Base):
    def test_additives_never_reach_other_roles_or_stock(self):
        g = self.group()
        self.simple_item(g)
        a = self.additive("افزودنی ۷")
        self.version(self.breast, rows=[(a, D("2"))])
        self.assertNotIn(a.pk, [c["id"] for c in pricing.catalog(self.today)])
        self.assertNotIn(a.pk, [i.pk for i in stock.stock_items(include_inactive=True)])
        with self.assertRaises(BusinessError):
            stock.save_counts(req(self.cm), self.kitchen, self.today, {a: T([], D("1"))})
        pages = [reverse("warehouse:stock", args=[self.kitchen.code]), reverse("warehouse:count", args=[self.kitchen.code]),
                 reverse("warehouse:waste", args=[self.kitchen.code]), reverse("office:branch", args=["fatemi"])]
        for u in (self.cm, self.partner):
            self.login(u)
            for url in pages:
                for q in ("", "?g=additive", f"?g={g.code}", "?g=cold"):
                    body = self.client.get(url + q).content.decode()
                    self.assertNotIn("افزودنی ۷", body, (u.username, url, q))
        self.login(self.cm)
        self.assertEqual(self.client.get(reverse("warehouse:groups")).status_code, 404)
        self.assertEqual(self.client.get(reverse("warehouse:item", args=[self.breast.pk])).status_code, 404)
