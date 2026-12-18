"""T-014a (owner 1405/09/23, D-033): one supplier, separate accounts (per branch and/or central); per-row choice
«بابت حساب شعبه / بابت حساب مرکزی»; every supplier payment is a branch expense, once. Invented amounts only."""
from apps.branch import services as branch_services
from apps.branch.models import CashClosing, CashFieldDef, PersonAccount
from apps.core import jalali
from apps.finance import services as finance
from apps.parties import services as parties
from apps.parties.models import Barat, Counterparty, PartyAccount
from .tests_t013_flow import BRANCHES, D, Base, req

A = 40_000_000


class T014aBase(Base):
    def setUp(self):
        super().setUp()
        o = req(self.owner)
        self.arsh = Counterparty.objects.get(name="آقای آرش")
        self.tavakoli = Counterparty.objects.get(name="آقای توکلی")
        for cp in (self.arsh, self.tavakoli):
            for acc in PartyAccount.objects.filter(counterparty=cp, is_active=True):
                parties.set_opening(o, acc=acc, direction="settled", amount=0, start_date=D, note="آزمون")

    def acc(self, cp, code=None):
        return PartyAccount.objects.get(counterparty=cp, location=self.locs[code] if code else None)

    def pos(self, cp, code):
        return PersonAccount.objects.get(location=self.locs[code], counterparty=cp)

    def closing_data(self, code, rows):
        """Full-day closing form data; rows = [(person, amount, target)]; every other amount 0."""
        data = {"business_date": jalali.format_input(D), "shift": "3", "note": ""}
        for f in CashFieldDef.objects.filter(location=self.locs[code], is_active=True, kind=CashFieldDef.Kind.MANUAL):
            data[f"f_{f.code}"] = "0"
        data["f_total_receipts"] = str(sum(a for _, a, _ in rows))
        data["pl_person"] = [str(p.pk) for p, _, _ in rows]
        data["pl_amount"] = [str(a) for _, a, _ in rows]
        data["pl_target"] = [t for _, _, t in rows]
        return data

    def post_closing(self, code, rows):
        self.login(self.mgr[code])
        r = self.client.post(f"/branch/{code}/closings/new/?shift=3", self.closing_data(code, rows))
        self.assertEqual(r.status_code, 302, r.content.decode()[:600])
        return CashClosing.objects.get(location=self.locs[code], business_date=D, shift=3)


class AccountsStructureTests(T014aBase):
    def test_migration_accounts_and_one_pos_per_supplier(self):
        for code in BRANCHES:
            self.assertTrue(self.acc(self.arsh, code).is_active)
            self.assertTrue(self.acc(self.tavakoli, code).is_active)
        self.assertTrue(self.acc(self.arsh).is_active)                      # Arsh: 4 accounts
        self.assertFalse(self.acc(self.tavakoli).is_active)                 # Tavakoli: central had no history
        for code in BRANCHES:
            persons = PersonAccount.objects.filter(location=self.locs[code])
            self.assertEqual(persons.count(), persons.values("counterparty").distinct().count())   # once per supplier
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/closings/new/?shift=1").content.decode()
            self.assertEqual(page.count('data-both="1"'), 1)               # only Arsh has the choice
            self.assertIn(f'value="{self.pos(self.arsh, code).pk}" data-both="1"', page)
            self.assertIn("پوز آقای توکلی", page)
            self.assertIn("بابت حساب مرکزی", page)

    def test_supplier_without_account_for_the_branch_does_not_appear(self):
        parties.create_counterparty(req(self.owner), name="نان فقط فاطمی", scope="branch", location=self.locs["fatemi"])
        for code in BRANCHES:
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/closings/new/?shift=1").content.decode()
            self.assertEqual("نان فقط فاطمی" in page, code == "fatemi")


class ClosingChoiceTests(T014aBase):
    def test_arsh_both_choices_ghasemi_central_tavakoli_branch_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            others = [c for c in BRANCHES if c != code]
            before = {c: parties.account(self.acc(self.arsh, c)).balance for c in BRANCHES}
            arsh_central, ghasemi = parties.account(self.acc(self.arsh)).balance, parties.account(self.gc).balance
            debts = {o: self.branch_debt(self.locs[o]) for o in others}
            c = self.post_closing(code, [(self.pos(self.arsh, code), A, "branch"),
                                         (self.pos(self.arsh, code), 10_000_000, "central"),
                                         (self.pos(self.ghasemi, code), 5_000_000, "branch"),
                                         (self.pos(self.tavakoli, code), 3_000_000, "central")])
            # Arsh «بابت حساب شعبه»: only this branch's Arsh account
            self.assertEqual(parties.account(self.acc(self.arsh, code)).balance, before[code] - A)
            for o in others:
                self.assertEqual(parties.account(self.acc(self.arsh, o)).balance, before[o])
            # Arsh «بابت حساب مرکزی» + Ghasemi (central only; the choice is ignored): barats, both central debts
            self.assertEqual(parties.account(self.acc(self.arsh)).balance, arsh_central - 10_000_000)
            self.assertEqual(parties.account(self.gc).balance, ghasemi - 5_000_000)
            self.assertEqual(sorted((b.account.counterparty.name, b.amount)
                                    for b in Barat.objects.filter(closing=c, is_void=False)),
                             [("آقای آرش", 10_000_000), ("آقای قاسمی", 5_000_000)])
            self.assertEqual(self.branch_debt(loc), -15_000_000)
            # Tavakoli: branch account only (the choice is ignored)
            self.assertEqual(parties.account(self.acc(self.tavakoli, code)).balance, -3_000_000)
            # T-024 (D-039): rows on own-branch accounts are expenses; central rows (10M + 5M) are not
            s = branch_services.day_summary(loc, D)
            self.assertEqual((s.expenses, s.supplier_pos), (43_000_000, 43_000_000))
            # the edit form keeps each row's choice
            page = self.client.get(f"/branch/{code}/closings/{c.pk}/edit/").content.decode()
            self.assertIn('<option value="central" selected>', page)
            for o in others:
                self.assertEqual(self.branch_debt(self.locs[o]), debts[o])     # other branches unaffected

    def test_moving_a_row_from_central_to_branch_voids_its_barat(self):
        code, loc = "shahrara", self.locs["shahrara"]
        c = self.post_closing(code, [(self.pos(self.arsh, code), A, "central")])
        self.assertEqual(self.branch_debt(loc), -A)
        data = self.closing_data(code, [(self.pos(self.arsh, code), A, "branch")])
        self.assertEqual(self.client.post(f"/branch/{code}/closings/{c.pk}/edit/", data).status_code, 302)
        self.assertEqual(self.branch_debt(loc), 0)
        self.assertFalse(Barat.objects.filter(closing=c, is_void=False).exists())
        self.assertEqual(parties.account(self.acc(self.arsh, code)).balance, -A)
        self.assertEqual(parties.account(self.acc(self.arsh)).balance, 0)
        self.assertEqual(branch_services.day_summary(loc, D).expenses, A)


class BankFormTests(T014aBase):
    def test_arsh_both_choices_from_the_source_card_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            finance.set_opening(req(self.owner), source=src, amount=100_000_000, start_date=D, note="شمارش")
            arsh_central = parties.account(self.acc(self.arsh)).balance
            self.login(self.mgr[code])
            url = f"/branch/{code}/sources/{src.pk}/supplier-payment/?date={jalali.format_input(D)}"
            page = self.client.get(f"/branch/{code}/sources/?date={jalali.format_input(D)}").content.decode()
            self.assertIn(f'value="{self.arsh.pk}" data-acc="branch central"', page)     # T-057: data-acc
            base = {"counterparty": str(self.arsh.pk), "day": jalali.format_input(D), "note": ""}
            self.assertEqual(self.client.post(url, {**base, "amount": "20,000,000", "target": "branch",
                                                    "client_token": f"b-{code}"}).status_code, 302)
            self.assertEqual(parties.account(self.acc(self.arsh, code)).balance, -20_000_000)
            self.assertEqual((self.branch_debt(loc), parties.account(self.acc(self.arsh)).balance), (0, arsh_central))
            self.assertEqual(self.client.post(url, {**base, "amount": "30,000,000", "target": "central",
                                                    "client_token": f"c-{code}"}).status_code, 302)
            self.assertEqual(parties.account(self.acc(self.arsh)).balance, arsh_central - 30_000_000)
            self.assertEqual(self.branch_debt(loc), -30_000_000)
            self.assertEqual(finance.computed_balance(src, D), 50_000_000)       # source −20M −30M, once each
            s = branch_services.day_summary(loc, D)
            self.assertEqual((s.expenses, s.supplier_bank), (50_000_000, 20_000_000))
            # Tavakoli: branch only. (Superseded 1405/09/27, T-057 / D-067: the «مرکزی» choice is no longer ignored —
            # it is refused, nothing saved; «شعبه» records it on the branch account.)
            self.client.post(url, {**base, "counterparty": str(self.tavakoli.pk), "amount": "1,000,000",
                                   "target": "central", "client_token": f"t-{code}"})
            self.assertEqual(parties.account(self.acc(self.tavakoli, code)).balance, 0)
            self.client.post(url, {**base, "counterparty": str(self.tavakoli.pk), "amount": "1,000,000",
                                   "target": "branch", "client_token": f"t2-{code}"})
            self.assertEqual(parties.account(self.acc(self.tavakoli, code)).balance, -1_000_000)
            self.assertEqual(self.branch_debt(loc), -30_000_000)
