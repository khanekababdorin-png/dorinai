"""T-016 (owner 1405/09/22): cleanup items 1, 2, 4, 5 of docs/reviews/T-015-code-cleanup-report.md + D-034 (expense
above the source balance = warning only). Invented amounts only, temporary test database."""
import datetime

from django.contrib.messages import get_messages
from django.test import override_settings

from apps.branch import services as branch_services
from apps.branch.models import Expense, PaymentSource
from apps.central import services as central
from apps.core import jalali
from apps.core.testing import ask_then_confirm
from apps.finance import services as finance
from apps.parties import services as parties
from apps.parties.models import CounterpartyEntry
from .tests_t013_flow import BRANCHES, D, req
from .tests_t014a import T014aBase

M = 1_000_000


class DoubleSubmitTests(T014aBase):
    def test_branch_account_payment_submitted_twice_is_recorded_once(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            finance.set_opening(req(self.owner), source=src, amount=100 * M, start_date=D, note="شمارش")
            self.login(self.mgr[code])
            url = f"/branch/{code}/sources/{src.pk}/supplier-payment/?date={jalali.format_input(D)}"
            post = {"counterparty": str(self.tavakoli.pk), "target": "branch", "amount": "5,000,000",
                    "day": jalali.format_input(D), "note": "", "client_token": f"same-{code}"}
            self.assertEqual(self.client.post(url, post).status_code, 302)
            self.assertEqual(self.client.post(url, post).status_code, 302)          # double submit
            acc = self.acc(self.tavakoli, code)
            self.assertEqual(CounterpartyEntry.objects.filter(account=acc, kind="payment").count(), 1)
            self.assertEqual(parties.account(acc).balance, -5 * M)
            self.assertEqual(finance.computed_balance(src, D), 95 * M)
            self.assertEqual(self.client.post(f"/branch/{code}/sources/{src.pk}/central-supplier/", post).status_code,
                             404)                                                     # old T-014 URL removed


class EveryPaymentCountedOnceTests(T014aBase):
    """Control test (cleanup item 2): every payment/expense kind on one day of each branch, and what the branch
    expense total (branch.services.day_summary, shown on branch and owner pages) must contain."""

    def test_each_kind_once_every_branch(self):
        for code in BRANCHES:
            loc, m = self.locs[code], req(self.mgr[code])
            src, _ = self.bank_source(loc)
            finance.set_opening(req(self.owner), source=src, amount=200 * M, start_date=D, note="شمارش")

            def expense(amount, text):
                return Expense.objects.create(location=loc, expense_date=D, expense_time=datetime.time(9),
                                              amount=amount, description=text, payment_source=src,
                                              created_by=self.mgr[code])
            expense(1 * M, "خرید نان")                                                    # a. COUNTED
            e2 = expense(2 * M, "واریز به مرکزی")                                          # b. plain central payment
            central.save_payments(m, location=loc, day=D, lines=[central.PaymentLine(f"e:{e2.pk}", 2 * M)])  # NOT
            self.post_closing(code, [(self.pos(self.arsh, code), 3 * M, "branch"),         # c. COUNTED
                                     (self.pos(self.ghasemi, code), 4 * M, "central")])     # d. NOT (T-024: auto barat only)
            parties.pay_supplier(m, location=loc, source=src, counterparty=self.tavakoli, target="branch",
                                 day=D, amount=5 * M, client_token=f"e-{code}")             # e. COUNTED
            parties.pay_supplier(m, location=loc, source=src, counterparty=self.crockery.counterparty,
                                 target="central", day=D, amount=6 * M, client_token=f"f-{code}")             # f. COUNTED (expense+barat)
            e3 = expense(7 * M, "برات دستی")                                               # g. COUNTED once
            parties.create_barat(m, location=loc, day=D, source_key=f"e:{e3.pk}", amount=7 * M,
                                 client_token=f"g-{code}", account=self.crockery)
            finance.save_exit(m, location=loc, source=src, day=D, title=finance.exit_titles(loc, source=src)[0][0],
                              amount=8 * M)                                                 # h. partner exit: NOT
            parties.save_entry(m, acc=self.acc(self.tavakoli, code), kind="payment", entry_date=D, amount=9 * M,
                               payment_source=src)                                          # j. COUNTED
            if code == "fatemi":                                                            # i. «خروج مرکزی»: NOT
                csrc = PaymentSource.objects.filter(location=loc, is_active=True, exit_titles__contains="C").first()
                finance.set_opening(req(self.owner), source=csrc, amount=50 * M, start_date=D, note="شمارش")
                finance.save_exit(m, location=loc, source=csrc, day=D, title="C", amount=10 * M)
            s = branch_services.day_summary(loc, D)
            self.assertEqual(s.central_settlement, 2 * M, code)
            self.assertEqual(s.supplier_pos, 3 * M, code)
            self.assertEqual(s.supplier_bank, 14 * M, code)
            self.assertEqual(s.expenses, (1 + 3 + 5 + 6 + 7 + 9) * M, code)
            self.login(self.owner)
            from apps.core.money import format_amount
            self.assertContains(self.client.get(f"/owner/?date={jalali.format_input(D)}"), format_amount(31 * M))


@override_settings(PREWARN_ENABLED=True)            # T-107d: said BEFORE saving, in the one window
class ExpenseWarningTests(T014aBase):
    def test_expense_above_balance_is_saved_with_a_warning_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            finance.set_opening(req(self.owner), source=src, amount=1 * M, start_date=D, note="شمارش")
            self.login(self.mgr[code])
            msgs, r = ask_then_confirm(self.client, f"/branch/{code}/expenses/new/", {
                "expense_date": jalali.format_input(D), "expense_time": "10:00", "amount": "3,000,000",
                "description": "خرید بزرگ", "payment_source": src.pk})
            self.assertEqual(r.status_code, 302)                                         # never blocked
            self.assertTrue(Expense.objects.filter(location=loc, amount=3 * M, is_void=False).exists())
            self.assertTrue(any("موجودی منفی می‌شود" in x and src.name in x for x in msgs), msgs)
            after = [str(x) for x in get_messages(r.wsgi_request)]
            self.assertFalse(any("هشدار" in x for x in after), after)                    # never two warnings for one thing
            self.assertEqual(finance.computed_balance(src, D), -2 * M)
            self.client.get(f"/branch/{code}/")                                          # shows (clears) messages
            r = self.client.post(f"/branch/{code}/expenses/new/", {                    # within balance: no warning
                "expense_date": jalali.format_input(D), "expense_time": "10:00", "amount": "1",
                "description": "x", "payment_source": PaymentSource.objects.filter(
                    location=loc, is_active=True).exclude(pk=src.pk).first().pk})
            self.assertFalse(any("هشدار" in str(x) for x in get_messages(r.wsgi_request)))


class SharedHelpersTests(T014aBase):
    def test_month_start_same_as_before(self):
        for d in (datetime.date(2026, 12, 13), datetime.date(2026, 3, 20), datetime.date(2026, 3, 21),
                  datetime.date(2027, 3, 20)):
            jy, jm, _ = jalali.gregorian_to_jalali(d.year, d.month, d.day)
            self.assertEqual(jalali.month_start(d), datetime.date(*jalali.jalali_to_gregorian(jy, jm, 1)))
