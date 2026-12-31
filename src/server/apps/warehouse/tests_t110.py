"""T-110 part A (D-130): goods invoices of a branch — access, money once, never twice, stock, warnings. Invented data."""
import datetime

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.branch.models import Expense
from apps.core import jalali
from apps.core.tests_t109_data import build, req
from apps.owner import delete as owner_delete
from apps.parties import services as ps
from apps.parties.models import CounterpartyEntry as CE
from . import bought as svc, stock
from .models import BranchInvoice, BranchInvoiceLine, Item, ItemGroup

M = 1_000_000


class Base:
    @classmethod
    def setUpTestData(cls):
        cls.x = x = build(passwords=False)
        cls.loc, cls.mgr, cls.day = x.br["fatemi"], x.mgr["fatemi"], x.days[1]
        cls.src = x.src["fatemi"][0]
        cls.acc = x.branch_accs["fatemi"][-1]
        group = ItemGroup.objects.create(code="t110-goods", name="گروه آزمایشی")
        cls.item = Item.objects.create(group=group, name="لیموی آزمایشی", unit=Item.Unit.KG)

    def url(self, name, *args):
        return reverse(f"warehouse:{name}", args=[self.loc.code, *args])

    def data(self, **kw):
        d = {"account": self.acc.pk, "invoice_date": jalali.format_input(self.day), "number": "", "b_item": [self.item.pk],
             "b_name": [""], "b_packs": [""], "b_content": [""], "b_loose": ["10"], "b_price": ["150,000"], "b_per": ["unit"]}
        d.update(kw)
        return d

    def add(self, who=None, choice="", **kw):
        """Through the service: `price` × 10 kg."""
        price = kw.pop("price", 150_000)
        args = {"account_id": self.acc.pk, "day": self.day, "rows": [svc.RowIn(item_id=self.item.pk, loose=svc.Decimal(10), price=price)]}
        args.update(kw)
        return svc.save(req(who or self.mgr), self.loc, choice=choice, **args)


class Access:
    def test_who_opens_what(self):
        inv = self.add(self.x.acct)
        for who, code in ((self.x.owner, 200), (self.x.partner, 200), (self.x.acct, 200), (self.mgr, 200),
                          (self.x.mgr["shahin"], 404), (self.x.cm, 404)):
            self.client.force_login(who)
            for u in (self.url("bought"), self.url("bought_one", inv.pk)):
                self.assertEqual(self.client.get(u).status_code, code, (who.username, u))
        self.client.force_login(self.x.partner)
        for name, args in (("bought_new", ()), ("bought_void", (inv.pk,)), ("bought_money", (inv.pk,)), ("bought_mark", (inv.pk,))):
            self.assertEqual(self.client.post(self.url(name, *args), {"reason": "x", "act": "unpaid"}).status_code, 403, name)
        self.client.force_login(self.x.acct)
        self.assertIn(self.client.post(self.url("bought_money", inv.pk), {"act": "unpaid"}).status_code, (403, 404))
        inv.refresh_from_db()
        self.assertEqual((inv.is_void, inv.entry_id, inv.expense_id), (False, None, None))

    def test_owner_switch_changes_new_entries_only(self):
        inv = self.add(self.x.acct)
        svc.set_who(req(self.x.owner), self.loc, "manager")
        self.client.force_login(self.x.acct)
        self.assertEqual(self.client.get(self.url("bought_new")).status_code, 403)
        self.assertEqual(self.client.get(self.url("bought_edit", inv.pk)).status_code, 200)
        svc.set_who(req(self.x.owner), self.loc, "accountant")
        self.client.force_login(self.mgr)
        self.assertEqual(self.client.get(self.url("bought_new")).status_code, 403)
        self.client.force_login(self.x.acct)
        self.assertEqual(self.client.post(self.url("bought_setting"), {"who": "both"}).status_code in (302, 403, 404), True)
        self.assertEqual(svc.setting(self.loc).who, "accountant")

    def test_others_records_are_not_editable(self):
        inv = self.add(self.mgr, "unpaid")
        self.client.force_login(self.x.acct)
        self.assertEqual(self.client.get(self.url("bought_edit", inv.pk)).status_code, 403)


class Form:
    def test_paid_makes_one_expense_and_a_second_tap_nothing(self):
        self.client.force_login(self.mgr)
        d = self.data(money="paid", source=self.src.pk, client_token="t110-1")
        n = Expense.objects.count()
        for _ in range(2):
            self.assertEqual(self.client.post(self.url("bought_new"), d).status_code, 302)
        inv = BranchInvoice.objects.get()
        self.assertEqual((Expense.objects.count() - n, inv.total, inv.expense.amount), (1, 1_500_000, 1_500_000))
        self.assertEqual(inv.expense.description, self.acc.counterparty.name)

    def test_accountant_waits_and_cannot_pay(self):
        self.client.force_login(self.x.acct)
        self.client.post(self.url("bought_new"), self.data())
        self.assertEqual(svc.state_of(BranchInvoice.objects.get()), svc.WAITING)
        r = self.client.post(self.url("bought_new"), self.data(money="paid", source=self.src.pk, number="9"))
        self.assertNotEqual(r.status_code, 302)
        self.assertEqual(BranchInvoice.objects.count(), 1)

    def test_errors_keep_the_page_and_write_nothing(self):
        self.client.force_login(self.mgr)
        future = jalali.format_input(self.x.today + datetime.timedelta(days=1))
        cold = Item.objects.filter(group__code=ItemGroup.COLD).first()
        for bad in ({"b_loose": ["x"]}, {"b_price": [""]}, {"invoice_date": future}, {"money": "paid"}, {"b_item": [cold.pk]},
                    {"discount": "2,000,000"}):
            r = self.client.post(self.url("bought_new"), self.data(**{"money": "unpaid", **bad}))
            self.assertEqual(r.status_code, 200, bad)
            self.assertContains(r, "msg--error")
        self.assertFalse(BranchInvoice.objects.exists())

    def test_look_shows_total_recent_and_never_central_prices(self):
        self.add(self.mgr, "unpaid", number="77")
        self.client.force_login(self.x.acct)
        d = self.client.get(self.url("bought_look"), self.data(discount="100,000", delivery="50,000")).json()
        self.assertIn("1٬450٬000".translate(str.maketrans("0123456789٬", "۰۱۲۳۴۵۶۷۸۹٬")), d["total"].translate(
            str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")))
        self.assertIn("همین است", d["html"])
        keys = set().union(*svc.catalog(self.loc))
        self.assertEqual(keys, {"id", "name", "unit", "pack", "content", "last", "per"})

    def test_pages_open_for_every_role(self):
        inv = self.add(self.x.acct)
        self.add(self.mgr, "paid", source=self.src, price=90_000)
        for who in (self.x.owner, self.x.acct, self.mgr):
            self.client.force_login(who)
            for u in (self.url("bought") + "?all=1", self.url("bought_new"), self.url("bought_one", inv.pk)):
                self.assertEqual(self.client.get(u).status_code, 200, u)
            self.assertEqual(self.client.get(reverse("warehouse:bought_home")).status_code, 302 if who == self.mgr else 200)


class Money:
    def test_unpaid_is_one_debt(self):
        before = CE.objects.filter(account=self.acc, is_void=False).count()
        inv = self.add(self.x.acct, number="12")
        svc.decide(req(self.mgr), inv, "unpaid")
        self.assertTrue(svc.decide(req(self.mgr), inv, "unpaid").is_repeat)
        self.assertEqual(CE.objects.filter(account=self.acc, is_void=False).count(), before + 1)

    def test_linked_record_is_never_touched(self):
        from apps.finance.cards import create_expense
        e = create_expense(req(self.mgr), self.loc, source=self.src, day=self.day, amount=1_600_000, category="",
                           description=self.acc.counterparty.name)
        inv = self.add(self.x.acct, f"link:expense:{e.pk}")
        self.assertEqual((svc.state_of(inv), svc.linked_diff(inv)), (svc.LINKED, 100_000))
        with self.assertRaises(svc.BusinessError):                     # the rest of that expense is only 100,000
            self.add(self.x.acct, f"link:expense:{e.pk}", number="2")
        svc.void(req(self.x.acct), inv, "اشتباه")
        e.refresh_from_db()
        self.assertEqual((e.is_void, e.amount), (False, 1_600_000))

    def test_accountant_edit_waits_for_a_new_confirmation(self):
        inv = self.add(self.x.acct)
        svc.decide(req(self.mgr), inv, "paid", source=self.src)
        inv = self.add(self.x.acct, inv=BranchInvoice.objects.get(pk=inv.pk), price=200_000)
        inv = BranchInvoice.objects.get(pk=inv.pk)
        self.assertEqual((inv.total, inv.expense.amount, svc.needs_confirm(inv)), (2 * M, 1_500_000, True))
        self.assertEqual(svc.waiting_counts([self.loc]), {self.loc.pk: 1})
        svc.decide(req(self.mgr), inv, "again")
        inv = BranchInvoice.objects.get(pk=inv.pk)
        self.assertEqual((inv.expense.amount, svc.needs_confirm(inv)), (2 * M, False))
        with self.assertRaises(svc.BusinessError):
            svc.void(req(self.x.acct), inv, "اشتباه")

    def test_made_money_changes_only_with_its_invoice(self):
        inv = self.add(self.mgr, "unpaid")
        with self.assertRaises(svc.BusinessError):
            ps.void_entry(req(self.x.owner), inv.entry, "x")
        paid = self.add(self.mgr, "paid", source=self.src, price=70_000)
        from apps.central.services import check_expense_change
        with self.assertRaises(svc.BusinessError):
            check_expense_change(paid.expense, voiding=True, user=self.x.owner)
        self.client.force_login(self.mgr)
        r = self.client.get(reverse("branch:expense_edit", args=[self.loc.code, paid.expense_id]))
        self.assertRedirects(r, svc.url_of(paid))
        svc.undo_money(req(self.mgr), paid)
        paid.refresh_from_db()
        self.assertEqual((svc.state_of(paid), Expense.objects.filter(description=paid.supplier, is_void=False, amount=700_000).count()),
                         (svc.WAITING, 0))

    def test_owner_delete_takes_both_and_restore_brings_both(self):
        inv = self.add(self.mgr, "paid", source=self.src)
        self.assertIn(inv.expense, owner_delete.linked(inv))
        self.assertIn(inv, owner_delete.linked(inv.expense))
        self.assertIn(self.add(self.mgr, "unpaid", number="5").entry.pk, [e.pk for e in owner_delete.linked(BranchInvoice.objects.get(number="5"))])

    def test_expense_that_fits_asks_once(self):
        inv = self.add(self.x.acct)
        self.client.force_login(self.mgr)
        from apps.finance.cards import create_expense
        e = create_expense(req(self.mgr), self.loc, source=self.src, day=self.day, amount=inv.total, category="", description="خرید")
        self.assertEqual(svc.match_waiting(e), inv)
        self.assertEqual(self.client.get(self.url("bought_same", inv.pk) + f"?rec=expense:{e.pk}").status_code, 200)
        self.client.post(self.url("bought_same", inv.pk), {"rec": f"expense:{e.pk}"})
        self.assertEqual(svc.state_of(BranchInvoice.objects.get(pk=inv.pk)), svc.LINKED)
        self.assertIsNone(svc.match_waiting(e))


class Twice:
    def test_same_number_is_blocked_in_any_writing(self):
        first = self.add(self.mgr, "unpaid", number="۰۰۱۲ ۳")
        with self.assertRaises(svc.SameInvoice) as c:
            self.add(self.x.acct, number="123")
        self.assertEqual(c.exception.url, svc.url_of(first))
        with self.assertRaises(svc.BusinessError):                     # typed in the supplier's account
            ps.save_entry(req(self.mgr), acc=self.acc, kind="invoice", entry_date=self.day, amount=M, external_ref="123")
        svc.void(req(self.mgr), first, "اشتباه")
        self.add(self.x.acct, number="123")

    def test_typed_entry_with_the_number_must_be_linked(self):
        e = ps.save_entry(req(self.mgr), acc=self.acc, kind="invoice", entry_date=self.day, amount=1_500_000, external_ref="55")
        with self.assertRaises(svc.SameInvoice):
            self.add(self.x.acct, number="55")
        self.assertEqual(self.add(self.x.acct, f"link:entry:{e.pk}", number="55").entry_id, e.pk)

    def test_a_waiting_paper_typed_meanwhile_is_never_a_second_debt(self):
        inv = self.add(self.x.acct, number="12")
        e = ps.save_entry(req(self.mgr), acc=self.acc, kind="invoice", entry_date=self.day, amount=M, external_ref="12")
        for choice, kw in (("unpaid", {}), ("paid", {"source": self.src})):
            with self.assertRaises(svc.SameInvoice):
                svc.decide(req(self.mgr), inv, choice, **kw)
        self.assertEqual(svc.state_of(BranchInvoice.objects.get(pk=inv.pk)), svc.WAITING)
        svc.decide(req(self.mgr), inv, f"link:entry:{e.pk}")
        type(e).objects.filter(pk=e.pk).update(kind="payment", payment_source=self.src)      # the ✎ editor: no invoice any more
        now = svc.joined(BranchInvoice.objects.filter(pk=inv.pk)).get()
        self.assertEqual((svc.state_of(now), BranchInvoice.objects.filter(svc.waiting_q(), pk=inv.pk).count()), (svc.WAITING, 1))

    def test_a_payment_that_exists_is_said_before_paid(self):
        inv = self.add(self.x.acct)
        self.assertEqual(svc.paid_already(inv), "")
        ps.save_entry(req(self.mgr), acc=self.acc, kind="payment", entry_date=self.day, amount=inv.total, payment_source=self.src)
        self.assertIn("پرداخت شده است", svc.paid_already(inv))

    def test_a_corrected_number_waits_too(self):
        inv = self.add(self.x.acct, number="7")
        svc.decide(req(self.mgr), inv, "unpaid")
        self.add(self.x.acct, inv=BranchInvoice.objects.get(pk=inv.pk), number="8")
        now = svc.joined(BranchInvoice.objects.filter(pk=inv.pk)).get()
        self.assertTrue(svc.needs_confirm(now))
        self.assertEqual(BranchInvoice.objects.filter(svc.waiting_q(), pk=inv.pk).count(), 1)
        svc.decide(req(self.mgr), now, "again")
        self.assertEqual(svc.joined(BranchInvoice.objects.filter(pk=inv.pk)).get().entry.external_ref, "8")

    def test_the_unit_of_a_bought_item_is_locked(self):
        from .stock import has_records
        self.assertFalse(has_records(self.item))
        self.add(self.x.acct)
        self.assertTrue(has_records(self.item))

    def test_same_amount_only_warns(self):
        self.add(self.mgr, "unpaid")
        self.client.force_login(self.x.acct)
        d = self.client.post(self.url("bought_new"), self.data(), headers={"X-Prewarn": "1"})
        self.assertLessEqual(BranchInvoice.objects.count(), 2)
        from .prechecks import branch_invoice
        inv = self.add(self.x.acct, number="8")
        codes = [w.code for w in branch_invoice(self.x.acct, svc.joined(BranchInvoice.objects.filter(pk=inv.pk)).get())]
        self.assertEqual(codes.count("duplicate"), 1, d)


class Stock:
    def test_goods_enter_once_and_leave_with_a_void(self):
        def moved():
            return sum(m.loose for _, m in stock._bought_moves(self.loc, [self.item.pk]))
        inv = self.add(self.mgr, "unpaid")
        self.assertEqual(moved(), 10)
        self.add(self.mgr, inv=inv, rows=[svc.RowIn(item_id=self.item.pk, loose=svc.Decimal(4), price=M)])
        self.assertEqual(moved(), 4)
        svc.void(req(self.mgr), BranchInvoice.objects.get(pk=inv.pk), "اشتباه")
        self.assertEqual(moved(), 0)

    def test_unknown_goods_wait_for_the_owner(self):
        inv = self.add(self.x.acct, rows=[svc.RowIn(name="سبد حصیری", loose=svc.Decimal(3), price=M)])
        line = inv.current_lines()[0]
        self.assertIsNone(line.item_id)
        self.assertEqual(svc.unknown_lines().count(), 1)
        self.client.force_login(self.x.owner)
        self.client.post(reverse("warehouse:pending"), {"act": "connect_branch", "line": line.pk, "item": self.item.pk})
        line.refresh_from_db()
        self.assertEqual((line.item_id, svc.total_of(inv.current_lines())), (self.item.pk, 3 * M))
        self.add(self.x.acct, inv=inv, rows=[svc.RowIn(name="سبد حصیری", loose=svc.Decimal(5), price=M)])
        self.assertEqual(BranchInvoiceLine.live().get(invoice=inv).item_id, self.item.pk)

    def test_not_final_label(self):
        self.assertTrue(svc.final_of(self.loc).open(self.day))
        svc.set_upto(req(self.x.acct), self.loc, self.day)
        f = svc.final_of(self.loc)
        self.assertEqual((f.open(self.day), f.open(self.x.today)), (False, True))
        svc.set_who(req(self.x.owner), self.loc, "manager")
        self.assertFalse(svc.final_of(self.loc).open(self.x.today))

    def test_check_links_is_clean(self):
        self.add(self.mgr, "paid", source=self.src)
        self.add(self.mgr, "unpaid", number="3")
        self.assertEqual(svc.problems(self.loc), [])
        inv = BranchInvoice.objects.get(number="3")
        CE.objects.filter(pk=inv.entry_id).update(amount=5)
        self.assertEqual(len(svc.problems(self.loc)), 1)


@override_settings(PILOT_SOFT_RULES=True)
class BranchInvoices(Access, Form, Money, Twice, Stock, Base, TestCase):
    """One invented data set for all of them (its build is the slow part)."""
