"""T-101 PART B (owner, D-119): the ✎ editor gives the same result as the normal page — B1 staff payment person,
B2 the link holds by id after a name correction, B3 an employee removed with ✎ ends the employment period, B4 a
manager's ✎ on a confirmed invoice is a proposal, B5 an owner edit ends an open proposal, B9 a cash report moved to
another date takes its customer debts / payments with it. Every branch, the roles that may edit. Invented data only."""
from datetime import timedelta

from django.urls import reverse

from apps.branch import services as branch_services
from apps.branch.models import Expense, Receivable, ReceivablePayment
from apps.central import services as central
from apps.central.models import CentralInvoice, CentralInvoiceChange
from apps.core import jalali
from apps.owner import record_edit as re_
from apps.parties.tests_t013_flow import BRANCHES, D, req
from apps.personnel import services as ps
from apps.personnel.models import Employee
from apps.personnel.tests import data, nid
from apps.central.tests_t101 import Base as T101Base

DI = jalali.format_input(D)


class Base(T101Base):
    def employee(self, code, first, n):
        return ps.create_employee(req(self.owner), location=self.locs[code],
                                  data=data(first, "آزمونی", national_id=nid(f"{n:09d}"), hire_date=D - timedelta(days=200)))

    def staff_expense(self, code, emp, amount=5_000_000):
        loc = self.locs[code]
        src, _ = self.bank_source(loc)
        self.login(self.mgr[code])
        r = self.client.post(reverse("branch:expense_create", args=[code]), {
            "expense_date": DI, "expense_time": "10:00", "amount": str(amount),
            "description": f"مساعده {emp.payee_label}", "payment_source": src.pk, "source_note": ""})
        self.assertEqual(r.status_code, 302, r.content.decode()[:600])
        return Expense.objects.filter(location=loc).latest("id")


class StaffPaymentTests(Base):
    def test_pencil_person_change_moves_the_money_like_the_page(self):
        n = 100_000_000
        for code in BRANCHES:
            ali, reza = self.employee(code, "علی", n + 1), self.employee(code, "رضا", n + 2)
            n += 10
            e = self.staff_expense(code, ali)
            self.assertEqual(e.employee, ali)
            for user in (self.mgr[code], self.owner):
                target, other = (reza, ali) if e.employee_id == ali.pk else (ali, reza)
                self.edit_pencil(user, e, description=f"مساعده {target.payee_label}")
                e.refresh_from_db()
                self.assertEqual((e.employee_id, e.employee_kind), (target.pk, Expense.EmployeeKind.ADVANCE))
                self.assertFalse(Expense.objects.filter(employee=other, is_void=False).exists())

    def test_link_holds_by_id_after_a_name_correction(self):
        code = "fatemi"
        ali = self.employee(code, "علی", 200_000_001)
        e = self.staff_expense(code, ali)
        Employee.objects.filter(pk=ali.pk).update(first_name="علیرضا")       # the name is corrected later
        ali.refresh_from_db()
        self.edit_page(self.mgr[code], code, e, amount=4_000_000)               # page: amount only
        e.refresh_from_db()
        self.assertEqual((e.employee_id, e.amount), (ali.pk, 4_000_000))
        self.edit_pencil(self.owner, e, source_note="یادداشت")                  # ✎: note only
        e.refresh_from_db()
        self.assertEqual(e.employee_id, ali.pk)
        self.login(self.owner)                                                   # the new name everywhere
        self.assertContains(self.client.get(f"/branch/{code}/expenses/?date={DI}"), "علیرضا")


class EmployeeRemoveTests(Base):
    def test_pencil_delete_ends_the_period_and_active_is_not_a_field(self):
        for k, code in enumerate(BRANCHES):
            emp = self.employee(code, "حسن", 300_000_001 + k * 10)
            self.assertNotIn("is_active", re_.editable_fields(Employee))
            self.login(self.owner)
            r = self.client.post(f"/owner/record/employee/{emp.pk}/", {"delete": "1", "reason": "ترک کار", "next": "/",
                                                                     "day": DI})
            self.assertEqual(r.status_code, 302)
            emp.refresh_from_db()
            self.assertFalse(emp.is_active)
            self.assertIsNone(ps.current_period(emp))                 # no salary for the following months


class InvoiceProposalTests(Base):
    def branch_invoice(self, code, amount=1_000_000):
        loc = self.locs[code]
        inv = central.save_invoice(req(self.mgr[code]), location=loc, invoice=None, data={
            "invoice_date": D, "category": CentralInvoice.Category.OTHER, "description": "اقلام آزمون",
            "amount": amount, "note": "", "external_ref": ""})
        central.confirm_invoice(req(self.cm), inv)
        inv.refresh_from_db()
        return inv

    def test_manager_pencil_on_a_confirmed_invoice_is_a_proposal(self):
        for code in BRANCHES:
            loc = self.locs[code]
            debt0 = self.branch_debt(loc)
            inv = self.branch_invoice(code)
            self.assertEqual(self.branch_debt(loc), debt0 + 1_000_000)
            self.edit_pencil(self.mgr[code], inv, amount=1_200_000)
            inv.refresh_from_db()
            self.assertEqual((inv.status, inv.amount), (CentralInvoice.Status.CONFIRMED, 1_000_000))
            self.assertEqual(self.branch_debt(loc), debt0 + 1_000_000)          # keeps counting (was 10 -> 0)
            ch = central.open_change(inv)
            self.assertEqual(ch.amount, 1_200_000)
            central.approve_change(req(self.cm), ch)
            self.assertEqual(self.branch_debt(loc), debt0 + 1_200_000)

    def test_owner_pencil_ends_an_open_proposal(self):
        code = "shahin"
        loc = self.locs[code]
        debt0 = self.branch_debt(loc)
        inv = self.branch_invoice(code)
        ch = central.propose_change(req(self.mgr[code]), inv, {"amount": 1_100_000})
        self.edit_pencil(self.owner, inv, amount=2_000_000)
        self.assertFalse(CentralInvoiceChange.objects.filter(invoice=inv, status="pending").exists())
        inv.refresh_from_db()
        self.assertEqual(inv.amount, 2_000_000)
        self.assertEqual(self.branch_debt(loc), debt0 + 2_000_000)
        with self.assertRaises(branch_services.BusinessError):     # the closed proposal can never overwrite it
            central.approve_change(req(self.cm), ch)
        self.assertEqual(self.branch_debt(loc), debt0 + 2_000_000)


class CheckLinksCommandTests(Base):
    def test_lists_old_records_of_part_b_and_writes_nothing(self):
        import io
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from apps.core.models import AuditLog
        out = io.StringIO()
        call_command("check_links", stdout=out)
        self.assertIn("0 different", out.getvalue())
        emp = self.employee("shahin", "کاظم", 400_000_001)
        Employee.objects.filter(pk=emp.pk).update(is_active=False)          # an old ✎ delete: period still open
        e = self.staff_expense("shahin", self.employee("shahin", "ناصر", 400_000_011))
        Expense.objects.filter(pk=e.pk).update(employee=None)               # text names a person, none linked
        n = (AuditLog.objects.count(), Expense.objects.count(), Employee.objects.count())
        out = io.StringIO()
        with self.assertRaises(CommandError):
            call_command("check_links", stdout=out)
        text = out.getvalue()
        self.assertIn("کاظم", text)
        self.assertIn("وصل نیست", text)
        self.assertNotIn("30,000,000", text)                                 # never a salary
        self.assertEqual(n, (AuditLog.objects.count(), Expense.objects.count(), Employee.objects.count()))


class ReportDateTests(Base):
    def test_moved_report_takes_its_customer_debts_and_payments(self):
        for code in BRANCHES:
            loc = self.locs[code]
            zeros = {f.code: 0 for f in branch_services.closing_fields(loc) if f.kind == "manual"}
            old = branch_services.save_closing(req(self.mgr[code]), location=loc, closing=None, business_date=D,
                                               shift=1, manual_values=zeros, payments=[], note="",
                                               new_receivables=[branch_services.NewReceivableLine("مشتری", "", 9000)])
            r = Receivable.objects.get(closing=old)
            c = branch_services.save_closing(req(self.mgr[code]), location=loc, closing=None, business_date=D,
                                             shift=2, manual_values=zeros, note="", new_receivables=[],
                                             payments=[branch_services.PaymentLine(r.pk, 4000)])
            self.edit_pencil(self.owner, c, business_date=D + timedelta(days=2))
            self.edit_pencil(self.owner, old, business_date=D + timedelta(days=1))
            r.refresh_from_db()
            p = ReceivablePayment.objects.get(closing=c)
            self.assertEqual(r.created_on, D + timedelta(days=1))
            self.assertEqual(p.paid_on, D + timedelta(days=2))
