"""T-057 (owner, D-067): cards «پرداخت به تأمین‌کننده» — FIRST «مرکزی» / «شعبه», then the person. Only «مرکزی» lowers the
branch's debt to central; «شعبه» lowers only the branch's own account with that person. The side is never swapped
(the old fallback of resolve_account). All three branches. Invented amounts only."""
from apps.core import jalali
from apps.finance import services as finance
from apps.parties import services as parties
from apps.parties.models import Barat, CounterpartyEntry
from .tests_t013_flow import BRANCHES, D, req
from .tests_t014a import T014aBase

M = 1_000_000


class CardSupplierPaymentTests(T014aBase):
    def post(self, code, src, **data):
        base = {"action": "supplier", "date": jalali.format_input(D), "day": jalali.format_input(D), "note": "",
                "amount": "3,000,000"}
        return self.client.post(f"/branch/{code}/cards/{src.pk}/save/", {**base, **data})

    def test_card_form_label_and_side_first(self):
        for code in BRANCHES:
            src, _ = self.bank_source(self.locs[code])
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={jalali.format_input(D)}").content.decode()
            self.assertIn("+ پرداخت به تأمین‌کننده", page)
            self.assertNotIn("+ پرداخت به مرکزی", page)
            self.assertLess(page.index('name="target"'), page.index('name="counterparty"'))     # side first
            self.assertIn(f'value="{self.arsh.pk}" data-acc="branch central"', page)
            self.assertIn(f'value="{self.tavakoli.pk}" data-acc="branch"', page)
            self.assertIn(f'value="{self.crockery.counterparty_id}" data-acc="central"', page)

    def test_branch_side_lowers_only_that_account_central_side_lowers_central_debt(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            finance.set_opening(req(self.owner), source=src, amount=100 * M, start_date=D, note="شمارش")
            arsh_central = parties.account(self.acc(self.arsh)).balance
            self.login(self.mgr[code])
            # «شعبه» → آرش (e.g. «آرش شهرارا»): only the branch's account with him; central debt unchanged
            self.assertEqual(self.post(code, src, target="branch", counterparty=str(self.arsh.pk),
                                       client_token=f"b-{code}").status_code, 302)
            self.assertEqual(parties.account(self.acc(self.arsh, code)).balance, -3 * M)
            self.assertEqual(self.branch_debt(loc), 0)
            self.assertEqual(parties.account(self.acc(self.arsh)).balance, arsh_central)
            # «مرکزی» → آرش: the branch's debt to central goes down (and central's to Arsh)
            self.assertEqual(self.post(code, src, target="central", counterparty=str(self.arsh.pk), amount="5,000,000",
                                       client_token=f"c-{code}").status_code, 302)
            self.assertEqual(self.branch_debt(loc), -5 * M)
            self.assertEqual(parties.account(self.acc(self.arsh)).balance, arsh_central - 5 * M)
            self.assertEqual(finance.computed_balance(src, D), 92 * M)          # the card −3M −5M, once each

    def test_wrong_side_is_refused_never_swapped(self):
        """The fixed wrong mapping: before T-057 «شعبه» + a central-only supplier silently went to central."""
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            self.login(self.mgr[code])
            crockery = self.crockery.counterparty
            before = parties.account(self.crockery).balance
            r = self.post(code, src, target="branch", counterparty=str(crockery.pk), client_token=f"x-{code}")
            self.assertEqual(r.status_code, 200)                     # the form opens again with the reason
            self.assertEqual((self.branch_debt(loc), parties.account(self.crockery).balance), (0, before))
            self.assertFalse(Barat.objects.filter(client_token=f"x-{code}").exists())
            r = self.post(code, src, target="central", counterparty=str(self.tavakoli.pk), client_token=f"y-{code}")
            self.assertEqual(r.status_code, 200)
            self.assertFalse(CounterpartyEntry.objects.filter(client_token=f"y-{code}").exists())
            r = self.post(code, src, target="", counterparty=str(self.tavakoli.pk), client_token=f"z-{code}")
            self.assertEqual(r.status_code, 200)                     # no side chosen
            self.assertFalse(CounterpartyEntry.objects.filter(client_token=f"z-{code}").exists())
            # the service itself is strict too
            with self.assertRaises(parties.BusinessError):
                parties.pay_supplier(req(self.mgr[code]), location=loc, source=src, counterparty=crockery,
                                     target="branch", day=D, amount=M, client_token=f"s-{code}")
            with self.assertRaises(parties.BusinessError):
                parties.pay_supplier(req(self.mgr[code]), location=loc, source=src, counterparty=crockery,
                                     target="", day=D, amount=M, client_token=f"t-{code}")
