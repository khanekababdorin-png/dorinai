"""T-066 (owner), all three branches + central + owner. Invented test data only.
(1) D-082: two reset buttons per card on the owner dashboard — «ریست کامل» (owner-chosen date, balance 0) and «ریست با
    ماندهٔ واقعی» (today, opening = last night's real balance): preview, typed confirmation, history, undo; nothing is
    deleted; owner only.
(2) D-084: an edit of a CONFIRMED central invoice by either side is a proposal; the invoice keeps counting with its
    confirmed values until the other side (or the owner) approves; reject keeps it; owner edit / void end the proposal.
(3) D-083: smart guess — only above the owner's threshold; ONE entered amount (zero / swapped digits) explains the
    difference allowing for the normal one; hint on the entry page, owner dashboard, partner's branch dashboard."""
from datetime import timedelta

from django.utils import timezone

from apps.central import services as central
from apps.central.models import CentralInvoice, CentralInvoiceChange
from apps.central.tests_t012 import Base as CentralBase
from apps.core import jalali
from apps.core.models import AuditLog
from apps.parties.tests_t013_flow import BRANCHES, req
from . import guess, services
from .models import SourceOpening
from .tests_t060 import M1, M3, OPENING, MtdBase

M2 = M1 + timedelta(days=1)


# ------------------------------------------------------------------ (1) card reset

class CardResetTests(MtdBase):
    def url(self, src):
        return f"/owner/cards/{src.pk}/reset/"

    def test_reset_full_preview_confirm_undo_every_branch(self):
        for code in BRANCHES:
            src = self.card(code)
            self.real(code, src, M1, OPENING - 100_000)
            self.login(self.owner)
            start = jalali.format_input(M3)
            page = self.client.get(self.url(src) + f"?start={start}").content.decode()
            self.assertIn("ریست کامل", page)
            self.assertIn("ثبت‌هایی که «فقط‌نمایش» می‌شوند", page)
            bad = self.client.post(self.url(src), {"action": "reset_full", "start": start,
                                                   "reset_full-reason": "آزمون", "reset_full-confirm": "اشتباه"})
            self.assertEqual(bad.status_code, 200)                            # wrong phrase: nothing done
            self.assertEqual(services.current_opening(src).start_date, M1)
            r = self.client.post(self.url(src), {"action": "reset_full", "start": start,
                                                 "reset_full-reason": "آزمون", "reset_full-confirm": "ریست کامل"})
            self.assertEqual(r.status_code, 302)
            op = services.current_opening(src)
            self.assertEqual((op.start_date, op.amount), (M3, 0))
            self.assertTrue(SourceOpening.objects.filter(source=src, start_date=M1).exists())   # old version kept
            self.assertTrue(src.real_balances.filter(day=M1).exists())                          # nothing deleted
            log = AuditLog.objects.filter(action="account.restart", object_id=str(src.pk)).latest("id")
            self.assertEqual(log.after["mode"], "reset_full")
            r = self.client.post(self.url(src), {"action": "undo", "reason": "آزمون", "confirm": "برگشت"})
            self.assertEqual(r.status_code, 302)
            op = services.current_opening(src)
            self.assertEqual((op.start_date, op.amount), (M1, OPENING))

    def test_reset_with_last_nights_real_balance(self):
        code = "shahin"
        src = self.card(code)
        today = timezone.localdate()
        self.login(self.owner)
        page = self.client.get(self.url(src)).content.decode()
        self.assertIn("موجودی واقعی دیشب", page)
        self.assertIn("ثبت نشده است", page)                                   # missing: never zero
        r = self.client.post(self.url(src), {"action": "reset_real", "reset_real-reason": "آزمون",
                                             "reset_real-confirm": "ریست با ماندهٔ واقعی"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(services.current_opening(src).start_date, M1)
        self.real(code, src, today - timedelta(days=1), 7_654_000)
        self.login(self.owner)
        r = self.client.post(self.url(src), {"action": "reset_real", "reset_real-reason": "آزمون",
                                             "reset_real-confirm": "ریست با مانده‌ی واقعی"})       # ZWNJ / ی accepted
        self.assertEqual(r.status_code, 302)
        op = services.current_opening(src)
        self.assertEqual((op.start_date, op.amount), (today, 7_654_000))
        self.assertEqual(services.computed_balance(src, today), 7_654_000)

    def test_owner_only_and_link_on_owner_strip(self):
        src = self.card("fatemi")
        for user in (self.mgr["fatemi"], self.partner):
            self.login(user)
            self.assertIn(self.client.get(self.url(src)).status_code, (403, 404), user.username)
        self.login(self.owner)
        page = self.client.get(f"/owner/?date={jalali.format_input(M3)}").content.decode()
        self.assertIn(self.url(src), page)


# ------------------------------------------------------------------ (3) smart guess

class GuessUnitTests(MtdBase):
    def test_variants(self):
        v = guess.variants(2_000_000)
        self.assertIn(20_000_000, v)                    # missing zero / toman instead of rial
        self.assertIn(200_000, v)                       # extra zero
        self.assertIn(1_250_000, guess.variants(1_520_000) | guess.variants(1_205_000))   # swapped digits
        self.assertNotIn(2_000_000, v)

    def test_search_one_amount_allowing_normal_fee(self):
        # owner example: cash shortage 18,110,000 toman = 181,100,000 rial; a POS row (sign +) of 20,000,000 toman
        # typed as 2,000,000 toman (20,000,000 rial); the remaining 110,000 toman ≈ the normal 100,000 toman
        hit = guess._search(-181_100_000, -1_000_000, [("پوز ملت", 20_000_000, 1), ("هزینه نان", 300_000, 1)])
        self.assertIsNotNone(hit)
        self.assertEqual(hit[1:3], (20_000_000, 200_000_000))
        self.assertIsNone(guess._search(-181_100_000, 0, [("هزینه نان", 300_000, 1)]))         # nothing explains it
        self.assertIsNone(guess._search(-18_000_000, 0, [("الف", 2_000_000, 1), ("ب", 20_000_000, -1)]))  # two: none


class CardGuessTests(MtdBase):
    def setUp(self):
        super().setUp()
        self.code = "shahrara"
        self.src = self.card(self.code)
        self.login(self.mgr[self.code])
        r = self.client.post(f"/branch/{self.code}/cards/{self.src.pk}/save/",
                             {"action": "expense", "date": jalali.format_input(M2), "category": "",
                              "description": "خرید آزمون", "amount": "20,000,000"})     # true amount 2,000,000
        self.assertEqual(r.status_code, 302)
        self.real(self.code, self.src, M3, OPENING - 2_000_000)

    def test_hint_on_card_page_owner_and_partner_not_manager_dashboard(self):
        h = guess.card_guess(self.src, M3)
        self.assertIsNotNone(h)
        self.assertEqual((h.wrong, h.right), (20_000_000, 2_000_000))
        d = jalali.format_input(M3)
        page = self.client.get(f"/branch/{self.code}/cards/{self.src.pk}/?date={d}").content.decode()
        self.assertIn("حدس هوشمند", page)                                         # manager: on the entry page
        self.assertIn("۲۰٬۰۰۰٬۰۰۰", page)
        dash = self.client.get(f"/branch/{self.code}/?date={d}").content.decode()
        self.assertNotIn("گزارش کسری و حدس هوشمند", dash)                          # manager dashboard: no report
        self.login(self.partner)
        dash = self.client.get(f"/branch/{self.code}/?date={d}").content.decode()
        self.assertIn("گزارش کسری و حدس هوشمند", dash)
        self.assertIn("خرید آزمون", dash)
        self.login(self.owner)
        self.assertIn("حدس هوشمند برای اختلاف‌های بزرگ", self.client.get(f"/owner/?date={d}").content.decode())

    def test_no_hint_below_threshold_and_figures_unchanged(self):
        before = services.computed_balance(self.src, M3)
        self.assertIsNotNone(guess.card_guess(self.src, M3))
        self.assertEqual(services.computed_balance(self.src, M3), before)          # read only
        other = self.card("fatemi")
        self.real("fatemi", other, M3, OPENING - 1_000)                            # tiny shortage, below allowance
        self.assertIsNone(guess.card_guess(other, M3))


# ------------------------------------------------------------------ (2) edit requests of a confirmed invoice

class InvoiceChangeTests(CentralBase):
    def confirmed(self, loc, amount="1,000,000"):
        self.central_create(loc, amount, ref="F-9")
        inv = CentralInvoice.objects.filter(location=loc).latest("id")
        self.login(self.mgr[loc.code])
        self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/confirm/")
        inv.refresh_from_db()
        self.assertEqual(inv.status, CentralInvoice.Status.CONFIRMED)
        return inv

    def branch_propose(self, loc, inv, amount):
        self.login(self.mgr[loc.code])
        return self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/edit/", {
            "invoice_date": self.d, "category": "cold", "description": inv.description, "amount": amount,
            "note": "", "external_ref": inv.external_ref})

    def test_branch_proposes_balance_waits_central_approves(self):
        for loc in self.branches:
            inv = self.confirmed(loc)
            self.assertEqual(self.branch_propose(loc, inv, "800,000").status_code, 302)
            inv.refresh_from_db()
            self.assertEqual((inv.amount, inv.status), (1_000_000, "confirmed"))   # unchanged while waiting
            self.assertEqual(central.balance(loc).balance, 1_000_000)
            ch = inv.changes.get(status="pending")
            self.assertEqual(ch.side, "branch")
            page = self.client.get(f"/branch/{loc.code}/central/").content.decode()
            self.assertIn("پیشنهادهای اصلاح منتظر طرف مقابل", page)
            self.assertNotIn(f"/invoice-changes/{ch.pk}/approve/", page)            # the proposer cannot approve
            self.login(self.cm)
            page = self.client.get(f"/central-office/{loc.code}/").content.decode()
            self.assertIn(f"/invoice-changes/{ch.pk}/approve/", page)
            self.assertEqual(self.client.post(f"/central-office/{loc.code}/invoice-changes/{ch.pk}/approve/").status_code, 302)
            inv.refresh_from_db()
            self.assertEqual((inv.amount, inv.category, inv.status), (800_000, "cold", "confirmed"))
            self.assertEqual(central.balance(loc).balance, 800_000)
            self.assertTrue(AuditLog.objects.filter(action="central_invoice.change_approve", object_id=str(inv.pk)).exists())

    def test_central_proposes_branch_rejects(self):
        loc = self.branches[0]
        inv = self.confirmed(loc)
        self.login(self.cm)
        r = self.client.post(f"/central-office/{loc.code}/invoices/{inv.pk}/edit/", {
            "invoice_date": self.d, "amount": "1,500,000", "external_ref": "F-9", "note": ""})
        self.assertEqual(r.status_code, 302)
        ch = inv.changes.get(status="pending")
        self.assertEqual(ch.side, "central")
        self.login(self.mgr[loc.code])
        badge = self.client.get(f"/branch/{loc.code}/central/").content.decode().split('id="awaiting"', 1)[1]
        self.assertIn(f">{jalali.to_fa_digits('1')}</span>", badge.split("</summary>", 1)[0])
        r = self.client.post(f"/branch/{loc.code}/central/invoice-changes/{ch.pk}/reject/", {"reason": "مبلغ درست است"})
        self.assertEqual(r.status_code, 302)
        inv.refresh_from_db()
        ch.refresh_from_db()
        self.assertEqual((inv.amount, ch.status), (1_000_000, "rejected"))
        self.assertEqual(central.balance(loc).balance, 1_000_000)

    def test_rules_one_open_proposal_owner_edit_and_void_end_it(self):
        loc = self.branches[1]
        inv = self.confirmed(loc)
        self.branch_propose(loc, inv, "900,000")
        self.login(self.cm)                                         # the other side cannot propose on top of it
        self.client.post(f"/central-office/{loc.code}/invoices/{inv.pk}/edit/", {
            "invoice_date": self.d, "amount": "1,700,000", "external_ref": "F-9", "note": ""})
        self.assertEqual(inv.changes.filter(status="pending").count(), 1)
        self.assertEqual(inv.changes.get(status="pending").side, "branch")
        self.branch_propose(loc, inv, "950,000")                    # the same side replaces its own proposal
        self.assertEqual(inv.changes.get(status="pending").amount, 950_000)
        self.assertEqual(inv.changes.filter(status="withdrawn").count(), 1)
        central.save_invoice(req(self.owner), location=loc, invoice=inv, data={
            "invoice_date": inv.invoice_date, "category": inv.category, "description": inv.description,
            "amount": 1_100_000, "note": "", "external_ref": inv.external_ref})
        self.assertFalse(inv.changes.filter(status="pending").exists())          # owner edit ends it
        self.assertEqual(central.balance(loc).balance, 1_100_000)
        self.branch_propose(loc, inv, "990,000")
        central.void_invoice(req(self.owner), CentralInvoice.objects.get(pk=inv.pk), "آزمون")
        self.assertFalse(inv.changes.filter(status="pending").exists())          # void ends it
        self.assertEqual(CentralInvoiceChange.objects.filter(invoice=inv).count(), 3)  # history kept, none deleted
        self.assertEqual(CentralInvoiceChange.objects.filter(invoice=inv, status="withdrawn").count(), 3)

    def test_pending_invoice_still_edited_directly(self):
        loc = self.branches[2]
        self.login(self.mgr[loc.code])
        self.client.post(f"/branch/{loc.code}/central/invoices/new/", {
            "invoice_date": self.d, "amount": "400,000", "category": "store", "description": "اقلام آزمون"})
        inv = CentralInvoice.objects.get(location=loc)
        self.assertEqual(inv.status, "pending")
        self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/edit/", {
            "invoice_date": self.d, "amount": "450,000", "category": "store", "description": "اقلام آزمون"})
        inv.refresh_from_db()
        self.assertEqual(inv.amount, 450_000)
        self.assertFalse(inv.changes.exists())

    # ---- T-066 (owner answer 2, D-084 extended): void of a CONFIRMED invoice = a request the other side approves
    def test_branch_requests_void_central_approves_every_branch(self):
        for loc in self.branches:
            inv = self.confirmed(loc)
            self.login(self.mgr[loc.code])
            page = self.client.get(f"/branch/{loc.code}/central/invoices/{inv.pk}/").content.decode()
            self.assertIn("پیشنهاد ابطال", page)
            r = self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/void/", {"reason": "دو بار ثبت شده"})
            self.assertEqual(r.status_code, 302)
            inv.refresh_from_db()
            self.assertFalse(inv.is_void)                                         # still counted while waiting
            self.assertEqual(central.balance(loc).balance, 1_000_000)
            ch = inv.changes.get(status="pending")
            self.assertEqual((ch.kind, ch.side, ch.void_reason), ("void", "branch", "دو بار ثبت شده"))
            self.assertNotIn(f"/invoice-changes/{ch.pk}/approve/",
                             self.client.get(f"/branch/{loc.code}/central/").content.decode())
            self.login(self.cm)
            page = self.client.get(f"/central-office/{loc.code}/").content.decode()
            self.assertIn("پیشنهاد ابطال فاکتور", page)
            self.assertEqual(self.client.post(f"/central-office/{loc.code}/invoice-changes/{ch.pk}/approve/").status_code, 302)
            inv.refresh_from_db()
            ch.refresh_from_db()
            self.assertTrue(inv.is_void)
            self.assertEqual(ch.status, "approved")
            self.assertEqual(central.balance(loc).balance, 0)
            self.assertTrue(CentralInvoice.objects.filter(pk=inv.pk).exists())   # voided, never deleted
            self.assertTrue(AuditLog.objects.filter(action="central_invoice.void", object_id=str(inv.pk)).exists())
            self.assertTrue(AuditLog.objects.filter(action="central_invoice.void_request", object_id=str(ch.pk)).exists())

    def test_central_requests_void_branch_rejects_direct_void_refused(self):
        loc = self.branches[0]
        inv = self.confirmed(loc)
        with self.assertRaises(central.BusinessError):                 # the recording side may not void it directly
            central.void_invoice(req(self.cm), inv, "آزمون")
        self.login(self.cm)
        r = self.client.post(f"/central-office/{loc.code}/invoices/{inv.pk}/void/", {"reason": "فاکتور اشتباه"})
        self.assertEqual(r.status_code, 302)
        ch = inv.changes.get(status="pending")
        self.assertEqual((ch.kind, ch.side), ("void", "central"))
        inv.refresh_from_db()
        self.assertFalse(inv.is_void)
        self.login(self.mgr[loc.code])
        r = self.client.post(f"/branch/{loc.code}/central/invoice-changes/{ch.pk}/reject/", {"reason": "فاکتور درست است"})
        self.assertEqual(r.status_code, 302)
        inv.refresh_from_db()
        ch.refresh_from_db()
        self.assertEqual((inv.is_void, ch.status), (False, "rejected"))
        self.assertEqual(central.balance(loc).balance, 1_000_000)
        central.void_invoice(req(self.owner), inv, "آزمون مالک")       # the owner still voids directly
        inv.refresh_from_db()
        self.assertTrue(inv.is_void)

    def test_pending_invoice_still_voided_directly(self):
        loc = self.branches[1]
        self.login(self.mgr[loc.code])
        self.client.post(f"/branch/{loc.code}/central/invoices/new/", {
            "invoice_date": self.d, "amount": "400,000", "category": "store", "description": "اقلام آزمون"})
        inv = CentralInvoice.objects.get(location=loc)
        self.client.post(f"/branch/{loc.code}/central/invoices/{inv.pk}/void/", {"reason": "اشتباه"})
        inv.refresh_from_db()
        self.assertTrue(inv.is_void)
        self.assertFalse(inv.changes.exists())
