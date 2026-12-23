"""T-055 (owner, BACKLOG): the cash-report check «a person's row may not fall below what was paid to central from it»
sums ONLY the person's rows «بابت حساب مرکزی» (a row on the branch's own supplier account is not a source).
Central manager sees each branch's debt to central (read only). Invented amounts only."""
from apps.central import services as central
from apps.central.models import CentralPayment
from apps.parties.tests_t013_flow import BRANCHES, D, req
from apps.parties.tests_t014a import T014aBase


class CentralRowsOnlyTests(T014aBase):
    def test_branch_row_does_not_cover_a_central_payment(self):
        code, loc = "shahrara", self.locs["shahrara"]
        pa = self.pos(self.arsh, code)
        c = self.post_closing(code, [(pa, 5_000_000, "central"), (pa, 10_000_000, "branch")])
        # an OLDER manual payment from this «پوز» row (before barats took the whole row; today only old data has one)
        from apps.branch import services as branch_services
        CentralPayment.objects.create(location=loc, paid_on=D, amount=4_000_000, closing=c, person=pa,
                                      source_kind=CentralPayment.SourceKind.PERSON_POS, created_by=self.owner)
        branch_services.refresh_day(req(self.owner), loc, D)        # the automatic settlement takes the rest
        used = sum(p.amount for p in CentralPayment.objects.filter(closing=c, person=pa, is_void=False)
                   .exclude(barat__origin="closing"))
        self.assertEqual(used, 4_000_000)
        # central row below what was paid to central, a big branch row beside it -> refused (before: allowed)
        data = self.closing_data(code, [(pa, used - 1_000_000, "central"), (pa, 50_000_000, "branch")])
        r = self.client.post(f"/branch/{code}/closings/{c.pk}/edit/", data)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "نمی‌توان کمتر از این عدد کرد")
        # the central row at least the paid amount -> saved
        data = self.closing_data(code, [(pa, used, "central"), (pa, 50_000_000, "branch")])
        self.assertEqual(self.client.post(f"/branch/{code}/closings/{c.pk}/edit/", data).status_code, 302)


class CentralManagerSeesDebtTests(T014aBase):
    def test_debt_on_each_branch_tab_read_only(self):
        self.login(self.cm)
        for code in BRANCHES:
            page = self.client.get(f"/central-office/{code}/").content.decode()
            self.assertIn("با مرکزی (امروز)", page, code)   # T-076 (D-096): «حساب کل شعبه X با مرکزی», signed
            self.assertNotIn("ثبت حواله‌ی مرکزی", page)                 # owner-only actions not shown
            # the branch's own central page stays closed to the central manager
            self.assertEqual(self.client.get(f"/branch/{code}/central/").status_code, 404)
