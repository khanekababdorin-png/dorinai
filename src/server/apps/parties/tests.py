"""
Counterparty / supplier accounts and barats (owner requests 1405/09/22 and 1405/09/23). Temporary test database only.

- identity vs accounts: central account (owner only) and independent accounts per branch, never merged
- payments read from cash closings, never counted twice; versioned openings; invoices / payments with audit
- barat: one real payment, two effects (central -> supplier and branch -> central), no double counting, no duplicates
- access: owner everything; branch manager only its own branch's supplier accounts and barats
"""
from apps.core.templatetags.fa import jdate
import datetime

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.models import CashClosing, CashClosingPersonLine, Expense, PaymentSource, PersonAccount
from apps.branch.tests import PW, closing_post, legacy_closings, make_users, shahin_person
from apps.central import services as central_services
from apps.central.models import CentralInvoice, CentralPayment
from apps.core import jalali
from apps.core.models import AuditLog, Location
from . import services
from .models import Barat, Counterparty, CounterpartyEntry, CounterpartyOpening, PartyAccount

D = datetime.timedelta


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class Base(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.shahrara = Location.objects.get(code="shahrara")
        self.today = timezone.localdate()
        self.yesterday = self.today - D(days=1)
        self.ghasemi = Counterparty.objects.get(name="آقای قاسمی")
        self.gc = services.central_account(self.ghasemi)          # created by data migration 0004
        self.login(self.mgr)

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW}).status_code, 302)

    def closing(self, shift=1, day=None, **over):
        """Shahin closing through the real form: «اشخاص» = قاسمی 100,000 + حامدی 200,000 + حیرانی 300,000 + ارش 400,000."""
        d = day or self.today
        r = self.client.post(f"/branch/shahin/closings/new/?shift={shift}", closing_post(jalali.format_input(d), shift, **over))
        self.assertEqual(r.status_code, 302, r.content.decode()[:800] if r.status_code != 302 else "")
        return CashClosing.objects.get(location=self.shahin, business_date=d, shift=shift)

    def other_branch_payment(self, loc, amount, day=None, shift=3, account=None):
        """A «پوز قاسمی» row in another branch's closing. Shahrara/Fatemi forms wait for their fields (open item 1),
        so the rows are created at model level; the accounts read them exactly like Shahin's."""
        pa, _ = PersonAccount.objects.get_or_create(location=loc, name="آقای قاسمی",
                                                    defaults={"counterparty": self.ghasemi, "account": account or self.gc})
        c, _ = CashClosing.objects.get_or_create(location=loc, business_date=day or self.today, shift=shift,
                                                 defaults={"created_by": self.owner})
        return CashClosingPersonLine.objects.create(closing=c, person=pa, account=pa.account, amount=amount,
                                                    created_by=self.owner)

    def opening(self, acc=None, direction="we_owe", amount=5_000_000, start=None, note="مانده دفتر"):
        return services.set_opening(req(self.owner), acc=acc or self.gc, direction=direction, amount=amount,
                                    start_date=start or self.yesterday, note=note)

    def fund(self, loc=None, code="cash", amount=5_000_000):
        """Opening balance of a branch main source (so manual supplier payments can leave it)."""
        from apps.finance import services as finance
        src = PaymentSource.objects.get(location=loc or self.shahin, code=code)
        finance.set_opening(req(self.owner), source=src, amount=amount, start_date=self.yesterday, note="شمارش")
        return src

    def branch_acc(self, loc, cp=None, user=None):
        return services.open_branch_account(req(user or self.owner), location=loc, counterparty=cp or self.ghasemi)


# ------------------------------------------------------------------ central account (shared by the branches)

class CentralAccountTests(Base):
    def test_migration_gave_each_counterparty_a_central_account(self):
        for p in PersonAccount.objects.filter(location=self.shahin):
            self.assertIsNotNone(p.account)
            # T-014a (D-033): ارش and توکلی default to Shahin's own account; every identity still has its central one
            self.assertEqual(p.account.is_central, p.name not in ("آقای آرش", "آقای توکلی"))
            self.assertEqual(p.account.counterparty, p.counterparty)
            self.assertIsNotNone(services.central_account(p.counterparty))
        self.assertEqual(PartyAccount.objects.filter(counterparty=self.ghasemi, location__isnull=True).count(), 1)

    def test_payments_of_three_branches_reduce_the_one_central_account(self):
        self.closing(1)                                          # Shahin: قاسمی 100,000
        self.other_branch_payment(self.shahrara, 250_000)
        self.other_branch_payment(self.fatemi, 50_000)
        self.opening(amount=5_000_000)
        acc = services.account(self.gc)
        self.assertEqual(acc.payments, 400_000)
        self.assertEqual(acc.balance, 4_600_000)
        self.assertEqual(acc.balance_label, "مرکزی به آقای قاسمی بدهکار است")   # T-075 (D-094): real names
        self.assertEqual(services.account(services.central_account(Counterparty.objects.get(name="آقای حامدی"))).payments, 200_000)

    def test_closing_edit_never_counts_twice(self):
        c = self.closing(1)
        self.opening(amount=1_000_000)
        for amount in ("150000", "120000"):
            post = closing_post(jalali.format_input(self.today), 1)
            post["pl_amount"] = [amount, "200000", "300000", "400000"]
            self.assertEqual(self.client.post(f"/branch/shahin/closings/{c.pk}/edit/", post).status_code, 302)
        self.assertEqual(services.account(self.gc).payments, 120_000)
        self.assertEqual(CashClosingPersonLine.objects.filter(person__counterparty=self.ghasemi).count(), 3)  # history kept
        self.assertEqual(services.account(self.gc).balance, 880_000)

    def test_ledger_rows_filter_and_running_balance(self):
        self.closing(1, day=self.yesterday)
        self.other_branch_payment(self.shahrara, 250_000)
        self.other_branch_payment(self.fatemi, 50_000, day=self.yesterday)
        self.opening(amount=1_000_000, start=self.yesterday)
        led = services.ledger(self.gc)
        self.assertEqual([(r.day, r.location.code, r.amount) for r in led.rows],
                         [(self.yesterday, "shahin", 100_000), (self.yesterday, "fatemi", 50_000),
                          (self.today, "shahrara", 250_000)])
        self.assertEqual([r.running for r in led.rows], [900_000, 850_000, 600_000])
        led = services.ledger(self.gc, location=self.shahrara)
        self.assertEqual([r.location.code for r in led.rows], ["shahrara"])
        self.assertFalse(led.show_running)
        led = services.ledger(self.gc, date_from=self.today, date_to=self.today)
        self.assertEqual((led.payments, led.balance_before, led.balance_end), (250_000, 850_000, 600_000))
        self.login(self.owner)
        url = f"/owner/parties/account/{self.gc.pk}/"
        page = self.client.get(url).content.decode()
        for text in ("گردش حساب و سوابق پرداختی", "حساب مرکزی", "شعبه شاهین", "شعبه شهرآرا", "شعبه فاطمی",
                     jdate(self.yesterday), "پرداخت از پوز X"):     # T-056: shown dates use non-breaking spaces
            self.assertIn(text, page)
        self.assertEqual(self.client.get(url, {"branch": "fatemi"}).context["led"].payments, 50_000)
        bad = self.client.get(url, {"date_from": jalali.format_input(self.today), "date_to": jalali.format_input(self.yesterday)})
        self.assertContains(bad, "«از تاریخ» نباید بعد از «تا تاریخ» باشد.")
        # the 1405/09/22 URL still opens the central account
        self.assertEqual(self.client.get(f"/owner/parties/{self.ghasemi.pk}/").context["acc"], self.gc)

    def test_opening_change_keeps_history_and_records(self):
        self.closing(1, day=self.yesterday)
        self.opening(amount=1_000_000, start=self.yesterday)
        lines = CashClosingPersonLine.objects.count()
        self.login(self.owner)
        r = self.client.post(f"/owner/parties/{self.ghasemi.pk}/opening/", {
            "direction": "party_owes", "amount": "300000", "start_date": jalali.format_input(self.today), "note": "اصلاح"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(CounterpartyOpening.objects.filter(account=self.gc).count(), 2)
        self.assertEqual(CounterpartyOpening.objects.filter(account=self.gc, superseded_at__isnull=True).count(), 1)
        self.assertEqual(CashClosingPersonLine.objects.count(), lines)
        acc = services.account(self.gc)
        self.assertEqual((acc.payments, acc.payments_all, acc.balance), (0, 100_000, -300_000))
        self.assertTrue(services.ledger(self.gc).rows[0].before_opening)
        self.assertTrue(AuditLog.objects.filter(action="counterparty_opening.update").exists())

    def test_owner_central_invoice_and_payment_entries(self):
        self.opening(amount=0, direction="settled")
        services.save_entry(req(self.owner), acc=self.gc, kind="invoice", entry_date=self.yesterday, amount=2_000_000,
                            description="گوشت انبار مرکزی", external_ref="F-12")
        self.assertEqual(services.account(self.gc).balance, 2_000_000)
        # owner decision 1405/09/23: a manual payment needs a branch source; a central account has none, so its
        # payments are the «پوز X» rows and barats only
        with self.assertRaises(services.BusinessError):
            services.save_entry(req(self.owner), acc=self.gc, kind="payment", entry_date=self.today, amount=500_000,
                                payment_source=PaymentSource.objects.get(location=self.shahin, code="cash"))
        with self.assertRaises(services.BusinessError):            # central accounts: owner only
            services.save_entry(req(self.mgr), acc=self.gc, kind="invoice", entry_date=self.today, amount=1)


# ------------------------------------------------------------------ branch supplier accounts

class BranchAccountTests(Base):
    def test_central_and_branch_accounts_of_one_identity_are_separate(self):
        sa = self.branch_acc(self.shahin)
        self.opening(acc=self.gc, amount=1_000_000)
        self.opening(acc=sa, amount=300_000)
        self.closing(1)                                   # «پوز قاسمی» pays into his CENTRAL account
        services.save_entry(req(self.mgr), acc=sa, kind="invoice", entry_date=self.today, amount=200_000)
        self.assertEqual(services.account(self.gc).balance, 900_000)
        self.assertEqual(services.account(sa).balance, 500_000)
        ov = services.overview(self.ghasemi)
        self.assertEqual((ov.central.balance, [a.balance for a in ov.branches], ov.branch_total), (900_000, [500_000], 500_000))

    def test_same_supplier_independent_per_branch(self):
        veg = Counterparty.objects.create(name="تره‌بار نمونه")
        s = services.open_branch_account(req(self.owner), location=self.shahin, counterparty=veg)   # owner only (T-005)
        f = self.branch_acc(self.fatemi, cp=veg)
        for acc, amount in ((s, 700_000), (f, 50_000)):
            self.opening(acc=acc, direction="settled", amount=0)
            services.save_entry(req(self.owner), acc=acc, kind="invoice", entry_date=self.today, amount=amount)
        cash = self.fund()
        services.save_entry(req(self.mgr), acc=s, kind="payment", entry_date=self.today, amount=200_000,
                            payment_source=cash)
        self.assertEqual((services.account(s).balance, services.account(f).balance), (500_000, 50_000))
        self.assertIsNone(services.central_account(veg))            # no central account was created
        with self.assertRaises(services.BusinessError):
            services.open_branch_account(req(self.owner), location=self.shahin, counterparty=veg)   # one per branch

    def test_manager_full_cycle_via_pages(self):
        # T-005: the OWNER opens the account (choice «طرف حساب خود شعبه») and sets its opening; the manager records.
        self.login(self.owner)
        r = self.client.post("/branch/shahin/suppliers/new/", {"scope": "branch", "counterparty": "",
                                                              "new_name": "سبزی فروشی آزمون"})
        self.assertEqual(r.status_code, 302)
        acc = PartyAccount.objects.get(counterparty__name="سبزی فروشی آزمون", location=self.shahin)
        base = f"/branch/shahin/suppliers/{acc.pk}/"
        self.assertEqual(self.client.post(base + "opening/", {"direction": "we_owe", "amount": "1000000",
                                                              "start_date": jalali.format_input(self.yesterday),
                                                              "note": "دفتر قبلی"}).status_code, 302)
        self.login(self.mgr)
        d = jalali.format_input(self.today)
        cash = self.fund()
        r = self.client.post(base + "entry/", {"kind": "payment", "entry_date": d, "amount": "1000000", "description": "تسویه"})
        self.assertContains(r, "منبع پرداخت را انتخاب کنید")                     # no payment without a source
        self.client.post(base + "entry/", {"kind": "payment", "entry_date": d, "amount": "1000000", "description": "تسویه",
                                           "payment_source": cash.pk})
        self.assertEqual(services.account(acc).balance, 0)                       # settled
        self.client.post(base + "entry/", {"kind": "invoice", "entry_date": d, "amount": "400000",
                                           "description": "بار جدید سبزی", "external_ref": "۱۲۳"})   # after settlement
        self.assertEqual(services.account(acc).balance, 400_000)
        inv = CounterpartyEntry.objects.get(account=acc, kind="invoice")
        # controlled correction: audited with before / after
        self.assertEqual(self.client.post(f"/branch/shahin/suppliers/entries/{inv.pk}/edit/", {
            "kind": "invoice", "entry_date": d, "amount": "450000", "description": "بار جدید سبزی", "external_ref": "123"}).status_code, 302)
        log = AuditLog.objects.filter(action="counterparty_entry.update").latest("pk")
        self.assertEqual((log.before["amount"], log.after["amount"]), (400_000, 450_000))
        self.assertEqual(services.account(acc).balance, 450_000)
        self.client.post(f"/branch/shahin/suppliers/entries/{inv.pk}/void/", {"reason": "ثبت اشتباه"})
        self.assertEqual(services.account(acc).balance, 0)
        self.assertTrue(CounterpartyEntry.objects.filter(pk=inv.pk, is_void=True).exists())        # kept
        page = self.client.get(base).content.decode()
        for text in ("گردش حساب و سوابق پرداختی", "حساب شعبه شاهین", "بار جدید سبزی", "+ فاکتور"):
            self.assertIn(text, page)
        self.assertContains(self.client.get("/branch/shahin/suppliers/"), "سبزی فروشی آزمون")

    @override_settings(BRANCH_BACKFILL_UNTIL="")   # T-006: one-day rule, backfill period off
    def test_edit_window_for_manager(self):
        acc = self.branch_acc(self.shahin)
        old = self.today - D(days=5)
        with self.assertRaises(services.BusinessError):
            services.save_entry(req(self.mgr), acc=acc, kind="invoice", entry_date=old, amount=1000)
        e = services.save_entry(req(self.owner), acc=acc, kind="invoice", entry_date=old, amount=1000)   # owner: any date
        with self.assertRaises(services.BusinessError):
            services.void_entry(req(self.mgr), e, "قدیمی")

    def test_branch_pos_x_pays_the_branch_account(self):
        sa = self.branch_acc(self.shahin, cp=Counterparty.objects.create(name="آقای میوه"))
        p = PersonAccount.objects.get(location=self.shahin, account=sa)      # T-014a: created with the account
        self.assertFalse(PersonAccount.objects.filter(counterparty=sa.counterparty).exclude(location=self.shahin).exists())
        post = closing_post(jalali.format_input(self.today), 1)
        post["pl_person"] = [str(p.pk)]
        post["pl_amount"] = ["90000"]
        self.assertEqual(self.client.post("/branch/shahin/closings/new/?shift=1", post).status_code, 302)
        self.assertEqual(services.account(sa).payments_all, 90_000)
        self.assertEqual(services.account(self.gc).payments_all, 0)
        # a branch-supplier POS is never a barat source
        self.assertEqual([s for s in services.barat_sources(self.shahin, self.today) if s.src.person_id == p.pk], [])


# ------------------------------------------------------------------ barat (three-way settlement)

class BaratTests(Base):
    """Manual barats from «پوز X» rows: the path of HISTORIC closings (before T-014). New closings: tests_t014.py."""
    def setUp(self):
        legacy_closings(self)
        super().setUp()
        self.login(self.owner)
        self.client.post("/owner/central/shahin/opening/", {"direction": "branch_owes", "amount": "1000000",
                                                            "start_date": jalali.format_input(self.yesterday), "note": "دفتر"})
        self.opening(acc=self.gc, amount=1_000_000)
        self.login(self.mgr)
        self.c = self.closing(1)                                   # «پوز قاسمی» 100,000 today
        self.key = f"p:{self.c.pk}:{shahin_person('آقای قاسمی').pk}"

    def post_barat(self, amount="100000", token="t-1", key=None, account=""):
        """T-038 (D-048): the barat page is gone; the same service records it (returns the error text or None)."""
        acc = PartyAccount.objects.get(pk=account) if account else None
        try:
            services.create_barat(req(self.mgr), location=self.shahin, day=self.today, source_key=key or self.key,
                                  amount=int(amount), account=acc, description="تسویه گوشت", client_token=token)
        except services.BusinessError as e:
            return str(e)
        return None

    def test_barat_reduces_both_debts_once(self):
        self.assertEqual(services.account(self.gc).balance, 900_000)                 # the real payment (POS row)
        self.assertEqual(central_services.balance(self.shahin).balance, 1_000_000)
        gp = shahin_person("آقای قاسمی").pk
        self.assertEqual([p["remaining"] for p in services.pending_barat_lines(self.shahin) if p["person_id"] == gp],
                         [100_000])                                                   # paid, not yet settled with central
        self.assertIsNone(self.post_barat())
        b = Barat.objects.get()
        self.assertEqual(services.account(self.gc).balance, 900_000)                 # NOT reduced a second time
        self.assertEqual(central_services.balance(self.shahin).balance, 900_000)      # branch -> central reduced
        self.assertEqual((b.central_payment.amount, b.account, b.location), (100_000, self.gc, self.shahin))
        self.assertEqual([p for p in services.pending_barat_lines(self.shahin) if p["person_id"] == gp], [])
        led = services.ledger(self.gc)
        self.assertEqual([x.number for x in led.rows[0].barats], [b.number])          # link shown on the supplier side
        self.assertIn("تسویه با تأمین‌کننده‌ی مرکزی", b.central_payment.source_label)   # central side (T-038: no «برات N»)
        for action in ("barat.create", "central_payment.create"):
            self.assertTrue(AuditLog.objects.filter(action=action).exists())

    def test_no_duplicate_and_no_double_use_of_the_payment(self):
        self.post_barat(token="same")
        self.assertIsNone(self.post_barat(token="same"))     # resubmitted form: same document
        self.assertEqual((Barat.objects.count(), CentralPayment.objects.count()), (1, 1))
        self.assertIn("بیشتر است", self.post_barat(amount="1", token="other"))   # the POS row is fully used
        self.assertEqual(Barat.objects.count(), 1)
        with self.assertRaises(services.BusinessError):
            services.create_barat(req(self.mgr), location=self.shahin, day=self.today, source_key=self.key,
                                  amount=1, client_token="direct")
        d = jalali.format_input(self.today)                   # an ordinary central payment from it: also refused
        self.client.post(f"/branch/shahin/central/payments/new/?date={d}",
                         {"date": d, "pay_source": [self.key], "pay_amount": ["1"], "pay_note": [""]})
        self.assertEqual(CentralPayment.objects.count(), 1)
        post = closing_post(d, 1)                             # the closing cannot drop below what the barat used
        post["pl_amount"] = ["50000", "200000", "300000", "400000"]
        self.assertContains(self.client.post(f"/branch/shahin/closings/{self.c.pk}/edit/", post), "بابت پرداخت به مرکزی")
        self.assertEqual(services.account(self.gc).payments_all, 100_000)
        self.assertEqual(central_services.balance(self.shahin).balance, 900_000)

    def test_void_removes_both_effects_and_frees_the_source(self):
        self.post_barat()
        b = Barat.objects.get()
        # (Superseded 1405/10/07, T-101 / D-119: voiding the central payment alone was refused with a message that
        #  pointed elsewhere; now it voids the barat with it — one document, never a dead end.)
        central_services.void_payment(req(self.mgr), b.central_payment, "اشتباه ثبت شد")
        b.refresh_from_db()
        self.assertTrue(b.is_void and b.central_payment.is_void)
        self.assertEqual(central_services.balance(self.shahin).balance, 1_000_000)
        self.assertEqual(services.account(self.gc).balance, 900_000)                 # the POS payment stays real
        self.assertIsNone(self.post_barat(token="t-2"))                              # source free again
        self.assertTrue(AuditLog.objects.filter(action="barat.void").exists())

    def test_barat_paid_from_an_expense(self):
        cash = PaymentSource.objects.get(location=self.shahin, code="cash")
        e = Expense.objects.create(location=self.shahin, expense_date=self.today, expense_time=datetime.time(9),
                                   amount=50_000, description="واریز به تأمین‌کننده", payment_source=cash, created_by=self.mgr)
        self.assertIsNone(self.post_barat(amount="30000", key=f"e:{e.pk}", account=str(self.gc.pk), token="exp"))
        self.assertEqual(services.account(self.gc).balance, 870_000)                 # barat row = the payment
        self.assertEqual(central_services.balance(self.shahin).balance, 970_000)
        self.assertEqual([r.kind for r in services.ledger(self.gc).rows], ["pos", "barat"])
        r = self.post_barat(amount="1000", key=f"e:{e.pk}", account="", token="exp2")   # expense needs a supplier
        self.assertIn("تأمین‌کننده‌ی مرکزی را انتخاب کنید", r)
        r = self.post_barat(amount="30000", key=f"e:{e.pk}", account=str(self.gc.pk), token="exp3")
        self.assertIn("بیشتر است", r)                                                    # 20,000 left

    def test_barat_pages_removed_but_rules_kept(self):
        """T-038 (owner, D-048): no barat page (branch or owner) and no «برات» word on the related pages; the
        service still refuses another branch's manager."""
        self.post_barat()
        b = Barat.objects.get()
        for url in ("/branch/shahin/barats/", "/branch/shahin/barats/new/", f"/branch/shahin/barats/{b.pk}/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        for url in ("/branch/shahin/suppliers/", "/branch/shahin/central/"):
            self.assertNotIn("برات", self.client.get(url).content.decode(), url)
        with self.assertRaises(services.BusinessError):
            services.create_barat(req(self.other), location=self.shahin, day=self.today, source_key=self.key,
                                  amount=1, client_token="x")
        self.login(self.owner)
        self.assertEqual(self.client.get("/owner/parties/barats/").status_code, 404)
        for url in ("/owner/parties/", f"/owner/parties/account/{self.gc.pk}/"):
            self.assertNotIn("برات", self.client.get(url).content.decode(), url)


# ------------------------------------------------------------------ access

class AccessTests(Base):
    def test_manager_sees_only_own_branch_accounts_never_central(self):
        sa = self.branch_acc(self.shahin)
        fa = self.branch_acc(self.fatemi)
        self.opening(acc=self.gc, amount=1_000_000)
        self.assertEqual(self.client.get(f"/branch/shahin/suppliers/{sa.pk}/").status_code, 200)
        for pk in (self.gc.pk, fa.pk):                                # central / other branch via own URL: 404
            self.assertEqual(self.client.get(f"/branch/shahin/suppliers/{pk}/").status_code, 404)
            self.assertEqual(self.client.get(f"/branch/shahin/suppliers/{pk}/opening/").status_code, 404)
        list_page = self.client.get("/branch/shahin/suppliers/").content.decode()
        self.assertNotIn("حساب مرکزی", list_page)
        cm = User.objects.create_user("t_cm", password=PW, role=Role.CENTRAL_MANAGER)
        for user in (self.mgr, self.other, cm):
            self.login(user)
            for url in ("/owner/parties/", f"/owner/parties/{self.ghasemi.pk}/", f"/owner/parties/account/{self.gc.pk}/",
                        f"/owner/parties/{self.ghasemi.pk}/accounts/", "/owner/parties/new/",
                        f"/owner/parties/account/{sa.pk}/"):
                expected = 404 if user is cm else 403        # T-012: central manager sees only its dashboard
                self.assertEqual(self.client.get(url).status_code, expected, (user.username, url))
        self.login(self.other)
        self.assertEqual(self.client.get("/branch/shahin/suppliers/").status_code, 404)
        for f in (lambda: services.set_opening(req(self.mgr), acc=self.gc, direction="settled", amount=0,
                                               start_date=self.today, note="x"),
                  lambda: services.save_entry(req(self.mgr), acc=fa, kind="invoice", entry_date=self.today, amount=1),
                  lambda: services.open_branch_account(req(self.mgr), location=self.fatemi, name="x"),
                  lambda: services.create_counterparty(req(self.mgr), name="x", scope="central")):
            with self.assertRaises(services.BusinessError):
                f()
        self.assertFalse(services.can_view_account(self.mgr, self.gc))

    def test_closing_and_pos_pages_show_no_central_figures(self):
        self.closing(1)
        self.opening(amount=1_000_000)
        for url in ("/branch/shahin/", "/branch/shahin/closings/new/?shift=2"):     # T-093c: «پوزهای X» = owner only
            page = self.client.get(url).content.decode()
            for secret in ("مبلغ افتتاحیه", "گردش حساب", "دُرین به تأمین‌کننده", "/owner/parties"):
                self.assertNotIn(secret, page, (url, secret))

    def test_pos_x_account_locked_after_history(self):
        nouri = Counterparty.objects.create(name="آقای نوری")
        na = PartyAccount.objects.create(counterparty=nouri, location=None)
        self.login(self.owner)                                       # T-093c (D-111): owner only
        self.assertEqual(self.client.post("/branch/shahin/pos-x/new/", {"account": na.pk, "pos_name": ""}).status_code, 302)
        r = self.client.post("/branch/shahin/pos-x/new/", {"account": na.pk, "pos_name": "پوز دوم"})
        self.assertContains(r, "قبلاً پوز X ثبت شده")
        self.login(self.mgr)
        self.closing(1)
        self.login(self.owner)
        p = shahin_person("آقای قاسمی")
        self.client.post(f"/branch/shahin/pos-x/{p.pk}/edit/", {"account": na.pk, "pos_name": "پوز ملت"})
        p.refresh_from_db()
        self.assertEqual((p.account, p.pos_name), (self.gc, "پوز ملت"))
        other = self.branch_acc(self.fatemi, cp=nouri)              # another branch's account is not offered
        self.assertNotContains(self.client.get("/branch/shahin/pos-x/new/"), f'value="{other.pk}"')


# ------------------------------------------------------------------ owner management and identities

class OwnerManagementTests(Base):
    def test_owner_crud_delete_rules_and_audit(self):
        self.login(self.owner)
        self.assertEqual(self.client.post("/owner/parties/new/", {"name": "آقای نوری", "note": "", "scope": "central"}).status_code, 302)
        cp = Counterparty.objects.get(name="آقای نوری")
        self.assertIsNotNone(services.central_account(cp))
        self.client.post("/owner/parties/new/", {"name": "تره‌بار فقط شعبه", "note": "", "scope": "branch",
                                                 "branch": self.shahin.pk})
        self.assertIsNone(services.central_account(Counterparty.objects.get(name="تره‌بار فقط شعبه")))
        self.client.post(f"/owner/parties/{cp.pk}/edit/", {"name": "آقای نوری‌زاده", "note": "", "reason": "اصلاح نام"})
        cp.refresh_from_db()
        self.assertEqual(cp.name, "آقای نوری‌زاده")
        # T-029 (D-044): the name must be typed again to confirm
        self.assertContains(self.client.post(f"/owner/parties/{cp.pk}/delete/", {"reason": "اشتباه"}), "نام طرف‌حساب")
        self.assertEqual(self.client.post(f"/owner/parties/{cp.pk}/delete/", {"reason": "اشتباه", "confirm_name": cp.name}).status_code, 302)
        self.assertFalse(Counterparty.objects.filter(pk=cp.pk).exists())
        self.login(self.mgr)
        self.closing(1)
        self.login(self.owner)
        # T-029 (D-044, replaces «only without history»): the owner can delete a counterparty WITH history
        r = self.client.post(f"/owner/parties/{self.ghasemi.pk}/delete/", {"reason": "حذف", "confirm_name": self.ghasemi.name})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Counterparty.objects.filter(pk=self.ghasemi.pk).exists())
        for action in ("counterparty.create", "party_account.create", "counterparty.update", "counterparty.hard_delete"):
            self.assertTrue(AuditLog.objects.filter(action=action).exists(), action)

    def test_deactivated_identity_not_offered_in_closing(self):
        self.assertContains(self.client.get("/branch/shahin/closings/new/?shift=1"), "پوز آقای قاسمی")
        services.set_active(req(self.owner), cp=self.ghasemi, active=False, reason="پایان همکاری")
        self.assertNotContains(self.client.get("/branch/shahin/closings/new/?shift=1"), "پوز آقای قاسمی")

    def test_list_detail_pages_and_missing_opening_not_zero(self):
        sa = self.branch_acc(self.shahin)
        self.login(self.owner)
        page = self.client.get("/owner/parties/").content.decode()
        # (Superseded 1405/09/26 (2026-12-17), T-047: the list shows only names; balances are on the detail page.)
        self.assertIn("آقای قاسمی", page)
        self.assertIn(f'href="/owner/parties/{self.ghasemi.pk}/accounts/"', page)
        page = self.client.get(f"/owner/parties/{self.ghasemi.pk}/accounts/").content.decode()
        self.assertIn("حساب مرکزی", page)
        self.assertIn("حساب شعبه شاهین", page)
        self.assertIn("ناقص — افتتاحیه ثبت نشده", page)          # T-047: moved here from the list
        self.assertIsNone(services.account(sa).balance)
        self.assertIn("طرف‌حساب‌ها", self.client.get("/owner/parties/").content.decode())   # T-024: «حساب‌ها» tab

    def test_opening_validation(self):
        with self.assertRaises(services.BusinessError):
            self.opening(direction="we_owe", amount=0)
        self.opening(direction="settled", amount=999)
        self.assertEqual(CounterpartyOpening.objects.get().amount, 0)


# ------------------------------------------------------------------ branch -> central debt: future transfers

class CentralTransferStructureTests(Base):
    def test_transfer_invoice_is_idempotent_and_owner_only(self):
        inv, created = central_services.record_transfer_invoice(
            req(self.owner), location=self.shahin, invoice_date=self.today, amount=3_000_000, description="برنج",
            external_ref="H-100")
        again, created2 = central_services.record_transfer_invoice(
            req(self.owner), location=self.shahin, invoice_date=self.today, amount=3_000_000, description="برنج",
            external_ref="H-100")
        self.assertTrue(created)
        self.assertFalse(created2)
        self.assertEqual(again.pk, inv.pk)
        self.assertEqual(inv.origin, CentralInvoice.Origin.TRANSFER)
        self.assertEqual(central_services.balance(self.shahin).invoices, 3_000_000)
        with self.assertRaises(services.BusinessError):
            central_services.record_transfer_invoice(req(self.mgr), location=self.shahin, invoice_date=self.today,
                                                     amount=1, description="x", external_ref="H-101")


# ------------------------------------------------------------------ owner decisions 1405/09/23

class SupplierPaymentSourceTests(Base):
    def test_manual_payment_requires_a_source_and_leaves_it(self):
        from apps.finance import services as finance
        acc = self.branch_acc(self.shahin, cp=Counterparty.objects.create(name="قصابی آزمون"))
        cash = self.fund(amount=1_000_000)
        with self.assertRaises(services.BusinessError):
            services.save_entry(req(self.mgr), acc=acc, kind="payment", entry_date=self.today, amount=100_000)
        e = services.save_entry(req(self.mgr), acc=acc, kind="payment", entry_date=self.today, amount=300_000,
                                payment_source=cash)
        st = finance.source_status(cash, self.today)
        self.assertEqual((st.supplier, st.computed, st.expenses), (300_000, 700_000, 0))   # source: supplier column
        from apps.branch.services import day_summary
        self.assertEqual(day_summary(self.shahin, self.today).expenses, 300_000)   # T-014a: a branch expense, once
        # D-034 (T-016a): a payment above the source balance is no longer blocked (tests_t016a.py)
        services.save_entry(req(self.mgr), acc=acc, entry=e, kind="payment", entry_date=self.today, amount=1_000_000,
                            payment_source=cash)                         # its own amount is freed for the correction
        self.assertEqual(finance.computed_balance(cash, self.today), 0)
        with self.assertRaises(services.BusinessError):                 # another branch's source
            services.save_entry(req(self.owner), acc=acc, kind="payment", entry_date=self.today, amount=1,
                                payment_source=PaymentSource.objects.get(location=self.fatemi, code="cash"))
        services.void_entry(req(self.mgr), e, "اشتباه")
        self.assertEqual(finance.computed_balance(cash, self.today), 1_000_000)
        self.login(self.owner)
        self.assertContains(self.client.get("/owner/sources/"), "پرداخت به تأمین‌کننده")


class CentralReturnTests(Base):
    def test_return_reduces_debt_without_payment(self):
        from apps.central.models import CentralReturn
        from apps.central.tests import before_t107c
        d = jalali.format_input(self.today)
        with before_t107c():
            self.client.post("/branch/shahin/central/invoices/new/", {"invoice_date": d, "category": "cold",
                                                                      "description": "کباب منجمد", "amount": "2000000"})
        from apps.central.tests import confirm_all_by_central            # T-012: central confirms branch invoices
        from apps.central.models import CentralInvoice
        confirm_all_by_central(CentralInvoice.objects.all())
        r = self.client.post("/branch/shahin/central/returns/new/", {
            "return_date": d, "category": "cold", "description": "برگشت کباب منجمد", "amount": "500000",
            "external_ref": "R-1", "note": ""})
        self.assertEqual(r.status_code, 302)
        ret = CentralReturn.objects.get()
        b = central_services.balance(self.shahin)
        self.assertEqual((b.invoices, b.payments, b.returns, b.balance), (2_000_000, 0, 500_000, 1_500_000))
        self.assertEqual(CentralPayment.objects.count(), 0)          # not a payment, not a barat
        self.assertEqual(Barat.objects.count(), 0)
        self.assertIn("return", [row["kind"] for row in central_services.ledger(self.shahin)])
        page = self.client.get("/branch/shahin/central/").content.decode()
        self.assertIn("برگشت کالا به مرکزی", page)
        self.assertIn(ret.number, page)
        self.assertContains(self.client.get(f"/branch/shahin/central/returns/{ret.pk}/"), "پرداخت نقدی نیست")
        self.client.post(f"/branch/shahin/central/returns/{ret.pk}/void/", {"reason": "اشتباه ثبت شد"})
        self.assertEqual(central_services.balance(self.shahin).balance, 2_000_000)
        self.assertTrue(CentralReturn.objects.filter(pk=ret.pk, is_void=True).exists())
        for action in ("central_return.create", "central_return.void"):
            self.assertTrue(AuditLog.objects.filter(action=action).exists())
        self.login(self.other)
        self.assertEqual(self.client.get(f"/branch/shahin/central/returns/{ret.pk}/").status_code, 404)

    def test_owner_transfer_form_blocks_duplicates(self):
        self.login(self.owner)
        data = {"external_ref": "H-200", "invoice_date": jalali.format_input(self.today), "category": "other",
                "description": "برنج", "amount": "4000000", "note": ""}
        self.assertEqual(self.client.post("/owner/central/shahin/transfer/", data).status_code, 302)
        r = self.client.post("/owner/central/shahin/transfer/", data, follow=True)
        self.assertContains(r, "قبلاً برای شعبه شاهین ثبت شده بود")
        self.assertEqual(CentralInvoice.objects.filter(origin="transfer").count(), 1)
        self.assertEqual(self.client.post("/owner/central/fatemi/transfer/", data).status_code, 302)   # another branch
        self.assertEqual(CentralInvoice.objects.filter(origin="transfer").count(), 2)
        self.login(self.mgr)
        self.assertEqual(self.client.get("/owner/central/shahin/transfer/").status_code, 403)
