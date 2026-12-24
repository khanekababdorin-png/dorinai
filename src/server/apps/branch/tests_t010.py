"""T-010 (owner 1405/09/23).
1. The owner edits any counterparty (central or branch): name (reason required, audited, old name kept in history)
   and opening balance (existing versioned opening). Branch managers: rights unchanged.
2. Fatemi only: exit title «خروج مرکزی» ("C") via the per-branch config; behaves like every other exit."""
import datetime

from apps.branch.services import BusinessError
from apps.branch.tests_multibranch import Base, PartnerExitTests
from apps.core import jalali
from apps.core.models import AuditLog
from apps.finance.models import ExitReview, SourceExit
from apps.parties import services as ps
from apps.parties.models import CounterpartyOpening, PartyAccount


WE_OWE = CounterpartyOpening.Direction.WE_OWE


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class OwnerEditsCounterpartyTests(Base):
    def setUp(self):
        super().setUp()
        self.cp = ps.create_counterparty(req(self.owner), name="تره‌بار نمونه", scope="branch", location=self.fatemi)
        self.acc = PartyAccount.objects.get(counterparty=self.cp)
        self.central = ps.create_counterparty(req(self.owner), name="قصابی نمونه", scope="central")
        self.cacc = PartyAccount.objects.get(counterparty=self.central)

    def test_owner_renames_branch_and_central_counterparty_with_reason_and_history(self):
        self.login(self.owner)
        for cp, new in ((self.cp, "تره‌بار جدید"), (self.central, "قصابی جدید")):
            url = f"/owner/parties/{cp.pk}/edit/"
            self.assertEqual(self.client.post(url, {"name": new, "note": "", "reason": ""}).status_code, 200)  # reason required
            old = cp.name
            self.assertEqual(self.client.post(url, {"name": new, "note": "", "reason": "اصلاح نام"}).status_code, 302)
            cp.refresh_from_db()
            self.assertEqual(cp.name, new)
            log = AuditLog.objects.get(action="counterparty.update", object_id=str(cp.pk))
            self.assertEqual((log.before["name"], log.after["name"]), (old, new))
            self.assertEqual(ps.name_history(cp)[0]["old"], old)
            page = self.client.get(f"/owner/parties/{cp.pk}/accounts/")
            self.assertContains(page, "سابقه‌ی نام")
            self.assertContains(page, old)

    def test_ledger_pages_offer_name_edit_and_history_only_to_owner(self):
        ps.update_counterparty(req(self.owner), cp=self.cp, name="تره‌بار دوم", note="", reason="آزمون")
        self.login(self.owner)
        for url in (f"/owner/parties/account/{self.acc.pk}/", f"/branch/fatemi/suppliers/{self.acc.pk}/"):
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200)
            self.assertContains(page, f"/owner/parties/{self.cp.pk}/edit/")
            self.assertContains(page, "تره‌بار نمونه")         # old name in the history
        self.login(self.fatemi_mgr)
        page = self.client.get(f"/branch/fatemi/suppliers/{self.acc.pk}/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, f"/owner/parties/{self.cp.pk}/edit/")
        self.assertNotContains(page, "سابقه‌ی نام")
        self.assertEqual(self.client.get(f"/owner/parties/{self.cp.pk}/edit/").status_code, 403)
        with self.assertRaises(BusinessError):
            ps.update_counterparty(req(self.fatemi_mgr), cp=self.cp, name="x", note="", reason="r")

    def test_owner_corrects_opening_of_branch_and_central_account_versioned(self):
        for acc in (self.acc, self.cacc):
            ps.set_opening(req(self.owner), acc=acc, direction=WE_OWE, amount=1_000, start_date=self.today, note="اول")
            ps.set_opening(req(self.owner), acc=acc, direction=WE_OWE, amount=2_000,
                           start_date=self.today, note="اصلاح")
            ops = list(acc.openings.order_by("id"))
            self.assertEqual(len(ops), 2)
            self.assertIsNotNone(ops[0].superseded_at)               # earlier version kept
            self.assertEqual(ps.current_opening(acc).amount, 2_000)
            with self.assertRaises(BusinessError):                   # reason required
                ps.set_opening(req(self.owner), acc=acc, direction=WE_OWE,
                               amount=3_000, start_date=self.today, note=" ")
        self.assertEqual(AuditLog.objects.filter(action="counterparty_opening.update").count(), 2)
        with self.assertRaises(BusinessError):                       # manager rights unchanged
            ps.set_opening(req(self.fatemi_mgr), acc=self.acc, direction=WE_OWE,
                           amount=5, start_date=self.today, note="x")


class ExitFixture(Base):
    add = PartnerExitTests.add                # same helper, without re-running PartnerExitTests' own tests

    def setUp(self):
        super().setUp()
        from apps.finance import services as fs
        self.fs, self.owner_req = fs, req(self.owner)
        for loc in (self.shahin, self.shahrara, self.fatemi):
            fs.set_opening(self.owner_req, source=self.src(loc, "cash"), amount=10_000_000,
                           start_date=jalali.month_start(self.today) - datetime.timedelta(days=40), note="شمارش")

class FatemiCentralExitTests(ExitFixture):
    def test_only_fatemi_has_central_exit(self):
        titles = lambda loc: [c for c, _ in self.fs.exit_titles(loc)]
        self.assertIn("C", titles(self.fatemi))
        self.assertNotIn("C", titles(self.shahin))
        self.assertNotIn("C", titles(self.shahrara))
        self.assertTrue(all("C" in s.exit_titles for s in self.fatemi.payment_sources.all()))
        self.assertEqual(dict(SourceExit.Title.choices)["C"], "خروج مرکزی")
        with self.assertRaises(BusinessError):
            self.add(self.shahin, "C", 100)

    def test_manager_records_central_exit_deducted_and_sent_for_review(self):
        cash = self.src(self.fatemi, "cash")
        self.login(self.fatemi_mgr)
        page = self.client.get(f"/branch/fatemi/sources/{cash.pk}/exit/").content.decode()
        self.assertIn("خروج مرکزی", page)
        r = self.client.post(f"/branch/fatemi/sources/{cash.pk}/exit/", {
            "exit_date": self.d, "title": "C", "amount": "250000", "note": "آزمون"})
        self.assertEqual(r.status_code, 302)
        ex = SourceExit.objects.get(location=self.fatemi, title="C")
        self.assertEqual(self.fs.source_status(cash, self.today).computed, 10_000_000 - 250_000)
        self.assertFalse(ExitReview.objects.filter(exit=ex).exists())         # T-087: no approval step

    def test_owner_dashboard_central_expense_separate_from_partners(self):
        """T-010a: «خروج مرکزی» is a central expense, not a partner withdrawal."""
        self.add(self.fatemi, "C", 700)
        self.add(self.fatemi, "A", 5)
        self.add(self.shahin, "A", 10)
        self.login(self.owner)
        # T-086: the former page is removed — the new home: «خروج‌ها» (partners only) and «هزینه‌های مرکزی از فاطمی»
        from apps.finance.services import partner_exits
        _, boxes, pe_total = partner_exits(self.today, [self.shahrara, self.fatemi, self.shahin])
        box = {b.location.code: b for b in boxes}["fatemi"]
        self.assertNotIn("C", box.by_title)
        self.assertEqual(box.total, 5)                                   # Fatemi partners only
        self.assertEqual(pe_total.total, 15)                             # 3-branch total: partners only
        r = self.client.get("/owner/")
        self.assertEqual(r.context["exits"].total, 15)
        ce = r.context["central_costs"]
        self.assertEqual([(c.location.code, c.total) for c in ce], [("fatemi", 700)])   # only Fatemi has the title
        self.assertContains(r, "هزینه‌های مرکزی از فاطمی")
        # still deducted from the Fatemi source
        self.assertEqual(self.fs.source_status(self.src(self.fatemi, "cash"), self.today).computed, 10_000_000 - 705)


class CentralExpenseInCentralAccountTests(ExitFixture):
    """T-010a: «خروج مرکزی» counts in «حساب فاطمی با مرکزی» as a payment on behalf of central (read, not copied)."""

    def test_reduces_fatemi_debt_and_follows_edit_and_void(self):
        from apps.central import services as cs
        from apps.central.models import CentralInvoice
        CentralInvoice.objects.create(location=self.fatemi, invoice_date=self.today, description="آزمون",
                                      amount=1_000_000, created_by=self.owner)
        self.assertEqual(cs.balance(self.fatemi).balance, 1_000_000)
        ex = self.add(self.fatemi, "C", 300_000)
        b = cs.balance(self.fatemi)
        self.assertEqual((b.central_expenses, b.balance, b.payments), (300_000, 700_000, 0))
        self.fs.save_exit(self.owner_req, location=self.fatemi, source=self.src(self.fatemi, "cash"), exit_obj=ex,
                          day=self.today, title="C", amount=1_200_000, note="اصلاح")
        b = cs.balance(self.fatemi)
        self.assertEqual((b.balance, b.status), (-200_000, "central_owes"))   # same sign logic: central owes branch
        self.assertEqual(cs.balance(self.fatemi, self.today - datetime.timedelta(days=1)).central_expenses, 0)
        rows = [r for r in cs.ledger(self.fatemi) if r["kind"] == "central_expense"]
        self.assertEqual((len(rows), rows[0]["credit"], rows[-1]["running"]), (1, 1_200_000, -200_000))
        self.fs.void_exit(self.owner_req, ex, "اشتباه")
        self.assertEqual(cs.balance(self.fatemi).balance, 1_000_000)
        self.assertEqual(cs.ledger(self.fatemi)[-1]["running"], 1_000_000)  # void listed, not counted
        # partner exits never touch the central account; other branches unaffected
        self.add(self.fatemi, "A", 50)
        self.add(self.shahin, "A", 50)
        self.assertEqual(cs.balance(self.fatemi).balance, 1_000_000)
        self.assertEqual(cs.balance(self.shahin).central_expenses, 0)

    def test_central_page_shows_the_row(self):
        self.add(self.fatemi, "C", 400_000)
        self.login(self.fatemi_mgr)
        r = self.client.get("/branch/fatemi/central/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "خروج مرکزی — ")              # T-089: its own green card in the timeline, with the source
        self.login(self.owner)
        self.assertContains(self.client.get("/owner/central/"), "هزینه‌های مرکزی (خروج مرکزی)")
