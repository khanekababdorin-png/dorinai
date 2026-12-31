"""T-107b part 5 (owner, D-127): «تسویه کامل نرم». Invented names and amounts only."""
import uuid

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch import services as branch_services
from apps.branch.models import Expense, PaymentSource
from apps.branch.services import BusinessError
from apps.branch.tests import PW
from apps.central import services as central
from apps.core.models import AppSetting, AuditLog
from apps.finance import services as finance
from apps.parties import services as parties, soft
from apps.parties.models import CounterpartyEntry
from .tests_t013_flow import BRANCHES, D, Base, req

LIMIT = 10_000_000


class SoftBase(Base):
    def setUp(self):
        super().setUp()
        self.partner = User.objects.create_user("t_partner", password=PW, role=Role.PARTNER)
        self.accountant = User.objects.create_user("t_acc", password=PW, role=Role.ACCOUNTANT)
        o = req(self.owner)
        self.accs = {}
        for code in BRANCHES:
            acc = parties.open_branch_account(o, location=self.locs[code], name=f"طرف آزمون {code}")
            parties.set_opening(o, acc=acc, direction="settled", amount=0, start_date=D, note="آزمون")
            self.accs[code] = acc

    def owe(self, acc, amount):
        """Brings the balance of `acc` to `amount` (+ = we owe) with one opening version."""
        parties.set_opening(req(self.owner), acc=acc, direction="we_owe" if amount > 0 else "party_owes" if amount < 0 else "settled",
                            amount=0, start_date=D, note="آزمون") if amount == 0 else None
        diff = amount - parties.account(acc).balance
        if diff:
            op = parties.current_opening(acc)
            new = op.signed_amount + diff
            parties.set_opening(req(self.owner), acc=acc, direction="we_owe" if new > 0 else "party_owes" if new < 0 else "settled",
                                amount=abs(new), start_date=D, note="آزمون")
        self.assertEqual(parties.account(acc).balance, amount)

    def bal(self, acc):
        return parties.account(acc).balance

    def settle(self, user, acc, shown=None, token=None, reason="آزمون"):
        return soft.settle(req(user), acc=acc, shown=self.bal(acc) if shown is None else shown, reason=reason,
                           client_token=token or uuid.uuid4().hex)

    def url(self, user, acc):
        if acc.is_central:
            return f"/owner/parties/account/{acc.pk}/soft/" if user.is_owner else f"/central-office/purchases/party/{acc.pk}/soft/"
        return f"/branch/{acc.location.code}/suppliers/{acc.pk}/soft/"

    def figures(self):
        """Everything that must never move: cards, cash, expenses, payment and invoice sums, the debt to central."""
        today = timezone.localdate()
        out = {"exp": Expense.objects.count(), "n_pay": CounterpartyEntry.objects.filter(kind="payment").count()}
        for c, loc in self.locs.items():
            out[c] = (central.balance(loc).balance, branch_services.day_summary(loc, today).__dict__
                      if hasattr(branch_services.day_summary(loc, today), "__dict__") else str(branch_services.day_summary(loc, today)))
            for s in PaymentSource.objects.filter(location=loc, is_active=True):
                out[c, s.pk] = finance.computed_balance(s, today)
            a = parties.account(self.accs[c])
            out[c, "acc"] = (a.payments, a.payments_all, a.invoices, a.returns)
        return out


class SoftSettleTests(SoftBase):
    def test_closed_to_zero_stays_active_and_nothing_else_moves(self):
        for code in BRANCHES:
            for user in (self.owner, self.partner, self.mgr[code]):
                acc = self.accs[code]
                self.owe(acc, 4_321_007)
                before = self.figures()
                self.login(user)
                page = self.client.get(f"/branch/{code}/suppliers/{acc.pk}/")
                self.assertContains(page, self.url(user, acc) if user.role != Role.OWNER else "/soft/")
                form = self.client.get(self.url(user, acc))
                self.assertContains(form, 'name="shown" value="4321007"')
                r = self.client.post(self.url(user, acc), {"shown": "4321007", "reason": "خرده", "client_token": uuid.uuid4().hex})
                self.assertEqual(r.status_code, 302)
                self.assertEqual(self.bal(acc), 0)
                acc.refresh_from_db()
                self.assertTrue(acc.is_active and acc.counterparty.is_active)
                self.assertEqual(self.figures(), before)
                e = CounterpartyEntry.objects.filter(account=acc).latest("pk")
                self.assertEqual((e.kind, e.soft, e.payment_source_id, e.created_by, e.amount),
                                 ("writeoff_down", True, None, user, 4_321_007))
                page = self.client.get(f"/branch/{code}/suppliers/{acc.pk}/")
                self.assertContains(page, "تسویه نرم")
                self.assertNotContains(page, "حذف اختلاف</span>")
                self.assertTrue(AuditLog.objects.filter(action="soft_settle.create", object_id=str(e.pk)).exists())

    def test_central_accounts_owner_and_partner_only(self):
        for user in (self.owner, self.partner):
            self.owe(self.crockery, 900_000_000)                      # any amount
            before = self.figures()
            self.login(user)
            self.assertContains(self.client.get("/central-office/purchases/"), "تسویه کامل نرم")
            r = self.client.post(self.url(user, self.crockery), {"shown": "900000000", "reason": "x", "client_token": uuid.uuid4().hex})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(self.bal(self.crockery), 0)
            self.assertEqual(self.figures(), before)
        self.owe(self.crockery, 5_000)
        for user in [self.cm, self.accountant, *self.mgr.values()]:
            with self.assertRaises(BusinessError):
                self.settle(user, self.crockery)
            self.login(user)
            for url in (self.url(user, self.crockery), f"/owner/parties/account/{self.crockery.pk}/soft/"):
                self.assertIn(self.client.get(url).status_code, (403, 404))
                self.assertIn(self.client.post(url, {"shown": "5000", "reason": "x", "client_token": "t"}).status_code, (403, 404))
        self.login(self.cm)
        self.assertNotContains(self.client.get("/central-office/purchases/"), "تسویه کامل نرم")
        self.assertEqual(self.bal(self.crockery), 5_000)

    def test_branch_account_refused_for_the_others_by_direct_address(self):
        acc = self.accs["shahin"]
        self.owe(acc, 50_000)
        for user in (self.cm, self.accountant, self.mgr["fatemi"], self.mgr["shahrara"]):
            with self.assertRaises(BusinessError):
                self.settle(user, acc)
            self.login(user)
            for code in BRANCHES:
                r = self.client.post(f"/branch/{code}/suppliers/{acc.pk}/soft/", {"shown": "50000", "reason": "x", "client_token": "t"})
                self.assertIn(r.status_code, (403, 404))
        self.assertEqual(self.bal(acc), 50_000)

    def test_a_counterparty_that_owes_us_is_refused_for_everyone(self):
        for acc, users in ((self.accs["fatemi"], (self.owner, self.partner, self.mgr["fatemi"])),
                           (self.crockery, (self.owner, self.partner))):
            self.owe(acc, -70_000)
            for user in users:
                for shown in (-70_000, 70_000):
                    with self.assertRaises(BusinessError):
                        self.settle(user, acc, shown=shown)
                self.login(user)
                r = self.client.post(self.url(user, acc), {"shown": "70000", "reason": "x", "client_token": uuid.uuid4().hex})
                self.assertEqual(r.status_code, 200)
                self.assertNotContains(self.client.get(self.url(user, acc)), 'name="shown"')
            self.assertEqual(self.bal(acc), -70_000)
        self.login(self.owner)
        self.assertNotContains(self.client.get(f"/owner/parties/account/{self.crockery.pk}/"), "تسویه کامل نرم")
        self.assertFalse(CounterpartyEntry.objects.filter(soft=True).exists())

    def test_direction_or_amount_changed_between_opening_and_confirming(self):
        acc = self.accs["shahrara"]
        self.login(self.mgr["shahrara"])
        for now in (-20_000, 60_000, 0):
            self.owe(acc, 40_000)
            self.assertContains(self.client.get(self.url(self.mgr["shahrara"], acc)), 'value="40000"')
            self.owe(acc, now)
            r = self.client.post(self.url(self.mgr["shahrara"], acc), {"shown": "40000", "reason": "خرده", "client_token": uuid.uuid4().hex})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(self.bal(acc), now)
            if now > 0:
                self.assertContains(r, f'name="shown" value="{now}"')
                self.assertContains(r, 'value="خرده"')                       # nothing typed is lost
        self.assertFalse(CounterpartyEntry.objects.filter(soft=True).exists())

    def test_limit_default_exact_above_zero_and_change(self):
        self.assertFalse(AppSetting.objects.filter(key=soft.LIMIT_KEY).exists())
        self.assertEqual(soft.manager_limit(), LIMIT)
        for code in BRANCHES:
            acc, m = self.accs[code], self.mgr[code]
            self.owe(acc, LIMIT + 1)
            with self.assertRaises(BusinessError):
                self.settle(m, acc)
            self.login(m)
            self.assertNotContains(self.client.get(f"/branch/{code}/suppliers/{acc.pk}/"), "تسویه کامل نرم")
            self.owe(acc, LIMIT)
            self.settle(m, acc)
            self.assertEqual(self.bal(acc), 0)
        acc, m = self.accs["shahin"], self.mgr["shahin"]
        old = CounterpartyEntry.objects.filter(soft=True).count()
        self.assertTrue(soft.set_manager_limit(req(self.owner), 0))
        self.owe(acc, 10)
        with self.assertRaises(BusinessError):
            self.settle(m, acc)
        self.settle(self.partner, acc)                                       # owner / partner: no limit
        self.assertTrue(soft.set_manager_limit(req(self.owner), LIMIT * 3))
        self.owe(acc, LIMIT * 3)
        self.settle(m, acc)                                                  # at once
        self.assertEqual(CounterpartyEntry.objects.filter(soft=True, is_void=False).count(), old + 2)
        self.assertEqual(AuditLog.objects.filter(action="soft_settle.limit").count(), 2)

    def test_only_the_owner_changes_the_limit(self):
        for user in (self.partner, self.cm, self.accountant, self.mgr["shahin"]):
            with self.assertRaises(BusinessError):
                soft.set_manager_limit(req(user), 0)
            self.login(user)
            self.assertIn(self.client.post("/owner/parties/soft/limit/", {"limit": "0"}).status_code, (403, 404))
        self.login(self.owner)
        self.assertContains(self.client.get("/owner/parties/soft/limit/"), 'value="1000000"')          # toman
        self.assertEqual(self.client.post("/owner/parties/soft/limit/", {"limit": "2,000,000"}).status_code, 302)
        self.assertEqual(soft.manager_limit(), 20_000_000)
        self.assertEqual(self.client.post("/owner/parties/soft/limit/", {"limit": "-5"}).status_code, 200)
        self.assertEqual(soft.manager_limit(), 20_000_000)
        self.assertContains(self.client.get("/owner/more/"), "/owner/parties/soft/limit/")

    def test_double_tap_one_record_and_a_second_one_later(self):
        acc, m = self.accs["fatemi"], self.mgr["fatemi"]
        self.owe(acc, 30_000)
        t = uuid.uuid4().hex
        a = self.settle(m, acc, token=t)
        self.assertEqual(self.settle(m, acc, shown=30_000, token=t).pk, a.pk)
        self.login(m)
        self.assertEqual(self.client.post(self.url(m, acc), {"shown": "30000", "reason": "x", "client_token": t}).status_code, 302)
        self.assertEqual(CounterpartyEntry.objects.filter(soft=True).count(), 1)
        self.owe(acc, 20_000)
        self.settle(m, acc)
        self.assertEqual(CounterpartyEntry.objects.filter(soft=True).count(), 2)
        self.assertEqual(self.bal(acc), 0)

    def test_void_owner_always_others_only_their_own(self):
        acc = self.accs["shahin"]
        entries = {}
        for user in (self.partner, self.mgr["shahin"]):
            self.owe(acc, 12_000)
            entries[user] = self.settle(user, acc)
        for user, other in ((self.partner, self.mgr["shahin"]), (self.mgr["shahin"], self.partner)):
            with self.assertRaises(BusinessError):
                parties.void_entry(req(user), entries[other], "آزمون")
        self.login(self.mgr["shahin"])
        page = self.client.get(f"/branch/shahin/suppliers/{acc.pk}/")
        self.assertContains(page, f"/entries/{entries[self.mgr['shahin']].pk}/void/")
        self.assertNotContains(page, f"/entries/{entries[self.partner].pk}/void/")
        for user in (self.partner, self.mgr["shahin"]):
            before = self.bal(acc)
            parties.void_entry(req(user), entries[user], "آزمون")
            self.assertEqual(self.bal(acc), before + 12_000)
        self.owe(self.crockery, 8_000)
        e = self.settle(self.partner, self.crockery)
        self.login(self.partner)
        self.assertContains(self.client.get("/central-office/purchases/"), f"/purchases/soft/{e.pk}/void/")
        self.assertEqual(self.client.post(f"/central-office/purchases/soft/{e.pk}/void/", {"reason": "آزمون"}).status_code, 302)
        self.assertEqual(self.bal(self.crockery), 8_000)
        e = self.settle(self.partner, self.crockery)
        parties.void_entry(req(self.owner), e, "آزمون")
        self.assertEqual(self.bal(self.crockery), 8_000)

    def test_void_outside_the_edit_window_is_refused(self):
        from datetime import timedelta
        with self.settings(PILOT_SOFT_RULES=False, BRANCH_BACKFILL_FROM="", BRANCH_BACKFILL_UNTIL=""):
            for acc, user in ((self.accs["shahin"], self.mgr["shahin"]), (self.accs["shahin"], self.partner), (self.crockery, self.partner)):
                self.owe(acc, 9_000)
                e = self.settle(user, acc)
                CounterpartyEntry.objects.filter(pk=e.pk).update(entry_date=timezone.localdate() - timedelta(days=40))
                e.refresh_from_db()
                self.assertFalse(soft.can_void(user, e))
                with self.assertRaises(BusinessError):
                    parties.void_entry(req(user), e, "آزمون")
                parties.void_entry(req(self.owner), e, "آزمون")
                self.owe(acc, 0)

    def test_older_invoice_corrected_afterwards(self):
        acc, m = self.accs["fatemi"], self.mgr["fatemi"]
        inv = parties.save_entry(req(m), acc=acc, kind="invoice", entry_date=D, amount=500_000)
        s = self.settle(m, acc)
        parties.save_entry(req(m), acc=acc, entry=inv, kind="invoice", entry_date=D, amount=450_000)
        self.assertEqual(self.bal(acc), -50_000)                              # simply right again
        s.refresh_from_db()
        self.assertEqual((s.amount, s.is_void), (500_000, False))
        parties.void_entry(req(m), s, "آزمون")
        self.assertEqual(self.bal(acc), 450_000)

    def test_no_opening_refused(self):
        acc = parties.open_branch_account(req(self.owner), location=self.locs["shahin"], name="بی افتتاحیه")
        with self.assertRaisesMessage(BusinessError, parties.NO_OPENING_MSG):
            self.settle(self.owner, acc, shown=1)

    def test_old_write_off_with_deactivation_unchanged_in_both_directions(self):
        for code, amount, kind in (("shahin", 25_000, "writeoff_down"), ("fatemi", -25_000, "writeoff_up")):
            acc = self.accs[code]
            self.owe(acc, amount)
            parties.write_off_and_deactivate(req(self.owner), acc=acc, reason="آزمون", confirm=True)
            acc.refresh_from_db()
            e = CounterpartyEntry.objects.get(account=acc)
            self.assertEqual((e.kind, e.soft, acc.is_active, self.bal(acc)), (kind, False, False, 0))
            for user in (self.partner, self.mgr[code]):
                with self.assertRaises(BusinessError):
                    parties.void_entry(req(user), e, "آزمون")

    def test_owner_line_for_others_and_seen(self):
        acc = self.accs["shahin"]
        self.owe(acc, 1_000)
        self.settle(self.owner, acc)
        self.assertEqual(soft.unseen().count(), 0)
        for user in (self.partner, self.mgr["shahin"]):
            self.owe(acc, 1_000)
            self.settle(user, acc)
        self.login(self.owner)
        self.assertContains(self.client.get("/", follow=True), "/owner/parties/soft/")
        page = self.client.get("/owner/parties/soft/")
        self.assertEqual(len(page.context["rows"]), 2)
        self.assertEqual(self.client.post("/owner/parties/soft/", {"upto": page.context["upto"]}).status_code, 302)
        self.assertEqual(soft.unseen().count(), 0)
        with self.assertRaises(BusinessError):
            soft.mark_seen(req(self.partner), 5)

    def test_offered_after_a_payment_only_when_small(self):
        for code in BRANCHES:
            acc, m, loc = self.accs[code], self.mgr[code], self.locs[code]
            src, _ = self.bank_source(loc)
            self.login(m)
            for left, offered in ((LIMIT, True), (LIMIT + 1, False), (0, False), (-5_000, False)):
                self.owe(acc, 2_000_000 + left)
                r = self.client.post(f"/branch/{code}/suppliers/{acc.pk}/entry/", {
                    "kind": "payment", "entry_date": "1405/09/21", "amount": "2000000", "payment_source": src.pk,
                    "client_token": uuid.uuid4().hex}, follow=True)
                self.assertEqual(self.bal(acc), left)
                said = any("فقط" in str(x) and "/soft/" in str(x) for x in r.context["messages"])
                self.assertEqual(said, offered, (code, left))
        self.assertFalse(CounterpartyEntry.objects.filter(soft=True).exists())       # never by itself

    def test_a_managers_card_payment_to_a_central_counterparty_never_shows_central_debt(self):
        acc = parties.account(self.gc)
        self.owe(self.gc, 5_000)
        self.assertIsNone(soft.offer_after_payment(self.mgr["shahin"], acc.acc))
        self.assertIsNone(soft.offer_after_payment(self.cm, acc.acc))
        self.assertIsNotNone(soft.offer_after_payment(self.partner, acc.acc))

    def test_pencil_is_no_way_around(self):
        from apps.owner import record_edit
        acc, m = self.accs["shahin"], self.mgr["shahin"]
        self.owe(acc, 7_000)
        e = self.settle(m, acc)
        for user in (self.owner, m):
            self.login(user)
            self.client.post(f"/owner/record/party_entry/{e.pk}/", {"kind": "writeoff_down", "amount": "1", "entry_date": "1405/09/21",
                                                                    "reason": "x", "action": "save"})
            self.client.post(f"/record/party_entry/{e.pk}/", {"kind": "writeoff_down", "amount": "1", "entry_date": "1405/09/21",
                                                              "reason": "x", "action": "save"})
            e.refresh_from_db()
            self.assertEqual((e.amount, e.is_void), (7_000, False))


class QuickDefineTests(TestCase):
    """Part 9: «+ تعریف جدید» on the money pages gives nobody a new right."""

    def setUp(self):
        from apps.accounts.models import Role, User
        from apps.core.models import Location
        self.locs = {c: Location.objects.get(code=c) for c in ("shahin", "shahrara", "fatemi")}
        mk = lambda n, r, loc=None: User.objects.create_user(n, password="x-Quick-107", role=r, location=loc)  # noqa: E731
        self.owner, self.cm = mk("q_owner", Role.OWNER), mk("q_cm", Role.CENTRAL_MANAGER)
        self.partner, self.acct = mk("q_partner", Role.PARTNER), mk("q_acct", Role.ACCOUNTANT)
        self.mgr = {c: mk(f"q_{c}", Role.BRANCH_MANAGER, loc) for c, loc in self.locs.items()}

    def test_counterparty_owner_only(self):
        from django.urls import reverse
        from apps.parties.models import Counterparty, PartyAccount
        central = reverse("office:quick_party")
        for user in (self.cm, self.partner, self.acct, *self.mgr.values()):
            self.client.force_login(user)
            for url in (central, *(reverse("parties:quick_party", args=[c]) for c in self.locs)):
                self.assertIn(self.client.get(url, {"q": "نام"}).status_code, (403, 404))
                self.assertIn(self.client.post(url, {"name": "نام تازه", "scope": "branch"}).status_code, (403, 404))
        self.assertFalse(Counterparty.objects.filter(name="نام تازه").exists())
        self.client.force_login(self.owner)
        r = self.client.post(central, {"name": "نام تازه"}).json()["item"]
        acc = PartyAccount.objects.get(pk=r["id"])
        self.assertEqual((acc.location_id, acc.counterparty.name), (None, "نام تازه"))
        self.assertEqual(self.client.post(central, {"name": "نام تازه"}).status_code, 400)          # never twice
        self.assertEqual(self.client.get(central, {"q": "نام تازه"}).json()["similar"][0]["id"], acc.pk)
        for code, loc in self.locs.items():
            url = reverse("parties:quick_party", args=[code])
            s = self.client.get(url, {"q": "نام تازه", "scope": "branch"}).json()["similar"][0]
            self.assertFalse(s["usable"])                                                        # no account with this branch yet
            item = self.client.post(url, {"name": "نام تازه", "scope": "branch"}).json()["item"]
            self.assertEqual((item["id"], item["side"]), (acc.counterparty_id, "branch"))
            self.assertTrue(PartyAccount.objects.filter(counterparty=acc.counterparty, location=loc).exists())
            self.assertTrue(self.client.get(url, {"q": "نام تازه", "scope": "branch"}).json()["similar"][0]["usable"])

    def test_employee_same_right_as_the_new_page(self):
        from django.urls import reverse
        from apps.personnel.models import Employee
        data = {"first_name": "آزمون", "name": "نمونه", "nationality": "foreign"}
        for code, loc in self.locs.items():
            url = reverse("personnel:quick", args=[code])
            others = [m for c, m in self.mgr.items() if c != code]
            for user in (self.cm, self.partner, self.acct, *others):
                self.client.force_login(user)
                same = self.client.get(reverse("personnel:new", args=[code])).status_code
                self.assertEqual(self.client.get(url).status_code, same, (code, user.username))
            self.client.force_login(self.mgr[code])
            item = self.client.post(url, data).json()["item"]
            self.assertEqual(Employee.objects.get(pk=item["id"]).location, loc)
            self.assertEqual(self.client.post(url, data).status_code, 400)                       # same name, same branch
            self.assertEqual(self.client.post(url, {**data, "name": "دیگر", "nationality": "iranian"}).status_code, 400)
            self.assertEqual(self.client.get(url, {"q": "آزمون نمونه"}).json()["similar"][0]["id"], item["id"])

    def test_buttons_only_where_the_right_exists(self):
        from django.urls import reverse
        self.client.force_login(self.owner)
        for name in ("office:purchases", "office:purchase_return", "office:purchase_amount"):
            self.assertContains(self.client.get(reverse(name)), 'data-quickdef="party"')
        self.client.force_login(self.cm)
        for name in ("office:purchases", "office:purchase_return"):
            r = self.client.get(reverse(name))
            self.assertNotContains(r, 'data-quickdef="party"')
            self.assertNotContains(r, "data-quick-chip")
        from apps.branch.models import PaymentSource
        for code, loc in self.locs.items():
            src = PaymentSource.objects.filter(location=loc, is_active=True).exclude(code="cash").order_by("pk").first()
            url = reverse("finance:card", args=[code, src.pk])
            self.client.force_login(self.mgr[code])
            r = self.client.get(url)
            self.assertNotContains(r, 'data-quickdef="party"')
            self.assertContains(r, 'data-quickdef="person"')
            self.client.force_login(self.owner)
            r = self.client.get(url)
            self.assertContains(r, 'data-quickdef="party"')
            self.assertContains(r, 'data-quickdef="person"')
