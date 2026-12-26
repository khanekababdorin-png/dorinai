"""T-095 (owner) part F — «بدون هزینه» on an item invoice (owner only: stock moves, amount 0, no debt, marked on both
sides, logged, undone) and the forgotten-load hint (neutral, nothing saved). Invented amounts only."""
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied

from apps.branch.services import BusinessError
from apps.central import services as central
from apps.central.models import CentralInvoice
from apps.core.models import AuditLog

from . import hints
from .tests_t093a import L, req
from .tests_t094 import Base, SalesBase


class NoChargeTests(Base):
    def free(self, user=None, inv=None, flag=True, day=None):
        return central.save_item_invoice(req(user or self.owner), location=self.f, invoice=inv, invoice_date=day or self.d[3],
                                         lines=[L(self.plain.pk, 2, None)], typed_amount=None, no_charge=flag)

    def test_owner_free_invoice_moves_stock_no_debt_logged_undo(self):
        before = central.balance(self.f).balance
        self.bcnt(self.d[5], 1)
        inv = self.free()
        self.assertEqual((inv.amount, inv.no_charge, inv.status), (0, True, CentralInvoice.Status.CONFIRMED))
        self.assertEqual(central.balance(self.f).balance, before)               # no debt
        self.assertEqual(self.btotal(), D("30"))                                # 1 + 2 packs of 10 kg in stock
        self.assertTrue(AuditLog.objects.filter(summary__contains="بدون هزینه").exists())
        inv = self.free(inv=inv, flag=False)                                    # undo = the normal amount again
        self.assertFalse(inv.no_charge)
        self.assertGreater(inv.amount, 0)
        self.assertEqual(central.balance(self.f).balance, before + inv.amount)
        self.assertEqual(self.btotal(), D("30"))                                # the goods were counted once

    def test_only_the_owner(self):
        with self.assertRaises((BusinessError, PermissionDenied)):
            self.free(user=self.cm)
        inv = self.free()
        # the central side never turns it into a charged invoice nor proposes a change of it
        with self.assertRaises(BusinessError):
            central.propose_item_change(req(self.cm), inv, invoice_date=inv.invoice_date, lines=[L(self.plain.pk, 3, None)])

    def test_marked_on_both_sides(self):
        inv = self.free()
        self.login(self.mf)
        self.assertIn("بدون هزینه", self.client.get(f"/branch/fatemi/central/invoices/{inv.pk}/").content.decode())
        self.login(self.cm)
        self.assertIn("بدون هزینه", self.client.get("/central-office/fatemi/").content.decode())

    def test_generic_editor_never_touches_the_flag(self):
        """finance review: the ✎ editor has no «بدون هزینه» field and refuses a change of it (also for the owner)."""
        import copy
        from apps.owner.record_edit import SKIP
        self.assertIn("no_charge", SKIP)
        inv = self.free()
        new = copy.copy(inv)
        new.no_charge, new.amount = False, 5000
        with self.assertRaises(BusinessError):
            central.check_item_record_edit(inv, new, self.owner)
        plain = copy.copy(inv)
        plain.no_charge, plain.amount = True, 5000
        with self.assertRaises(BusinessError):
            central.check_item_record_edit(inv, plain, self.owner)

    def test_not_in_the_owners_changed_list(self):
        from . import services
        self.free()
        self.assertEqual(services.changed_invoices(), [])


class ForgottenLoadTests(SalesBase):
    def test_low_stock_after_sales_without_a_load(self):
        self.bcnt(self.d[6], 0, "2")
        self.night(self.d[5], ("9001", 2, 1000))                               # 2 kg sold: stock 0
        rows = hints.missing_loads(self.f)
        self.assertIn(self.plain.pk, [r["item"].pk for r in rows])
        self.login(self.cm)
        page = self.client.get("/central-office/fatemi/").content.decode()
        self.assertIn("احتمالاً باری ثبت نشده", page)
        self.assertFalse(CentralInvoice.objects.filter(location=self.f).exists())     # nothing saved by itself
        self.login(self.mf)
        self.assertNotIn("احتمالاً باری ثبت نشده", self.client.get("/branch/fatemi/central/").content.decode())

    def test_no_hint_when_a_load_is_recorded(self):
        self.bcnt(self.d[6], 0, "2")
        self.sell(self.d[5], 1)
        self.night(self.d[4], ("9001", 2, 1000))
        self.assertNotIn(self.plain.pk, [r["item"].pk for r in hints.missing_loads(self.f)])

    def test_central_shortage_equal_to_branch_surplus(self):
        self.cnt(self.d[8], 5)                                                   # central 50
        self.bcnt(self.d[8], 1)                                                  # branch 10
        self.all_nights(self.d[7], self.d[6])
        self.cnt(self.d[6], 4)                                                   # central: 10 short
        self.bcnt(self.d[6], 2)                                                  # branch: 10 more
        rows = hints.count_matches(self.f)
        self.assertEqual([(r["item"].pk, r["qty"]) for r in rows], [(self.plain.pk, D("10"))])
