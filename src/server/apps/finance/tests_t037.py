"""T-037 (owner feedback, all three branches): cash-report receivable rows in the table, کسر/اضافه = کل صندوق − کل فیش,
fixed shift columns (any two → third), optional category, «پرداخت به مرکزی» label, numeric dates in warnings, hard
delete of an expense with its linked records. Temporary test database only; invented amounts."""
from django.urls import reverse

from apps.branch import cash
from apps.branch import services as branch_services
from apps.branch.models import CashClosing, CashFieldDef, Expense, ExpenseReview, Receivable, ReceivablePayment
from apps.central.models import CentralPayment
from apps.core import jalali
from apps.core.models import AuditLog
from apps.finance import services as finance
from apps.parties import services as parties
from apps.parties.models import Barat
from apps.parties.tests_t013_flow import BRANCHES, D, Base, req

DI = jalali.format_input(D)
R = CashFieldDef.Role


def card_url(loc, src, day=D):
    return f"/branch/{loc.code}/cards/{src.pk}/?date={jalali.format_input(day)}"


def grid_post(loc, day, **typed):
    """The cash form as the page posts it: every input of the grid (empty unless typed) + one empty rc / rp row."""
    grid = cash.cash_grid(loc, day)
    data = {"date": jalali.format_input(day)}
    for row in grid.rows:
        for c in row.cells:
            if c.name:
                data[c.name] = c.raw
    for prefix in ("rc", "rp"):
        for col in (1, 2, 3):
            data[f"{prefix}_a{col}"] = ""
    data.update({"rc_name": "", "rc_phone": "", "rp_receivable": ""})
    data.update(typed)
    return data


def field_code(loc, role):
    return CashFieldDef.objects.filter(location=loc, is_active=True, role=role).order_by("sort_order").first().code


class OverShortTests(Base):
    def test_over_short_is_register_minus_slips_returns_not_taken_out_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            fields = branch_services.closing_fields(loc)
            amounts = {f.code: 0 for f in fields}
            pos = next(f for f in fields if f.role == R.POS and f.kind == CashFieldDef.Kind.MANUAL)
            amounts[pos.code] = 1_000_000
            amounts[field_code(loc, R.RETURNED)] = 200_000
            amounts[field_code(loc, R.TOTAL_SLIPS)] = 1_000_000
            t = branch_services.compute_totals(fields, amounts)
            self.assertEqual(t["total_register"], 1_200_000)                 # مرجوعی is part of کل صندوق
            self.assertEqual(t["over_short"], 200_000)                       # 1,200,000 − 1,000,000 → «اضافه»
            self.assertEqual(t["sales"], 1_000_000)                          # sales unchanged
            amounts[field_code(loc, R.TOTAL_SLIPS)] = 1_500_000
            self.assertEqual(branch_services.compute_totals(fields, amounts)["over_short"], -300_000)   # «کسری»


class CashTableTests(Base):
    def test_receivable_rows_in_the_table_each_column_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            self.login(self.mgr[code])
            pos = field_code(loc, R.POS)
            data = grid_post(loc, D, **{f"c1_f_{pos}": "5,000,000", "rc_name": "مشتری آزمون", "rc_phone": "",
                                        "rc_a1": "300,000"})
            r = self.client.post(f"/branch/{code}/cash/save/", data)
            self.assertEqual(r.status_code, 302, r.content.decode()[:600])
            rc = Receivable.objects.get(location=loc)
            self.assertEqual((rc.amount, rc.closing.shift, rc.customer_name), (300_000, 1, "مشتری آزمون"))
            page = self.client.get(f"/branch/{code}/cash/?date={DI}").content.decode()
            self.assertIn('data-dg-add="rc"', page)                           # the small «+»
            self.assertIn('data-new="rc"', page)
            # payment of that debt: a row of the table, lunch column
            data = grid_post(loc, D, rp_receivable=str(rc.pk), rp_a1="100,000")
            r = self.client.post(f"/branch/{code}/cash/save/", data)
            self.assertEqual(r.status_code, 302, r.content.decode()[:600])
            self.assertEqual(ReceivablePayment.objects.get(receivable=rc).amount, 100_000)

    def test_saving_lunch_keeps_dinner_and_total_open_and_column_kept(self):
        loc = self.locs["shahin"]
        self.login(self.mgr["shahin"])
        pos = field_code(loc, R.POS)
        r = self.client.post("/branch/shahin/cash/save/", grid_post(loc, D, show_col="1", **{f"c1_f_{pos}": "5,000,000"}))
        self.assertEqual(r.status_code, 302)
        self.assertIn("col=1", r["Location"])                                 # the same column after the save
        grid = cash.cash_grid(loc, D)
        row = next(x for x in grid.rows if x.code == pos)
        cells = {c.col: c for c in row.cells}
        self.assertFalse(cells[1].open)                                       # saved: value + ✎
        self.assertTrue(cells[2].open and cells[3].open)                      # not switched to edit mode
        page = self.client.get(f"/branch/shahin/cash/?date={DI}&col=1").content.decode()
        self.assertIn('data-show="1"', page)
        self.assertIn("is-open", page)

    def test_two_columns_then_third_is_calculated_and_three_refused(self):
        loc = self.locs["fatemi"]
        self.login(self.mgr["fatemi"])
        pos = field_code(loc, R.POS)
        r = self.client.post("/branch/fatemi/cash/save/", grid_post(loc, D, **{
            f"c1_f_{pos}": "1,000,000", f"c2_f_{pos}": "2,000,000", f"c3_f_{pos}": "4,000,000"}))
        self.assertEqual(r.status_code, 200)                 # T-038 (D-048): refused only when ناهار + شام ≠ جمع
        self.assertContains(r, "ناهار + شام با جمع برابر نیست")
        self.assertFalse(CashClosing.objects.filter(location=loc).exists())   # nothing saved
        r = self.client.post("/branch/fatemi/cash/save/", grid_post(loc, D, **{
            f"c1_f_{pos}": "1,000,000", f"c3_f_{pos}": "3,000,000"}))
        self.assertEqual(r.status_code, 302)
        grid = cash.cash_grid(loc, D)
        row = next(x for x in grid.rows if x.code == pos)
        self.assertEqual({c.col: c.value for c in row.cells}, {1: 1_000_000, 2: 2_000_000, 3: 3_000_000})


class CardFormTests(Base):
    def test_category_optional_and_label_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            self.login(self.mgr[code])
            r = self.client.post(f"/branch/{code}/cards/{src.pk}/save/", {"action": "expense", "date": DI,
                                                                           "category": "", "amount": "250,000"})
            self.assertEqual(r.status_code, 302)
            e = Expense.objects.get(location=loc)
            self.assertEqual((e.category, e.amount), ("", 250_000))
            self.assertTrue(e.description)                                    # never empty
            page = self.client.get(card_url(loc, src)).content.decode()
            # (Superseded 1405/09/27, T-057 / D-067: label «پرداخت به تأمین‌کننده» with «مرکزی» / «شعبه» first.)
            self.assertIn("+ پرداخت به تأمین‌کننده", page)
            self.assertNotIn("+ پرداخت به مرکزی", page)

    def test_warning_dates_numeric(self):
        import re
        from django.test import override_settings
        from apps.core.jalali import MONTHS
        written = re.compile(r"[۰-۹0-9]+ (" + "|".join(MONTHS) + r")")     # «۲۵ آذر» = a date written out
        self.assertIsNone(written.search(branch_services.edit_window_message()))
        with override_settings(BRANCH_BACKFILL_FROM="2026-12-01", BRANCH_BACKFILL_UNTIL="2099-01-01"):
            msg = branch_services.edit_window_message()
            self.assertIn("/", msg)                                        # numeric dates (۱۴۰۵/۰۹/۱۰)
            self.assertIsNone(written.search(msg))


class HardDeleteTests(Base):
    def test_manager_deletes_plain_expense_card_balance_follows_audit_kept_every_branch(self):
        from unittest import mock
        with mock.patch("django.utils.timezone.localdate", return_value=D):   # T-038: managers delete only today/yesterday
            self._manager_deletes()

    def _manager_deletes(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            bal0 = finance.computed_balance(src, D)
            self.login(self.mgr[code])
            self.client.post(f"/branch/{code}/cards/{src.pk}/save/", {"action": "expense", "date": DI,
                                                                      "category": "نان", "amount": "800,000"})
            e = Expense.objects.get(location=loc)
            self.assertEqual(finance.computed_balance(src, D), bal0 - 800_000)
            url = reverse("branch:expense_delete", args=[code, e.pk])
            self.assertContains(self.client.get(url), "بله، کامل حذف شود")    # confirm page first
            self.assertTrue(Expense.objects.filter(pk=e.pk).exists())
            r = self.client.post(url, {"confirm": "1", "reason": "اشتباه"})
            self.assertEqual(r.status_code, 302)
            self.assertFalse(Expense.objects.filter(pk=e.pk).exists())
            self.assertFalse(ExpenseReview.objects.filter(expense_id=e.pk).exists())
            self.assertEqual(finance.computed_balance(src, D), bal0)          # recomputed
            log = AuditLog.objects.get(action="expense.hard_delete", object_id=str(e.pk))
            self.assertEqual((log.actor, log.before["expense"]["amount"]), (self.mgr[code], 800_000))
            self.assertIn("حذف کامل هزینه", log.summary)
            # another branch's manager: 404
            other = next(c for c in BRANCHES if c != code)
            self.login(self.mgr[other])
            e2 = self.expense(loc, src, 100_000, "یخ")
            self.assertEqual(self.client.post(reverse("branch:expense_delete", args=[code, e2.pk]),
                                              {"confirm": "1"}).status_code, 404)
            self.assertTrue(Expense.objects.filter(pk=e2.pk).exists())

    def test_owner_deletes_expense_with_central_payment_both_go_debt_follows(self):
        loc = self.locs["shahrara"]
        src, _ = self.bank_source(loc)
        debt0 = self.branch_debt(loc)
        self.login(self.mgr["shahrara"])
        r = self.client.post("/branch/shahrara/central/payments/direct/", {
            "method": "card", "source": src.pk, "date": DI, "amount": "3,000,000", "note": "قسط"})
        self.assertEqual(r.status_code, 302)
        p = CentralPayment.objects.get(location=loc)
        e = p.expense
        self.assertEqual(self.branch_debt(loc), debt0 - 3_000_000)
        self.login(self.owner)
        url = reverse("branch:expense_delete", args=["shahrara", e.pk])
        self.assertContains(self.client.get(url), "پرداخت به مرکزی")          # linked record listed
        self.assertEqual(self.client.post(url, {"confirm": "1"}).status_code, 302)
        self.assertFalse(Expense.objects.filter(pk=e.pk).exists())
        self.assertFalse(CentralPayment.objects.filter(pk=p.pk).exists())
        self.assertEqual(self.branch_debt(loc), debt0)
        log = AuditLog.objects.get(action="expense.hard_delete")
        self.assertEqual(len(log.before["central_payments"]), 1)

    def test_delete_supplier_barat_expense_removes_barat_and_payment(self):
        loc = self.locs["fatemi"]
        src, _ = self.bank_source(loc)
        debt0 = self.branch_debt(loc)
        kind, doc = parties.pay_supplier(req(self.mgr["fatemi"]), location=loc, source=src, counterparty=self.ghasemi,
                                         target="central", day=D, amount=2_000_000, note="", client_token="t037-b1")
        self.assertEqual(kind, "central")
        b = Barat.objects.get(pk=doc.pk)
        e, cp_id = b.expense, b.central_payment_id
        self.assertEqual(self.branch_debt(loc), debt0 - 2_000_000)
        self.login(self.mgr["fatemi"])
        from unittest import mock
        with mock.patch("django.utils.timezone.localdate", return_value=D):   # T-038: managers delete only today/yesterday
            r = self.client.post(reverse("branch:expense_delete", args=["fatemi", e.pk]), {"confirm": "1"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Barat.objects.filter(pk=b.pk).exists())
        self.assertFalse(CentralPayment.objects.filter(pk=cp_id).exists())
        self.assertFalse(Expense.objects.filter(pk=e.pk).exists())
        self.assertEqual(self.branch_debt(loc), debt0)


class ReviewerGapTests(Base):
    """finance-reviewer WARNs on T-037 (W1, W2, W6)."""

    def save(self, loc, shift, pos_amount):
        manual = {f.code: 0 for f in CashFieldDef.objects.filter(location=loc, is_active=True,
                                                                 kind=CashFieldDef.Kind.MANUAL)}
        manual[field_code(loc, R.POS)] = pos_amount
        return branch_services.save_closing(req(self.owner), location=loc, closing=None, business_date=D, shift=shift,
                                            manual_values=manual, new_receivables=[], payments=[], note="")

    def test_legacy_day_with_three_reports_stays_editable(self):
        loc = self.locs["shahin"]
        for shift, amount in ((1, 1_000_000), (2, 2_000_000), (3, 3_000_000)):
            self.save(loc, shift, amount)
        self.login(self.owner)
        pos = field_code(loc, R.POS)
        r = self.client.post("/branch/shahin/cash/save/", grid_post(loc, D, **{f"c3_f_{pos}": "3,100,000"}))
        self.assertEqual(r.status_code, 302, r.content.decode()[:600])
        c = CashClosing.objects.get(location=loc, shift=3)
        self.assertEqual(branch_services.closing_amounts(c)[pos], 3_100_000)

    def test_receivable_in_calculated_column_refused_and_covered_rule_kept(self):
        loc = self.locs["fatemi"]
        self.login(self.mgr["fatemi"])
        self.save(loc, 1, 1_000_000)
        self.save(loc, 2, 2_000_000)                                       # جمع = calculated now
        r = self.client.post("/branch/fatemi/cash/save/", grid_post(loc, D, rc_a3="50,000"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "این ستون خودکار است")
        self.assertFalse(Receivable.objects.filter(location=loc).exists())
        loc2 = self.locs["shahrara"]
        self.save(loc2, 3, 3_000_000)                                      # «کل شیفت» live
        self.login(self.mgr["shahrara"])
        pos = field_code(loc2, R.POS)
        r = self.client.post("/branch/shahrara/cash/save/", grid_post(loc2, D, rc_a1="50,000",
                                                                      **{f"c1_f_{pos}": "1,000,000"}))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "یک بار شمرده شود")                          # «__covered»
        self.assertFalse(Receivable.objects.filter(location=loc2).exists())

    def test_barat_delete_audit_holds_everything(self):
        loc = self.locs["shahin"]
        src, _ = self.bank_source(loc)
        kind, doc = parties.pay_supplier(req(self.mgr["shahin"]), location=loc, source=src, counterparty=self.ghasemi,
                                         target="central", day=D, amount=1_500_000, note="", client_token="t037-b2")
        e = Barat.objects.get(pk=doc.pk).expense
        branch_services.hard_delete_expense(req(self.owner), e, "آزمون")
        log = AuditLog.objects.get(action="expense.hard_delete")
        self.assertEqual((len(log.before["barats"]), len(log.before["central_payments"])), (1, 1))
        self.assertEqual(log.before["expense"]["amount"], 1_500_000)
        self.assertIn("review", log.before)
        self.assertIn("attachments_unlinked", log.before)
        self.assertEqual(log.before["reason"], "آزمون")
