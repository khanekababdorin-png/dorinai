"""T-049 (owner, D-058): central staff in the central dashboard; Fatemi's cards may pay them (ONE record: card once,
the person's window, Fatemi's debt to central once); personnel saved with only name (+ national ID); cash-report
counterparty POS picker = defined counterparties only, amounts flow per T-014 / T-014a. Invented test data only."""
import datetime

from apps.branch import cash
from apps.branch import services as branch_services
from apps.branch.models import CashFieldDef, Expense, PaymentSource, PersonAccount
from apps.branch.services import BusinessError
from apps.central import services as central
from apps.core import jalali
from apps.core.models import Location
from apps.finance import services as finance
from apps.parties import services as parties
from apps.parties.tests_t013_flow import BRANCHES, D, Z, Base, req
from apps.personnel import services as ps
from apps.personnel.models import Employee
from .tests import data, nid, post_data

DI = jalali.format_input(D)


class T049Base(Base):
    def setUp(self):
        super().setUp()
        self.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)

    def central_emp(self, first="آشپز", **over):
        # hired on the 1st of D's month: no open previous month, so an advance stays an advance (T-042)
        d = data(first=first, national_id=nid("223456789"), hire_date=ps.month_bounds(*ps.month_of(D))[0], **over)
        return ps.create_employee(req(self.owner), location=self.kitchen, data=d)

    def cash_src(self, code):
        return PaymentSource.objects.get(location=self.locs[code], code="cash")


class CentralStaffTests(T049Base):
    def test_central_manager_manages_central_staff_only(self):
        self.login(self.cm)
        base = f"/branch/{self.kitchen.code}/personnel/"
        self.assertEqual(self.client.get(base).status_code, 200)
        r = self.client.post(base + "new/", post_data(first="نانوا", national_id=nid("323456789")))
        self.assertEqual(r.status_code, 302, r.content.decode()[:500])
        e = Employee.objects.get(first_name="نانوا")
        self.assertEqual(e.location, self.kitchen)
        self.assertEqual(self.client.get(base + f"{e.pk}/").status_code, 200)
        self.assertIn("پرسنل مرکزی", self.client.get(base).content.decode())      # tab in the central dashboard
        for code in BRANCHES:                                                        # never a branch's personnel
            self.assertEqual(self.client.get(f"/branch/{code}/personnel/").status_code, 404)
        for code in BRANCHES:                                                        # branch managers: 404
            self.login(self.mgr[code])
            self.assertEqual(self.client.get(base).status_code, 404)
            self.assertEqual(self.client.get(base + f"{e.pk}/").status_code, 404)
        self.login(self.owner)
        self.assertEqual(self.client.get(base + f"{e.pk}/").status_code, 200)

    def test_only_fatemi_offers_central_staff_with_label(self):
        e = self.central_emp()
        self.assertTrue(self.locs["fatemi"].pays_central_staff)
        for code in BRANCHES:
            src = self.cash_src(code)
            self.login(self.mgr[code])
            ps.create_employee(req(self.owner), location=self.locs[code],
                               data=data(first=f"شعبه {code}", national_id=nid("423456789")))
            page = self.client.get(f"/branch/{code}/cards/{src.pk}/?date={DI}").content.decode()
            if code == "fatemi":
                self.assertIn(f"{e.full_name} (مرکزی)", page)
            else:
                self.assertNotIn(e.full_name, page)
                with self.assertRaises(BusinessError):
                    ps.record_staff_payment(req(self.mgr[code]), location=self.locs[code], employee=e,
                                            kind="advance", source=src, day=D, amount=1_000_000)

    def test_fatemi_payment_is_one_record_and_lowers_debt_once(self):
        loc = self.locs["fatemi"]
        e = self.central_emp()
        src = self.cash_src("fatemi")
        bal0, debt0 = finance.computed_balance(src, D), self.branch_debt(loc)
        self.login(self.mgr["fatemi"])
        r = self.client.post(f"/branch/fatemi/cards/{src.pk}/save/", {
            "action": "staff", "date": DI, "employee": str(e.pk), "kind": "advance", "amount": "3,000,000"})
        self.assertEqual(r.status_code, 302)
        x = Expense.objects.get(employee=e)                                       # ONE record
        self.assertEqual((x.location, x.amount, x.description), (loc, 3_000_000, f"مساعده {e.full_name} (مرکزی)"))
        self.assertEqual(finance.computed_balance(src, D), bal0 - 3_000_000)       # card: once
        self.assertEqual(self.branch_debt(loc), debt0 - 3_000_000)                 # debt to central: once
        b = central.balance(loc)
        self.assertEqual((b.central_staff, b.payments), (3_000_000, 0))
        self.assertEqual(ps.month_salary(e, *ps.month_of(D)).advances, 3_000_000)  # the person's window
        # not a Fatemi operating expense, never a «پرداخت به مرکزی» source (no double debt reduction)
        s = branch_services.day_summary(loc, D)
        self.assertEqual((s.central_settlement, s.expenses), (3_000_000, 0))
        self.assertNotIn(f"e:{x.pk}", [k.key for k in central.sources_for_day(loc, D, only_available=False)])
        self.assertEqual(branch_services.with_central_used(Expense.objects.filter(pk=x.pk)).get().central_used, 3_000_000)
        self.assertIn("پرداخت به پرسنل مرکزی", self.client.get("/branch/fatemi/central/").content.decode())
        # the central dashboard: the person's window lists the Fatemi payment
        self.login(self.cm)
        page = self.client.get(f"/branch/{self.kitchen.code}/personnel/{e.pk}/?month=%d/%02d" % ps.month_of(D)).content.decode()
        self.assertIn("شعبه فاطمی", page)
        # void -> card and debt back, counted nowhere
        self.login(self.mgr["fatemi"])
        r = self.client.post(f"/branch/fatemi/expenses/{x.pk}/void/", {"reason": "آزمون ابطال"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Expense.objects.get(pk=x.pk).is_void)
        self.assertEqual(self.branch_debt(loc), debt0)
        self.assertEqual(finance.computed_balance(src, D), bal0)
        # other branches' debts never change
        for code in ("shahin", "shahrara"):
            self.assertEqual(central.balance(self.locs[code]).central_staff, 0)


class CentralStaffDoubleUseTests(T049Base):
    def test_expense_used_for_central_payment_cannot_become_central_staff_payment(self):
        """finance-reviewer BLOCKER (T-049): re-linking an expense that already pays central to a central employee
        would lower the debt twice — refused, the debt falls once."""
        from apps.finance import cards
        loc = self.locs["fatemi"]
        e = self.central_emp()
        src = self.cash_src("fatemi")
        x = cards.create_expense(req(self.mgr["fatemi"]), loc, source=src, day=D, amount=2_000_000, category="",
                                 description="نان")
        debt0 = self.branch_debt(loc)
        central.save_payments(req(self.mgr["fatemi"]), location=loc, day=D,
                              lines=[central.PaymentLine(f"e:{x.pk}", 2_000_000)])
        self.assertEqual(self.branch_debt(loc), debt0 - 2_000_000)
        x.description = f"مساعده {e.payee_label}"
        with self.assertRaises(BusinessError):
            ps.link_expense(x)
        self.login(self.mgr["fatemi"])
        self.client.post(f"/branch/fatemi/expenses/{x.pk}/edit/", {
            "expense_date": DI, "expense_time": "10:00", "amount": "2,000,000", "category": "",
            "description": f"مساعده {e.payee_label}", "payment_source": str(src.pk)})
        x.refresh_from_db()
        self.assertIsNone(x.employee_id)
        self.assertEqual(self.branch_debt(loc), debt0 - 2_000_000)                 # once, not twice


class OptionalFieldsTests(T049Base):
    def test_name_and_national_id_only_then_pay_math_skips_with_warning(self):
        for code in BRANCHES:
            self.login(self.mgr[code])
            r = self.client.post(f"/branch/{code}/personnel/new/", {
                "first_name": "فقط", "last_name": f"نام {code}", "nationality": "iranian", "national_id": nid("523456789")})
            self.assertEqual(r.status_code, 302, code)
            e = Employee.objects.get(last_name=f"نام {code}")
            self.assertIsNone(e.hire_date)
            self.assertIsNone(e.monthly_salary)
            self.assertEqual(e.periods.count(), 0)
            self.assertIn("حقوق ماهانه", e.missing_info)
            page = self.client.get(f"/branch/{code}/personnel/{e.pk}/").content.decode()
            self.assertIn("اطلاعات ناقص", page)
            self.assertIn("حقوق این ماه محاسبه نمی‌شود", page)
            r = ps.month_salary(e, *ps.month_of(D))
            self.assertIsNone(r.payable)
            self.assertTrue(r.pay_missing)
            # an advance is still recorded (listed, nothing computed); «کامل» is refused with a clear message
            src = self.cash_src(code)
            parts, _ = ps.record_staff_payment(req(self.mgr[code]), location=self.locs[code], employee=e,
                                               kind="advance", source=src, day=D, amount=1_000_000)
            self.assertEqual(parts[0].amount, 1_000_000)
            with self.assertRaises(BusinessError):
                ps.record_staff_payment(req(self.mgr[code]), location=self.locs[code], employee=e,
                                        kind="settlement_full", source=src, day=D, amount=None,
                                        salary_month=ps.shift_month(*ps.month_of(D), -1))
            # completing hire date + salary later creates the first employment period; pay is computed again
            r = self.client.post(f"/branch/{code}/personnel/{e.pk}/edit/", {
                "first_name": "فقط", "last_name": f"نام {code}", "nationality": "iranian", "national_id": nid("523456789"),
                "hire_date": jalali.format_input(D - datetime.timedelta(days=60)), "monthly_salary": "31,000,000"})
            self.assertEqual(r.status_code, 302)
            e.refresh_from_db()
            self.assertEqual(e.periods.count(), 1)
            self.assertIsNotNone(ps.month_salary(e, *ps.month_of(D)).payable)

    def test_foreign_only_name_required(self):
        self.login(self.mgr["shahin"])
        r = self.client.post("/branch/shahin/personnel/new/", {"first_name": "تبعه", "last_name": "بی‌مدرک",
                                                                 "nationality": "foreign"})
        self.assertEqual(r.status_code, 302)
        r = self.client.post("/branch/shahin/personnel/new/", {"first_name": "", "last_name": "بی‌نام",
                                                                 "nationality": "foreign"})
        self.assertEqual(r.status_code, 200)                                  # the name stays required
        self.assertFalse(Employee.objects.filter(last_name="بی‌نام").exists())
        r = self.client.post("/branch/shahin/personnel/new/", {"first_name": "ایرانی", "last_name": "بی‌کد",
                                                                 "nationality": "iranian"})
        self.assertEqual(r.status_code, 200)                                  # Iranian: national ID required
        self.assertFalse(Employee.objects.filter(last_name="بی‌کد").exists())


class CashPickerTests(T049Base):
    def branch_pos(self, loc):
        cp = parties.create_counterparty(req(self.owner), name=f"نانوایی آزمون {loc.code}", scope="branch", location=loc)
        acc = parties.supplier_accounts(cp, loc)[0]
        pa = PersonAccount.objects.filter(location=loc, account=acc).first()
        if pa is None:
            self.login(self.owner)                                  # T-093c (D-111): «پوزهای X» = owner only
            self.client.post(f"/branch/{loc.code}/pos-x/new/", {"account": str(acc.pk), "pos_name": ""})
            pa = PersonAccount.objects.get(location=loc, account=acc)
            self.login(self.mgr[loc.code])
        return cp, pa

    def post_grid(self, loc, values):
        grid = cash.cash_grid(loc, D)
        d = {"date": DI}
        for row in grid.rows:
            for c in row.cells:
                if c.name:
                    d[c.name] = ""
        src, pos_field = self.bank_source(loc)
        d[f"c3_f_{pos_field.code}"] = "100,000,000"
        d.update(values)
        return self.client.post(f"/branch/{loc.code}/cash/save/", d)

    def test_picker_lists_defined_counterparties_and_amounts_flow_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            central_pa = self.ghasemi_pos(loc)
            cp, branch_pa = self.branch_pos(loc)
            grid = cash.cash_grid(loc, D)
            groups = {g.group: g for g in grid.rows if g.kind == "group"}
            self.assertEqual(set(groups), {"branch", "central"})
            self.assertIn(f"p_{branch_pa.pk}_x", [o["key"] for o in groups["branch"].options])
            self.assertIn(f"p_{central_pa.pk}_x", [o["key"] for o in groups["central"].options])
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/cash/?date={DI}").content.decode()
            self.assertIn(f'<select id="pl-central" data-pos-pick="central"', page)        # a list, no free text
            self.assertIn(f'<option value="p_{central_pa.pk}_x"', page)
            self.assertNotIn("<datalist", page)
            debt0 = self.branch_debt(loc)
            r = self.post_grid(loc, {f"c3_p_{central_pa.pk}_x": "7,000,000", f"c3_p_{branch_pa.pk}_x": "4,000,000"})
            self.assertEqual(r.status_code, 302, code)
            # «پوز طرف‌حساب مرکزی» -> lowers the branch's debt to central (automatic barat, T-014) and is NOT a branch
            # expense; «پوز طرف‌حساب شعبه» -> a payment on the branch's own supplier account, counted as a branch expense
            self.assertEqual(self.branch_debt(loc), debt0 - 7_000_000, code)
            s = branch_services.day_summary(loc, D)
            self.assertEqual((s.supplier_pos, s.expenses), (4_000_000, 4_000_000), code)
            acc = parties.supplier_accounts(cp, loc)[0]
            self.assertEqual(parties.account(acc).payments_all, 4_000_000, code)
            # the rows are part of the closing's deposit total (کل صندوق)
            closing = branch_services.CashClosing.objects.get(location=loc, business_date=D, shift=3, is_void=False)
            reg = branch_services.closing_figures(closing)[0]
            code_reg = CashFieldDef.objects.get(location=loc, role=CashFieldDef.Role.TOTAL_REGISTER).code
            self.assertEqual(reg[code_reg], 100_000_000 + 7_000_000 + 4_000_000, code)

    def test_deactivated_counterparty_not_offered(self):
        loc = self.locs["fatemi"]
        cp, pa = self.branch_pos(loc)
        cp.is_active = False
        cp.save(update_fields=["is_active"])
        grid = cash.cash_grid(loc, D)
        offered = [o["key"] for g in grid.rows if g.kind == "group" for o in g.options]
        self.assertNotIn(f"p_{pa.pk}_x", offered)
