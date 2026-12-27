"""T-093b (owner, D-112): the stock of CENTRAL — read from purchases, branch invoices, returns, waste and counts; the
count as the new base (like a card's real balance), late entries, «شروع از این موجودی», delete + restore, «مرجوعی بار»
with an item, access per role by direct address, and no money effect. INVENTED numbers and neutral names only."""
import datetime
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.branch.services import BusinessError
from apps.central import services as central
from apps.central.models import CentralInvoice
from apps.core import jalali
from apps.core.models import AuditLog, DeletedRecord, Location
from apps.owner import delete as od
from apps.parties import services as parties
from apps.parties.models import CounterpartyEntry

from . import services, stock
from .models import Item, StockCount, StockStart, StockWaste
from .tests_t093a import Base as Base93, L, R, req

T = stock.Typed


def T1(full, partial="0", size="10"):
    """A complete count; `partial=None` = the field was left empty."""
    return T([(D(size).quantize(stock.Q3), full)], None if partial is None else D(partial))


class Base(Base93):
    def setUp(self):
        super().setUp()
        self.kitchen = Location.objects.get(kind="kitchen", is_active=True)
        self.d = [self.today - datetime.timedelta(days=n) for n in range(12)]          # d[3] = three days ago
        self.version(self.plain, pack_kg=D("10"))
        self.version(self.breast, pack_kg=D("10"))
        for a in (self.acc, self.acc2):                  # real debts, so «no money changed» is really compared
            parties.set_opening(req(self.owner), acc=a, direction="we_owe", amount=5000, start_date=self.d[11], note="آزمون")

    def s(self, item=None):
        item = item or self.plain
        return stock.load(self.kitchen, [item])[item.pk]

    def total(self, day=None, item=None):
        return self.s(item).state(day or self.today).total

    def cnt(self, day, full, partial="0", item=None, user=None, size="10"):
        stock.save_counts(req(user or self.cm), self.kitchen, day, {item or self.plain: T1(full, partial, size)})
        return StockCount.objects.get(item=item or self.plain, day=day, is_void=False)

    def purchase(self, day, kg, item=None, **kw):
        """`kg` raw; the yield is 50 %, so half of it is ready."""
        return self.buy([R(item_id=(item or self.plain).pk, qty=D(kg), price=1000, **kw)], day=day)

    def sell(self, day, full, partial=None, item=None, confirm=True, code="fatemi"):
        inv = central.save_item_invoice(req(self.cm), location=self.br[code], invoice_date=day, typed_amount=None,
                                        lines=[L((item or self.plain).pk, full, None if partial is None else D(partial))])
        if confirm:
            central.confirm_invoice(req(self.mgr[code]), inv)
        inv.refresh_from_db()
        return inv

    def ret(self, day, amount=700, item=None, kg=None, entry=None, user=None):
        return parties.save_entry(req(user or self.cm), acc=self.acc, entry=entry, kind=CounterpartyEntry.Kind.SUPPLIER_RETURN,
                                  entry_date=day, amount=amount, weight_kg=None if kg is None else D(kg), stock_item=item)

    def money(self):
        """Every balance the stock could touch by mistake."""
        return ([parties.account(a).balance for a in (self.acc, self.acc2)]
                + [central.balance(b).balance for b in self.br.values()])


class ReadingTests(Base):
    def test_nothing_before_the_first_count(self):
        self.purchase(self.d[5], "100")
        self.sell(self.d[4], 2)
        st = self.s().state(self.today)
        self.assertIsNone(st.total)
        self.assertEqual(st.missing, "داده ثبت نشده")
        self.login(self.cm)
        page = self.client.get(f"/warehouse/{self.kitchen.code}/stock/").content.decode()
        self.assertIn("داده ثبت نشده", page)

    def test_every_source_moves_the_stock_once(self):
        self.cnt(self.d[6], 10)                                         # 100 kg
        self.purchase(self.d[5], "50")                                  # + 25 ready
        self.sell(self.d[4], 3, "2.5")                                  # − 32.5
        self.ret(self.d[3], item=self.plain, kg="4")                    # − 4
        stock.save_waste(req(self.cm), self.kitchen, item=self.plain, day=self.d[2], qty=D("1.5"), reason="آزمون")
        self.assertEqual(self.total(self.d[5]), D("125"))
        self.assertEqual(self.total(self.d[4]), D("92.5"))
        self.assertEqual(self.total(), D("87"))

    def test_records_of_the_count_day_are_inside_the_count(self):
        self.purchase(self.d[3], "40")
        self.cnt(self.d[3], 5)
        self.sell(self.d[3], 1)
        self.assertEqual(self.total(), D("50"))

    def test_pending_and_sent_back_invoice_is_on_the_way_and_subtracted(self):
        self.cnt(self.d[4], 10)
        inv = self.sell(self.d[2], 3, confirm=False)
        self.assertEqual((self.total(), self.s().transit["qty"].total), (D("70"), D("30")))
        central.reject_invoice(req(self.mgr["fatemi"]), inv, "تعداد فرق دارد")
        self.assertEqual((self.total(), self.s().transit["qty"].total), (D("70"), D("30")))
        self.login(self.cm)
        self.assertIn("در راه: ۳۰ کیلو", self.client.get(f"/warehouse/{self.kitchen.code}/stock/").content.decode())
        central.save_item_invoice(req(self.cm), location=self.loc, invoice=inv, invoice_date=self.d[2], typed_amount=None,
                                  lines=[L(self.plain.pk, 2, None)])
        central.confirm_invoice(req(self.mgr["fatemi"]), CentralInvoice.objects.get(pk=inv.pk))
        self.assertEqual((self.total(), self.s().transit), (D("80"), None))

    def test_partial_pack_opens_a_full_one_and_packs_are_never_negative(self):
        self.cnt(self.d[4], 3, "2")
        self.sell(self.d[2], 0, "7")
        q = self.s().state(self.today).qty
        self.assertEqual((q.packs, q.loose, q.total), ({D("10.000"): 2}, D("5"), D("25")))
        self.assertEqual(q.packs_text, "۲ بسته + ۵ کیلو")
        self.sell(self.d[1], 3)                                         # more than there is: only the total goes below zero
        q = self.s().state(self.today).qty
        self.assertEqual((q.packs, q.total), ({}, D("-5")))

    def test_old_and_new_pack_size_are_counted_apart(self):
        self.cnt(self.d[6], 4)                                          # 4 × 10
        self.version(self.plain, day=self.d[4], pack_kg=D("12"))
        self.purchase(self.d[3], "48")                                  # 24 ready = 2 × 12
        s = self.s()
        q = s.state(self.today).qty
        self.assertEqual((q.packs, q.total), ({D("10.000"): 4, D("12.000"): 2}, D("64")))
        self.assertEqual(stock.sizes_for(s, self.today), [D("12.000"), D("10.000")])
        self.assertIn("۱۲ کیلویی", q.packs_text)
        stock.save_counts(req(self.cm), self.kitchen, self.d[1], {self.plain: T([(D("12.000"), 1), (D("10.000"), 4)], D(0))})
        c = StockCount.objects.get(day=self.d[1])
        self.assertEqual(self.s().diff(c), D("-12"))
        self.sell(self.today, 2)                                        # 2 × 12, one of them is not there: old packs open
        q = self.s().state(self.today).qty
        self.assertEqual((q.total, all(n > 0 for n in q.packs.values())), (D("28"), True))

    def test_breast_with_its_second_output(self):
        services.save_item(req(self.owner), self.breast, name=self.breast.name, unit="kg", second_output=self.plain)
        self.breast.refresh_from_db()
        self.cnt(self.d[5], 0, "0", item=self.breast)
        self.cnt(self.d[5], 0, "0")
        self.purchase(self.d[3], "100", item=self.breast, second=D("40"))
        full = (self.total(item=self.breast), self.total())
        self.assertEqual(sum(full), D("50"))                            # 100 raw × 50 %: split, never counted twice
        self.assertTrue(all(x > 0 for x in full), full)
        batch = od.delete_record(req(self.owner), CounterpartyEntry.objects.get(kind="invoice"))
        self.assertEqual((self.total(item=self.breast), self.total()), (D(0), D(0)))
        od.restore(req(self.owner), batch)
        self.assertEqual((self.total(item=self.breast), self.total()), full)

    def test_piece_item_and_return_in_kg(self):
        self.version(self.chicken, pack_kg=None, pack_pieces=5, piece_kg=D("2"))
        self.cnt(self.d[4], 3, "2", item=self.chicken, size="5")        # 17 pieces
        self.sell(self.d[3], 1, "1", item=self.chicken)                 # − 6
        self.ret(self.d[2], item=self.chicken, kg="5.8")                # 2.9 → 3 pieces
        self.assertEqual(self.total(item=self.chicken), D("8"))
        with self.assertRaises(BusinessError):
            self.cnt(self.d[1], 0, "1.5", item=self.chicken, size="5")

    def test_missing_ready_count_is_incomplete_not_a_number(self):
        self.version(self.plain, day=self.d[9], yield_kg=None)
        self.cnt(self.d[6], 5)
        self.purchase(self.d[4], "50")                                  # no yield, nothing typed
        st = self.s().state(self.today)
        self.assertEqual((st.total, st.missing), (None, "ناقص"))
        c = self.cnt(self.d[2], 6)
        self.assertIsNone(self.s().diff(c))                              # never a false surplus
        self.assertEqual(self.total(), D("60"))                          # the count is a full base again

    def test_corrected_ready_count_is_used(self):
        self.cnt(self.d[4], 0, "0")
        self.purchase(self.d[3], "100", real_full=4, real_partial=D("6"))
        self.assertEqual(self.total(), D("46"))


class CountTests(Base):
    def test_difference_is_measured_once_and_the_count_is_the_new_base(self):
        first = self.cnt(self.d[6], 10)
        self.assertIsNone(self.s().diff(first))
        self.sell(self.d[5], 2)
        c = self.cnt(self.d[4], 7, "5")
        self.assertEqual(self.s().diff(c), D("-5"))
        c2 = self.cnt(self.d[2], 7, "5")
        self.assertEqual(self.s().diff(c2), D(0))                        # not repeated
        self.assertEqual(self.total(), D("75"))

    def test_late_entry_before_a_count_changes_only_its_difference(self):
        self.cnt(self.d[6], 10)
        c = self.cnt(self.d[3], 8)
        self.assertEqual(self.s().diff(c), D("-20"))
        self.sell(self.d[5], 2)                                          # recorded late
        self.assertEqual(self.s().diff(c), D(0))
        c.refresh_from_db()
        self.assertEqual((c.packs, c.partial, self.total()), ([["10.000", 8]], D(0), D("80")))
        self.purchase(self.d[1], "20")
        self.assertEqual(self.total(), D("90"))

    def test_empty_item_is_not_counted_and_raw_numbers_stay(self):
        self.login(self.cm)
        url = f"/warehouse/{self.kitchen.code}/count/"
        a, b = self.plain, self.breast
        data = {"day": jalali.format_input(self.d[1]), f"s-{a.pk}-0": "10.000", f"p-{a.pk}-0": "۳", f"q-{a.pk}": "",
                f"s-{b.pk}-0": "10.000", f"p-{b.pk}-0": "", f"q-{b.pk}": ""}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        c = StockCount.objects.get()
        self.assertEqual((c.item, c.packs, c.partial), (a, [["10.000", 3]], None))
        self.assertIn("یک خانه خالی ماند", self.client.get(url).content.decode())
        self.assertEqual(self.s().state(self.today).missing, "ناقص")          # the empty field is not zero
        r = self.client.post(url, {"day": jalali.format_input(self.d[1])})
        self.assertEqual((r.status_code, StockCount.objects.count()), (200, 1))
        r = self.client.post(url, {**data, f"q-{a.pk}": "abc"})
        self.assertEqual(r.status_code, 200)
        self.assertIn('role="alert"', r.content.decode())
        r = self.client.post(url, {**data, f"s-{a.pk}-0": "11.000", f"p-{a.pk}-0": "9"})      # an unknown pack size
        self.assertIn("اندازه‌ی بسته", r.content.decode())
        c.refresh_from_db()
        self.assertEqual((c.packs, c.partial), ([["10.000", 3]], None))

    def test_half_filled_count_is_not_zero_and_not_a_base(self):
        self.cnt(self.d[6], 3, "5")
        c = self.cnt(self.d[2], 3, None)                                     # the partial pack was left empty
        self.assertIsNone(self.s().diff(c))                                  # no false shortage of 5
        self.assertEqual(stock.diff_view(self.s(), c), {"note": "ناقص"})
        self.assertEqual(self.total(), D("35"))                              # goes on from the last complete count
        c = self.cnt(self.d[2], 3, "1")
        self.assertEqual((self.s().diff(c), self.total()), (D("-4"), D("31")))
        with self.assertRaises(BusinessError):
            stock.start_from(req(self.owner), self.kitchen, self.d[1], {self.plain: T1(3, None)})

    def test_a_later_pack_size_does_not_touch_a_saved_count(self):
        c = self.cnt(self.d[1], 3)
        stock.save_counts(req(self.owner), self.kitchen, self.d[1], {self.plain: T([(D("12.000"), None), (D("10.000"), 3)], D(0))})
        c.refresh_from_db()
        self.assertEqual((c.packs, c.updated_by), ([["10.000", 3]], None))

    def test_wrong_day_is_refused_never_saved_on_today(self):
        self.login(self.owner)
        a = self.plain
        data = {f"s-{a.pk}-0": "10.000", f"p-{a.pk}-0": "3", f"q-{a.pk}": "0", "action": "confirm", "zero": "1"}
        for day in ("", "1405/99/99"):
            for page in ("count", "start"):
                r = self.client.post(f"/warehouse/{self.kitchen.code}/{page}/", {**data, "day": day})
                self.assertContains(r, "تاریخ نامعتبر است")
        self.assertEqual((StockCount.objects.count(), StockStart.objects.count()), (0, 0))

    def test_second_save_corrects_the_same_count_with_a_log(self):
        self.cnt(self.d[1], 3)
        self.cnt(self.d[1], 4)
        c = StockCount.objects.get()
        self.assertEqual(c.packs, [["10.000", 4]])
        log = AuditLog.objects.get(action="stock.count.update")
        self.assertEqual((log.before["packs"], log.after["packs"]), ([["10.000", 3]], [["10.000", 4]]))
        self.cnt(self.d[1], 4)                                            # unchanged: no new log
        self.assertEqual(AuditLog.objects.filter(action="stock.count.update").count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockCount.objects.create(location=self.kitchen, item=self.plain, day=self.d[1], unit="kg", packs=[], created_by=self.cm)

    def test_no_money_record_is_ever_created(self):
        self.purchase(self.d[6], "100")
        self.sell(self.d[5], 2)
        before, n = self.money(), CounterpartyEntry.objects.count()
        self.cnt(self.d[7], 9)
        c = self.cnt(self.d[2], 1)
        stock.save_waste(req(self.cm), self.kitchen, item=self.plain, day=self.d[2], qty=D("2"), reason="آزمون")
        stock.start_from(req(self.owner), self.kitchen, self.d[1], {self.plain: T1(5)})
        od.delete_record(req(self.owner), c)
        self.assertEqual((self.money(), CounterpartyEntry.objects.count()), (before, n))

    def test_owner_count_is_not_changed_by_the_central_manager(self):
        self.cnt(self.d[1], 3, user=self.owner)
        with self.assertRaises(BusinessError):
            self.cnt(self.d[1], 4)
        self.cnt(self.d[1], 4, user=self.owner)
        self.cnt(self.d[2], 4)
        self.cnt(self.d[2], 6, user=self.owner)                            # the owner edits every record
        self.assertEqual(self.s().counts[self.d[2]].packs, [["10.000", 6]])

    def test_future_day_is_refused_for_the_manager(self):
        with self.assertRaises(BusinessError):
            self.cnt(self.today + datetime.timedelta(days=1), 3)


class WasteAndReturnTests(Base):
    def test_waste_page_edit_and_double_click(self):
        self.cnt(self.d[4], 5)
        self.login(self.cm)
        url = f"/warehouse/{self.kitchen.code}/waste/"
        data = {"item": self.plain.pk, "qty": "۲٫۵", "reason": "آزمون", "day": jalali.format_input(self.d[1]), "client_token": "tok-1"}
        self.client.post(url, data)
        self.client.post(url, data)
        w = StockWaste.objects.get()
        self.assertEqual((w.qty, self.total()), (D("2.5"), D("47.5")))
        r = self.client.post(f"{url}{w.pk}/", {**data, "qty": "4"})
        self.assertEqual((r.status_code, self.total()), (302, D("46")))
        self.assertNotIn("سابقه‌ی اصلاح", self.client.get(f"{url}{w.pk}/").content.decode())
        self.login(self.owner)
        self.assertIn("سابقه‌ی اصلاح", self.client.get(f"{url}{w.pk}/").content.decode())
        for bad in ({"reason": ""}, {"qty": "0"}, {"item": ""}):
            self.assertEqual(self.client.post(url, {**data, "client_token": "x", **bad}).status_code, 200)
        self.assertEqual(StockWaste.objects.count(), 1)

    def test_return_without_item_works_exactly_as_before(self):
        self.cnt(self.d[4], 5)
        self.purchase(self.d[6], "100")
        debt = parties.account(self.acc).balance
        self.ret(self.d[2], amount=700, kg="4")
        self.assertEqual((parties.account(self.acc).balance, self.total()), (debt - 700, D("50")))

    def test_return_with_item_same_debt_and_less_stock(self):
        self.cnt(self.d[4], 5)
        debt = parties.account(self.acc).balance
        e = self.ret(self.d[2], amount=700, item=self.plain, kg="4")
        self.assertEqual((parties.account(self.acc).balance, self.total()), (debt - 700, D("46")))
        self.ret(self.d[2], amount=700, item=self.plain, kg="6", entry=e)
        self.assertEqual((parties.account(self.acc).balance, self.total()), (debt - 700, D("44")))
        self.ret(self.d[2], amount=700, entry=e)                           # item taken out again
        self.assertEqual((parties.account(self.acc).balance, self.total()), (debt - 700, D("50")))
        with self.assertRaises(BusinessError):
            self.ret(self.d[2], item=self.plain)                           # an item needs its weight
        with self.assertRaises(BusinessError):
            self.ret(self.d[2], item=self.additive(), kg="1")

    def test_return_form(self):
        self.cnt(self.d[4], 5)
        self.login(self.cm)
        data = {"form": "return", "ret-account": self.acc.pk, "ret-entry_date": jalali.format_input(self.d[1]),
                "ret-amount": "700", "ret-stock_item": self.plain.pk, "ret-weight_kg": "3"}
        self.assertEqual(self.client.post(reverse("office:purchases"), data).status_code, 302)
        e = CounterpartyEntry.objects.get(kind="supplier_return")
        self.assertEqual((e.stock_item, e.stock_qty, self.total()), (self.plain, D("3"), D("47")))
        r = self.client.post(reverse("office:purchase_edit", args=[e.pk]), {**data, "ret-weight_kg": "5"})
        self.assertEqual((r.status_code, self.total()), (302, D("45")))
        r = self.client.post(reverse("office:purchases"), {**data, "ret-weight_kg": ""})
        self.assertEqual(r.status_code, 200)

    def test_piece_return_without_piece_weight_never_blocks_the_debt(self):
        self.version(self.chicken, pack_kg=None, pack_pieces=5, piece_kg=None)
        self.cnt(self.d[4], 2, item=self.chicken, size="5")
        debt = parties.account(self.acc).balance
        self.ret(self.d[2], amount=700, item=self.chicken, kg="4")
        self.assertEqual(parties.account(self.acc).balance, debt - 700)
        self.assertEqual(self.s(self.chicken).state(self.today).missing, "ناقص")

    def test_counterparty_full_delete_keeps_its_returns_in_the_log(self):
        r = self.ret(self.d[2], item=self.plain, kg="4")
        cp = self.acc.counterparty
        batch = od.delete_record(req(self.owner), r)
        with self.assertRaises(BusinessError):                             # it can still be restored
            parties.hard_delete_counterparty(req(self.owner), cp=cp, reason="آزمون", confirm_name=cp.name)
        od.restore(req(self.owner), batch)
        before = parties.hard_delete_counterparty(req(self.owner), cp=cp, reason="آزمون", confirm_name=cp.name)
        self.assertIn(r.pk, [e["id"] for e in before["entries"]])


class OwnerTests(Base):
    def test_delete_and_restore_move_goods_and_debt_together(self):
        self.cnt(self.d[8], 10)
        p = self.purchase(self.d[6], "100")
        inv = self.sell(self.d[5], 2)
        r = self.ret(self.d[4], amount=700, item=self.plain, kg="4")
        full = (self.money(), self.total())
        self.assertEqual(full[1], D("126"))
        for obj, kg in ((p.entry, D("76")), (inv, D("146")), (r, D("130"))):
            obj.refresh_from_db()
            batch = od.delete_record(req(self.owner), obj)
            self.assertNotEqual(self.money(), full[0])
            self.assertEqual(self.total(), kg)
            od.restore(req(self.owner), batch)
            self.assertEqual((self.money(), self.total()), full)

    def test_return_debt_effect_of_the_owner_delete(self):
        debt = parties.account(self.acc).balance
        r = self.ret(self.d[4], amount=700)
        batch = od.delete_record(req(self.owner), r)
        self.assertEqual(parties.account(self.acc).balance, debt)
        od.restore(req(self.owner), batch)
        self.assertEqual(parties.account(self.acc).balance, debt - 700)

    def test_count_and_waste_delete_page_and_restore(self):
        self.cnt(self.d[6], 10)
        c = self.cnt(self.d[3], 5)
        w = stock.save_waste(req(self.cm), self.kitchen, item=self.plain, day=self.d[2], qty=D("2"), reason="آزمون")
        self.login(self.owner)
        for key, obj, kg in (("stock_count", c, D("98")), ("stock_waste", w, D("50"))):
            url = reverse("owner:record_delete", args=[key, obj.pk])
            self.assertContains(self.client.get(url), "مقدار")
            batch = od.delete_record(req(self.owner), obj)
            self.assertEqual(self.total(), kg)
            self.assertTrue(DeletedRecord.objects.filter(object_id=obj.pk, model=obj._meta.label_lower).exists())
            od.restore(req(self.owner), batch)
            self.assertEqual(self.total(), D("48"))
            obj.refresh_from_db()
        for u in (self.cm, self.partner, self.acct, self.mgr["fatemi"]):
            self.login(u)
            self.client.post(reverse("owner:record_delete", args=["stock_count", c.pk]), {"confirm": "1"})
            c.refresh_from_db()
            self.assertFalse(c.is_void, u.username)

    def test_restore_never_makes_two_counts_of_one_day(self):
        c = self.cnt(self.d[3], 5)
        batch = od.delete_record(req(self.owner), c)
        self.cnt(self.d[3], 6)
        with self.assertRaises(BusinessError):
            od.restore(req(self.owner), batch)
        self.assertEqual(self.total(), D("60"))

    def test_start_of_one_item_and_undo(self):
        self.cnt(self.d[6], 10)
        self.sell(self.d[5], 1)
        old = self.cnt(self.d[3], 2)
        rows = stock.start_preview(req(self.owner), self.kitchen, self.d[2], {self.plain: T1(7)})
        self.assertEqual((rows[0]["old"].total, rows[0]["new"].total, StockStart.objects.count()), (D("20"), D("70"), 0))
        stock.start_from(req(self.owner), self.kitchen, self.d[2], {self.plain: T1(7)})
        self.sell(self.d[2], 1)                                            # that day's records are inside the start
        self.sell(self.d[1], 1)
        self.assertEqual(self.total(), D("60"))
        self.assertIsNone(self.s().diff(old))
        rows = stock.history(self.s(), self.owner)
        self.assertTrue([r for r in rows if r["old"] and r["kind"] == "count"])    # older records stay visible
        c = self.cnt(self.today, 5)
        self.assertEqual(self.s().diff(c), D("-10"))
        st = stock.current_start(self.kitchen, self.plain)
        with self.assertRaises(BusinessError):
            stock.undo_start(req(self.owner), self.kitchen, [st], reason="x", confirm="بله")
        stock.undo_start(req(self.owner), self.kitchen, [st], reason="آزمون", confirm="برگشت")
        self.assertIsNone(stock.current_start(self.kitchen, self.plain))
        self.assertEqual(self.s().diff(c), D("50"))                        # 20 − 10 − 10 = 0, counted 50

    def test_undo_brings_back_the_previous_start(self):
        stock.start_from(req(self.owner), self.kitchen, self.d[5], {self.plain: T1(3)})
        stock.start_from(req(self.owner), self.kitchen, self.d[2], {self.plain: T1(9)})
        stock.undo_start(req(self.owner), self.kitchen, [stock.current_start(self.kitchen, self.plain)], reason="آزمون", confirm="برگشت")
        cur = stock.current_start(self.kitchen, self.plain)
        self.assertEqual((cur.day, self.total(), stock.can_undo(cur)), (self.d[5], D("30"), False))

    def test_whole_place_from_zero_page_and_undo(self):
        self.cnt(self.d[4], 10)
        self.login(self.owner)
        url = f"/warehouse/{self.kitchen.code}/start/"
        data = {"day": jalali.format_input(self.d[1]), "zero": "1", f"s-{self.breast.pk}-0": "10.000", f"p-{self.breast.pk}-0": "4"}
        self.assertContains(self.client.post(url, {**data, "action": "preview"}), "هنوز ثبت نشده")
        self.assertEqual(StockStart.objects.count(), 0)
        self.assertEqual(self.client.post(url, {**data, "action": "confirm"}).status_code, 302)
        n = Item.objects.filter(group="cold", is_active=True).count()
        self.assertEqual((StockStart.objects.count(), self.total(), self.total(item=self.breast)), (n, D(0), D("40")))
        self.client.post(url, {"action": "undo", "reason": "آزمون", "confirm": "برگشت"})
        self.assertEqual((StockStart.objects.filter(superseded_at__isnull=True).count(), self.total()), (0, D("100")))
        # without «zero»: only the items with a typed stock start (every field of it filled)
        self.client.post(url, {"day": jalali.format_input(self.d[1]), "action": "confirm", f"s-{self.breast.pk}-0": "10.000",
                               f"p-{self.breast.pk}-0": "4", f"q-{self.breast.pk}": "0"})
        self.assertEqual(list(StockStart.objects.filter(superseded_at__isnull=True).values_list("item", flat=True)), [self.breast.pk])

    def test_unit_of_a_counted_item_does_not_change(self):
        self.cnt(self.d[1], 3)
        with self.assertRaises(BusinessError):
            services.save_item(req(self.owner), self.plain, name=self.plain.name, unit="piece")
        self.purchase(self.d[1], "10", item=self.breast)                    # a purchase in kg locks it too
        with self.assertRaises(BusinessError):
            services.save_item(req(self.owner), self.breast, name=self.breast.name, unit="piece")

    def test_owner_window(self):
        # T-099 (owner): central's stock moved to «موجودی همه‌جا», its shortage to «کسری و اضافه», the reminder stays on
        # the count page of each place
        self.login(self.owner)
        count_url = f"/warehouse/{self.kitchen.code}/count/?g=cold"
        self.assertContains(self.client.get(count_url), "هنوز شمارشی ثبت نشده است")
        self.cnt(self.d[11], 10, user=self.owner)
        self.sell(self.d[10], 1)
        self.cnt(self.d[9], 8, user=self.owner)
        self.assertIn("۸۰ کیلو", self.client.get("/warehouse/all/").content.decode())
        self.assertIn("۱۰ کیلو کسری", self.client.get("/warehouse/diffs/").content.decode())
        self.assertIn("۹ روز گذشته", self.client.get(count_url).content.decode())
        self.assertIn("۹ روز پیش", self.client.get("/", follow=True).content.decode())
        self.cnt(self.d[7], 8, user=self.owner)
        self.assertNotIn("روز گذشته", self.client.get(count_url).content.decode())      # 7 days: not yet

class AccessTests(Base):
    def setUp(self):
        super().setUp()
        self.c = self.cnt(self.d[2], 3)
        self.w = stock.save_waste(req(self.cm), self.kitchen, item=self.plain, day=self.d[1], qty=D("1"), reason="آزمون")
        self.k = f"/warehouse/{self.kitchen.code}/"
        self.pages = {"place": self.k, "stock": self.k + "stock/", "item": self.k + f"stock/{self.plain.key}/",
                      "count": self.k + "count/", "waste": self.k + "waste/", "edit": self.k + f"waste/{self.w.pk}/",
                      "start": self.k + "start/", "start1": self.k + f"start/{self.plain.key}/"}

    def test_direct_addresses_per_role(self):
        see = {self.owner: set(self.pages), self.cm: set(self.pages) - {"start", "start1"},
               self.partner: {"place", "stock", "item", "count", "waste"}, self.acct: {"stock", "item"},
               **{m: set() for m in self.mgr.values()}}
        for u, ok in see.items():
            self.login(u)
            for name, url in self.pages.items():
                code = self.client.get(url).status_code
                if name in ok:
                    self.assertEqual(code, 200, (u.username, name))
                else:
                    self.assertIn(code, (403, 404), (u.username, name))

    def test_nobody_else_writes(self):
        data = {"day": jalali.format_input(self.today), "item": self.plain.pk, "qty": "1", "reason": "x", "action": "confirm",
                "zero": "1", f"s-{self.plain.pk}-0": "10.000", f"p-{self.plain.pk}-0": "9"}
        n = (StockCount.objects.count(), StockWaste.objects.count(), StockStart.objects.count())
        for u in (self.partner, self.acct, *self.mgr.values()):
            self.login(u)
            for url in self.pages.values():
                self.client.post(url, data)
        self.login(self.cm)
        for name in ("start", "start1", "place", "stock", "item"):
            self.assertIn(self.client.post(self.pages[name], data).status_code, (403, 404), name)
        self.assertEqual((StockCount.objects.count(), StockWaste.objects.count(), StockStart.objects.count()), n)
        self.w.refresh_from_db()
        self.assertEqual(self.w.qty, D("1"))
        for u in (self.cm, self.partner, self.acct, self.mgr["fatemi"]):
            with self.assertRaises(PermissionDenied):
                stock.start_from(req(u), self.kitchen, self.d[1], {self.plain: T1(1)})

    def test_branches_stay_the_preview(self):
        # T-094: a branch whose owner switch is off (Shahin) stays the preview; Fatemi is live (tests_t094)
        shahin = Location.objects.get(code="shahin")
        mgr = self.mgr["shahin"]
        for u in (self.owner, mgr):
            self.login(u)
            for page in ("stock", "count", "waste"):
                r = self.client.get(f"/warehouse/shahin/{page}/")
                self.assertIn("به‌زودی", r.content.decode())
                self.assertEqual(self.client.post(f"/warehouse/shahin/{page}/", {"x": "1"}).status_code, 403)
            self.assertEqual(self.client.get("/warehouse/shahin/start/").status_code, 404)
        with self.assertRaises(BusinessError):
            stock.load(shahin, [self.plain])

    def test_no_yield_additive_or_price_on_central_pages(self):
        a = self.additive("افزودنی ۱")
        self.version(self.plain, day=self.d[3], yield_kg=D("61.234"), overhead=98765, rows=[(a, D("7"))])
        self.purchase(self.d[1], "100")
        for u in (self.cm, self.partner, self.acct):
            self.login(u)
            for name in ("stock", "item", "count", "waste"):
                if u == self.acct and name in ("count", "waste"):
                    continue
                page = self.client.get(self.pages[name]).content.decode()
                page = page[page.index("<main"):]
                for secret in ("98765", "۹۸٬۷۶۵", "افزودنی ۱", "بازده", "پیچ تنظیم", "سهم هزینه", "ریال"):
                    self.assertNotIn(secret, page, (u.username, name, secret))

    def test_central_manager_does_not_touch_an_owner_waste(self):
        w = stock.save_waste(req(self.owner), self.kitchen, item=self.plain, day=self.d[1], qty=D("1"), reason="آزمون")
        self.login(self.cm)
        self.assertEqual(self.client.get(self.k + f"waste/{w.pk}/").status_code, 404)
        self.assertNotIn(f"waste/{w.pk}/", self.client.get(self.pages["waste"]).content.decode())
