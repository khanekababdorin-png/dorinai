"""T-029a: (1) a day auto-created by a direct POS payment is «ناقص»; (2) a double submit of the direct-payment form
records ONE payment; (3) re-saving a cash report never moves a «پوز» row between the branch and the central account
when an account was deactivated. Invented amounts only."""
from apps.branch import cash
from apps.branch import services as branch_services
from apps.branch.models import CashClosing, CashFieldDef
from apps.central import services as central
from apps.central.models import CentralPayment
from apps.core import jalali
from apps.parties.models import PartyAccount
from apps.parties.tests_t013_flow import BRANCHES, D, req
from apps.parties.tests_t014a import T014aBase

DI = jalali.format_input(D)


def manual_zero(loc):
    return {f.code: 0 for f in branch_services.closing_fields(loc) if f.kind == CashFieldDef.Kind.MANUAL}


class AutoCreatedDayTests(T014aBase):
    def test_pos_payment_day_is_incomplete_until_the_report_is_saved(self):
        for code in BRANCHES:
            loc = self.locs[code]
            pa = self.ghasemi_pos(loc)
            central.pay_direct(req(self.mgr[code]), location=loc, day=D, method="pos", amount=1_000_000,
                               person=pa, shift="2")
            c = CashClosing.objects.get(location=loc, business_date=D, shift=2)
            self.assertTrue(c.auto_created)
            s = branch_services.day_summary(loc, D)
            self.assertFalse(s.sales_complete)
            self.assertEqual(s.missing_shift_labels, ["شیفت اول", "شیفت دوم"])
            self.assertFalse(cash.day_total(loc, D).complete)
            self.assertFalse(branch_services.sales_rows([c])[0]["complete"])
            self.login(self.mgr[code])
            # T-071 note: the dashboard lists the month of the shown day; open day D itself (was: today, which broke
            # from 1405/10/01 on because D is in the previous month — date-dependent test, not a code change)
            page = self.client.get(f"/branch/{code}/?date={DI}").content.decode()
            self.assertIn("ناقص", page)
            # a second POS payment on the same report keeps it «ناقص»
            central.pay_direct(req(self.mgr[code]), location=loc, day=D, method="pos", amount=500_000,
                               person=pa, shift="2")
            c.refresh_from_db()
            self.assertTrue(c.auto_created)
            # the report itself saved (same rows) -> a real report
            branch_services.save_closing(req(self.mgr[code]), location=loc, closing=c, business_date=D, shift=2,
                                         manual_values=manual_zero(loc), new_receivables=[], payments=[], note="",
                                         person_lines=cash._keep_lines(c))
            c.refresh_from_db()
            self.assertFalse(c.auto_created)

    def test_a_real_report_stays_real_after_a_pos_payment(self):
        loc = self.locs["shahin"]
        pa = self.ghasemi_pos(loc)
        full = self.save_closing(loc, pa)
        central.pay_direct(req(self.mgr["shahin"]), location=loc, day=D, method="pos", amount=1_000_000, person=pa)
        full.refresh_from_db()
        self.assertFalse(full.auto_created)
        self.assertTrue(branch_services.day_summary(loc, D).sales_complete)


class DoubleSubmitTests(T014aBase):
    def test_same_token_records_one_payment(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            pa = self.ghasemi_pos(loc)
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/central/").content.decode()
            self.assertIn('name="client_token"', page)
            for data in ({"method": "card", "source": src.pk, "amount": "3,000,000", "client_token": f"c-{code}"},
                         {"method": "pos", "person": pa.pk, "shift": "2", "amount": "2,000,000",
                          "client_token": f"p-{code}"}):
                for _ in range(2):
                    r = self.client.post(f"/branch/{code}/central/payments/direct/", dict(data, date=DI))
                    self.assertEqual(r.status_code, 302)
            live = CentralPayment.objects.filter(location=loc, is_void=False)
            self.assertEqual(sorted(p.amount for p in live), [2_000_000, 3_000_000])
            self.assertEqual(self.branch_debt(loc), -5_000_000)                   # counted once
            # a new token is a new payment
            r = self.client.post(f"/branch/{code}/central/payments/direct/", {
                "method": "card", "source": src.pk, "amount": "1,000,000", "date": DI, "client_token": f"c2-{code}"})
            self.assertEqual(CentralPayment.objects.filter(location=loc, is_void=False).count(), 3)


class KeepAccountTests(T014aBase):
    def test_deactivated_central_account_row_never_moves(self):
        for code in BRANCHES:
            loc = self.locs[code]
            c = self.post_closing(code, [(self.pos(self.arsh, code), 10_000_000, "central")])
            central_acc = self.acc(self.arsh)
            PartyAccount.objects.filter(pk=central_acc.pk).update(is_active=False)
            # re-save through a direct POS payment of another supplier (rows of the report are rewritten)
            central.pay_direct(req(self.mgr[code]), location=loc, day=D, method="pos", amount=1_000_000,
                               person=self.ghasemi_pos(loc), shift="1")
            rows = {(l.person.counterparty_id, l.account_id) for l in branch_services.current_person_lines(
                CashClosing.objects.get(pk=c.pk))}
            self.assertIn((self.arsh.pk, central_acc.pk), rows)
            # re-save through the grid's unchanged rows and through a form row without a choice («»)
            c = CashClosing.objects.get(pk=c.pk)
            for lines in (cash._keep_lines(c),
                          [branch_services.PersonLine(l.person_id, l.amount, "" if l.person.counterparty_id == self.arsh.pk
                                                      else cash._target_of(l))
                           for l in branch_services.current_person_lines(c)]):
                branch_services.save_closing(req(self.owner), location=loc, closing=c, business_date=D, shift=3,
                                             manual_values=manual_zero(loc), new_receivables=[], payments=[],
                                             note="", person_lines=lines)
                arsh = [l for l in branch_services.current_person_lines(c) if l.person.counterparty_id == self.arsh.pk]
                self.assertEqual([(l.amount, l.account_id) for l in arsh], [(10_000_000, central_acc.pk)])
            PartyAccount.objects.filter(pk=central_acc.pk).update(is_active=True)
