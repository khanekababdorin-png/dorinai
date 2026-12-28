"""T-102 part 5 (D-120): the T-101 mismatch guard holds in the REVERSE direction too — the owner's ✎ on the central
payment or the barat of an old mismatched document (even a note-only save) and the central page edit of a card
«پرداخت بدهی به مرکزی» are refused; all three records, the card, the branch debt and the supplier balance stay.
Invented amounts only."""
from datetime import timedelta

from apps.branch.models import Expense
from apps.central import services as central
from apps.central.models import CentralPayment
from apps.core import jalali
from apps.owner import record_edit as re_
from apps.parties.models import Barat
from apps.parties.tests_t013_flow import BRANCHES, D, req

from .tests_t101 import AMOUNT, D2, DI, Base


class ReverseMismatchGuardTests(Base):
    def make_mismatch(self, code, how):
        b = self.pay(code)
        if how == "amount":
            CentralPayment.objects.filter(pk=b.central_payment_id).update(amount=1_800_000)
            Barat.objects.filter(pk=b.pk).update(amount=1_800_000)
        else:
            CentralPayment.objects.filter(pk=b.central_payment_id).update(paid_on=D2)
            Barat.objects.filter(pk=b.pk).update(barat_date=D2)
        e = Expense.objects.get(pk=b.expense_id)
        self.assertTrue(central.doc_mismatch(e))
        return Barat.objects.get(pk=b.pk), e

    def records(self, b):
        b = Barat.objects.get(pk=b.pk)
        p = CentralPayment.objects.get(pk=b.central_payment_id)
        e = Expense.objects.get(pk=b.expense_id)
        return [(x.amount, getattr(x, "barat_date", None) or getattr(x, "paid_on", None)
                 or x.expense_date, x.is_void, getattr(x, "note", None) or getattr(x, "description", ""))
                for x in (e, p, b)]

    def pencil_post(self, obj, **changes):
        """The owner's ✎ save; returns the response (200 = refused with a message)."""
        self.login(self.owner)
        obj.refresh_from_db()
        data = {"save": "1", "next": "/"}
        for f in re_.editable_fields(type(obj)):
            v = changes.get(f, getattr(obj, f))
            if isinstance(v, bool):
                if v:
                    data[f] = "on"
                continue
            if hasattr(v, "isoformat"):
                v = v.isoformat()
            data[f] = "" if v is None else str(v)
        return self.client.post(f"/owner/record/{re_.key_for(obj)}/{obj.pk}/", data)

    def test_owner_pencil_on_payment_and_barat_refused(self):
        for code in BRANCHES:
            for how in ("amount", "date"):
                for target in ("payment", "barat"):
                    for change in ("note", "amount"):
                        with self.subTest(code=code, how=how, target=target, change=change):
                            b, e = self.make_mismatch(code, how)
                            before, figs = self.records(b), self.figures(code)
                            obj = b if target == "barat" else CentralPayment.objects.get(pk=b.central_payment_id)
                            kw = {"note": "فقط یادداشت"} if change == "note" else {"amount": 1_500_000}
                            r = self.pencil_post(obj, **kw)
                            self.assertEqual(r.status_code, 200)
                            self.assertContains(r, "مبلغ درست را انتخاب کنید")
                            self.assertEqual(self.records(b), before)
                            self.assertEqual(self.figures(code), figs)
                            Expense.objects.filter(pk=e.pk).update(is_void=True)   # out of the next round's list
                            CentralPayment.objects.filter(pk=b.central_payment_id).update(is_void=True)
                            Barat.objects.filter(pk=b.pk).update(is_void=True)

    def test_matching_document_still_edits_from_payment(self):
        for code in BRANCHES:
            base = self.figures(code)
            b = self.pay(code)
            p = CentralPayment.objects.get(pk=b.central_payment_id)
            r = self.pencil_post(p, note="یادداشت تازه")
            self.assertEqual(r.status_code, 302)
            r = self.pencil_post(p, amount=1_300_000)
            self.assertEqual(r.status_code, 302)
            self.assert_doc(b, 1_300_000, D)
            self.assert_figures(code, base, 1_300_000)

    def card_payment(self, code, user=None):
        loc = self.locs[code]
        src, _ = self.bank_source(loc)
        self.n += 1
        return central.pay_direct(req(user or self.mgr[code]), location=loc, day=D, method=central.DIRECT_CARD,
                                  amount=AMOUNT, source=src, client_token=f"t102-{self.n}")

    def test_central_page_edit_of_mismatched_card_payment_refused(self):
        for code in BRANCHES:
            for user in (self.mgr[code], self.owner):
                with self.subTest(code=code, user=user.username):
                    p = self.card_payment(code)
                    CentralPayment.objects.filter(pk=p.pk).update(amount=1_800_000)   # an old record
                    p.refresh_from_db()
                    e = Expense.objects.get(pk=p.expense_id)
                    self.assertTrue(central.doc_mismatch(e))
                    figs = self.figures(code)
                    snap = (e.amount, e.expense_date, e.is_void, p.amount, p.paid_on, p.is_void)
                    self.login(user)
                    r = self.client.post(f"/branch/{code}/central/payments/{p.pk}/edit/",
                                         {"amount": "1,900,000", "date": DI, "note": "x"})
                    self.assertIn(r.status_code, (200, 302))
                    e.refresh_from_db()
                    p.refresh_from_db()
                    self.assertEqual((e.amount, e.expense_date, e.is_void, p.amount, p.paid_on, p.is_void), snap)
                    self.assertEqual(self.figures(code), figs)
                    with self.assertRaises(central.BusinessError):
                        central.edit_direct(req(user), p, amount=1_900_000, day=D, note="")
                    Expense.objects.filter(pk=e.pk).update(is_void=True)
                    CentralPayment.objects.filter(pk=p.pk).update(is_void=True)

    def test_matching_card_payment_still_edits_from_central_page(self):
        code = "shahin"
        p = self.card_payment(code)
        central.edit_direct(req(self.mgr[code]), p, amount=1_600_000, day=D + timedelta(days=1), note="")
        p.refresh_from_db()
        e = Expense.objects.get(pk=p.expense_id)
        self.assertEqual((e.amount, e.expense_date), (1_600_000, D + timedelta(days=1)))
        self.assertEqual((p.amount, p.paid_on), (1_600_000, e.expense_date))
        self.assertEqual(jalali.format_input(D), DI)
