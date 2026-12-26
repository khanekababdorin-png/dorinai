"""T-095 (owner) part D — interchangeable items and «پشت‌چرخی». Owner only; staff never see a group or a share; the use
of the group total is fixed, the split is the usual share; shortage / surplus on the group total; «پشت‌چرخی» lowers the
linked group's total (a later link counts back). Invented item names and amounts only."""
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied

from apps.branch.services import BusinessError

from . import dishes, parts, stock, swap
from .dishes import RowIn as R3
from .models import Item
from .models_swap import BackWaste
from .tests_t093a import req
from .tests_t094 import SalesBase


class SwapBase(SalesBase):
    def setUp(self):
        super().setUp()
        self.a = Item.objects.create(key="t-swap-a", name="مرغ ساختگی الف", unit="kg", group_id="cold")
        self.b = Item.objects.create(key="t-swap-b", name="مرغ ساختگی ب", unit="kg", group_id="cold")
        dishes.save_dish(req(self.owner), "9400", rows=[R3(item=self.a, unit="gram", qty=D(1000))])
        self.g = swap.save_group(req(self.owner), name="گروه ساختگی", members=[(self.a, D(60)), (self.b, D(40))])

    def both(self, day, ka, kb, user=None, place=None):
        self.bcnt(day, 0, ka, item=self.a, user=user, place=place)
        self.bcnt(day, 0, kb, item=self.b, user=user, place=place)


class SwapTests(SwapBase):
    def test_split_by_usual_share_total_fixed(self):
        self.both(self.d[6], "10", "10")
        self.night(self.d[5], ("9400", 5, 1000))                        # 5 kg of the group
        self.assertEqual(self.btotal(item=self.a), D("7"))              # 60 %
        self.assertEqual(self.btotal(item=self.b), D("8"))              # 40 %

    def test_incomplete_shares_change_nothing(self):
        swap.save_group(req(self.owner), self.g, name="گروه ساختگی", members=[(self.a, D(60)), (self.b, None)])
        self.both(self.d[6], "10", "10")
        self.night(self.d[5], ("9400", 5, 1000))
        self.assertEqual(self.btotal(item=self.a), D("5"))
        self.assertEqual(self.btotal(item=self.b), D("10"))

    def test_group_total_judged_real_share_and_far(self):
        self.both(self.d[6], "10", "10")
        self.night(self.d[5], ("9400", 10, 1000))                       # expected a 4, b 6
        self.all_nights(self.d[4], self.d[4])
        self.both(self.d[4], "8", "1")                                  # real use: a 2, b 9 → total 11 (1 short)
        r = swap.group_report(self.f, self.g)
        self.assertEqual(r.diff, D("-1"))
        real = {l.item.pk: l.real for l in r.lines}
        self.assertEqual(real[self.a.pk], D("18.2"))
        self.assertTrue(r.any_far)
        s = stock.load(self.f, [self.a])[self.a.pk]
        self.assertEqual(stock.diff_view(s, s.counts[self.d[4]]), {"note": "شمرده شد"})   # never per item

    def test_back_waste_stored_then_counts_back_when_linked(self):
        self.both(self.d[6], "10", "10")
        self.night(self.d[5], ("9400", 5, 1000))
        swap.save_back_waste(req(self.mf), self.f, day=self.d[5], kg=D("2"))
        self.all_nights(self.d[4], self.d[4])
        self.both(self.d[4], "6", "7")                                   # 2 kg less than computed (7 + 8)
        self.assertEqual(swap.group_report(self.f, self.g).diff, D("-2"))      # not linked: deducts nothing
        swap.link_back_waste(req(self.owner), self.g)
        r = swap.group_report(self.f, self.g)
        self.assertEqual((r.diff, r.back_kg), (D("0"), D("2")))                # linked later: counted back

    def test_one_branch_never_touches_another(self):
        parts.set_place_on(req(self.owner), self.br["shahin"], True)
        swap.link_back_waste(req(self.owner), self.g)
        self.both(self.d[6], "10", "10")
        swap.save_back_waste(req(self.mgr["shahin"]), self.br["shahin"], day=self.d[5], kg=D("3"))
        self.all_nights(self.d[5], self.d[4])
        self.both(self.d[4], "10", "10")
        self.assertEqual(swap.group_report(self.f, self.g).diff, D("0"))
        with self.assertRaises(PermissionDenied):
            swap.save_back_waste(req(self.mgr["shahin"]), self.f, day=self.d[5], kg=D("1"))

    def test_owner_only_and_staff_never_see_the_group(self):
        for u in (self.cm, self.partner, self.acct, self.mf):
            self.login(u)
            self.assertEqual(self.client.get("/warehouse/swaps/").status_code, 404)
            self.assertIn(self.client.post("/warehouse/swaps/", {"act": "new"}).status_code, (403, 404))
            with self.assertRaises(PermissionDenied):
                swap.save_group(req(u), name="x", members=[(self.a, None), (self.b, None)])
            with self.assertRaises(PermissionDenied):
                swap.link_back_waste(req(u), None)
        self.both(self.d[6], "10", "10")
        self.login(self.mf)
        for url in ("/warehouse/fatemi/stock/?g=cold", "/warehouse/fatemi/count/?g=cold", "/warehouse/fatemi/waste/?kind=back",
                    f"/warehouse/fatemi/stock/{self.a.key}/"):
            body = self.client.get(url).content.decode()
            self.assertNotIn("گروه ساختگی", body, url)
            self.assertNotIn("٪", body.split("<main", 1)[1], url)
        self.login(self.owner)
        page = self.client.get("/warehouse/swaps/").content.decode()
        self.assertIn("گروه ساختگی", page)

    def test_a_member_taken_out_is_switched_off_never_deleted(self):
        from .models_swap import SwapMember
        c = Item.objects.create(key="t-swap-d", name="مرغ ساختگی ت", unit="kg", group_id="cold")
        swap.save_group(req(self.owner), self.g, name="گروه ساختگی", members=[(self.a, D(50)), (c, D(50))])
        row = SwapMember.objects.get(item=self.b)
        self.assertFalse(row.active)                                   # kept, switched off
        self.assertNotIn(self.b.pk, swap.shares())
        g2 = swap.save_group(req(self.owner), name="دوم", members=[(self.b, None), (Item.objects.get(key="loin"), None)])
        self.assertTrue(SwapMember.objects.get(item=self.b, group=g2).active)   # free again for another group

    def test_an_item_in_one_group_only_and_two_items(self):
        c = Item.objects.create(key="t-swap-c", name="مرغ ساختگی پ", unit="kg", group_id="cold")
        with self.assertRaises(BusinessError):
            swap.save_group(req(self.owner), name="دوم", members=[(self.a, None), (c, None)])
        with self.assertRaises(BusinessError):
            swap.save_group(req(self.owner), name="سوم", members=[(c, None)])

    def test_manager_enters_back_waste_kg_only_void_restore(self):
        self.login(self.mf)
        r = self.client.post("/warehouse/fatemi/waste/", {"kind": "back", "act": "back", "day": "", "kg": "۱٫۵"})
        self.assertEqual(r.status_code, 200)                              # day required
        from apps.core import jalali
        r = self.client.post("/warehouse/fatemi/waste/", {"kind": "back", "act": "back",
                                                          "day": jalali.format_input(self.today), "kg": "۱٫۵"})
        self.assertEqual(r.status_code, 302)
        w = BackWaste.objects.get(location=self.f)
        self.assertEqual(w.kg, D("1.5"))
        swap.void_back_waste(req(self.mf), w, "اشتباه")
        swap.restore_back_waste(req(self.owner), w)
        w.refresh_from_db()
        self.assertFalse(w.is_void)
        self.assertEqual(self.client.get("/warehouse/central_kitchen/waste/?kind=back").status_code, 404)
