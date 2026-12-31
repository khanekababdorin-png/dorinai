"""T-042 (owner, D-051): monthly salary cycle (last month not settled -> payments settle it; split above its
remaining), three payment types, the 5-day advance warning, half-day off / leave, leave without a monthly cap, missing
attendance = full month; pilot edit/delete for branch managers (own branch); branch name on pending invoices; version
1.1. Invented test data only (salary 30,000,000 -> daily 1,000,000)."""
from datetime import timedelta
from decimal import Decimal

from django.test import override_settings

from apps.branch import services as bs
from apps.branch.models import Expense, PaymentSource
from apps.central.models import CentralInvoice
from apps.core import jalali
from apps.finance import services as finance
from apps.parties.models import Counterparty
from apps.personnel import services as ps
from apps.personnel.models import Attendance
from .tests import Base, nid, req

BRANCHES = ("shahin", "shahrara", "fatemi")


class T042Base(Base):
    def setUp(self):
        super().setUp()
        self.day = jalali.format_input(self.today)
        self.cur = ps.month_of(self.today)
        self.prev = ps.shift_month(*self.cur, -1)

    def cash(self, code):
        return PaymentSource.objects.get(location=self.locs[code], code="cash")

    def pay(self, code, e, kind, amount=None, month=None, user=None):
        return ps.record_staff_payment(req(user or self.mgr[code]), location=self.locs[code], employee=e, kind=kind,
                                       source=self.cash(code), day=self.today, amount=amount, salary_month=month)

    def prev_remaining(self, e):
        return ps.month_salary(e, *self.prev).remaining


class SalaryCycleTests(T042Base):
    def test_missing_attendance_is_a_full_month(self):
        e = self.emp("fatemi")
        r = ps.month_salary(e, *self.prev)
        # 30 days, no leave taken -> + 2 unused leave days (T-011a bonus kept)
        self.assertEqual((r.payable, r.leave_bonus, r.leave_deduction), (32_000_000, 2_000_000, 0))
        self.assertTrue(r.notes)
        self.assertFalse(r.settled)

    def test_advance_while_last_month_open_settles_it_every_branch(self):
        for i, code in enumerate(BRANCHES):
            e = self.emp(code, first=f"الف{i}", national_id=nid(f"23456789{i}"))
            bal0 = finance.computed_balance(self.cash(code), self.today)
            parts, msgs = self.pay(code, e, "advance", 5_000_000)
            self.assertEqual(len(parts), 1)
            x = parts[0]
            self.assertEqual((x.employee_kind, (x.salary_jyear, x.salary_jmonth)),
                             (Expense.EmployeeKind.SETTLEMENT, self.prev))
            self.assertTrue(x.description.startswith("تسویه حقوق "))
            self.assertEqual(self.prev_remaining(e), 27_000_000)
            self.assertEqual(ps.month_salary(e, *self.cur).advances, 0)                    # not an advance
            self.assertEqual(finance.computed_balance(self.cash(code), self.today), bal0 - 5_000_000)
            self.assertTrue(any("مساعده حساب نشد" in m for m in msgs))

    def test_payment_above_last_month_remaining_is_split(self):
        code = "shahin"
        e = self.emp(code)
        bal0 = finance.computed_balance(self.cash(code), self.today)
        parts, msgs = self.pay(code, e, "advance", 40_000_000)
        self.assertEqual([(p.employee_kind, p.amount) for p in parts],
                         [(Expense.EmployeeKind.SETTLEMENT, 32_000_000), (Expense.EmployeeKind.ADVANCE, 8_000_000)])
        self.assertTrue(parts[0].staff_split and parts[0].staff_split == parts[1].staff_split)
        self.assertEqual(self.prev_remaining(e), 0)
        self.assertTrue(ps.month_salary(e, *self.prev).settled)
        self.assertEqual(ps.month_salary(e, *self.cur).advances, 8_000_000)
        self.assertEqual(finance.computed_balance(self.cash(code), self.today), bal0 - 40_000_000)     # counted once
        self.assertEqual(Expense.objects.filter(employee=e).count(), 2)
        # the person's window shows both parts and links them
        self.login(self.mgr[code])
        page = self.client.get(f"/branch/{code}/personnel/{e.pk}/?month=%d/%02d" % self.cur).content.decode()
        self.assertIn("بخشی از یک پرداخت", page)

    def test_after_settlement_payments_are_advances(self):
        code = "fatemi"
        e = self.emp(code)
        parts, _ = self.pay(code, e, "settlement_full", month=self.prev)
        self.assertEqual((parts[0].amount, parts[0].salary_full), (32_000_000, True))
        self.assertEqual(parts[0].staff_kind_label, "تسویه حقوق کامل")
        self.assertTrue(ps.month_salary(e, *self.prev).settled)
        parts, _ = self.pay(code, e, "advance", 3_000_000)
        self.assertEqual(parts[0].employee_kind, Expense.EmployeeKind.ADVANCE)
        self.assertEqual(ps.month_salary(e, *self.cur).advances, 3_000_000)
        with self.assertRaises(bs.BusinessError):                         # a second «کامل» for the same month
            self.pay(code, e, "settlement_full", month=self.prev)

    def test_partial_settlement_reduces_and_full_pays_the_rest(self):
        code = "shahrara"
        e = self.emp(code)
        self.pay(code, e, "settlement", 10_000_000, month=self.prev)
        self.assertFalse(ps.month_salary(e, *self.prev).settled)
        # (Superseded 1405/10/10 (2026-12-31), T-107a / D-126: «typed amount ignored» — a typed lower amount is now an
        #  ordinary «تسویه حقوق», see tests_t107a; no amount = the full remaining, as here)
        parts, _ = self.pay(code, e, "settlement_full", month=self.prev)
        self.assertEqual(parts[0].amount, 22_000_000)
        self.assertEqual(self.prev_remaining(e), 0)

    def test_low_advance_warning_pilot_only_warns(self):
        code = "shahin"
        e = self.emp(code)
        self.pay(code, e, "settlement_full", month=self.prev)
        parts, msgs = self.pay(code, e, "advance", 28_000_000)       # leaves 32M - 28M = 4M < 5 days (5M)
        self.assertEqual(parts[0].employee_kind, Expense.EmployeeKind.ADVANCE)
        self.assertTrue(any("کمتر از حقوق ۵ روز" in m for m in msgs))
        e2 = self.emp(code, first="ب", national_id=nid("345678901"))
        self.pay(code, e2, "settlement_full", month=self.prev)
        _, msgs = self.pay(code, e2, "advance", 2_000_000)
        self.assertFalse(any("کمتر از حقوق" in m for m in msgs))

    def test_cards_tab_offers_three_types_and_full_from_post(self):
        code = "fatemi"
        e = self.emp(code)
        src = self.cash(code)
        self.login(self.mgr[code])
        page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={self.day}").content.decode()
        for label in ("مساعده", "تسویه حقوق", "تسویه حقوق کامل"):
            self.assertIn(f">{label}</option>", page)
        r = self.client.post(f"/branch/{code}/cards/{src.pk}/save/", {
            "action": "staff", "date": self.day, "employee": str(e.pk), "kind": "settlement_full",
            "salary_month": "%d/%02d" % self.prev, "amount": "32,000,000", "shown": "32000000"})   # T-107a: the figure seen
        self.assertEqual(r.status_code, 302)
        x = Expense.objects.get(employee=e)
        self.assertEqual((x.amount, x.salary_full), (32_000_000, True))

    def test_expense_form_advance_is_diverted_when_last_month_open(self):
        code = "shahrara"
        e = self.emp(code)
        self.login(self.mgr[code])
        r = self.client.post(f"/branch/{code}/expenses/new/", {
            "expense_date": self.day, "expense_time": "12:00", "amount": "4,000,000",
            "description": f"مساعده {e.full_name}", "payment_source": str(self.cash(code).pk)})
        self.assertEqual(r.status_code, 302)
        x = Expense.objects.get(employee=e)
        self.assertEqual((x.employee_kind, (x.salary_jyear, x.salary_jmonth)), (Expense.EmployeeKind.SETTLEMENT, self.prev))


class HalfDayLeaveTests(T042Base):
    def att(self, e, off, leave, absence=0):
        return ps.save_attendance(req(self.owner), employee=e, jy=self.prev[0], jm=self.prev[1], off_days=off,
                                  leave_days=leave, absence_days=absence)

    def test_half_days_and_leave_without_cap(self):
        e = self.emp("shahin")
        self.att(e, Decimal("2.5"), Decimal("1.5"))
        r = ps.month_salary(e, *self.prev)
        self.assertEqual((r.leave_bonus, r.leave_deduction), (500_000, 0))          # half unused day
        self.assertEqual(r.payable, 30_500_000)                                     # off has no effect
        self.assertTrue(any("آف" in w for w in r.warnings))                         # off above allowance: warning
        self.att(e, 2, Decimal("4.5"), 1)                                           # no monthly leave cap
        r = ps.month_salary(e, *self.prev)
        self.assertEqual((r.leave_bonus, r.leave_deduction, r.absence_deduction), (0, 2_500_000, 1_000_000))
        self.assertEqual(r.payable, 26_500_000)
        self.assertEqual(Attendance.objects.get(employee=e).leave_days, Decimal("4.5"))

    def test_quarter_day_refused_and_form_accepts_persian_half(self):
        e = self.emp("fatemi")
        with self.assertRaises(bs.BusinessError):
            self.att(e, Decimal("0.25"), 0)
        # (Superseded 1405/09/26 (2026-12-17), T-051 / D-061: a half leave day is entered as a date row «نیم‌روز».)
        day = ps.month_bounds(*self.prev)[0] + timedelta(days=3)
        ps.save_attendance_day(req(self.owner), employee=e, day=day, kind="leave", is_half=True)
        self.assertEqual(ps.month_salary(e, *self.prev).leave_used, Decimal("0.5"))


@override_settings(PILOT_SOFT_RULES=True)
class PilotEditDeleteTests(T042Base):
    def expense(self, code, day):
        return Expense.objects.create(location=self.locs[code], expense_date=day, expense_time="10:00",
                                      amount=1_000_000, description="خرید تست", payment_source=self.cash(code),
                                      created_by=self.mgr[code])

    def test_manager_pencil_own_branch_only(self):
        old = self.today - timedelta(days=20)
        x = self.expense("fatemi", old)
        other = self.expense("shahin", old)
        self.login(self.mgr["fatemi"])
        page = self.client.get(f"/branch/fatemi/expenses/?date={jalali.format_input(old)}").content.decode()
        self.assertIn(f"/record/expense/{x.pk}/", page)
        self.assertEqual(self.client.get(f"/record/expense/{x.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/record/expense/{other.pk}/").status_code, 404)     # other branch
        r = self.client.post(f"/record/expense/{x.pk}/", {"delete": "1", "reason": "اشتباه", "next": "/"})
        self.assertEqual(r.status_code, 302)
        x.refresh_from_db()
        self.assertTrue(x.is_void)
        # owner-only records stay owner-only (also through the owner URL)
        cp = Counterparty.objects.create(name="طرف تست T042")
        self.assertEqual(self.client.get(f"/record/counterparty/{cp.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/owner/record/counterparty/{cp.pk}/").status_code, 404)
        self.login(self.central)
        self.assertEqual(self.client.get(f"/record/expense/{other.pk}/").status_code, 404)

    def test_manager_edit_cannot_move_to_future(self):
        x = self.expense("shahrara", self.today)
        self.login(self.mgr["shahrara"])
        page = self.client.get(f"/record/expense/{x.pk}/")
        self.assertEqual(page.status_code, 200)
        form = page.context["form"]
        post = {k: (v if v is not None else "") for k, v in form.initial.items()}
        post.update({"save": "1", "expense_date": str(self.today + timedelta(days=3)), "next": "/"})
        self.client.post(f"/record/expense/{x.pk}/", post)
        x.refresh_from_db()
        self.assertEqual(x.expense_date, self.today)                 # refused: future = owner only

    def test_manager_hard_delete_any_past_day_not_future(self):
        # (Superseded 1405/10/04 (2026-12-25), T-090 / D-106: no hard delete; the delete is owner only)
        self.assertFalse(hasattr(bs, "can_hard_delete_expense"))
        self.assertFalse(hasattr(bs, "hard_delete_expense"))


class DashboardAndVersionTests(T042Base):
    def test_owner_dashboard_pending_invoice_shows_branch(self):
        loc = self.locs["shahrara"]
        # (Superseded T-107b, D-127: the page offers a plain invoice to the owner only — recorded here by the service)
        from apps.central import services as cs
        cs.save_central_invoice(req(self.central), location=loc, data={"invoice_date": self.today, "amount": 1_000_000,
                                                                       "external_ref": "", "note": ""})
        self.login(self.central)
        inv = CentralInvoice.objects.get(location=loc)
        self.assertEqual(inv.status, CentralInvoice.Status.PENDING)
        page = self.client.get(f"/central-office/{loc.code}/").content.decode()
        self.assertIn(f"در انتظار تأیید شعبه {loc.name}", page)
        self.login(self.owner)
        page = self.client.get("/owner/").content.decode()
        self.assertIn("فاکتورهای مرکزی منتظر", page)      # T-084: «منتظر شما» detail
        self.assertIn(f"شعبه {loc.name}", page)

    def test_version_label(self):
        self.login(self.mgr["fatemi"])
        # (Superseded 1405/09/26 (2026-12-17), T-055 version 1.3 — the label is checked in tests_t039; fixed in T-056)
        # (Superseded 1405/09/27 (2026-12-18), T-061 version 1.4)
        # (Superseded 1405/10/01 (2026-12-22), T-071: expected «۱.۴» but VERSION is 1.5 since W-083 (T-067); the label
        #  now comes from the one function, so a version change never breaks this test again)
        from apps.core.version import app_version_label
        self.assertContains(self.client.get("/branch/fatemi/personnel/"), app_version_label())


@override_settings(PILOT_SOFT_RULES=True)
class ManagerEditorGuardTests(T042Base):
    """finance-reviewer T-042: the manager ✎ editor never bypasses two-sided confirmation or double-use guards."""

    def test_manager_edit_of_confirmed_branch_invoice_is_a_proposal(self):
        """(Superseded 1405/10/07, T-101 B4 / D-119: was «goes back to pending» — the whole invoice left the branch's
        debt until central confirmed, against D-084. Now a proposal; the confirmed amount keeps counting.)"""
        loc = self.locs["fatemi"]
        inv = CentralInvoice.objects.create(location=loc, invoice_date=self.today, amount=1_000_000,
                                            description="فاکتور تست", created_side="branch",
                                            status=CentralInvoice.Status.CONFIRMED, created_by=self.mgr["fatemi"])
        self.login(self.mgr["fatemi"])
        page = self.client.get(f"/record/central_invoice/{inv.pk}/")
        self.assertEqual(page.status_code, 200)
        post = {k: ("" if v is None else v) for k, v in page.context["form"].initial.items()}
        post.update({"save": "1", "amount": "2000000", "invoice_date": str(self.today), "next": "/"})
        self.client.post(f"/record/central_invoice/{inv.pk}/", post)
        inv.refresh_from_db()
        self.assertEqual((inv.amount, inv.status), (1_000_000, CentralInvoice.Status.CONFIRMED))
        self.assertEqual(inv.changes.get(status="pending").amount, 2_000_000)

    def test_central_side_invoice_and_central_payment_not_open_to_managers(self):
        loc = self.locs["shahin"]
        inv = CentralInvoice.objects.create(location=loc, invoice_date=self.today, amount=1_000_000,
                                            description="فاکتور مرکزی", created_side="central",
                                            status=CentralInvoice.Status.PENDING, created_by=self.central)
        self.login(self.mgr["shahin"])
        self.assertEqual(self.client.get(f"/record/central_invoice/{inv.pk}/").status_code, 404)
        from apps.owner.record_edit import MANAGER_KEYS
        self.assertNotIn("central_payment", MANAGER_KEYS)
        self.assertNotIn("pos_x", MANAGER_KEYS)

