"""T-036 (owner feedback, all three branches): cash report counterparty POS in two groups with a picker, owner
decisions on exits/expenses (the «تصمیم نامعتبر» cause), likely-duplicate expense warning, compact card rows.
Temporary test database only; invented amounts."""
from pathlib import Path

from django.conf import settings
from django.test import override_settings
from django.urls import reverse

from apps.branch import cash
from apps.branch.models import Expense, ExpenseReview, PersonAccount
from apps.core import jalali
from apps.finance import services as finance
from apps.finance.models import ExitReview
from apps.parties import services as parties
from apps.parties.tests_t013_flow import BRANCHES, D, Base, req

DI = jalali.format_input(D)


def card_url(loc, src, day=D):
    return f"/branch/{loc.code}/cards/{src.pk}/?date={jalali.format_input(day)}"


class CashGroupTests(Base):
    def branch_pos(self, loc):
        """A «طرف حساب خود شعبه» supplier and its «پوز X», through the branch page «پوزهای X»."""
        cp = parties.create_counterparty(req(self.owner), name=f"قصابی آزمون {loc.code}", scope="branch", location=loc)
        acc = parties.supplier_accounts(cp, loc)[0]
        pa = PersonAccount.objects.filter(location=loc, account=acc).first()
        if pa is None:
            self.login(self.owner)                                  # T-093c (D-111): «پوزهای X» = owner only
            r = self.client.post(f"/branch/{loc.code}/pos-x/new/", {"account": str(acc.pk), "pos_name": ""})
            self.assertEqual(r.status_code, 302, r.content.decode()[:500])
            pa = PersonAccount.objects.get(location=loc, account=acc)
            self.login(self.mgr[loc.code])
        return pa

    def test_two_groups_only_rows_with_amount_shown_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            central_pa, branch_pa = self.ghasemi_pos(loc), self.branch_pos(loc)
            grid = cash.cash_grid(loc, D)
            rows = {r.key: r for r in grid.rows}
            self.assertEqual(rows[f"p_{central_pa.pk}_x"].group, "central")
            self.assertEqual(rows[f"p_{branch_pa.pk}_x"].group, "branch")
            self.assertFalse(rows[f"p_{central_pa.pk}_x"].shown)           # no amount yet: not listed
            groups = [r for r in grid.rows if r.kind == "group"]
            self.assertEqual([g.label for g in groups], ["پوز طرف‌حساب شعبه", "پوز طرف‌حساب مرکزی"])
            self.assertIn(f"p_{central_pa.pk}_x", [o["key"] for o in groups[1].options])
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/cash/?date={DI}").content.decode()
            self.assertIn('data-pos-pick="central"', page)
            self.assertIn('data-pos-pick="branch"', page)
            self.assertRegex(page, rf'data-row="p_{central_pa.pk}_x"[^>]*class="[^"]*is-hidden')
            # a saved amount -> the row is listed (and removable), the money logic is unchanged
            self.save_closing(loc, central_pa)
            grid = cash.cash_grid(loc, D)
            row = next(r for r in grid.rows if r.key == f"p_{central_pa.pk}_x")
            self.assertTrue(row.shown)
            page = self.client.get(f"/branch/{code}/cash/?date={DI}").content.decode()
            self.assertIn(f'data-pos-remove="p_{central_pa.pk}_x"', page)

    def test_picked_row_is_saved_through_the_same_form(self):
        loc = self.locs["fatemi"]
        branch_pa = self.branch_pos(loc)
        self.login(self.mgr["fatemi"])
        grid = cash.cash_grid(loc, D)
        data = {"date": DI, "open_row": f"p_{branch_pa.pk}_x"}
        for row in grid.rows:
            for c in row.cells:
                if c.name:
                    data[c.name] = ""
        data[f"c3_p_{branch_pa.pk}_x"] = "5,000,000"
        r = self.client.post("/branch/fatemi/cash/save/", data)
        self.assertEqual(r.status_code, 302, r.content.decode()[:800])
        row = next(r for r in cash.cash_grid(loc, D).rows if r.key == f"p_{branch_pa.pk}_x")
        self.assertTrue(row.shown)
        self.assertEqual(next(c.value for c in row.cells if c.col == 3), 5_000_000)


class DecisionTests(Base):
    def test_submit_guard_keeps_the_clicked_button(self):
        """Cause of «تصمیم نامعتبر»: the double-submit guard disabled the clicked button, so its name/value
        (decision=approved) was not sent. The guard now copies it into a hidden field."""
        js = (Path(settings.BASE_DIR) / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("data-submitter-copy", js)
        self.assertIn("e.submitter", js)

    def test_exit_counts_at_once_no_pending_label(self):
        """T-087 (D-102, supersedes T-036 «every exit pending»): no approval step, no «در انتظار تأیید» on the card."""
        for code in BRANCHES:
            loc = self.locs[code]
            from apps.finance import cards
            src = next((s for s in cards.card_sources(loc) if s.is_active and finance.exit_titles(loc, source=s)), None)
            self.assertIsNotNone(src, code)
            titles = finance.exit_titles(loc, source=src)
            ex = finance.save_exit(req(self.mgr[code]), location=loc, source=src, day=D, title=titles[0][0],
                                   amount=300_000)
            own = finance.save_exit(req(self.owner), location=loc, source=src, day=D, title=titles[0][0],
                                    amount=200_000)
            self.assertFalse(ExitReview.objects.filter(exit__in=[ex, own]).exists())
            self.login(self.mgr[code])
            page = self.client.get(card_url(loc, src)).content.decode()
            self.assertNotIn("در انتظار تأیید", page)
            self.assertNotIn("تأیید مالک", page)

    def test_expense_stays_unreviewed(self):
        loc = self.locs["shahin"]
        src, _ = self.bank_source(loc)
        self.login(self.mgr["shahin"])
        self.client.post(f"/branch/shahin/cards/{src.pk}/save/", {"action": "expense", "date": DI, "category": "نان",
                                                                  "amount": "700,000"})
        rv = ExpenseReview.objects.get(expense__location=loc)
        self.assertEqual(rv.status, ExpenseReview.Status.PENDING)        # «بررسی‌نشده», never marked approved
        self.login(self.owner)
        self.assertEqual(self.client.post(f"/owner/expense-reviews/{rv.pk}/decide/", {"decision": "rejected"}).status_code, 404)
        rv.refresh_from_db()
        self.assertEqual(rv.status, ExpenseReview.Status.PENDING)


@override_settings(PREWARN_ENABLED=True)            # T-104: the duplicate is a warning of core.prewarn
class DuplicateTests(Base):
    def test_card_duplicate_warns_with_recorder_then_saves_on_confirm_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            save = f"/branch/{code}/cards/{src.pk}/save/"
            data = {"action": "expense", "date": DI, "category": "گوشت", "description": "گوشت گوسفندی",
                    "amount": "4,000,000"}
            self.login(self.owner)
            self.assertEqual(self.client.post(save, data).status_code, 302)
            self.login(self.mgr[code])
            r = self.client.post(save, dict(data, description="گوشت"))          # same day + card + amount
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, "احتمالاً این هزینه قبلاً ثبت شده است")
            self.assertContains(r, self.owner.label)
            # T-104 part 3e (D-123): the duplicate is one warning of THE shared window (core.prewarn)
            self.assertContains(r, "ثبت با همین مقدار")
            self.assertEqual(Expense.objects.filter(location=loc).count(), 1)  # not saved yet, never blocked
            r = self.client.post(save, dict(data, description="گوشت", warn_ok=r.context["prewarn"].token))
            self.assertEqual(r.status_code, 302)
            self.assertEqual(Expense.objects.filter(location=loc).count(), 2)
            # another amount -> no warning
            self.assertEqual(self.client.post(save, dict(data, amount="4,100,000")).status_code, 302)
            # compact rows with the recorder's name on each
            page = self.client.get(card_url(loc, src)).content.decode()
            self.assertEqual(page.count('class="entry-row"'), 3)
            self.assertIn(self.owner.label, page)
            self.assertIn(self.mgr[code].label, page)

    def test_branch_expense_form_duplicate_warning(self):
        loc = self.locs["shahrara"]
        src, _ = self.bank_source(loc)
        self.expense(loc, src, 900_000, "نوشابه")
        self.login(self.owner)
        url = reverse("branch:expense_create", args=["shahrara"])
        data = {"expense_date": DI, "expense_time": "12:00", "amount": "900,000", "description": "نوشابه",
                "payment_source": src.pk, "source_note": ""}
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "احتمالاً این هزینه قبلاً ثبت شده است")
        self.assertContains(r, self.mgr["shahrara"].label)
        self.assertEqual(Expense.objects.filter(location=loc).count(), 1)
        r = self.client.post(url, dict(data, warn_ok=r.context["prewarn"].token))      # T-107d: the shared window
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Expense.objects.filter(location=loc).count(), 2)


class ReviewerGapTests(Base):
    """finance-reviewer WARNs on T-036: removal through the same form, no warning for void / other-branch rows."""

    def test_remove_then_save_supersedes_the_row_and_its_barat(self):
        from apps.branch.models import CashClosingPersonLine
        loc = self.locs["shahin"]
        pa = self.ghasemi_pos(loc)
        c = self.save_closing(loc, pa)
        self.assertEqual(self.branch_debt(loc), -120_000_000)
        self.login(self.mgr["shahin"])
        data = {"date": DI, "open_row": f"p_{pa.pk}_x"}
        for row in cash.cash_grid(loc, D).rows:
            for cell in row.cells:
                if cell.name:
                    data[cell.name] = cell.raw
        data[f"c3_p_{pa.pk}_x"] = ""                                        # «✕ حذف» empties the row
        r = self.client.post("/branch/shahin/cash/save/", data)
        self.assertEqual(r.status_code, 302, r.content.decode()[:800])
        self.assertFalse(CashClosingPersonLine.objects.filter(closing=c, superseded_at__isnull=True).exists())
        self.assertTrue(CashClosingPersonLine.objects.filter(closing=c, superseded_at__isnull=False).exists())  # kept
        self.assertEqual(self.branch_debt(loc), 0)                          # its automatic barat followed
        row = next(r for r in cash.cash_grid(loc, D).rows if r.key == f"p_{pa.pk}_x")
        self.assertFalse(row.shown)

    def test_no_duplicate_warning_for_void_or_other_branch(self):
        from apps.branch import services as branch_services
        shahin, fatemi = self.locs["shahin"], self.locs["fatemi"]
        src, _ = self.bank_source(shahin)
        e = self.expense(shahin, src, 650_000, "یخ")
        self.assertEqual(branch_services.likely_duplicate_expenses(shahin, D, src, 650_000), [e])
        self.assertEqual(branch_services.likely_duplicate_expenses(fatemi, D, src, 650_000), [])  # other branch
        e.is_void = True
        e.save(update_fields=["is_void"])
        self.assertEqual(branch_services.likely_duplicate_expenses(shahin, D, src, 650_000), [])  # void
