"""
T-013 (AUDIT ONLY, owner request 1405/09/23): end-to-end money flow between central, its suppliers and EVERY branch.
Temporary test database only; invented amounts; no app code is changed by this file.

Scenario on 1405/09/21 for each branch (one test per branch, so the other two branches must stay untouched):
  A. central buys from central supplier «آقای قاسمی»: invoice X            -> central owes supplier X
  B. central manager records a central invoice Y, branch confirms (T-012)  -> branch owes central Y
  C. branch pays Z on the supplier's «پوز X» in the cash closing           -> supplier X − Z ; branch→central needs a barat
  D. branch bank source: opening + closing POS − expense − exit, vs real balance
  E. «پوز قاسمی» offered in the branch's cash-closing form
  F. same figures on branch pages and owner pages; central manager sees no balance
  G. branch pays central supplier «ظروف X» W by bank from its own source  -> source −W, branch→central −W, supplier −W

What works today is asserted in FlowTests. Where the owner's expectation («ONE entry») is not met by the current
design, the expected behaviour is written in GapTests and marked expectedFailure, so the suite stays green and the gap
is visible. Details: docs/tasks/T-013-money-flow-audit.md.
"""
import datetime
import unittest

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch import services as branch_services
from apps.branch.models import CashFieldDef, Expense, PaymentSource, PersonAccount
from apps.branch.services import BusinessError, PersonLine
from apps.branch.tests import PW
from apps.central import services as central
from apps.central.models import CentralInvoice
from apps.core import jalali
from apps.core.models import Location
from apps.core.money import format_amount
from apps.finance import services as finance
from apps.parties import services as parties
from apps.parties.models import Counterparty, CounterpartyEntry

D = jalali.parse("1405/09/21")
X, Y, Z, W = 500_000_000, 300_000_000, 120_000_000, 80_000_000
OPENING_SRC = 10_000_000          # bank source opening on D
POS_IN = 150_000_000              # card amount of that source in the day's closing
EXPENSE, EXIT = 5_000_000, 2_000_000
REAL = 72_500_000                 # counted real balance at the end of the day
CROCKERY_INVOICE = 100_000_000    # central bought «ظروف X» for 100,000,000
BRANCHES = ("shahin", "shahrara", "fatemi")


def req(user):
    return type("R", (), {"user": user, "META": {}})()


@override_settings(BRANCH_BACKFILL_FROM="1405/09/01", BRANCH_BACKFILL_UNTIL="1499/12/29")   # 1405/09/21 stays editable
class Base(TestCase):
    def setUp(self):
        self.locs = {c: Location.objects.get(code=c) for c in BRANCHES}
        self.owner = User.objects.create_user("t_owner", password=PW, role=Role.OWNER)
        self.cm = User.objects.create_user("t_cm", password=PW, role=Role.CENTRAL_MANAGER)
        self.mgr = {c: User.objects.create_user(f"t_{c}", password=PW, role=Role.BRANCH_MANAGER, location=l)
                    for c, l in self.locs.items()}
        o = req(self.owner)
        self.ghasemi = Counterparty.objects.get(name="آقای قاسمی")
        self.gc = parties.central_account(self.ghasemi)
        parties.set_opening(o, acc=self.gc, direction="settled", amount=0, start_date=D, note="آزمون")
        cp = parties.create_counterparty(o, name="ظروف X", scope="central")
        self.crockery = parties.central_account(cp)
        parties.set_opening(o, acc=self.crockery, direction="settled", amount=0, start_date=D, note="آزمون")
        parties.save_entry(o, acc=self.crockery, kind=CounterpartyEntry.Kind.INVOICE, entry_date=D,
                           amount=CROCKERY_INVOICE, description="خرید ظروف مرکزی")
        for loc in self.locs.values():
            central.set_opening(o, location=loc, direction="settled", amount=0, start_date=D, note="آزمون")

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"),
                                          {"username": user.username, "password": PW}).status_code, 302)

    # ---- helpers (real services; pages where the step is a page in the app)
    def bank_source(self, loc):
        """The branch's first card (POS) source that feeds a cash-closing field: Shahin EO, Shahrara PM, Fatemi GF."""
        f = (CashFieldDef.objects.filter(location=loc, is_active=True, role=CashFieldDef.Role.POS, source__isnull=False)
             .order_by("sort_order").first())
        return f.source, f

    def ghasemi_pos(self, loc):
        """«پوز قاسمی» of the branch; created through the branch page «پوزهای X» when the branch has none."""
        pa = PersonAccount.objects.filter(location=loc, account=self.gc).first()
        if pa is None:
            self.login(self.mgr[loc.code])
            r = self.client.post(f"/branch/{loc.code}/pos-x/new/", {"account": str(self.gc.pk), "pos_name": ""})
            self.assertEqual(r.status_code, 302, r.content.decode()[:500])
            pa = PersonAccount.objects.get(location=loc, account=self.gc)
        return pa

    def save_closing(self, loc, person):
        """Full-day closing: the bank POS field = POS_IN, «اشخاص» = «پوز قاسمی» Z, every other amount 0; کل فیش = all
        money in, so کسر و اضافه = 0."""
        src, pos_field = self.bank_source(loc)
        manual = {f.code: 0 for f in CashFieldDef.objects.filter(location=loc, is_active=True, kind=CashFieldDef.Kind.MANUAL)}
        manual[pos_field.code] = POS_IN
        slips = next(f.code for f in CashFieldDef.objects.filter(location=loc, is_active=True, role=CashFieldDef.Role.TOTAL_SLIPS))
        manual[slips] = POS_IN + Z
        return branch_services.save_closing(req(self.mgr[loc.code]), location=loc, closing=None, business_date=D,
                                            shift=3, manual_values=manual, new_receivables=[], payments=[], note="",
                                            person_lines=[PersonLine(person.pk, Z)])

    def expense(self, loc, src, amount, description):
        return Expense.objects.create(location=loc, expense_date=D, expense_time=datetime.time(10), amount=amount,
                                      description=description, payment_source=src, created_by=self.mgr[loc.code])

    def branch_debt(self, loc):
        return central.balance(loc).balance


class FlowTests(Base):
    def run_flow(self, code):
        loc = self.locs[code]
        others = [l for c, l in self.locs.items() if c != code]
        m = req(self.mgr[code])

        # A. central buys from the central supplier -> central owes supplier X
        parties.save_entry(req(self.owner), acc=self.gc, kind=CounterpartyEntry.Kind.INVOICE, entry_date=D, amount=X,
                           description="خرید گوشت مرکزی")
        self.assertEqual(parties.account(self.gc).balance, X)
        with self.assertRaises(BusinessError):         # a branch manager cannot record on a central account
            parties.save_entry(m, acc=self.gc, kind=CounterpartyEntry.Kind.INVOICE, entry_date=D, amount=1)

        # B. central manager records the sale to the branch; it counts only after the branch confirms (T-012)
        inv = central.save_central_invoice(req(self.cm), location=loc, data={
            "invoice_date": D, "amount": Y, "external_ref": "F-1", "note": ""})
        self.assertEqual(inv.status, CentralInvoice.Status.PENDING)
        self.assertEqual(self.branch_debt(loc), 0)
        with self.assertRaises(BusinessError):         # the recording side cannot confirm its own invoice
            central.confirm_invoice(req(self.cm), inv)
        central.confirm_invoice(m, inv)
        self.assertEqual(self.branch_debt(loc), Y)
        for o in others:
            self.assertEqual(self.branch_debt(o), 0)

        # C. the branch swipes Z on «پوز قاسمی» in its cash closing
        pa = self.ghasemi_pos(loc)
        closing = self.save_closing(loc, pa)
        self.assertEqual(parties.account(self.gc).balance, X - Z)          # (2) central -> supplier reduced once
        self.assertEqual(self.branch_debt(loc), Y)                          # (1) NOT yet: needs a barat (GAP-C)
        pending = [p for p in parties.pending_barat_lines(loc) if p["person_id"] == pa.pk]
        self.assertEqual([p["remaining"] for p in pending], [Z])            # listed as «بدون برات»
        barat, created = parties.create_barat(m, location=loc, day=D, source_key=f"p:{closing.pk}:{pa.pk}",
                                              amount=Z, client_token=f"c-{code}")
        self.assertTrue(created)
        self.assertEqual(self.branch_debt(loc), Y - Z)                      # (1) reduced by the barat
        self.assertEqual(parties.account(self.gc).balance, X - Z)          # supplier NOT reduced a second time
        self.assertEqual(parties.create_barat(m, location=loc, day=D, source_key=f"p:{closing.pk}:{pa.pk}",
                                              amount=Z, client_token=f"c-{code}"), (barat, False))  # resubmit
        with self.assertRaises(BusinessError):                              # the POS row is used up
            parties.create_barat(m, location=loc, day=D, source_key=f"p:{closing.pk}:{pa.pk}", amount=1,
                                 client_token=f"c2-{code}")
        self.assertEqual(branch_services.day_summary(loc, D).sales, POS_IN + Z)   # «اشخاص» are part of the day's sales
        for o in others:
            self.assertEqual(self.branch_debt(o), 0)

        # D. bank source: opening + POS in the closing − expense − exit; vs real balance
        src, _ = self.bank_source(loc)
        o = req(self.owner)
        finance.set_opening(o, source=src, amount=OPENING_SRC, start_date=D, note="شمارش")
        self.assertEqual(finance.computed_balance(src, D), OPENING_SRC + POS_IN)
        self.expense(loc, src, EXPENSE, "خرید نان")
        title = finance.exit_titles(loc, source=src)[0][0]
        finance.save_exit(m, location=loc, source=src, day=D, title=title, amount=EXIT, note="")
        self.assertEqual(finance.computed_balance(src, D), OPENING_SRC + POS_IN - EXPENSE - EXIT)
        self.assertEqual(branch_services.day_summary(loc, D).expenses, EXPENSE)  # exit is not an expense

        # G. bank payment W to central supplier «ظروف X» from the same source (today: expense + barat)
        e = self.expense(loc, src, W, "واریز به ظروف X")
        parties.create_barat(m, location=loc, day=D, source_key=f"e:{e.pk}", amount=W, client_token=f"g-{code}",
                             account=self.crockery)
        computed = OPENING_SRC + POS_IN - EXPENSE - EXIT - W
        self.assertEqual(finance.computed_balance(src, D), computed)                # (1) source −W, once
        self.assertEqual(self.branch_debt(loc), Y - Z - W)                          # (2) branch -> central −W
        self.assertEqual(parties.account(self.crockery).balance, CROCKERY_INVOICE - W)   # (3) central -> supplier −W
        self.assertEqual(branch_services.day_summary(loc, D).expenses, EXPENSE)    # W is a settlement, not a cost
        with self.assertRaises(BusinessError):          # a manual payment on a central account is refused (GAP-G)
            parties.save_entry(o, acc=self.crockery, kind=CounterpartyEntry.Kind.PAYMENT, entry_date=D, amount=1,
                               payment_source=src)

        finance.save_real_balance(m, source=src, day=D, amount=REAL)
        st = finance.source_status(src, D)
        self.assertEqual((st.computed, st.real, st.diff), (computed, REAL, REAL - computed))
        for o_loc in others:
            self.assertEqual(self.branch_debt(o_loc), 0)
            self.assertFalse(CounterpartyEntry.objects.filter(location=o_loc).exists())

        # E. «پوز قاسمی» is offered in this branch's closing form (after it exists for the branch)
        self.login(self.mgr[code])
        form = self.client.get(f"/branch/{code}/closings/new/?shift=1")
        self.assertContains(form, pa.pos_label)

        # F. same figures on every page; central manager sees no balance
        debt, crock = format_amount(Y - Z - W), format_amount(CROCKERY_INVOICE - W)
        as_of = f"?date={jalali.format_input(D)}"
        self.assertContains(self.client.get(f"/branch/{code}/central/{as_of}"), debt)
        self.assertContains(self.client.get(f"/branch/{code}/sources/{as_of}"), format_amount(computed))
        self.login(self.owner)
        self.assertContains(self.client.get(f"/owner/central/{as_of}"), debt)
        self.assertContains(self.client.get(f"/owner/sources/{as_of}"), format_amount(computed))
        balances = self.client.get("/owner/parties/balances/")
        self.assertContains(balances, format_amount(X - Z))
        self.assertContains(balances, crock)
        self.login(self.cm)
        page = self.client.get("/central-office/").content.decode() + \
            self.client.get(f"/central-office/{code}/").content.decode()
        self.assertNotIn(debt, page)
        self.assertNotIn(format_amount(X - Z), page)
        self.assertEqual(self.client.get(f"/branch/{code}/central/").status_code, 404)
        self.assertEqual(self.client.get("/owner/parties/balances/").status_code, 404)

    def test_flow_shahin(self):
        self.run_flow("shahin")

    def test_flow_shahrara(self):
        self.run_flow("shahrara")

    def test_flow_fatemi(self):
        self.run_flow("fatemi")


class GapTests(Base):
    """The owner's expected behaviour where the app differs today. expectedFailure = GAP is still open; when a fix
    lands, the test passes, Python reports «unexpected success» and the marker must be removed."""

    def _gap_c(self, code):
        """GAP-C: ONE cash-closing row on a central supplier's «پوز X» should also lower branch -> central."""
        loc = self.locs[code]
        central.save_invoice(req(self.owner), location=loc, invoice=None, data={
            "invoice_date": D, "amount": Y, "category": CentralInvoice.Category.OTHER, "description": "فروش به شعبه",
            "external_ref": "", "note": ""})
        self.save_closing(loc, self.ghasemi_pos(loc))
        self.assertEqual(self.branch_debt(loc), Y - Z)

    def _gap_e(self, code):
        """GAP-E: a central supplier's POS should be offered in every branch's closing form without per-branch setup."""
        self.login(self.mgr[code])
        self.assertContains(self.client.get(f"/branch/{code}/closings/new/?shift=1"), "آقای قاسمی")

    def _gap_g(self, code):
        """GAP-G: ONE payment entry from a branch source to a central supplier should do all three effects."""
        loc = self.locs[code]
        src, _ = self.bank_source(loc)
        o = req(self.owner)
        finance.set_opening(o, source=src, amount=W, start_date=D, note="شمارش")
        central.save_invoice(o, location=loc, invoice=None, data={
            "invoice_date": D, "amount": Y, "category": CentralInvoice.Category.OTHER, "description": "فروش به شعبه",
            "external_ref": "", "note": ""})
        parties.save_entry(req(self.mgr[code]), acc=self.crockery, kind=CounterpartyEntry.Kind.PAYMENT, entry_date=D,
                           amount=W, payment_source=src)
        self.assertEqual(finance.computed_balance(src, D), 0)
        self.assertEqual(self.branch_debt(loc), Y - W)
        self.assertEqual(parties.account(self.crockery).balance, CROCKERY_INVOICE - W)

    @unittest.expectedFailure
    def test_gap_c_shahin(self):
        self._gap_c("shahin")

    @unittest.expectedFailure
    def test_gap_c_shahrara(self):
        self._gap_c("shahrara")

    @unittest.expectedFailure
    def test_gap_c_fatemi(self):
        self._gap_c("fatemi")

    def test_e_shahin_has_it_from_data_migration(self):
        self._gap_e("shahin")              # Shahin's «پوز قاسمی» was created by data migration branch/0006

    @unittest.expectedFailure
    def test_gap_e_shahrara(self):
        self._gap_e("shahrara")

    @unittest.expectedFailure
    def test_gap_e_fatemi(self):
        self._gap_e("fatemi")

    @unittest.expectedFailure
    def test_gap_g_shahin(self):
        self._gap_g("shahin")

    @unittest.expectedFailure
    def test_gap_g_shahrara(self):
        self._gap_g("shahrara")

    @unittest.expectedFailure
    def test_gap_g_fatemi(self):
        self._gap_g("fatemi")
