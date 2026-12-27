"""T-088 (owner): «مرجوعی بار» — goods central hands back to its SUPPLIER. Lowers central's debt to that supplier ONCE,
is NOT a payment (no source, no card, no cash), its own line «مرجوعی» in the supplier's account, the same edit / void /
log rules as the central purchase invoice, never mixed with the branch → central «برگشت کالا». Invented data only."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.branch.models import PaymentSource
from apps.core import jalali
from apps.core.models import AuditLog
from apps.finance import services as finance
from apps.parties import services as parties
from apps.parties.models import CounterpartyEntry
from .tests_t013_flow import BRANCHES, Base, req

M = 1_000_000
URL = "/central-office/purchases/"


class SupplierReturnTests(Base):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()

    def buy(self, amount, day=None):
        return parties.save_entry(req(self.cm), acc=self.gc, kind="invoice", entry_date=day or self.today, amount=amount)

    def post_return(self, amount, token, day=None, **extra):
        data = {"form": "return", "ret-account": str(self.gc.pk), "ret-entry_date": jalali.format_input(day or self.today),
                "ret-amount": f"{amount:,}", "ret-client_token": token}
        data.update({f"ret-{k}": v for k, v in extra.items()})
        return self.client.post(URL, data)

    def source_totals(self):
        """Every branch source's computed balance (cards / cash) — must not move with a return."""
        return {s.pk: finance.computed_balance(s, self.today) for s in PaymentSource.objects.all()}

    def test_example_200kg_then_5kg_back_lowers_debt_once(self):
        load = self.buy(40 * M, day=self.today - timedelta(days=1))          # 200 kg delivered yesterday
        before = parties.account(self.gc).balance
        sources = self.source_totals()
        self.login(self.cm)
        r = self.post_return(1 * M, "ret-1", return_of=str(load.pk), weight_kg="5", description="ضایعات مرغ")
        self.assertEqual(r.status_code, 302, r.context and r.context["ret_form"].errors)
        self.assertEqual(self.post_return(1 * M, "ret-1", return_of=str(load.pk), weight_kg="5").status_code, 302)  # resubmit
        e = CounterpartyEntry.objects.get(client_token="ret-1")
        self.assertEqual((e.kind, e.account_id, e.location_id, e.payment_source_id), ("supplier_return", self.gc.pk, None, None))
        self.assertEqual((e.weight_kg, e.return_of_id), (Decimal("5.00"), load.pk))
        a = parties.account(self.gc)
        self.assertEqual(a.balance, before - 1 * M)                           # counted once
        self.assertEqual(a.returns, 1 * M)
        self.assertEqual(self.source_totals(), sources)                       # no card / cash moved
        led = parties.ledger(self.gc)
        row = next(x for x in led.rows if x.obj == e)
        self.assertTrue(row.is_return)
        self.assertFalse(row.is_payment)                                      # never a payment
        self.assertEqual(led.returns, 1 * M)
        self.assertNotIn(1 * M, [x.amount for x in led.rows if x.is_payment])
        self.assertIn("5 کیلوگرم", row.description)
        self.assertIn("مربوط به بار", row.description)
        self.assertTrue(AuditLog.objects.filter(action="counterparty_entry.create", object_id=str(e.pk)).exists())

    def test_ledger_page_shows_own_line(self):
        self.buy(10 * M)
        parties.save_entry(req(self.cm), acc=self.gc, kind="supplier_return", entry_date=self.today, amount=2 * M)
        self.login(self.owner)
        page = self.client.get(f"/owner/parties/account/{self.gc.pk}/").content.decode()
        self.assertIn("مرجوعی", page)
        self.assertIn("پرداخت نیست", page)
        self.assertIn("جمع مرجوعی", page)

    def test_optional_fields_and_checks(self):
        self.login(self.cm)
        self.assertEqual(self.post_return(M, "ret-min").status_code, 302)    # weight / delivery / description optional
        e = CounterpartyEntry.objects.get(client_token="ret-min")
        self.assertIsNone(e.weight_kg)
        self.assertIsNone(e.return_of)
        other = parties.open_branch_account(req(self.owner), location=self.locs["fatemi"], name="فقط فاطمی")
        with self.assertRaises(parties.BusinessError):                      # branch accounts: never
            parties.save_entry(req(self.owner), acc=other, kind="supplier_return", entry_date=self.today, amount=M)
        later = self.buy(3 * M, day=self.today)
        with self.assertRaises(parties.BusinessError):                      # return dated before its delivery
            parties.save_entry(req(self.cm), acc=self.gc, kind="supplier_return", entry_date=self.today - timedelta(days=1),
                               amount=M, return_of=later)
        r = self.post_return(M, "ret-w", weight_kg="0")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(CounterpartyEntry.objects.filter(client_token="ret-w").exists())

    def test_edit_and_void_same_rules_with_log(self):
        self.login(self.cm)
        before = parties.account(self.gc).balance
        self.post_return(2 * M, "ret-e")
        e = CounterpartyEntry.objects.get(client_token="ret-e")
        r = self.client.post(f"{URL}{e.pk}/edit/", {"ret-entry_date": jalali.format_input(self.today),
                                                     "ret-amount": "3,000,000", "ret-weight_kg": "7.5"})
        self.assertEqual(r.status_code, 302)
        e.refresh_from_db()
        self.assertEqual((e.amount, e.weight_kg, e.kind), (3 * M, Decimal("7.50"), "supplier_return"))
        self.assertEqual(parties.account(self.gc).balance, before - 3 * M)
        self.assertTrue(AuditLog.objects.filter(action="counterparty_entry.update", object_id=str(e.pk)).exists())
        self.assertEqual(self.client.post(f"{URL}{e.pk}/void/", {"reason": "اشتباه"}).status_code, 302)
        e.refresh_from_db()
        self.assertTrue(e.is_void)                                           # voided, never deleted
        self.assertEqual(parties.account(self.gc).balance, before)
        # same rule as the invoice: one recorded by the owner is not the central manager's to change; future = owner
        old = parties.save_entry(req(self.owner), acc=self.gc, kind="supplier_return", entry_date=self.today, amount=M)
        self.assertFalse(parties.can_write_central_purchase(self.cm, old))
        with self.assertRaises(parties.BusinessError):
            parties.save_entry(req(self.cm), acc=self.gc, kind="supplier_return",
                               entry_date=self.today + timedelta(days=2), amount=M)

    def test_kind_never_switches(self):
        inv = self.buy(5 * M)
        with self.assertRaises(parties.BusinessError):
            parties.save_entry(req(self.owner), acc=self.gc, entry=inv, kind="supplier_return",
                               entry_date=self.today, amount=M)

    def test_voided_delivery_keeps_edit_possible_and_owner_pencil_refused(self):
        """finance-reviewer WARNs: a delivery voided later never blocks editing the return (shown «باطل‌شده»);
        the owner's generic ✎ never makes / changes a «مرجوعی بار»."""
        load = self.buy(8 * M)
        e = parties.save_entry(req(self.cm), acc=self.gc, kind="supplier_return", entry_date=self.today, amount=M,
                               return_of=load)
        parties.void_entry(req(self.owner), load, "آزمون")
        e.refresh_from_db()
        parties.save_entry(req(self.owner), acc=self.gc, entry=e, kind="supplier_return", entry_date=self.today,
                           amount=2 * M, return_of=e.return_of)
        self.assertIn("باطل‌شده", parties.return_details(e))
        from apps.owner import record_edit
        form = record_edit.form_class(CounterpartyEntry)(instance=e, data={"kind": "invoice", "entry_date": e.entry_date,
                                                                          "amount": e.amount})
        form.is_valid()
        with self.assertRaises(parties.BusinessError):
            record_edit.save_edit(req(self.owner), e, form)

    def test_branch_managers_have_no_access(self):
        for code in BRANCHES:
            self.login(self.mgr[code])
            self.assertEqual(self.post_return(M, f"x-{code}").status_code, 404)
        self.assertFalse(CounterpartyEntry.objects.filter(kind="supplier_return").exists())

    def test_purchases_page_lists_return_apart(self):
        self.login(self.cm)
        self.post_return(M, "ret-l", description="بار خراب")
        page = self.client.get(URL).content.decode()
        self.assertIn("ثبت مرجوعی بار", self.client.get("/central-office/purchases/return/").content.decode())  # T-099
        self.assertIn("pill--good\">مرجوعی</span>", page)
        self.assertIn("بار خراب", page)
