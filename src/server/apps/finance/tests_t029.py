"""T-029 (owner feedback on T-028 + cards, 1405/09/24): cards pages, source labels, central page order and direct
payment (two-way, counted once), review boxes, counterparty delete, personnel tabs, website source guard.
Temporary test database only; invented amounts."""
import datetime
import tempfile
from pathlib import Path

from django.test import override_settings
from django.urls import reverse

from apps.branch.models import CashClosing, CashClosingPersonLine, Expense, ExpenseReview, PaymentSource, PersonAccount
from apps.central import services as central
from apps.central.models import CentralInvoice, CentralPayment, CentralReturn
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.finance import services as finance
from apps.parties import services as parties
from apps.parties.models import Barat, Counterparty, CounterpartyEntry, PartyAccount
from apps.parties.tests_t013_flow import BRANCHES, D, Base, req

DI = jalali.format_input(D)


def card_url(loc, src, day=D):
    return f"/branch/{loc.code}/cards/{src.pk}/?date={jalali.format_input(day)}"


class LabelTests(Base):
    def test_one_source_two_labels(self):
        gf = PaymentSource.objects.get(location=self.locs["fatemi"], name="پوز GF")
        self.assertEqual((gf.cash_label, gf.card_label), ("پوز GF", "کارت GF"))
        bh = PaymentSource.objects.get(location=self.locs["fatemi"], name="واریزی BH")
        self.assertEqual((bh.cash_label, bh.card_label), ("واریزی BH", "کارت BH"))
        for code in BRANCHES:
            cash = PaymentSource.objects.get(location=self.locs[code], kind="cash", is_active=True)
            self.assertEqual((cash.cash_label, cash.card_label), ("نقدی", "کارت نقدی"))
        self.login(self.mgr["fatemi"])
        page = self.client.get(f"/branch/fatemi/cash/?date={DI}").content.decode()
        self.assertIn("پوز GF", page)
        self.assertNotIn("گزارش پوز تجمیعی GF", page)              # the row is named after the source now
        page = self.client.get(card_url(self.locs["fatemi"], gf)).content.decode()
        self.assertIn("کارت GF", page)
        self.assertIn("کارت BH", page)                               # one tab per card
        self.assertIn("کارت نقدی", page)


class CardPageTests(Base):
    def test_menu_opens_first_card(self):
        for code in BRANCHES:
            self.login(self.mgr[code])
            r = self.client.get(f"/branch/{code}/cards/")
            self.assertEqual(r.status_code, 302)
            self.assertIn(f"/branch/{code}/cards/", r["Location"])

    def test_expense_needs_category_and_stays_in_the_box_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            self.login(self.mgr[code])
            save = f"/branch/{code}/cards/{src.pk}/save/"
            # T-037 (D-047, supersedes the T-029 mandatory category): the category is optional for now
            r = self.client.post(save, {"action": "expense", "date": DI, "category": "", "description": "نان",
                                        "amount": "900,000"})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(Expense.objects.get(location=loc, description="نان").category, "")
            r = self.client.post(save, {"action": "expense", "date": DI, "category": "نان", "description": "نان سنگک",
                                        "amount": "1,000,000"})
            self.assertEqual(r.status_code, 302)
            e = Expense.objects.get(location=loc, description="نان سنگک")
            self.assertEqual((e.category, e.description, e.amount, e.expense_date, e.payment_source), ("نان", "نان سنگک", 1_000_000, D, src))
            page = self.client.get(card_url(loc, src)).content.decode()
            self.assertIn("نان سنگک", page)
            edit = reverse("branch:expense_edit", args=[code, e.pk])
            self.assertIn(f'href="{edit}?next=', page)                        # ✎ ویرایش, back to this card
            # the edit page returns to the card
            r = self.client.post(f"{edit}?next={card_url(loc, src).replace('?', '%3F').replace('=', '%3D')}", {
                "expense_date": DI, "expense_time": "10:00", "amount": "1,200,000", "description": "نان سنگک",
                "payment_source": src.pk, "source_note": "", "category": "نان"})
            self.assertEqual(r.status_code, 302)
            self.assertIn(f"/branch/{code}/cards/{src.pk}/", r["Location"])
            self.assertEqual(Expense.objects.get(pk=e.pk).amount, 1_200_000)

    def test_summary_like_the_paper_and_next_day_starts_from_real(self):
        loc = self.locs["fatemi"]
        src, _ = self.bank_source(loc)
        o = req(self.owner)
        finance.set_opening(o, source=src, amount=10_000_000, start_date=D - datetime.timedelta(days=1), note="آزمون")
        finance.save_real_balance(o, source=src, day=D - datetime.timedelta(days=1), amount=9_000_000)
        self.expense(loc, src, 1_000_000, "گوشت")
        fig = finance.card_day(src, D)
        self.assertEqual((fig.base, fig.base_kind, fig.inflow, fig.outflow, fig.computed, fig.diff),
                         (9_000_000, "real", 0, 1_000_000, 8_000_000, None))
        self.login(self.mgr["fatemi"])
        r = self.client.post(f"/branch/fatemi/cards/{src.pk}/save/", {"action": "real", "date": DI, "amount": "7,500,000"})
        self.assertEqual(r.status_code, 302)
        fig = finance.card_day(src, D)
        self.assertEqual((fig.real, fig.diff), (7_500_000, -500_000))
        # the day's diff equals the NEW difference of the existing source status (no new rule)
        self.assertEqual(fig.diff, finance.source_status(src, D).new_diff)
        nxt = finance.card_day(src, D + datetime.timedelta(days=1))
        self.assertEqual((nxt.base, nxt.base_kind), (7_500_000, "real"))
        page = self.client.get(card_url(loc, src)).content.decode()
        self.assertIn("موجودی واقعی دیشب کارت", page)
        self.assertIn("کسر", page)
        # past days: balance only
        page = self.client.get(card_url(loc, src, D + datetime.timedelta(days=1))).content.decode()
        self.assertIn("واقعی", page)

    def test_owner_sees_any_branch_card_and_other_manager_gets_404(self):
        loc = self.locs["shahin"]
        src, _ = self.bank_source(loc)
        self.login(self.owner)
        self.assertEqual(self.client.get(card_url(loc, src)).status_code, 200)
        self.login(self.mgr["fatemi"])
        self.assertEqual(self.client.get(card_url(loc, src)).status_code, 404)


class DirectPaymentTests(Base):
    def test_card_method_creates_expense_counted_once_and_both_sides_follow(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            self.assertFalse(Expense.objects.filter(location=loc, expense_date=D).exists())   # nothing that day
            debt0, src0 = self.branch_debt(loc), finance.computed_balance(src, D)
            self.login(self.mgr[code])
            r = self.client.post(f"/branch/{code}/central/payments/direct/", {
                "method": "card", "source": src.pk, "date": DI, "amount": "3,000,000", "note": "قسط"})
            self.assertEqual(r.status_code, 302)
            p = CentralPayment.objects.get(location=loc)
            e = p.expense
            self.assertTrue(p.auto_expense)
            self.assertEqual((e.amount, e.expense_date, e.payment_source, e.category), (3_000_000, D, src, central.DIRECT_CATEGORY))
            self.assertEqual(self.branch_debt(loc), debt0 - 3_000_000)               # once
            self.assertEqual(finance.computed_balance(src, D), src0 - 3_000_000)     # once
            # the expense cannot be used again for another payment (double-use guard kept)
            self.assertFalse([s for s in central.sources_for_day(loc, D) if s.expense_id == e.pk])
            # shown on the card page as one entry
            self.assertContains(self.client.get(card_url(loc, src)), "پرداخت به مرکزی")
            # edit on the card side -> the payment follows
            r = self.client.post(reverse("branch:expense_edit", args=[code, e.pk]), {
                "expense_date": DI, "expense_time": "10:00", "amount": "4,000,000", "description": e.description,
                "payment_source": src.pk, "source_note": "", "category": e.category})
            self.assertEqual(r.status_code, 302)
            p.refresh_from_db()
            self.assertEqual(p.amount, 4_000_000)
            self.assertEqual(self.branch_debt(loc), debt0 - 4_000_000)
            self.assertEqual(finance.computed_balance(src, D), src0 - 4_000_000)
            # edit on the central side -> the expense follows
            r = self.client.post(f"/branch/{code}/central/payments/{p.pk}/edit/", {"amount": "2,500,000", "date": DI, "note": "قسط"})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(Expense.objects.get(pk=e.pk).amount, 2_500_000)
            self.assertEqual(self.branch_debt(loc), debt0 - 2_500_000)
            # void on the central side -> both void, both figures back
            r = self.client.post(f"/branch/{code}/central/payments/{p.pk}/void/", {"reason": "اشتباه"})
            self.assertEqual(r.status_code, 302)
            self.assertTrue(Expense.objects.get(pk=e.pk).is_void)
            self.assertTrue(CentralPayment.objects.get(pk=p.pk).is_void)
            self.assertEqual(self.branch_debt(loc), debt0)
            self.assertEqual(finance.computed_balance(src, D), src0)

    def test_voiding_the_expense_voids_the_payment(self):
        loc = self.locs["shahrara"]
        src, _ = self.bank_source(loc)
        p = central.pay_direct(req(self.mgr["shahrara"]), location=loc, day=D, method="card", amount=1_000_000, source=src)
        self.login(self.mgr["shahrara"])
        r = self.client.post(reverse("branch:expense_void", args=["shahrara", p.expense_id]), {"reason": "اشتباه ثبت شد"})
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertTrue(p.is_void)
        self.assertEqual(self.branch_debt(loc), 0)
        self.assertTrue(AuditLog.objects.filter(action="central_payment.void", object_id=str(p.pk)).exists())

    def test_pos_method_writes_the_cash_report_row_and_follows_both_ways(self):
        for code in BRANCHES:
            loc = self.locs[code]
            pa = self.ghasemi_pos(loc)
            supplier0 = parties.account(self.gc).balance
            self.assertFalse(CashClosing.objects.filter(location=loc, business_date=D).exists())
            self.login(self.mgr[code])
            r = self.client.post(f"/branch/{code}/central/payments/direct/", {
                "method": "pos", "person": pa.pk, "shift": "2", "date": DI, "amount": "5,000,000"})
            self.assertEqual(r.status_code, 302)
            c = CashClosing.objects.get(location=loc, business_date=D, is_void=False)
            self.assertEqual(c.shift, 2)
            rows = [(l.person_id, l.amount, l.account.is_central) for l in c.person_lines.filter(superseded_at__isnull=True)]
            self.assertEqual(rows, [(pa.pk, 5_000_000, True)])
            b = Barat.objects.get(closing=c, is_void=False)
            self.assertEqual((b.amount, b.origin), (5_000_000, Barat.Origin.CLOSING))
            self.assertEqual(self.branch_debt(loc), -5_000_000)                     # counted once
            self.assertEqual(parties.account(self.gc).balance, supplier0 - 5_000_000)
            # edit from the central page -> the cash-report row follows
            r = self.client.post(f"/branch/{code}/central/payments/{b.central_payment_id}/edit/", {"amount": "6,000,000"})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(sum(l.amount for l in c.person_lines.filter(superseded_at__isnull=True)), 6_000_000)
            self.assertEqual(self.branch_debt(loc), -6_000_000)
            # void from the central page -> the row leaves the cash report
            p = Barat.objects.get(closing=c, is_void=False).central_payment
            r = self.client.post(f"/branch/{code}/central/payments/{p.pk}/void/", {"reason": "اشتباه"})
            self.assertEqual(r.status_code, 302)
            self.assertFalse(c.person_lines.filter(superseded_at__isnull=True).exists())
            self.assertFalse(Barat.objects.filter(closing=c, is_void=False).exists())
            self.assertEqual(self.branch_debt(loc), 0)
            self.assertEqual(parties.account(self.gc).balance, supplier0)

    def test_pos_goes_into_a_live_full_report(self):
        loc = self.locs["shahin"]
        pa = self.ghasemi_pos(loc)
        full = self.save_closing(loc, pa)                                    # «کل شیفت» with Z on the same POS
        central.pay_direct(req(self.mgr["shahin"]), location=loc, day=D, method="pos", amount=1_000_000, person=pa, shift="1")
        self.assertFalse(CashClosing.objects.filter(location=loc, business_date=D, shift=1).exists())
        lines = full.person_lines.filter(superseded_at__isnull=True)
        self.assertEqual(sum(l.amount for l in lines), 120_000_000 + 1_000_000)
        self.assertEqual(self.branch_debt(loc), -(120_000_000 + 1_000_000))

    def test_pos_never_creates_a_full_report(self):
        """finance-reviewer BLOCKER: «جمع» chosen beside real shift reports must not cover them."""
        loc = self.locs["shahin"]
        pa = self.ghasemi_pos(loc)
        central.pay_direct(req(self.mgr["shahin"]), location=loc, day=D, method="pos", amount=1_000_000, person=pa, shift="1")
        with self.assertRaises(Exception):
            central.pay_direct(req(self.mgr["shahin"]), location=loc, day=D, method="pos", amount=1_000_000, person=pa, shift="3")
        self.assertFalse(CashClosing.objects.filter(location=loc, business_date=D, shift=3).exists())
        self.assertFalse(CashClosing.objects.filter(location=loc, business_date=D, covered=True).exists())

    def test_owner_pencil_keeps_both_sides(self):
        from apps.owner import record_edit
        loc = self.locs["fatemi"]
        src, _ = self.bank_source(loc)
        p = central.pay_direct(req(self.mgr["fatemi"]), location=loc, day=D, method="card", amount=1_000_000, source=src)
        self.login(self.owner)
        r = self.client.post(f"/owner/record/central_payment/{p.pk}/", {"delete": "1", "reason": "اشتباه"})
        self.assertIn(r.status_code, (200, 302))
        p.refresh_from_db()
        self.assertTrue(p.is_void)
        self.assertTrue(Expense.objects.get(pk=p.expense_id).is_void)        # not left as an ordinary expense
        self.assertEqual(self.branch_debt(loc), 0)

    def test_central_manager_cannot_pay(self):
        loc = self.locs["shahin"]
        src, _ = self.bank_source(loc)
        with self.assertRaises(Exception):
            central.pay_direct(req(self.cm), location=loc, day=D, method="card", amount=1, source=src)


class CentralPageTests(Base):
    def test_owner_opens_every_central_page_with_every_record_kind_in_the_new_order(self):
        o = req(self.owner)
        for code in BRANCHES:
            loc = self.locs[code]
            m = req(self.mgr[code])
            src, _ = self.bank_source(loc)
            central.save_central_invoice(req(self.cm), location=loc, data={"invoice_date": D, "amount": 1_000, "external_ref": "F-1", "note": ""})
            inv = central.save_invoice(m, location=loc, invoice=None, data={
                "invoice_date": D, "category": CentralInvoice.Category.OTHER, "description": "گوشت", "amount": 2_000,
                "note": "", "external_ref": ""})
            central.reject_invoice(req(self.cm), inv, "مبلغ")
            central.save_return(m, location=loc, ret=None, data={
                "return_date": D, "category": CentralReturn._meta.get_field("category").choices[0][0],
                "description": "برگشت", "amount": 500, "external_ref": "", "note": ""})
            central.pay_direct(m, location=loc, day=D, method="card", amount=700, source=src)
            central.pay_direct(m, location=loc, day=D, method="pos", amount=900, person=self.ghasemi_pos(loc), shift="2")
        self.login(self.owner)
        for code in BRANCHES:
            for url in (f"/branch/{code}/central/", f"/branch/{code}/central/?date={DI}", f"/central-office/{code}/"):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200, url)
            page = self.client.get(f"/branch/{code}/central/").content.decode()
            # (Superseded 1405/09/29 (2026-12-20), T-065 / D-081: the history is ONE button at the very bottom)
            pos = [page.index(f'id="{x}"') for x in ("balance", "invoices", "payments", "returns", "history")]
            self.assertEqual(pos, sorted(pos))                                   # history last
            self.assertIn("+ پرداخت با کارت", page)
        self.assertEqual(self.client.get("/owner/central/").status_code, 200)


class ReviewBoxTests(Base):
    def test_decided_expense_box_closes(self):
        loc = self.locs["shahin"]
        src, _ = self.bank_source(loc)
        self.login(self.mgr["shahin"])
        self.client.post(f"/branch/shahin/cards/{src.pk}/save/", {"action": "expense", "date": DI, "category": "ابزار",
                                                                 "description": "چاقوی آزمایشی", "amount": "100,000"})
        rv = ExpenseReview.objects.get(expense__location=loc)
        self.assertEqual(rv.status, "pending")
        self.login(self.owner)
        page = self.client.get("/owner/expense-reviews/").content.decode()
        self.assertIn('name="decision" value="approved"', page)
        self.assertNotIn('class="review-change"', page)                         # pending: the box is open
        for decision in ("approved", "rejected", "standing"):
            r = self.client.post(f"/owner/expense-reviews/{rv.pk}/decide/", {"decision": decision, "back": "?status=all"})
            self.assertEqual(r.status_code, 302)
            page = self.client.get("/owner/expense-reviews/?status=all").content.decode()
            self.assertIn('class="review-change"', page)                        # decided: closed toggle only
            pending = self.client.get("/owner/expense-reviews/").content.decode()
            self.assertNotIn('name="decision"', pending.split("تأییدهای موقت فعال")[0])   # gone from the open list


class DeleteCounterpartyTests(Base):
    def setup_records(self, loc):
        src, _ = self.bank_source(loc)
        m = req(self.mgr[loc.code])
        kind, barat = parties.pay_supplier(m, location=loc, source=src, counterparty=self.crockery.counterparty,
                                           target="central", day=D, amount=4_000_000, client_token="t029-a")
        self.assertEqual(kind, "central")
        return src, barat

    def test_preview_lists_everything_then_delete_recomputes(self):
        loc = self.locs["fatemi"]
        src, barat = self.setup_records(loc)
        cp = self.crockery.counterparty
        debt0, src0 = self.branch_debt(loc), finance.computed_balance(src, D)
        self.login(self.owner)
        page = self.client.get(f"/owner/parties/{cp.pk}/delete/").content.decode()
        self.assertIn("خرید ظروف مرکزی", page)                                   # invoice with its amount
        self.assertIn(barat.number, page)
        self.assertIn(src.card_label, page)                                      # paid from which card
        # wrong name: nothing deleted
        r = self.client.post(f"/owner/parties/{cp.pk}/delete/", {"reason": "اشتباه", "confirm_name": "x"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Counterparty.objects.filter(pk=cp.pk).exists())
        r = self.client.post(f"/owner/parties/{cp.pk}/delete/", {"reason": "ثبت اشتباه", "confirm_name": cp.name})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Counterparty.objects.filter(pk=cp.pk).exists())
        self.assertFalse(PartyAccount.objects.filter(pk=self.crockery.pk).exists())
        self.assertFalse(Barat.objects.filter(pk=barat.pk).exists())
        self.assertFalse(CentralPayment.objects.filter(pk=barat.central_payment_id).exists())
        self.assertFalse(Expense.objects.filter(pk=barat.expense_id).exists())
        self.assertEqual(self.branch_debt(loc), debt0 + 4_000_000)               # the payment left the account
        self.assertEqual(finance.computed_balance(src, D), src0 + 4_000_000)     # and the card
        log = AuditLog.objects.get(action="counterparty.hard_delete")
        self.assertEqual(len(log.before["entries"]), 1)
        self.assertEqual(len(log.before["barats"]), 1)

    def test_pos_rows_stay_in_the_cash_report(self):
        loc = self.locs["shahin"]
        pa = self.ghasemi_pos(loc)
        c = self.save_closing(loc, pa)
        self.assertEqual(self.branch_debt(loc), -120_000_000)
        self.login(self.owner)
        r = self.client.post(f"/owner/parties/{self.ghasemi.pk}/delete/", {"reason": "آزمون", "confirm_name": self.ghasemi.name})
        self.assertEqual(r.status_code, 302)
        line = CashClosingPersonLine.objects.get(closing=c, superseded_at__isnull=True)
        self.assertEqual((line.amount, line.account_id), (120_000_000, None))     # till money kept, link removed
        pa.refresh_from_db()
        self.assertEqual((pa.is_active, pa.counterparty_id), (False, None))
        self.assertEqual(self.branch_debt(loc), 0)                               # its barat left the account
        self.assertEqual(self.client.get(f"/branch/shahin/cash/?date={DI}").status_code, 200)

    def test_manager_cannot_delete(self):
        self.login(self.mgr["shahin"])
        r = self.client.post(f"/owner/parties/{self.ghasemi.pk}/delete/", {"reason": "x", "confirm_name": self.ghasemi.name})
        self.assertIn(r.status_code, (302, 403, 404))
        self.assertNotEqual(r.get("Location"), "/owner/parties/")
        self.assertTrue(Counterparty.objects.filter(pk=self.ghasemi.pk).exists())


class PersonnelTabsTests(Base):
    def test_four_tabs(self):
        self.login(self.owner)
        page = self.client.get("/owner/personnel/").content.decode()
        for label in ("شهرآرا", "فاطمی", "شاهین", "مرکزی"):
            self.assertIn(f">{label} <small>", page)
        self.assertEqual(self.client.get("/owner/personnel/?loc=fatemi").status_code, 200)


class WebsiteSourceTests(Base):
    def test_missing_source_folder_is_not_a_500(self):
        missing = Path(tempfile.gettempdir()) / "dorin-t029-no-website-here"
        self.login(self.owner)
        with override_settings(WEBSITE_SOURCE_DIR=missing):
            r = self.client.get("/owner/website/")
        self.assertEqual(r.status_code, 503)
        self.assertContains(r, "فایل‌های سایت روی سرور پیدا نشد", status_code=503)
        self.assertEqual(self.client.get("/owner/website/").status_code, 200)     # with the source folder: works
