"""T-076 (owner, D-096): «حساب با مرکزی» = 4 titles (display only) and «قرض کالا» (goods + quantity only).

Rule under test: THE GIVER RECORDS, THE RECEIVER APPROVES. Loan: lender records, borrower approves. Return: borrower
records, lender approves. Edit / cancel after approval: the recording side asks, the other side approves. Nobody
approves their own record; the owner only views. Goods loans never change any money. Invented test data only."""
from decimal import Decimal
from pathlib import Path

from django.apps import apps as django_apps
from django.conf import settings
from django.db.models import Sum

from apps.accounts.models import Role, User
from apps.branch.models import PaymentSource
from apps.branch.tests import PW
from apps.central import services as central_services
from apps.central.models import CentralInvoice
from apps.central.tests_t012 import Base
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.finance.services import computed_balance
from . import services
from .models import GoodsLoan, GoodsLoanChange, GoodsLoanReturn, Status


class LoanBase(Base):
    def setUp(self):
        super().setUp()
        self.kitchen = Location.objects.filter(kind=Location.Kind.KITCHEN, is_active=True).first()
        self.assertIsNotNone(self.kitchen)
        self.places = self.branches[:3] + [self.kitchen]
        self.user_of = {b.code: self.mgr[b.code] for b in self.branches}
        self.user_of[self.kitchen.code] = self.cm
        self.p1 = User.objects.create_user("t_partner1", password=PW, role=Role.PARTNER)
        self.p2 = User.objects.create_user("t_partner2", password=PW, role=Role.PARTNER)

    def record(self, lender, borrower, qty="2", goods="ماست موسیر", unit="کارتن", user=None, token=None):
        self.login(user or self.user_of[lender.code])
        data = {"borrower": borrower.code, "loan_date": self.d, "goods": goods, "quantity": qty, "unit": unit}
        if token:
            data["client_token"] = token
        return self.client.post(f"/loans/{lender.code}/new/", data)

    def act(self, place, kind, pk, action, user=None, **data):
        self.login(user or self.user_of[place.code])
        return self.client.post(f"/loans/{place.code}/{kind}/{pk}/{action}/", data)

    def give_back(self, loan, qty, user=None):
        self.login(user or self.user_of[loan.borrower.code])
        return self.client.post(f"/loans/{loan.borrower.code}/{loan.pk}/return/", {"return_date": self.d, "quantity": qty})

    def money_snapshot(self):
        """Every money figure we have: the sum + count of EVERY model with an `amount` field, every branch's central
        balance and every payment source's computed balance today."""
        snap = {}
        for m in django_apps.get_models():
            if any(f.name == "amount" for f in m._meta.get_fields()):
                agg = m.objects.aggregate(s=Sum("amount"))
                snap[m._meta.label] = (m.objects.count(), agg["s"])
        for b in self.branches:
            bal = central_services.balance(b)
            snap[f"central:{b.code}"] = (bal.balance, bal.invoices, bal.payments, bal.returns)
        for s in PaymentSource.objects.all():
            snap[f"source:{s.pk}"] = computed_balance(s, self.today)
        return snap


class RecordApproveTests(LoanBase):
    def test_giver_records_receiver_approves_every_pair(self):
        for lender in self.places:
            for borrower in self.places:
                if lender == borrower:
                    continue
                self.assertEqual(self.record(lender, borrower).status_code, 302, (lender.code, borrower.code))
                loan = GoodsLoan.objects.latest("id")
                self.assertEqual((loan.lender, loan.borrower, loan.status), (lender, borrower, Status.PENDING))
                self.assertEqual(loan.quantity, Decimal("2"))
                # the lender cannot approve its own record (its page: not the approver; the borrower page: 404)
                self.act(lender, "loan", loan.pk, "approve")
                loan.refresh_from_db()
                self.assertEqual(loan.status, Status.PENDING)
                self.assertEqual(self.act(borrower, "loan", loan.pk, "approve").status_code, 302)
                loan.refresh_from_db()
                self.assertEqual(loan.status, Status.APPROVED, (lender.code, borrower.code))
        self.assertEqual(AuditLog.objects.filter(action="goods_loan.approve").count(), 12)

    def test_borrower_cannot_record_and_other_branch_404(self):
        a, b, c = self.branches[:3]
        # a manager can only record AS their own place (= the giver); another place's page is 404 / 403
        self.login(self.mgr[b.code])
        r = self.client.post(f"/loans/{a.code}/new/", {"borrower": b.code, "loan_date": self.d, "goods": "x",
                                                       "quantity": "1", "unit": "عدد"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(GoodsLoan.objects.count(), 0)
        self.record(a, b)
        loan = GoodsLoan.objects.get()
        self.login(self.mgr[c.code])                                    # a third branch sees nothing
        self.assertEqual(self.client.get(f"/loans/{b.code}/{loan.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/loans/{c.code}/{loan.pk}/").status_code, 404)
        self.assertEqual(self.client.post(f"/loans/{c.code}/loan/{loan.pk}/approve/").status_code, 404)
        self.login(self.cm)                                             # central manager: only Central's page
        self.assertEqual(self.client.get(f"/loans/{a.code}/").status_code, 404)
        self.assertEqual(self.client.get(f"/loans/{self.kitchen.code}/").status_code, 200)

    def test_owner_only_views(self):
        a, b = self.branches[:2]
        self.login(self.owner)
        r = self.client.post(f"/loans/{a.code}/new/", {"borrower": b.code, "loan_date": self.d, "goods": "x",
                                                       "quantity": "1", "unit": "عدد"})
        self.assertEqual(r.status_code, 403)
        self.record(a, b)
        loan = GoodsLoan.objects.get()
        self.assertEqual(self.act(b, "loan", loan.pk, "approve", user=self.owner).status_code, 403)
        self.assertEqual(self.act(b, "loan", loan.pk, "reject", user=self.owner, reason="آزمون").status_code, 403)
        self.assertEqual(self.act(a, "loan", loan.pk, "cancel", user=self.owner, reason="آزمون").status_code, 403)
        self.assertEqual(self.act(a, "loan", loan.pk, "edit", user=self.owner).status_code, 403)
        loan.refresh_from_db()
        self.assertEqual(loan.status, Status.PENDING)
        self.login(self.owner)
        for url in ("/loans/", f"/loans/{a.code}/", f"/loans/{b.code}/", f"/loans/{self.kitchen.code}/",
                    f"/loans/{a.code}/{loan.pk}/"):
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200, url)
            self.assertNotIn("/approve/", page.content.decode(), url)
        self.assertIn("ماست موسیر", self.client.get("/loans/").content.decode())

    def test_partner_who_recorded_cannot_approve_another_partner_can(self):
        a, b = self.branches[:2]
        self.record(a, b, user=self.p1)
        loan = GoodsLoan.objects.get()
        self.act(b, "loan", loan.pk, "approve", user=self.p1)           # same person, as the other place: refused
        loan.refresh_from_db()
        self.assertEqual(loan.status, Status.PENDING)
        self.act(b, "loan", loan.pk, "approve", user=self.p2)
        loan.refresh_from_db()
        self.assertEqual(loan.status, Status.APPROVED)
        # the partner recorded a return as b; the same partner cannot approve it as a
        self.give_back(loan, "1", user=self.p1)
        ret = GoodsLoanReturn.objects.get()
        self.act(a, "return", ret.pk, "approve", user=self.p1)
        ret.refresh_from_db()
        self.assertEqual(ret.status, Status.PENDING)
        self.act(a, "return", ret.pk, "approve", user=self.p2)
        ret.refresh_from_db()
        self.assertEqual(ret.status, Status.APPROVED)

    def test_reject_with_reason_then_edit_sends_back_to_pending(self):
        a, b = self.branches[:2]
        self.record(a, b)
        loan = GoodsLoan.objects.get()
        self.act(b, "loan", loan.pk, "reject", reason="")               # reason required
        loan.refresh_from_db()
        self.assertEqual(loan.status, Status.PENDING)
        self.act(b, "loan", loan.pk, "reject", reason="مقدار درست نیست")
        loan.refresh_from_db()
        self.assertEqual((loan.status, loan.review_note), (Status.REJECTED, "مقدار درست نیست"))
        # the receiver cannot edit; the recorder edits freely -> pending again
        self.assertEqual(self.act(b, "loan", loan.pk, "edit", loan_date=self.d, goods="x", quantity="1", unit="عدد").status_code, 403)
        self.act(a, "loan", loan.pk, "edit", loan_date=self.d, goods="ماست موسیر", quantity="3", unit="کارتن")
        loan.refresh_from_db()
        self.assertEqual((loan.status, loan.quantity), (Status.PENDING, Decimal("3")))
        log = AuditLog.objects.get(action="goods_loan.update")
        self.assertEqual((log.before["quantity"], log.after["quantity"]), ("2.000", "3"))

    def test_double_click_records_once_and_future_date_refused(self):
        a, b = self.branches[:2]
        self.record(a, b, token="tok-1")
        self.record(a, b, token="tok-1")
        self.assertEqual(GoodsLoan.objects.count(), 1)
        self.login(self.mgr[a.code])
        tomorrow = jalali.format_input(self.today.replace(year=self.today.year + 1))
        self.client.post(f"/loans/{a.code}/new/", {"borrower": b.code, "loan_date": tomorrow, "goods": "x",
                                                   "quantity": "1", "unit": "عدد"})
        self.assertEqual(GoodsLoan.objects.count(), 1)
        loan = GoodsLoan.objects.get()
        self.act(b, "loan", loan.pk, "approve")
        self.act(b, "loan", loan.pk, "approve")                           # second click: nothing new
        self.assertEqual(AuditLog.objects.filter(action="goods_loan.approve").count(), 1)


class ReturnTests(LoanBase):
    def approved(self, lender, borrower, qty="5"):
        self.record(lender, borrower, qty=qty)
        loan = GoodsLoan.objects.latest("id")
        self.act(borrower, "loan", loan.pk, "approve")
        loan.refresh_from_db()
        return loan

    def test_partial_then_full_return_settles(self):
        a = self.branches[0]
        loan = self.approved(self.kitchen, a, qty="5")                  # Central lends to a branch
        # the lender cannot record the return (only the one giving the goods back)
        self.login(self.cm)
        self.assertEqual(self.client.post(f"/loans/{self.kitchen.code}/{loan.pk}/return/",
                                          {"return_date": self.d, "quantity": "1"}).status_code, 403)
        self.give_back(loan, "2")
        ret = GoodsLoanReturn.objects.get()
        self.assertEqual(services.remaining(loan), Decimal("5"))         # pending return: not counted yet
        self.give_back(loan, "4")                                        # 2 pending + 4 > 5: refused
        self.assertEqual(GoodsLoanReturn.objects.count(), 1)
        self.act(a, "return", ret.pk, "approve")                         # the returner cannot approve
        ret.refresh_from_db()
        self.assertEqual(ret.status, Status.PENDING)
        self.act(self.kitchen, "return", ret.pk, "approve")
        self.assertEqual(services.remaining(loan), Decimal("3"))
        self.login(self.mgr[a.code])
        page = self.client.get(f"/branch/{a.code}/central/").content.decode()
        box = page.split('id="f-loans"', 1)[1]
        self.assertIn("ما بدهکاریم", box)
        self.assertIn(f">{jalali.to_fa_digits('3')} کارتن<", box)
        self.give_back(loan, "3")
        self.act(self.kitchen, "return", GoodsLoanReturn.objects.latest("id").pk, "approve")
        loan.refresh_from_db()
        self.assertTrue(services.is_settled(loan))
        self.login(self.cm)
        page = self.client.get(f"/loans/{self.kitchen.code}/").content.decode()
        closed = page.split("تسویه‌شده", 1)[1]
        self.assertIn("ماست موسیر", closed)
        self.assertIn("تسویه شد", closed)
        self.assertNotIn("ما طلبکاریم", page)                            # left the open list

    def test_edit_and_cancel_after_approval_need_other_side(self):
        a, b = self.branches[:2]
        loan = self.approved(a, b, qty="4")
        # the receiver cannot ask; the recorder asks; it keeps counting as before until approved
        self.assertEqual(self.act(b, "loan", loan.pk, "edit", loan_date=self.d, goods="x", quantity="1", unit="عدد").status_code, 403)
        self.act(a, "loan", loan.pk, "edit", loan_date=self.d, goods="ماست موسیر", quantity="6", unit="کارتن")
        ch = GoodsLoanChange.objects.get()
        loan.refresh_from_db()
        self.assertEqual(loan.quantity, Decimal("4"))
        self.login(self.mgr[a.code])                                    # requester cannot approve own request
        self.client.post(f"/loans/{a.code}/changes/{ch.pk}/approve/")
        ch.refresh_from_db()
        self.assertEqual(ch.status, GoodsLoanChange.CStatus.PENDING)
        self.login(self.mgr[b.code])
        self.client.post(f"/loans/{b.code}/changes/{ch.pk}/approve/")
        loan.refresh_from_db()
        self.assertEqual(loan.quantity, Decimal("6"))
        # cancel request -> rejected -> stays; then approved -> cancelled (never deleted)
        self.act(a, "loan", loan.pk, "cancel", reason="اشتباه ثبت شد")
        ch2 = GoodsLoanChange.objects.latest("id")
        self.login(self.mgr[b.code])
        self.client.post(f"/loans/{b.code}/changes/{ch2.pk}/reject/", {"reason": "درست است"})
        loan.refresh_from_db()
        self.assertEqual(loan.status, Status.APPROVED)
        self.act(a, "loan", loan.pk, "cancel", reason="اشتباه ثبت شد")
        ch3 = GoodsLoanChange.objects.latest("id")
        self.login(self.mgr[b.code])
        self.client.post(f"/loans/{b.code}/changes/{ch3.pk}/approve/")
        loan.refresh_from_db()
        self.assertEqual(loan.status, Status.CANCELLED)
        self.assertTrue(GoodsLoan.objects.filter(pk=loan.pk).exists())
        for action in ("goods_loan.change_request", "goods_loan.change_approve", "goods_loan.change_reject"):
            self.assertTrue(AuditLog.objects.filter(action=action).exists(), action)

    def test_return_change_requested_by_returner_approved_by_lender(self):
        a, b = self.branches[:2]
        loan = self.approved(a, b, qty="4")
        self.give_back(loan, "2")
        ret = GoodsLoanReturn.objects.get()
        self.act(a, "return", ret.pk, "approve")
        self.act(a, "return", ret.pk, "edit", return_date=self.d, quantity="1")      # lender cannot ask: 403
        self.assertFalse(GoodsLoanChange.objects.exists())
        self.act(b, "return", ret.pk, "edit", return_date=self.d, quantity="1")
        ch = GoodsLoanChange.objects.get()
        self.login(self.mgr[a.code])
        self.client.post(f"/loans/{a.code}/changes/{ch.pk}/approve/")
        ret.refresh_from_db()
        self.assertEqual(ret.quantity, Decimal("1"))
        self.assertEqual(services.remaining(loan), Decimal("3"))


class NoMoneyTests(LoanBase):
    def test_goods_loans_never_change_any_balance(self):
        a, b = self.branches[:2]
        CentralInvoice.objects.create(location=a, invoice_date=self.today, description="آزمون", amount=7_000_000,
                                      created_by=self.owner, status=CentralInvoice.Status.CONFIRMED)
        before = self.money_snapshot()
        self.record(a, b, qty="3")
        loan = GoodsLoan.objects.get()
        self.act(b, "loan", loan.pk, "approve")
        self.record(self.kitchen, a, qty="2")
        self.act(a, "loan", GoodsLoan.objects.latest("id").pk, "approve")
        self.give_back(loan, "1")
        self.act(a, "return", GoodsLoanReturn.objects.get().pk, "approve")
        self.act(a, "loan", loan.pk, "edit", loan_date=self.d, goods="ماست", quantity="5", unit="کارتن")
        self.login(self.mgr[b.code])
        self.client.post(f"/loans/{b.code}/changes/{GoodsLoanChange.objects.get().pk}/approve/")
        self.assertEqual(self.money_snapshot(), before)

    def test_no_amount_field_and_no_money_code_reads_loans(self):
        for m in (GoodsLoan, GoodsLoanReturn, GoodsLoanChange):
            names = {f.name for f in m._meta.get_fields()}
            self.assertFalse(names & {"amount", "price", "total", "rial"}, m.__name__)
        apps_dir = Path(settings.BASE_DIR) / "apps"
        for app in ("branch", "finance", "parties", "personnel", "owner"):
            for f in (apps_dir / app).glob("*.py"):
                self.assertNotIn("apps.loans", f.read_text(encoding="utf-8"), str(f))
        central_services_src = (apps_dir / "central" / "services.py").read_text(encoding="utf-8")
        self.assertNotIn("loans", central_services_src)


class AccountPageTests(LoanBase):
    def page(self, loc, user):
        self.login(user)
        return self.client.get(f"/branch/{loc.code}/central/").content.decode()

    def test_four_titles_and_signed_total_identical_balance(self):
        a, b, c = self.branches[:3]
        CentralInvoice.objects.create(location=a, invoice_date=self.today, description="آزمون", amount=1_200_000,
                                      created_by=self.owner, status=CentralInvoice.Status.CONFIRMED)
        from apps.central.models import CentralOpening
        CentralOpening.objects.create(location=b, start_date=self.today, amount=500_000,
                                      direction=CentralOpening.Direction.CENTRAL_OWES, created_by=self.owner)
        before = {x.code: central_services.balance(x).balance for x in self.branches}
        self.assertEqual((before[a.code], before[b.code], before[c.code]), (1_200_000, -500_000, 0))
        for loc, tone, txt in ((a, "neg", "-۱٬۲۰۰٬۰۰۰"), (b, "pos", "+۵۰۰٬۰۰۰"), (c, "zero", ">۰<")):
            for user in (self.mgr[loc.code], self.owner):
                page = self.page(loc, user)
                head = page.split('id="balance"', 1)[1].split("</section>", 1)[0]
                self.assertIn("مانده حساب کل", head)
                self.assertIn(f"acct-total--{tone}", page.split('id="balance"', 1)[0][-80:])
                self.assertIn(txt, head.replace("−", "-"), (loc.code, user.username))
                self.assertNotIn("<details", head)                                  # no click, no sub-window
                self.assertNotIn("شعبه به مرکزی بدهکار است", page)
                titles = ["فاکتورهای دریافتی از مرکزی", "پرداخت‌ها به مرکزی", "قرض کالا"]
                idx = [page.index(f'class="acct-fold__title">{t}') for t in titles]
                self.assertEqual(idx, sorted(idx))
                for fid in ("f-invoices", "f-payments", "f-loans"):              # closed until clicked
                    self.assertIn(f'<details class="card acct-fold" id="{fid}" data-keep-open>', page)
                # functions still reachable inside: history, returns, payments, balance details
                pay = page.split('id="f-payments"', 1)[1].split('id="f-loans"', 1)[0]
                for part in ('id="payments"', 'id="returns"', 'id="history"', 'id="balance-parts"'):
                    self.assertIn(part, pay)
                self.assertIn('id="awaiting"', page.split('id="f-invoices"', 1)[1].split('id="f-payments"', 1)[0])
            # the central manager's view: same meaning and sign
            self.login(self.cm)
            strip = self.client.get(f"/central-office/{loc.code}/").content.decode().split("debt-strip", 1)[1].split("</section>", 1)[0]
            self.assertIn(txt, strip.replace("−", "-"))
        self.assertEqual({x.code: central_services.balance(x).balance for x in self.branches}, before)

    def test_badges_for_invoices_and_loans(self):
        a, b = self.branches[:2]
        self.central_create(a, "1,000,000")
        self.record(b, a)                                              # waits for a
        page = self.page(a, self.mgr[a.code])
        inv = page.split('id="f-invoices"', 1)[1].split("</summary>", 1)[0]
        self.assertIn(f'class="count-badge"', inv)
        self.assertIn(f">{jalali.to_fa_digits('1')}</span>", inv)
        loans = page.split('id="f-loans"', 1)[1].split("</summary>", 1)[0]
        self.assertIn(f">{jalali.to_fa_digits('1')}</span>", loans)
        # Central = the first, main box; then the other branches
        body = page.split('id="f-loans"', 1)[1]
        self.assertLess(body.index(f'id="loans-{self.kitchen.code}"'), body.index(f'id="loans-{b.code}"'))
        self.assertIn("loan-box--main", body.split(f'id="loans-{self.kitchen.code}"', 1)[0][-60:])
        # a pending loan does not look counted: no «ما بدهکاریم» yet, box badge = title badge
        box = body.split(f'id="loans-{b.code}"', 1)[1].split("</section>", 1)[0]
        self.assertIn("هنوز حساب نشده", box)
        self.assertNotIn("ما بدهکاریم", box)
        self.assertIn(f">{jalali.to_fa_digits('1')}</span>", box.split("</h3>", 1)[0])
        page = self.page(b, self.mgr[b.code])                            # the recorder: no badge
        self.assertNotIn("count-badge", page.split('id="f-loans"', 1)[1].split("</summary>", 1)[0])
