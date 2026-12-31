"""T-107d part 1a (owner, D-129): the warnings before saving of the money forms — at / below / above each limit, confirm,
a figure changed after confirming, a double tap, hidden figures, no-JS page and the check request that never saves.
Invented amounts only."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from apps.branch.models import Expense
from apps.central import services as central
from apps.core import jalali, prewarn
from apps.core.models import AuditLog
from apps.core.money import format_amount
from apps.core.prewarn import LIMITS
from apps.core.testing import ask_then_confirm, window
from apps.finance import prechecks, services as finance
from apps.finance.models import SourceRealBalance
from apps.parties import services as parties
from apps.parties.models import CounterpartyEntry
from apps.parties.tests_t013_flow import BRANCHES, CROCKERY_INVOICE, D, Base, req

M = 1_000_000
DI = jalali.format_input(D)
FA = r"[0-9۰-۹]"


class OneFigureLimits(SimpleTestCase):
    def test_far_from_one_at_below_above(self):
        t = LIMITS["times"]
        far = lambda a, b=M, **k: prewarn.far_from_one(a, b, **k)              # noqa: E731
        self.assertIsNone(far(M * t - 1))
        self.assertIsNotNone(far(M * t))
        self.assertIsNotNone(far(M * t + 1))
        self.assertIsNone(far(M // t + 1))
        self.assertIsNotNone(far(M // t))
        for nothing in (far(None), far(0), far(M, None), far(M, 0), far(M)):
            self.assertIsNone(nothing)
        self.assertNotRegex(far(M * t, hidden=True).text, FA)

    def test_opening_and_side(self):
        self.assertEqual(prechecks.opening(2 * M, M), [])
        self.assertEqual([w.code for w in prechecks.opening(8 * M, M)], ["amount_far"])
        self.assertEqual([w.code for w in prechecks.opening(M, M, True)], ["side"])
        self.assertFalse(prechecks.turned("settled", "we_owe"))
        self.assertTrue(prechecks.turned("party_owes", "we_owe"))

    def test_cash_total_against_slips(self):
        """«کل صندوق» and «کل فیش»: a quarter of «کل فیش» is the limit."""
        def said(reg, slips, before=None):
            with mock.patch.object(prechecks, "cash_state", return_value={3: (reg, slips)}):
                return [w.code for w in prechecks.cash_report(None, D, before if before is not None else {3: (1, 1)})]
        self.assertEqual(said(76, 100), [])
        self.assertEqual(said(75, 100), ["cash_far"])
        self.assertEqual(said(74, 100), ["cash_far"])
        self.assertEqual(said(125, 100), ["cash_far"])
        self.assertEqual(said(124, 100), [])
        self.assertEqual(said(10, 100, {3: (10, 100)}), [])                      # nothing changed in this column
        self.assertEqual(said(None, 100), [])
        self.assertEqual(said(50, None), [])


@override_settings(PREWARN_ENABLED=True, BRANCH_BACKFILL_FROM="1405/09/01", BRANCH_BACKFILL_UNTIL="1499/12/29")
class MoneyForms(Base):
    def setUp(self):
        super().setUp()
        self._old = dict(LIMITS)
        LIMITS["old_days"] = 100_000                 # the scenario day is fixed; the old-day warning has its own test
        self.addCleanup(LIMITS.update, self._old)
        self.loc = self.locs["fatemi"]
        self.src, _ = self.bank_source(self.loc)

    # ---- the mechanism, on the real balance of a card
    def test_check_request_never_saves_and_gives_the_window(self):
        finance.set_opening(req(self.owner), source=self.src, amount=10 * M, start_date=D, note="آزمون")
        self.login(self.mgr["fatemi"])
        url = f"/branch/fatemi/sources/{self.src.pk}/real/"
        logs = AuditLog.objects.count()
        ask = lambda a: self.client.post(url, {"date": DI, "amount": a, "note": ""}, headers={"X-Prewarn-Check": "1"})   # noqa: E731
        self.assertEqual(ask("10,000,000").json(), {})
        d = ask("100,000,000").json()
        self.assertIn("ثبت با همین مقدار", d["html"])
        self.assertIn("اصلاح", d["html"])
        self.assertEqual((SourceRealBalance.objects.count(), AuditLog.objects.count()), (0, logs))     # nothing written
        r = self.client.post(url, {"date": DI, "amount": "100,000,001", "note": "", "warn_ok": d["token"]})
        self.assertEqual((r.status_code, SourceRealBalance.objects.count()), (200, 0))                  # changed figure
        r = self.client.post(url, {"date": DI, "amount": "100,000,000", "note": "", "warn_ok": d["token"]})
        self.assertEqual((r.status_code, SourceRealBalance.objects.count()), (302, 1))
        self.assertEqual(AuditLog.objects.filter(action=prewarn.ACCEPTED).count(), 1)

    def test_page_without_javascript_carries_every_value(self):
        finance.set_opening(req(self.owner), source=self.src, amount=10 * M, start_date=D, note="آزمون")
        self.login(self.mgr["fatemi"])
        r = self.client.post(f"/branch/fatemi/sources/{self.src.pk}/real/", {"date": DI, "amount": "100,000,000", "note": "ی‌ادداشت"})
        self.assertContains(r, 'value="100,000,000"')
        self.assertContains(r, "ی‌ادداشت")
        self.assertContains(r, "csrfmiddlewaretoken")
        self.assertNotContains(r, "ثبت شد")                                    # no message of the undone work

    def test_double_tap_after_confirming_is_one_record_and_no_new_window(self):
        self.login(self.mgr["shahrara"])
        loc = self.locs["shahrara"]
        src, _ = self.bank_source(loc)
        finance.set_opening(req(self.owner), source=src, amount=M, start_date=D, note="آزمون")
        data = {"action": "expense", "date": DI, "category": "نان", "description": "نان", "amount": "5,000,000",
                "client_token": "tap-1"}
        url = f"/branch/shahrara/cards/{src.pk}/save/"
        said, r = ask_then_confirm(self.client, url, data)
        self.assertEqual(r.status_code, 302)
        for extra in ({}, {"warn_ok": "whatever"}):                              # tapped again, with and without the tick
            r = self.client.post(url, {**data, **extra})
            self.assertEqual((r.status_code, window(r)), (302, []))
        self.assertEqual(Expense.objects.filter(location=loc).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action=prewarn.ACCEPTED).count(), 1)
        self.assertEqual(finance.computed_balance(src, D), -4 * M)                # the same as without a warning

    # ---- each form
    def test_expense_edit_warns_only_about_what_changed(self):
        finance.set_opening(req(self.owner), source=self.src, amount=2 * M, start_date=D, note="آزمون")
        e = self.expense(self.loc, self.src, 5 * M, "خرید")                      # already above the balance
        self.login(self.mgr["fatemi"])
        url = f"/branch/fatemi/expenses/{e.pk}/edit/"
        data = {"expense_date": DI, "expense_time": "10:00", "amount": "5,000,000", "description": "خرید تازه",
                "payment_source": self.src.pk, "source_note": ""}
        self.assertEqual(window(self.client.post(url, data)), [])                 # only the text changed
        said, r = ask_then_confirm(self.client, url, {**data, "amount": "6,000,000"})
        self.assertTrue(any("موجودی منفی می‌شود" in x for x in said))
        self.assertEqual(Expense.objects.get(pk=e.pk).amount if not Expense.objects.get(pk=e.pk).is_void else 6 * M, 6 * M)

    def test_central_payment_above_the_debt(self):
        inv = central.save_central_invoice(req(self.cm), location=self.loc, data={
            "invoice_date": D, "amount": 10 * M, "external_ref": "F-1", "note": ""})
        central.confirm_invoice(req(self.mgr["fatemi"]), inv)
        for amount, codes in ((10 * M - 1, []), (10 * M, []), (10 * M + 1, ["over_debt"])):
            debt = central.balance(self.loc).balance
            fake = SimpleNamespace(balance=debt - amount)
            with mock.patch("apps.central.services.balance", return_value=fake):
                self.assertEqual([w.code for w in prechecks.central_payment(self.loc, D, amount)], codes, amount)

    def test_central_office_invoice_far_twice_and_same_number(self):
        for k in range(LIMITS["min_history"]):
            central.save_central_invoice(req(self.cm), location=self.loc, data={
                "invoice_date": D - timedelta(days=k + 1), "amount": 10 * M, "external_ref": f"N-{k}", "note": ""})
        self.login(self.owner)
        url = "/central-office/fatemi/"
        with mock.patch("apps.central.office_views.sale_on", return_value=False):
            data = {"invoice_date": DI, "amount": "79,999,999", "external_ref": "Z-1", "note": ""}
            self.assertEqual(self.client.post(url, data).status_code, 302)                       # just below 8 ×
            said, r = ask_then_confirm(self.client, url, {**data, "amount": "80,000,000", "external_ref": "N-0"})
            self.assertEqual(len(said), 2, said)                               # far, and the number used before
            r = self.client.post(url, {**data, "external_ref": "Z-2"})          # the same day and amount
            self.assertTrue(any("همین روز یک فاکتور" in x for x in window(r)), window(r))

    def test_supplier_payment_more_than_the_debt_every_branch_and_role(self):
        """T-092b: a manager is told only about a ticked central supplier; the owner always."""
        for code in BRANCHES:
            loc = self.locs[code]
            acc = self.crockery
            for user, sees in ((self.owner, True), (self.mgr[code], False)):
                self.assertEqual(prechecks.sees_debt(user, loc, acc), sees)
        w = prechecks.supplier_side(self.crockery, 1)
        self.assertIsNone(w)                                                      # nothing paid: nothing to say
        parties.save_entry(req(self.owner), acc=self.gc, kind="invoice", entry_date=D, amount=3 * M)
        own = parties.create_counterparty(req(self.owner), name="تأمین‌کننده شعبه", scope="branch", location=self.loc)
        acc = parties.PartyAccount.objects.get(counterparty=own, location=self.loc)
        parties.set_opening(req(self.owner), acc=acc, direction="we_owe", amount=3 * M, start_date=D, note="آزمون")
        self.login(self.mgr["fatemi"])
        url = f"/branch/fatemi/suppliers/{acc.pk}/entry/"
        data = {"kind": "payment", "entry_date": DI, "description": "", "external_ref": "", "payment_source": self.src.pk}
        self.assertEqual(self.client.post(url, {**data, "amount": "3,000,000"}).status_code, 302)       # exactly the debt
        said, r = ask_then_confirm(self.client, url, {**data, "amount": "1,000,000"})
        self.assertTrue(any("بدهی نداریم" in x for x in said), said)
        self.assertEqual(parties.account(acc).balance, -M)

    def test_central_debt_never_in_a_managers_window_or_log(self):
        finance.set_opening(req(self.owner), source=self.src, amount=900 * M, start_date=D, note="آزمون")
        self.login(self.mgr["fatemi"])
        for k in range(2):
            r = self.client.post(f"/branch/fatemi/cards/{self.src.pk}/save/", {
                "action": "supplier", "date": DI, "day": DI, "note": "", "target": "central", "client_token": f"s-{k}",
                "counterparty": str(self.crockery.counterparty_id), "amount": format_amount(CROCKERY_INVOICE + M)})
            body = r.content.decode()
            self.assertFalse(any("ظروف" in x for x in window(r)), window(r))
            self.assertNotIn(format_amount(CROCKERY_INVOICE) + " ریال", body)
        for log in AuditLog.objects.filter(action=prewarn.ACCEPTED):
            self.assertNotIn(format_amount(CROCKERY_INVOICE), str(log.after) + log.summary)

    def test_the_history_other_roles_read_holds_no_figure_and_a_later_edit_is_noted_again(self):
        """finance review: the edit history of a record is read by other roles, so its line has no figure."""
        finance.set_opening(req(self.owner), source=self.src, amount=M, start_date=D, note="آزمون")
        e = self.expense(self.loc, self.src, M, "خرید")
        self.login(self.mgr["fatemi"])
        url = f"/branch/fatemi/expenses/{e.pk}/edit/"
        data = {"expense_date": DI, "expense_time": "10:00", "description": "خرید", "payment_source": self.src.pk, "source_note": ""}
        for amount in ("9,000,000", "99,000,000"):
            ask_then_confirm(self.client, url, {**data, "amount": amount})
        rows = AuditLog.objects.filter(action=prewarn.ACCEPTED, object_type="Expense", object_id=str(e.pk))
        self.assertEqual(rows.count(), 2)
        for r in rows:
            self.assertNotRegex(r.summary, FA)
            self.assertRegex(" ".join(r.after["warnings"]), FA)                      # the owner's page keeps the figures

    def test_owner_opening_far_from_the_one_before(self):
        finance.set_opening(req(self.owner), source=self.src, amount=10 * M, start_date=D, note="آزمون")
        self.login(self.owner)
        url = f"/owner/sources/s/{self.src.pk}/opening/"
        data = {"amount": "79,999,999", "start_date": DI, "note": "آزمون"}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        said, r = ask_then_confirm(self.client, url, {**data, "amount": "9,000,000"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(finance.current_opening(self.src).amount, 9 * M)

    def test_central_opening_other_side(self):
        central.set_opening(req(self.owner), location=self.loc, direction="branch_owes", amount=5 * M, start_date=D, note="آ")
        self.login(self.owner)
        said, r = ask_then_confirm(self.client, "/owner/central/fatemi/opening/", {
            "direction": "central_owes", "amount": "5,000,000", "start_date": DI, "note": "آزمون"})
        self.assertEqual(said, ["طرف بدهکار با شروع قبلی فرق دارد؛ درست انتخاب شده؟"])
        self.assertEqual(central.balance(self.loc).balance, -5 * M)

    def test_pencil_far_from_the_figure_before(self):
        e = self.expense(self.loc, self.src, M, "خرید")
        old = Expense.objects.get(pk=e.pk)
        for amount, n in ((8 * M - 1, 0), (8 * M, 1), (M // 8, 1), (M // 8 + 1, 0)):
            e.amount = amount
            self.assertEqual(len(prechecks.record_edit(old, e, ["amount", "description"], {"amount": amount})), n, amount)

    def test_salary_limit_and_hidden_first_salary(self):
        from apps.personnel.models import Employee
        mk = lambda n, s: Employee(location=self.loc, first_name="آزمون", last_name=n, monthly_salary=s)      # noqa: E731
        t = LIMITS["salary_times"]
        self.assertEqual(prechecks.salary(self.owner, mk("یک", 100 * M * t - 1), 100 * M), [])
        self.assertEqual(len(prechecks.salary(self.owner, mk("یک", 100 * M * t), 100 * M)), 1)
        self.assertEqual(prechecks.salary(self.owner, mk("یک", 100 * M), 100 * M), [])

    def test_every_old_day_warns_and_a_plain_record_does_not(self):
        LIMITS["old_days"] = 30
        today = timezone.localdate()
        self.login(self.mgr["fatemi"])
        data = {"expense_time": "10:00", "amount": "10,000", "description": "آزمون", "payment_source": self.src.pk}
        r = self.client.post("/branch/fatemi/expenses/new/", {**data, "expense_date": jalali.format_input(today)})
        self.assertEqual((r.status_code, window(r)), (302, []))
        old = jalali.format_input(today - timedelta(days=31))
        said = window(self.client.post("/branch/fatemi/expenses/new/", {**data, "expense_date": old}))
        self.assertEqual(len(said), 1)
        self.assertIn("روز پیش", said[0])


@override_settings(PREWARN_ENABLED=True)
class LoansAndContest(Base):
    def test_loan_twice_and_far(self):
        from apps.loans.models import GoodsLoan
        a, b, today = self.locs["fatemi"], self.locs["shahin"], timezone.localdate()
        for k in range(5):
            GoodsLoan.objects.create(lender=a, borrower=b, loan_date=today - timedelta(days=k + 1), goods="برنج",
                                     quantity=Decimal(2), unit="کیسه", created_by=self.owner)
        self.login(self.mgr["fatemi"])
        url = "/loans/fatemi/new/"
        data = {"borrower": "shahin", "loan_date": jalali.format_input(today), "goods": "برنج", "unit": "کیسه", "note": ""}
        r = self.client.post(url, {**data, "quantity": "15.999"})
        self.assertEqual((r.status_code, window(r)), (302, []), r.content.decode()[:300])
        said, r = ask_then_confirm(self.client, url, {**data, "quantity": "16"})
        self.assertIn("خیلی بیشتر از همیشه", said[0])
        said = window(self.client.post(url, {**data, "quantity": "15.999"}))
        self.assertTrue(any("همین قرض" in x for x in said), said)
