"""T-014 (owner 1405/09/23, D-032): edge cases of the automatic barat (C), central POS in every branch (E) and the
one form «پرداخت به تأمین‌کننده مرکزی» (G). Temporary test database only; invented amounts."""
import datetime

from apps.branch import services as branch_services
from apps.branch.models import CashClosing, Expense, PersonAccount
from apps.branch.services import BusinessError, PersonLine
from apps.central.models import CentralPayment
from apps.core import jalali
from apps.core.models import AuditLog
from apps.finance import services as finance
from apps.parties import services as parties
from apps.parties.models import Barat, Counterparty, CounterpartyEntry
from .tests_t013_flow import BRANCHES, D, Base, req


class AutoBaratTests(Base):
    def edit_closing(self, loc, closing, lines):
        manual = {v.field.code: v.amount for v in closing.values.select_related("field")
                  if v.field.kind == "manual" and v.field.is_active}
        return branch_services.save_closing(req(self.mgr[loc.code]), location=loc, closing=closing, business_date=D,
                                            shift=closing.shift, manual_values=manual, new_receivables=[],
                                            payments=[], note="", person_lines=lines)

    def test_edit_and_remove_row_keep_one_barat_in_step_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            pa = self.ghasemi_pos(loc)
            supplier_before = parties.account(self.gc).balance               # shared central account
            c = self.save_closing(loc, pa)                                     # Z = 120,000,000
            self.edit_closing(loc, c, [PersonLine(pa.pk, 50_000_000), PersonLine(pa.pk, 20_000_000)])
            live = Barat.objects.filter(closing=c, is_void=False)
            self.assertEqual([(b.amount, b.origin) for b in live], [(70_000_000, Barat.Origin.CLOSING)])
            self.assertEqual(self.branch_debt(loc), -70_000_000)              # no invoice: central owes the branch
            self.assertEqual(Barat.objects.filter(closing=c, is_void=True).count(), 1)   # old one voided, kept
            self.assertTrue(CentralPayment.objects.filter(closing=c, is_void=True).exists())
            self.edit_closing(loc, c, [])                                      # row removed
            self.assertFalse(Barat.objects.filter(closing=c, is_void=False).exists())
            self.assertEqual(self.branch_debt(loc), 0)
            self.assertEqual(parties.account(self.gc).balance, supplier_before)   # the row is gone
            self.edit_closing(loc, c, [PersonLine(pa.pk, 10_000_000)])         # same amount saved twice: no change
            n = Barat.objects.filter(closing=c).count()
            self.edit_closing(loc, c, [PersonLine(pa.pk, 10_000_000)])
            self.assertEqual(Barat.objects.filter(closing=c).count(), n)
            self.assertEqual(self.branch_debt(loc), -10_000_000)

    def test_branch_account_pos_gets_no_barat_and_manual_void_refused(self):
        loc = self.locs["shahrara"]
        acc = parties.open_branch_account(req(self.owner), location=loc, name="تره‌بار آزمایشی")
        tp = PersonAccount.objects.get(location=loc, account=acc)          # created with the account (T-014a)
        c = self.save_closing(loc, tp)
        self.assertFalse(Barat.objects.filter(closing=c).exists())            # not a central supplier: no barat
        pa = self.ghasemi_pos(loc)
        c2 = branch_services.save_closing(req(self.mgr["shahrara"]), location=loc, closing=None, business_date=D - datetime.timedelta(days=1),
                                          shift=3, manual_values={k: 0 for k in self.manual_codes(loc)}, new_receivables=[],
                                          payments=[], note="", person_lines=[PersonLine(pa.pk, 5_000_000)])
        b = Barat.objects.get(closing=c2)
        with self.assertRaises(BusinessError):
            parties.void_barat(req(self.owner), b, "آزمون")

    def manual_codes(self, loc):
        from apps.branch.models import CashFieldDef
        return [f.code for f in CashFieldDef.objects.filter(location=loc, is_active=True, kind="manual")]

    def test_historic_closing_not_converted(self):
        loc = self.locs["shahin"]
        pa = self.ghasemi_pos(loc)
        c = self.save_closing(loc, pa)
        CashClosing.objects.filter(pk=c.pk).update(auto_barat=False)           # as the migration marks old closings
        for b in Barat.objects.filter(closing=c, is_void=False):              # simulate: never had an automatic barat
            parties._void_barat_record(req(self.owner), b, "آزمون")
        c.refresh_from_db()
        self.edit_closing(loc, c, [PersonLine(pa.pk, Z_HIST)])
        self.assertFalse(Barat.objects.filter(closing=c, is_void=False).exists())
        self.assertEqual([p["remaining"] for p in parties.pending_barat_lines(loc) if p["closing_id"] == c.pk], [Z_HIST])


Z_HIST = 9_000_000


class CentralPosTests(Base):
    def test_new_central_supplier_appears_in_every_branch_once(self):
        cp = parties.create_counterparty(req(self.owner), name="لبنیات آزمایشی", scope="central")
        acc = parties.central_account(cp)
        for code in BRANCHES:
            self.assertEqual(PersonAccount.objects.filter(location=self.locs[code], account=acc).count(), 1)
            self.login(self.mgr[code])
            self.assertContains(self.client.get(f"/branch/{code}/closings/new/?shift=1"), "لبنیات آزمایشی")
        # a branch turns it off: it is not recreated when the identity is reactivated
        p = PersonAccount.objects.get(location=self.locs["fatemi"], account=acc)
        p.is_active = False
        p.save()
        parties.set_active(req(self.owner), cp=cp, active=False, reason="آزمون")
        parties.set_active(req(self.owner), cp=cp, active=True, reason="آزمون")
        self.assertEqual(PersonAccount.objects.filter(account=acc).count(), 3)
        self.assertFalse(PersonAccount.objects.get(pk=p.pk).is_active)
        # a branch-only counterparty never appears in other branches
        parties.create_counterparty(req(self.owner), name="فقط شهرآرا", scope="branch", location=self.locs["shahrara"])
        self.assertEqual(list(PersonAccount.objects.filter(name="فقط شهرآرا").values_list("location__code", flat=True)),
                         ["shahrara"])                               # T-014a: only where it has an account
        # an identity created by mistake (no history) can still be deleted with its unused POS rows
        parties.delete_counterparty(req(self.owner), cp=cp, reason="اشتباه")
        self.assertFalse(Counterparty.objects.filter(name="لبنیات آزمایشی").exists())
        self.assertTrue(AuditLog.objects.filter(action="person.delete").exists())


class SupplierPaymentTests(Base):
    def test_one_save_three_effects_badge_void_and_cap(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            finance.set_opening(req(self.owner), source=src, amount=100_000_000, start_date=D, note="شمارش")
            m = req(self.mgr[code])
            with self.assertRaises(BusinessError):                             # above the source's balance
                parties.pay_central_supplier(m, location=loc, source=src, account=self.crockery, day=D,
                                             amount=100_000_001, client_token=f"cap-{code}")
            b, created = parties.pay_central_supplier(m, location=loc, source=src, account=self.crockery, day=D,
                                                      amount=30_000_000, note="ظروف", client_token=f"ok-{code}")
            self.assertEqual(parties.pay_central_supplier(m, location=loc, source=src, account=self.crockery, day=D,
                                                          amount=30_000_000, client_token=f"ok-{code}"), (b, False))
            self.assertEqual(finance.computed_balance(src, D), 70_000_000)
            self.assertEqual(self.branch_debt(loc), -30_000_000)
            self.assertEqual(branch_services.day_summary(loc, D).expenses, 30_000_000)
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/expenses/?date={jalali.format_input(D)}").content.decode()
            self.assertIn("تسویه مرکزی", page)
            self.assertIn("پرداخت به تأمین‌کننده", self.client.get(
                f"/branch/{code}/sources/?date={jalali.format_input(D)}").content.decode())
            parties.void_barat(m, b, "اشتباه")                                  # one document: expense voided too
            self.assertTrue(Expense.objects.get(pk=b.expense_id).is_void)
            self.assertEqual((finance.computed_balance(src, D), self.branch_debt(loc)), (100_000_000, 0))
        self.assertEqual(parties.account(self.crockery).balance, 100_000_000)

    def test_access(self):
        loc = self.locs["fatemi"]
        src, _ = self.bank_source(loc)
        with self.assertRaises(BusinessError):                                  # another branch's manager
            parties.pay_central_supplier(req(self.mgr["shahin"]), location=loc, source=src, account=self.crockery,
                                         day=D, amount=1, client_token="x1")
        with self.assertRaises(BusinessError):                                  # central manager
            parties.pay_central_supplier(req(self.cm), location=loc, source=src, account=self.crockery,
                                         day=D, amount=1, client_token="x2")
        with self.assertRaises(BusinessError):              # central purchases from suppliers: owner only (unchanged)
            parties.save_entry(req(self.cm), acc=self.gc, kind=CounterpartyEntry.Kind.INVOICE, entry_date=D, amount=1)
        self.login(self.cm)
        self.assertEqual(self.client.get(f"/branch/fatemi/sources/").status_code, 404)
