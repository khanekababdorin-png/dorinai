"""T-008 (owner 1405/09/23): on ALL THREE branches (shared template/engine)
1. tab «گزارش صندوق»: Jalali date picker + daily sales of that month up to the picked day + month-to-date total;
2. tab «خرج‌کردها و موجودی کارت‌ها»: an expense form inside each source card with the source pre-set;
3. tab «طرف‌حساب‌ها»: an inline «ثبت فاکتور» per account using the existing invoice service.
A manager sees only its own branch; a pre-set source / account cannot be swapped for another branch's."""
import datetime

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch import services
from apps.branch.models import CashClosing, Expense, ExpenseReview, PaymentSource
from apps.branch.tests import PW
from apps.core import jalali
from apps.core.models import Location
from apps.parties import services as ps
from apps.parties.models import CounterpartyEntry

BRANCHES = ("shahin", "shahrara", "fatemi")
TODAY = timezone.localdate()
D = datetime.timedelta
OPEN = dict(BRANCH_BACKFILL_FROM=(TODAY - D(days=40)).isoformat(), BRANCH_BACKFILL_UNTIL=(TODAY + D(days=3)).isoformat())


def req(user):
    return type("R", (), {"user": user, "META": {}})()


@override_settings(**OPEN)
class Base(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("t8_owner", password=PW, role=Role.OWNER)
        self.locs = {c: Location.objects.get(code=c) for c in BRANCHES}
        self.mgrs = {c: User.objects.create_user(f"t8_{c}", password=PW, role=Role.BRANCH_MANAGER, location=loc)
                     for c, loc in self.locs.items()}

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"),
                                          {"username": user.username, "password": PW}).status_code, 302)

    def post_closing(self, code, day, shift=3):
        """A generic closing for ANY branch: every manual field of that branch gets 1,000,000 (fields read from config)."""
        loc = self.locs[code]
        data = {"business_date": jalali.format_input(day), "shift": str(shift), "note": ""}
        for f in services.closing_fields(loc):
            if f.kind == "manual":
                data[f"f_{f.code}"] = "1000000"
        r = self.client.post(f"/branch/{code}/closings/new/?shift={shift}", data)
        self.assertEqual(r.status_code, 302, (code, getattr(r, "context", None) and r.context.get("form") and r.context["form"].errors))
        return CashClosing.objects.get(location=loc, business_date=day, shift=shift)


class MonthSalesTests(Base):
    def test_picker_month_rows_and_total_on_every_branch(self):
        start = jalali.month_start(TODAY)
        days = [TODAY] + ([TODAY - D(days=1)] if TODAY - D(days=1) >= start else [])
        for code, loc in self.locs.items():
            self.login(self.mgrs[code])
            page = self.client.get(f"/branch/{code}/").content.decode()
            self.assertIn('class="datechip', page, code)               # T-055: date chip (input.jdate) replaces daynav
            self.assertIn("داده ثبت نشده", page.split('id="month-sales"', 1)[1], code)   # no closing -> never zero
            closings = [self.post_closing(code, d) for d in days]
            expected = sum(services.closing_sales(c) for c in closings)
            m = services.month_sales(loc, TODAY)
            self.assertEqual((m.start, m.total, len(m.rows)), (start, expected, len(days)), code)
            page = self.client.get(f"/branch/{code}/").content.decode()
            month = page.split('id="month-sales"', 1)[1]
            self.assertIn(jalali.to_fa_digits(f"{expected:,}".replace(",", "٬")), month, code)
            self.assertIn("کامل" if m.complete else "ناقص", month, code)
            # picking an earlier day limits the list to that day
            r = self.client.get(f"/branch/{code}/?date={jalali.format_input(start - D(days=1))}")
            self.assertEqual(r.context["month"].day, start - D(days=1))
            self.assertEqual(r.context["month"].rows, [], code)       # previous month: none of these closings

    def test_missing_days_make_the_total_partial_and_future_is_refused(self):
        start = jalali.month_start(TODAY)
        self.login(self.mgrs["fatemi"])
        self.post_closing("fatemi", TODAY)
        m = services.month_sales(self.locs["fatemi"], TODAY)
        self.assertEqual(m.missing_days, (TODAY - start).days)
        self.assertEqual(m.complete, m.missing_days == 0)
        r = self.client.get(f"/branch/fatemi/?date={jalali.format_input(TODAY + D(days=2))}")
        self.assertEqual(r.context["day"], TODAY)                       # future date -> today

    def test_month_list_is_only_own_branch(self):
        self.login(self.mgrs["shahin"])
        self.post_closing("shahin", TODAY)
        self.login(self.mgrs["shahrara"])
        self.assertEqual(self.client.get("/branch/shahrara/").context["month"].rows, [])
        self.assertEqual(self.client.get("/branch/shahin/").status_code, 404)


class SourceExpenseFormTests(Base):
    def test_each_source_card_has_its_own_form_on_every_branch(self):
        for code, loc in self.locs.items():
            self.login(self.mgrs[code])
            page = self.client.get(f"/branch/{code}/sources/").content.decode()
            for src in PaymentSource.objects.filter(location=loc, is_active=True):
                self.assertIn(f'id="id_src{src.pk}_amount"', page, (code, src.name))
                self.assertIn(f'name="payment_source" value="{src.pk}"', page, (code, src.name))
            self.assertNotIn('id="id_payment_source"', page, code)     # the shared form with a source list is gone

    def test_saves_with_the_same_service_and_review(self):
        for code, loc in self.locs.items():
            self.login(self.mgrs[code])
            src = PaymentSource.objects.filter(location=loc, is_active=True).first()
            r = self.client.post(f"/branch/{code}/expenses/new/", {
                "next": "sources", "payment_source": src.pk, "expense_date": jalali.format_input(TODAY),
                "expense_time": "10:00", "amount": "250,000", "description": f"خرید {code}"})
            self.assertEqual(r.status_code, 302, code)
            self.assertIn(f"/branch/{code}/sources/", r["Location"])
            e = Expense.objects.get(description=f"خرید {code}")
            self.assertEqual((e.location, e.payment_source, e.amount, e.created_by), (loc, src, 250_000, self.mgrs[code]))
            self.assertEqual(ExpenseReview.objects.get(expense=e).location, loc)   # same owner review as before

    def test_another_branchs_source_is_refused(self):
        self.login(self.mgrs["shahrara"])
        foreign = PaymentSource.objects.filter(location=self.locs["fatemi"], is_active=True).first()
        r = self.client.post("/branch/shahrara/expenses/new/", {
            "next": "sources", "payment_source": foreign.pk, "expense_date": jalali.format_input(TODAY),
            "expense_time": "10:00", "amount": "1000", "description": "تقلب"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Expense.objects.filter(description="تقلب").exists())
        self.assertEqual(self.client.post("/branch/fatemi/expenses/new/", {"payment_source": foreign.pk}).status_code, 404)


class InlineInvoiceTests(Base):
    def setUp(self):
        super().setUp()
        self.accs = {c: ps.open_branch_account(req(self.owner), location=loc, name=f"تره‌بار {loc.name}")
                     for c, loc in self.locs.items()}

    def test_inline_invoice_on_every_branch_updates_the_balance(self):
        for code, acc in self.accs.items():
            self.login(self.mgrs[code])
            # (Superseded 1405/09/26 (2026-12-17), T-047: the list shows only names; «+ فاکتور» is at the top of the
            # account's page. The posting path below is unchanged.)
            page = self.client.get(f"/branch/{code}/suppliers/").content.decode()
            self.assertIn(f'href="/branch/{code}/suppliers/{acc.pk}/"', page, code)
            ledger = self.client.get(f"/branch/{code}/suppliers/{acc.pk}/").content.decode()
            self.assertIn(f"/branch/{code}/suppliers/{acc.pk}/entry/?kind=invoice", ledger, code)
            before = ps.account(acc).invoices
            r = self.client.post(f"/branch/{code}/suppliers/{acc.pk}/entry/", {
                "next": "suppliers", "kind": "invoice", "entry_date": jalali.format_input(TODAY),
                "amount": "3,000,000", "description": "فاکتور سبزی", "external_ref": "F-1"})
            self.assertEqual(r.status_code, 302, code)
            self.assertTrue(r["Location"].endswith(f"/branch/{code}/suppliers/"), code)
            self.assertEqual(ps.account(acc).invoices, before + 3_000_000, code)
            e = CounterpartyEntry.objects.get(account=acc)
            self.assertEqual((e.kind, e.created_by), ("invoice", self.mgrs[code]))

    def test_other_branch_account_is_404_and_not_listed(self):
        self.login(self.mgrs["shahin"])
        other = self.accs["fatemi"]
        page = self.client.get("/branch/shahin/suppliers/").content.decode()
        self.assertNotIn(f"/suppliers/{other.pk}/entry/", page)
        r = self.client.post(f"/branch/shahin/suppliers/{other.pk}/entry/", {
            "next": "suppliers", "kind": "invoice", "entry_date": jalali.format_input(TODAY), "amount": "1000"})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(CounterpartyEntry.objects.filter(account=other).exists())
