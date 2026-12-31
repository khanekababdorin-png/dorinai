"""T-016a (owner 1405/09/22, D-034 extended): NO money-out entry is blocked by the source's balance — partner exit,
«خروج مرکزی», supplier payment (branch or central account, bank form or supplier tab). Saved + the same warning
as expenses. All three branches; invented amounts only."""
from django.contrib.messages import get_messages
from django.test import override_settings

from apps.branch.models import PaymentSource
from apps.core import jalali
from apps.core.testing import ask_then_confirm
from apps.finance import prechecks, services as finance
from apps.finance.models import SourceExit
from apps.parties.models import CounterpartyEntry
from .tests_t013_flow import BRANCHES, D, req
from .tests_t014a import T014aBase

M = 1_000_000


class NoBlockTests(T014aBase):
    def out(self, url, data):
        """T-107d: the warning comes before saving (core.prewarn), once; then the same record is saved."""
        said, r = ask_then_confirm(self.client, url, data)
        self.assertTrue(any("موجودی منفی می‌شود" in x for x in said), said)
        self.assertFalse(any("هشدار" in str(x) for x in get_messages(r.wsgi_request)))
        return r

    @override_settings(PREWARN_ENABLED=True)
    def test_every_money_out_above_balance_is_saved_with_warning(self):
        ds = jalali.format_input(D)
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            finance.set_opening(req(self.owner), source=src, amount=1 * M, start_date=D, note="شمارش")
            self.login(self.mgr[code])
            # partner exit
            title = finance.exit_titles(loc, source=src)[0][0]
            r = self.out(f"/branch/{code}/sources/{src.pk}/exit/", {
                "exit_date": ds, "title": title, "amount": "5,000,000", "note": ""})
            self.assertEqual(r.status_code, 302)
            self.assertTrue(SourceExit.objects.filter(source=src, amount=5 * M).exists())
            self.client.get(f"/branch/{code}/")                                   # clear messages
            # supplier payment from the bank form, branch account and central account
            url = f"/branch/{code}/sources/{src.pk}/supplier-payment/?date={ds}"
            for target, token in (("branch", f"b-{code}"), ("central", f"c-{code}")):
                r = self.out(url, {"counterparty": str(self.arsh.pk), "target": target, "amount": "7,000,000",
                                           "day": ds, "note": "", "client_token": token})
                self.assertEqual(r.status_code, 302)
                self.client.get(f"/branch/{code}/")
            # supplier payment from the «طرف‌حساب‌ها» tab (manual payment entry)
            acc = self.acc(self.tavakoli, code)
            r = self.out(f"/branch/{code}/suppliers/{acc.pk}/entry/", {
                "kind": "payment", "entry_date": ds, "amount": "2,000,000", "description": "", "external_ref": "",
                "payment_source": src.pk})
            self.assertEqual(r.status_code, 302)
            self.assertTrue(CounterpartyEntry.objects.filter(account=acc, amount=2 * M).exists())
            self.assertEqual(finance.computed_balance(src, D), (1 - 5 - 7 - 7 - 2) * M)

    def test_fatemi_central_exit_above_balance_saved(self):
        loc = self.locs["fatemi"]
        src = PaymentSource.objects.filter(location=loc, is_active=True, exit_titles__contains="C").first()
        finance.set_opening(req(self.owner), source=src, amount=1 * M, start_date=D, note="شمارش")
        ex = finance.save_exit(req(self.mgr["fatemi"]), location=loc, source=src, day=D, title="C", amount=3 * M)
        self.assertEqual(finance.computed_balance(src, D), -2 * M)
        self.assertIsNotNone(prechecks.balance(src, D, 3 * M, "خروج"))
        self.assertEqual(self.branch_debt(loc), -3 * M)              # still counted for central (T-010a)
        self.assertFalse(ex.is_void)

    def test_no_warning_without_opening_or_within_balance(self):
        loc = self.locs["shahrara"]
        src, _ = self.bank_source(loc)
        self.assertIsNone(prechecks.balance(src, D, 1 * M, "خروج"))      # no opening: balance unknown
        finance.set_opening(req(self.owner), source=src, amount=10 * M, start_date=D, note="شمارش")
        finance.save_exit(req(self.mgr["shahrara"]), location=loc, source=src, day=D,
                          title=finance.exit_titles(loc, source=src)[0][0], amount=1 * M)
        self.assertIsNone(prechecks.balance(src, D, 1 * M, "خروج"))
