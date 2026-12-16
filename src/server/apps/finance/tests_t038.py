"""T-038 (owner, D-048, all three branches): managers hard-delete only today's / yesterday's expenses (owner any date),
three shift columns accepted when ناهار + شام = جمع, no «برات» in the UI, no «نمایش» button next to date fields.
Temporary test database only; invented amounts."""
import datetime
from datetime import timedelta
from unittest import mock

from django.urls import reverse

from apps.branch import cash
from apps.branch import services as branch_services
from apps.branch.models import CashClosing, CashFieldDef, Expense
from apps.core import jalali
from apps.parties.tests_t013_flow import BRANCHES, D, Base, req
from .tests_t037 import field_code, grid_post

R = CashFieldDef.Role


class DeleteWindowTests(Base):
    def test_manager_today_and_yesterday_only_owner_any_date_every_branch(self):
        with mock.patch("django.utils.timezone.localdate", return_value=D):
            for code in BRANCHES:
                loc = self.locs[code]
                src, _ = self.bank_source(loc)
                mgr = self.mgr[code]
                self.login(mgr)
                ok = []
                for days, allowed in ((0, True), (1, True), (2, False), (30, False)):
                    e = self.expense(loc, src, 100_000 + days, f"آزمون {days}")
                    Expense.objects.filter(pk=e.pk).update(expense_date=D - timedelta(days=days))
                    e.refresh_from_db()
                    self.assertEqual(branch_services.can_hard_delete_expense(mgr, loc, e.expense_date), allowed, days)
                    url = reverse("branch:expense_delete", args=[code, e.pk])
                    r = self.client.get(url)
                    self.assertEqual(r.status_code, 200 if allowed else 302, days)
                    page = self.client.get(f"/branch/{code}/expenses/?date={jalali.format_input(e.expense_date)}")
                    self.assertEqual(url in page.content.decode(), allowed, days)        # 🗑 hidden on older rows
                    self.client.post(url, {"confirm": "1"})
                    self.assertEqual(Expense.objects.filter(pk=e.pk).exists(), not allowed, days)
                    if not allowed:
                        with self.assertRaises(branch_services.BusinessError):     # the service refuses too
                            branch_services.hard_delete_expense(req(mgr), e)
                        ok.append(e)
                self.login(self.owner)                                                    # owner: any date
                for e in ok:
                    self.assertTrue(branch_services.can_hard_delete_expense(self.owner, loc, e.expense_date))
                    self.client.post(reverse("branch:expense_delete", args=[code, e.pk]), {"confirm": "1"})
                    self.assertFalse(Expense.objects.filter(pk=e.pk).exists())


class ThreeColumnsTests(Base):
    def test_three_columns_saved_when_lunch_plus_dinner_equals_total_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            self.login(self.mgr[code])
            pos = field_code(loc, R.POS)
            r = self.client.post(f"/branch/{code}/cash/save/", grid_post(loc, D, **{
                f"c1_f_{pos}": "1,000,000", f"c2_f_{pos}": "2,500,000", f"c3_f_{pos}": "3,500,000"}))
            self.assertEqual(r.status_code, 302, code)
            shifts = set(CashClosing.objects.filter(location=loc, business_date=D, is_superseded=False)
                         .values_list("shift", flat=True)) if hasattr(CashClosing, "is_superseded") else \
                set(CashClosing.objects.filter(location=loc, business_date=D).values_list("shift", flat=True))
            self.assertNotIn(CashClosing.Shift.SECOND, shifts)          # stored once: dinner = جمع − ناهار
            grid = cash.cash_grid(loc, D)
            row = next(x for x in grid.rows if x.code == pos)
            self.assertEqual({c.col: c.value for c in row.cells}, {1: 1_000_000, 2: 2_500_000, 3: 3_500_000})

    def test_three_columns_with_central_pos_row_counted_once_every_branch(self):
        """finance-reviewer W4: a «پوز X» of a CENTRAL supplier typed in all three columns → one automatic barat
        (from «جمع» only); branch → central and central → supplier lowered once."""
        from apps.central import services as central
        from apps.central.models import CentralPayment
        from apps.parties import services as parties
        from apps.parties.models import Barat
        for code in BRANCHES:
            loc = self.locs[code]
            pa = self.ghasemi_pos(loc)
            self.login(self.mgr[code])
            debt0, sup0 = central.balance(loc).balance, parties.account(self.gc).balance
            names = {c.col: c.name for row in cash.cash_grid(loc, D).rows if row.kind == "person"
                     for c in row.cells if c.name and f"_p_{pa.pk}_" in c.name}
            self.assertEqual(set(names), {1, 2, 3}, code)
            r = self.client.post(f"/branch/{code}/cash/save/", grid_post(loc, D, **{
                names[1]: "300,000", names[2]: "200,000", names[3]: "500,000"}))
            self.assertEqual(r.status_code, 302, code)
            live = Barat.objects.filter(location=loc, is_void=False)
            self.assertEqual(sum(b.amount for b in live), 500_000, code)
            self.assertEqual(CentralPayment.objects.filter(location=loc, is_void=False).count(), live.count(), code)
            self.assertEqual(central.balance(loc).balance, debt0 - 500_000, code)
            self.assertEqual(parties.account(self.gc).balance, sup0 - 500_000, code)
            sup_after = parties.account(self.gc).balance
            self.assertEqual(sup_after, sup0 - 500_000)

    def test_three_columns_refused_when_they_do_not_match(self):
        loc = self.locs["shahin"]
        self.login(self.mgr["shahin"])
        pos = field_code(loc, R.POS)
        r = self.client.post("/branch/shahin/cash/save/", grid_post(loc, D, **{
            f"c1_f_{pos}": "1,000,000", f"c2_f_{pos}": "2,000,000", f"c3_f_{pos}": "3,000,001"}))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "ناهار + شام با جمع برابر نیست")
        self.assertFalse(CashClosing.objects.filter(location=loc).exists())


class UiRemovalTests(Base):
    def test_no_barat_and_no_show_button_on_branch_pages_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            self.login(self.mgr[code])
            d = jalali.format_input(D)
            for url in (f"/branch/{code}/?date={d}", f"/branch/{code}/closings/", f"/branch/{code}/expenses/?date={d}",
                        f"/branch/{code}/cards/{src.pk}/?date={d}", f"/branch/{code}/central/?date={d}",
                        f"/branch/{code}/suppliers/"):
                r = self.client.get(url, follow=True)
                self.assertEqual(r.status_code, 200, url)
                html = r.content.decode()
                self.assertNotIn("برات", html, url)
                self.assertNotIn(">نمایش</button>", html, url)
