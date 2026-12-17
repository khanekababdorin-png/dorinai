"""T-053 (owner): (1) no guessed numbers on a new day — a cash report AUTO-created by a POS payment to central shows its
untyped fields empty (stored 0 unchanged); (2) card entries of staff payments show name + type + salary month.
Invented data only."""
from datetime import timedelta

from apps.branch import cash
from apps.branch.models import CashClosing, PaymentSource
from apps.central import services as central
from apps.parties.tests_t013_flow import BRANCHES, D, req
from apps.parties.tests_t014a import T014aBase
from .tests_t029a import manual_zero
from apps.personnel import services as ps
from apps.personnel.tests import data, nid


class NoGuessedNumbersTests(T014aBase):
    def test_auto_created_report_fields_start_empty(self):
        for code in BRANCHES:
            loc = self.locs[code]
            central.pay_direct(req(self.mgr[code]), location=loc, day=D, method="pos", amount=1_000_000,
                               person=self.ghasemi_pos(loc), shift="2")
            c = CashClosing.objects.get(location=loc, business_date=D, shift=2)
            self.assertTrue(c.auto_created)
            grid = cash.cash_grid(loc, D)
            fields = [cell for r in grid.rows if r.kind == "field" for cell in r.cells if cell.col == 2]
            self.assertTrue(fields)
            self.assertTrue(all(cell.raw == "" for cell in fields), code)     # no «۰» typed by nobody
            # finance-reviewer W3: saving the report as shown (empty fields) keeps every stored amount (empty = 0)
            from apps.branch import services as branch_services
            before = branch_services.closing_amounts(c)
            branch_services.save_closing(req(self.mgr[code]), location=loc, closing=c, business_date=D, shift=2,
                                         manual_values=manual_zero(loc), new_receivables=[], payments=[],
                                         note="", person_lines=cash._keep_lines(c))
            c.refresh_from_db()
            self.assertEqual(branch_services.closing_amounts(c), before)
            # a day with no report at all: every field empty too
            new = [cell for r in cash.cash_grid(loc, D - timedelta(days=3)).rows if r.kind == "field"
                   for cell in r.cells]
            self.assertTrue(all(cell.raw == "" for cell in new))


class StaffEntryTitleTests(T014aBase):
    def test_card_entry_shows_name_type_and_salary_month(self):
        from apps.finance import cards
        loc = self.locs["shahin"]
        src = PaymentSource.objects.get(location=loc, code="cash")
        e = ps.create_employee(req(self.owner), location=loc,
                               data=data(first="نمونه", national_id=nid("623456789"),
                                         hire_date=ps.month_bounds(*ps.month_of(D))[0]))
        (adv,), _ = ps.record_staff_payment(req(self.owner), location=loc, employee=e, kind="advance", source=src,
                                            day=D, amount=1_000_000)
        rows = [x for x in cards.entries(loc, src, D, "/") if x.obj is not None and x.obj.pk == adv.pk]
        self.assertEqual(rows[0].subject, f"{e.full_name} — مساعده — ماه حقوق {ps.month_label(*ps.month_of(D))}")
        # «تسویه‌ی نهایی (ترک کار)» after leaving, for the final month
        ps.resign_employee(req(self.owner), employee=e, last_day=D)
        e.refresh_from_db()
        (st,), _ = ps.record_staff_payment(req(self.owner), location=loc, employee=e, kind="settlement", source=src,
                                           day=D + timedelta(days=1), amount=500_000)
        self.assertEqual(ps.staff_payment_title(st),
                         f"{e.full_name} — تسویه‌ی نهایی (ترک کار) — ماه حقوق {ps.month_label(*ps.month_of(D))}")
        self.login(self.mgr["shahin"])
        from apps.core import jalali
        page = self.client.get(f"/branch/shahin/cards/{src.pk}/?date={jalali.format_input(D)}").content.decode()
        self.assertIn("مساعده — ماه حقوق", page)

    def test_title_full_and_old_settlement_without_salary_month(self):
        from apps.branch.models import Expense
        loc = self.locs["fatemi"]
        src = PaymentSource.objects.get(location=loc, code="cash")
        e = ps.create_employee(req(self.owner), location=loc, data=data(first="آزمون", national_id=nid("723456789")))
        x = Expense(location=loc, expense_date=D, amount=1, description="x", payment_source=src, employee=e,
                    employee_kind=Expense.EmployeeKind.SETTLEMENT, salary_full=True, salary_jyear=1405, salary_jmonth=8)
        self.assertEqual(ps.staff_payment_title(x), f"{e.full_name} — تسویه حقوق کامل — ماه حقوق {ps.month_label(1405, 8)}")
        x.salary_full, x.salary_jyear, x.salary_jmonth = False, None, None       # older row: month of its date
        self.assertEqual(ps.staff_payment_title(x),
                         f"{e.full_name} — تسویه حقوق — ماه حقوق {ps.month_label(*ps.month_of(D))}")
        x.employee = None
        self.assertEqual(ps.staff_payment_title(x), "")

