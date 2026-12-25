"""T-090 (owner, D-106): «حذف مالک» (owner-only complete delete with restore), the card summary order, the website
comments entry. Temporary test database only; invented amounts and names."""
from datetime import timedelta

from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.models import Expense, PaymentSource
from apps.branch.tests import PW
from apps.central.models import CentralPayment
from apps.core.deleted import is_deleted
from apps.core.models import AuditLog, DeletedRecord
from apps.finance import services as finance
from apps.finance.models import SourceExit
from apps.owner import delete as od
from apps.parties import services as parties
from apps.parties.models import Barat, CounterpartyEntry, PartyAccount
from apps.parties.tests_t013_flow import BRANCHES, D, req
from apps.parties.tests_t014a import T014aBase
from apps.personnel import services as ps
from apps.personnel.tests import data, nid

from apps.core import jalali as _j
DI = _j.format_input(D)


def card_url(loc, src, day=D):
    from apps.core import jalali
    return f"/branch/{loc.code}/cards/{src.pk}/?date={jalali.format_input(day)}"


class Base(T014aBase):
    def setUp(self):
        super().setUp()
        for loc in self.locs.values():
            src, _ = self.bank_source(loc)
            finance.set_opening(req(self.owner), source=src, amount=10_000_000, start_date=D - timedelta(days=5),
                                note="آزمون")

    def exit_(self, loc, src, amount, title="A", day=D):
        return finance.save_exit(req(self.owner), location=loc, source=src, day=day, title=title, amount=amount)

    def snapshot(self):
        """Every balance the owner cares about, per branch: card closing balance and chain balance of 10 days, the real
        balances, the branch ↔ central balance."""
        out = {}
        for code, loc in self.locs.items():
            src, _ = self.bank_source(loc)
            for i in range(-3, 7):
                d = D + timedelta(days=i)
                out[(code, "computed", d)] = finance.computed_balance(src, d)
                out[(code, "expected", d)] = finance.expected_balance(src, d)
                cd = finance.card_day(src, d)
                out[(code, "diff", d)] = cd.diff
            out[(code, "reals")] = list(src.real_balances.filter(superseded_at__isnull=True)
                                        .values_list("day", "amount"))
            out[(code, "central")] = self.branch_debt(loc)
        return out

    def delete(self, obj, user=None):
        self.login(user or self.owner)
        return self.client.post(reverse("owner:record_delete", args=[od.key_for(obj), obj.pk]), {"confirm": "1"})


class OwnerDeleteTests(Base):
    def test_ordinary_expense_every_branch_gone_from_lists_and_totals_and_restore(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            before = self.snapshot()
            e = self.expense(loc, src, 700_000, "نان اشتباه")
            self.assertNotEqual(finance.computed_balance(src, D), before[(code, "computed", D)])
            self.login(self.owner)
            page = self.client.get(reverse("owner:record_delete", args=["expense", e.pk]))
            self.assertContains(page, "نان اشتباه")                     # one confirm: date, amount, description
            self.assertContains(page, "۷۰۰٬۰۰۰")
            self.assertEqual(self.delete(e).status_code, 302)
            e.refresh_from_db()
            self.assertTrue(e.is_void)                                  # never erased from the database
            self.assertTrue(Expense.objects.filter(pk=e.pk).exists())
            self.assertTrue(is_deleted(e))
            self.assertEqual(self.snapshot(), before)                   # every total back as before
            # gone from every list, for every role
            for u in (self.owner, self.mgr[code]):
                self.login(u)
                for url in (card_url(loc, src), f"/branch/{code}/expenses/?date={DI}"):
                    self.assertNotContains(self.client.get(url), "نان اشتباه")
            log = AuditLog.objects.get(action="owner.delete", object_id=str(e.pk))
            self.assertEqual((log.actor, log.before["amount"]), (self.owner, 700_000))
            # restore (owner only, once)
            batch = DeletedRecord.objects.get(model="branch.expense", object_id=e.pk).batch
            self.login(self.owner)
            self.client.post(reverse("owner:deleted_list"), {"batch": batch})
            e.refresh_from_db()
            self.assertFalse(e.is_void)
            self.assertFalse(is_deleted(e))
            self.assertEqual(finance.computed_balance(src, D), before[(code, "computed", D)] - 700_000)
            self.assertTrue(AuditLog.objects.filter(action="owner.restore", object_id=str(e.pk)).exists())
            od.delete_record(req(self.owner), e)                          # leave the branch as it was

    def test_exit_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            before = self.snapshot()
            x = self.exit_(loc, src, 1_200_000, title=loc.exit_titles[0])
            self.assertEqual(self.delete(x).status_code, 302)
            x.refresh_from_db()
            self.assertTrue(x.is_void and is_deleted(x))
            self.assertEqual(self.snapshot(), before)
            self.login(self.owner)
            self.assertNotContains(self.client.get(card_url(loc, src)), "۱٬۲۰۰٬۰۰۰")

    def test_supplier_payment_to_central_supplier_removes_expense_barat_and_central_payment(self):
        loc = self.locs["fatemi"]
        src, _ = self.bank_source(loc)
        before, sup0 = self.snapshot(), parties.account(self.gc).balance
        kind, doc = parties.pay_supplier(req(self.mgr["fatemi"]), location=loc, source=src, counterparty=self.ghasemi,
                                         target="central", day=D, amount=2_000_000, note="", client_token="t090-b1")
        b = Barat.objects.get(pk=doc.pk)
        e, cp = b.expense, b.central_payment
        self.assertNotEqual(parties.account(self.gc).balance, sup0)
        self.login(self.owner)
        self.assertContains(self.client.get(reverse("owner:record_delete", args=["expense", e.pk])), "تسویه مرکزی")
        self.delete(e)
        for o in (e, b, cp):
            o.refresh_from_db()
            self.assertTrue(o.is_void and is_deleted(o), o)           # no half-deleted record on any side
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(parties.account(self.gc).balance, sup0)
        # restore brings all three back together
        batch = DeletedRecord.objects.get(model="branch.expense", object_id=e.pk).batch
        self.assertEqual(od.restore(req(self.owner), batch), 3)
        self.assertEqual(self.branch_debt(loc), before[("fatemi", "central")] - 2_000_000)

    def test_branch_supplier_payment_entry(self):
        acc = PartyAccount.objects.filter(counterparty__in=[self.arsh, self.tavakoli], location__isnull=False,
                                          is_active=True).first()
        loc = acc.location
        src, _ = self.bank_source(loc)
        before, bal0 = self.snapshot(), parties.account(acc).balance
        kind, p = parties.pay_supplier(req(self.owner), location=loc, source=src, counterparty=acc.counterparty,
                                       target="branch", day=D, amount=900_000, note="", client_token="t090-p1")
        self.assertIsInstance(p, CounterpartyEntry)
        self.delete(p)
        p.refresh_from_db()
        self.assertTrue(p.is_void and is_deleted(p))
        self.assertEqual((self.snapshot(), parties.account(acc).balance), (before, bal0))
        self.login(self.owner)
        r = self.client.get(reverse("owner:party_ledger", args=[acc.counterparty.pk]) + f"?account={acc.pk}")
        self.assertNotContains(r, "۹۰۰٬۰۰۰")

    def test_salary_advance_and_split_payment_leave_the_person_account(self):
        loc = self.locs["shahin"]
        src = PaymentSource.objects.get(location=loc, code="cash")
        emp = ps.create_employee(req(self.owner), location=loc,
                                 data=data(first="نمونه", national_id=nid("623456789"),
                                           hire_date=ps.month_bounds(*ps.month_of(D))[0], monthly_salary=300_000_000))
        jy, jm = ps.month_of(D)
        m0 = ps.month_salary(emp, jy, jm)
        (adv,), _ = ps.record_staff_payment(req(self.owner), location=loc, employee=emp, kind="advance", source=src,
                                            day=D, amount=4_000_000)
        self.assertEqual(ps.month_salary(emp, jy, jm).advances, m0.advances + 4_000_000)
        self.delete(adv)
        self.assertEqual(ps.month_salary(emp, jy, jm).advances, m0.advances)
        self.assertNotIn(adv.pk, [x.pk for x in ps.all_payments(emp)])
        self.assertNotIn(adv.pk, [x.pk for x in ps.month_salary(emp, jy, jm).expenses])
        # a split payment (two rows of one payment) goes as a whole
        a = self.expense(loc, src, 1_000_000, "x")
        b = self.expense(loc, src, 2_000_000, "y")
        Expense.objects.filter(pk__in=[a.pk, b.pk]).update(staff_split="t090split")
        a.refresh_from_db()
        self.delete(a)
        b.refresh_from_db()
        self.assertTrue(b.is_void and is_deleted(b))

    def test_payment_to_central_from_card(self):
        loc = self.locs["shahrara"]
        src, _ = self.bank_source(loc)
        before = self.snapshot()
        self.login(self.mgr["shahrara"])
        r = self.client.post("/branch/shahrara/central/payments/direct/", {
            "method": "card", "source": src.pk, "date": DI,
            "amount": "3,000,000", "note": "قسط"})
        self.assertEqual(r.status_code, 302)
        p = CentralPayment.objects.get(location=loc, is_void=False)
        self.delete(p.expense)
        p.refresh_from_db()
        self.assertTrue(p.is_void and is_deleted(p))
        self.assertEqual(self.snapshot(), before)
        self.login(self.owner)
        self.assertNotContains(self.client.get(f"/branch/shahrara/central/"), "قسط")

    def _di(self):
        from apps.core import jalali
        return jalali.format_input(D)

    def test_past_day_before_a_recorded_real_balance_real_balance_never_changes(self):
        loc = self.locs["shahin"]
        src, _ = self.bank_source(loc)
        e = self.expense(loc, src, 500_000, "قدیمی")                  # day D
        finance.save_real_balance(req(self.owner), source=src, day=D + timedelta(days=2), amount=9_000_000)
        finance.save_real_balance(req(self.owner), source=src, day=D - timedelta(days=1), amount=9_800_000)
        reals0 = list(src.real_balances.filter(superseded_at__isnull=True).values_list("day", "amount"))
        cd_before = finance.card_day(src, D + timedelta(days=2))
        self.delete(e)
        self.assertEqual(list(src.real_balances.filter(superseded_at__isnull=True).values_list("day", "amount")),
                         reals0)                                       # typed figures untouched
        cd_after = finance.card_day(src, D + timedelta(days=2))
        self.assertEqual(cd_after.real, cd_before.real)
        self.assertEqual(cd_after.computed, cd_before.computed + 500_000)   # the shortage corrects itself
        self.assertEqual(cd_after.diff, cd_before.diff - 500_000)
        self.assertEqual(finance.card_day(src, D + timedelta(days=3)).base, 9_000_000)   # next day starts from typed

    def test_owner_only_on_every_path(self):
        loc = self.locs["shahin"]
        src, _ = self.bank_source(loc)
        e = self.expense(loc, src, 600_000, "فقط مالک")
        x = self.exit_(loc, src, 300_000, title=loc.exit_titles[0])
        partner = User.objects.create_user("t_partner", password=PW, role=Role.PARTNER, exit_letter="A")
        for u in (self.mgr["shahin"], self.mgr["fatemi"], self.cm, partner):
            for obj in (e, x):
                self.login(u)
                r = self.client.post(reverse("owner:record_delete", args=[od.key_for(obj), obj.pk]), {"confirm": "1"})
                self.assertIn(r.status_code, (403, 404))
                self.assertFalse(od.can_delete(u, obj))
                with self.assertRaises(Exception):
                    od.delete_record(req(u), obj)
            self.login(u)
            self.assertIn(self.client.post(f"/branch/shahin/expenses/{e.pk}/delete/", {"confirm": "1"}).status_code,
                          (403, 404))
            self.assertIn(self.client.post(reverse("owner:deleted_list"), {"batch": "x"}).status_code, (403, 404))
        e.refresh_from_db(), x.refresh_from_db()
        self.assertFalse(e.is_void or x.is_void)
        self.assertFalse(DeletedRecord.objects.exists())
        # the manager's page has no 🗑 for anyone but the owner
        self.login(self.mgr["shahin"])
        self.assertNotContains(self.client.get(card_url(loc, src)), "del-btn")
        self.login(self.owner)
        self.assertContains(self.client.get(card_url(loc, src)), "del-btn")
        # the owner's ✎ «حذف» is the same complete delete
        self.client.post(reverse("owner:record_edit", args=["expense", e.pk]), {"delete": "1", "reason": ""})
        self.assertTrue(is_deleted(e))
        # the old T-037 link sends the owner to the confirm page, never erases a row
        e2 = self.expense(loc, src, 100_000, "پیوند قدیمی")
        r = self.client.get(f"/branch/shahin/expenses/{e2.pk}/delete/")
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("owner:record_delete", args=["expense", e2.pk]), r["Location"])
        self.assertTrue(Expense.objects.filter(pk=e2.pk, is_void=False).exists())

    def test_deleted_twice_and_restored_twice_refused(self):
        loc = self.locs["shahrara"]
        src, _ = self.bank_source(loc)
        e = self.expense(loc, src, 100_000, "دوبار")
        batch = od.delete_record(req(self.owner), e)
        from apps.branch.services import BusinessError
        with self.assertRaises(BusinessError):
            od.delete_record(req(self.owner), e)
        od.restore(req(self.owner), batch)
        with self.assertRaises(BusinessError):
            od.restore(req(self.owner), batch)


class CardSummaryTests(Base):
    LABELS = ["مجموع خرج‌کرد", "موجودی واقعی دیشب", None, "موجودی حقیقی", "موجودی واقعی", "کسر و اضافه"]

    def test_order_labels_and_figures_every_branch_every_card(self):
        for code in BRANCHES:
            loc = self.locs[code]
            self.login(self.owner)
            for src in [s for s in finance.sources_of(loc) if s.kind != PaymentSource.Kind.OTHER]:
                finance.save_real_balance(req(self.owner), source=src, day=D - timedelta(days=1), amount=5_000_000)
                html = self.client.get(card_url(loc, src)).content.decode()
                part = html[html.index('id="summary"'):]
                inflow = finance.INFLOW_LABELS[src.kind]
                labels = [l or inflow for l in self.LABELS]
                labels = [f">{l}<" for l in labels]                   # the whole label element, in this order
                at = -1
                for l in labels:
                    at = part.index(l, at + 1)                          # raises if out of order / missing
                self.assertNotIn("جزئیات — مجموع خرج‌کرد", html)        # shown once
                self.assertEqual(html.count("مجموع خرج‌کرد"), 1)

    def test_inflow_labels(self):
        self.assertEqual(finance.INFLOW_LABELS, {PaymentSource.Kind.POS: "گزارش پوز",
                                                 PaymentSource.Kind.DEPOSIT: "واریزی", PaymentSource.Kind.CASH: "نقدی"})

    def test_outflow_with_and_without_exit_access_and_numbers_match(self):
        loc = self.locs["shahin"]
        src, _ = self.bank_source(loc)
        self.expense(loc, src, 1_000_000, "خرج")
        self.exit_(loc, src, 2_345_000, title=loc.exit_titles[0])
        cd = finance.card_day(src, D)
        self.assertEqual(cd.outflow, cd.expenses + cd.exits + cd.supplier)
        self.assertEqual(cd.outflow_for(self.owner), cd.outflow)
        none_mgr = User.objects.create_user("t_none", password=PW, role=Role.BRANCH_MANAGER, location=loc,
                                            exit_access="none")
        self.assertEqual(cd.outflow_for(none_mgr), cd.expenses + cd.supplier)
        self.login(none_mgr)
        html = self.client.get(card_url(loc, src)).content.decode()
        self.assertNotIn("۲٬۳۴۵٬۰۰۰", html)                              # the hidden exit never reaches the page
        self.assertNotIn("۳٬۳۴۵٬۰۰۰", html)
        self.assertIn("۱٬۰۰۰٬۰۰۰", html)
        from apps.core.templatetags.fa import rial
        self.assertIn(rial(cd.computed), html)                         # موجودی حقیقی still subtracts the exit
        self.login(self.owner)
        self.assertIn("۳٬۳۴۵٬۰۰۰", self.client.get(card_url(loc, src)).content.decode())

    def test_carried_base_label_is_honest(self):
        loc = self.locs["shahrara"]
        src, _ = self.bank_source(loc)
        finance.save_real_balance(req(self.owner), source=src, day=D - timedelta(days=3), amount=7_000_000)
        cd = finance.card_day(src, D)
        self.assertEqual(cd.base_kind, "carried")
        self.login(self.owner)
        self.assertContains(self.client.get(card_url(loc, src)), "آخرین موجودی واقعی")


class SiteCommentsEntryTests(Base):
    def test_more_menu_and_home_tile_owner_only_with_new_count(self):
        from apps.sitefeed.models import SiteComment
        SiteComment.objects.create(remote_id=90001, message="غذا عالی بود")
        self.login(self.owner)
        more = self.client.get(reverse("owner:more")).content.decode()
        self.assertIn("نظرات مشتریان (۱ جدید)", more)
        self.assertIn(reverse("sitefeed:comments"), more)
        home = self.client.get(reverse("owner:dashboard")).content.decode()
        self.assertIn('id="h-comments"', home)
        self.assertIn("نظر جدید", home)
        self.login(self.mgr["shahin"])
        self.assertNotIn("h-comments", self.client.get(reverse("home:dashboard")).content.decode())
        self.assertIn(self.client.get(reverse("sitefeed:comments")).status_code, (403, 404))
