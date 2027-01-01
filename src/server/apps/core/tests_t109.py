"""T-109: a page reads each thing once. What must stay true:
1. a figure read for many records together = the same figure worked out one record at a time, by the plain rule written
   out here (`plain_*`: the reading before T-109);
2. nothing is kept between two pages: the next page after any change shows the new figure;
3. the number of queries of the main pages has a ceiling and does not grow with counterparties, goods or days."""
import datetime
import io
import re
from decimal import Decimal as D

from django.core.management import call_command
from django.db import connection
from django.db.models import Sum
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.branch import cash, expense_flags, services as bs
from apps.branch.models import CashClosing, PaymentSource
from apps.central import services as cs
from apps.core.money import format_amount
from apps.finance import services as fs
from apps.parties import services as ps
from apps.parties.models import CounterpartyEntry as CE, PartyAccount
from apps.warehouse import pricing, purchases as wp, services as ws, stock, swap
from apps.warehouse.models import Item
from .tests_t109_data import M, VERSION, build, req


def plain_account(acc, as_of=None):
    """(payments, invoices, every payment, write-offs, returns) of one account: its records added one by one."""
    op = acc.openings.filter(superseded_at__isnull=True).first()
    sums = dict.fromkeys(("pay", "inv", "all", "off", "ret"), 0)

    def add(key, day, amount):
        if as_of is not None and day > as_of:
            return
        if key == "pay":
            sums["all"] += amount
        if op is None or day >= op.start_date:
            sums[key] += amount
    from apps.branch.models import CashClosingPersonLine
    from apps.parties.models import Barat
    for line in CashClosingPersonLine.objects.filter(account=acc, superseded_at__isnull=True, closing__is_void=False):
        if not CashClosingPersonLine.objects.filter(pk=line.pk).filter(bs.covered_split_q()).exists():
            add("pay", line.closing.business_date, line.amount)
    kinds = {CE.Kind.PAYMENT: ("pay", 1), CE.Kind.INVOICE: ("inv", 1), CE.Kind.WRITEOFF_UP: ("off", 1),
             CE.Kind.WRITEOFF_DOWN: ("off", -1), CE.Kind.SUPPLIER_RETURN: ("ret", 1)}
    for e in CE.objects.filter(account=acc, is_void=False):
        if e.kind in kinds:
            key, sign = kinds[e.kind]
            add(key, e.entry_date, sign * e.amount)
    for b in Barat.objects.filter(account=acc, is_void=False, expense__isnull=False, expense__is_void=False):
        add("pay", b.barat_date, b.amount)
    return tuple(sums.values())


@override_settings(PILOT_SOFT_RULES=True)          # as on the server (D-040)
class SameFigures(TestCase):
    """One big data set, read only."""

    @classmethod
    def setUpTestData(cls):
        cls.x = build(days=32, employees=3, passwords=False)

    def test_every_account_together_equals_record_by_record(self):
        accs = list(PartyAccount.objects.select_related("counterparty", "location"))
        self.assertGreater(len(accs), 25)
        for day in (None, self.x.today, self.x.days[3], self.x.days[17], self.x.days[-1], self.x.days[-1] - datetime.timedelta(days=9)):
            many = ps.accounts(accs, day)
            for acc in accs:
                a = many[acc.pk]
                got = (a.payments, a.invoices, a.payments_all, a.writeoffs, a.returns)
                self.assertEqual(got, plain_account(acc, day), (acc.pk, day))
                self.assertEqual(ps.account(acc, day).balance, a.balance)

    def test_debt_lists_hold_the_same_balances(self):
        rows = ps.central_supplier_debts(self.x.today).rows + [
            r for d in ps.branches_supplier_debts(list(self.x.br.values()), with_inactive_balances=True).values() for r in d.rows]
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r.balance, ps.account(r.acc).balance if r.acc.location_id else ps.account(r.acc, self.x.today).balance)

    def test_branch_balances_with_central_and_card_allowances(self):
        locs = list(self.x.br.values())
        for day in (self.x.today, self.x.days[6], self.x.days[25]):
            many = cs.balances(locs, day)
            for loc in locs:
                self.assertEqual(vars(many[loc.pk]), vars(cs.balance(loc, day)))
        sources = list(PaymentSource.objects.filter(location__in=locs))
        many = bs.card_allowances(sources)
        for s in sources:
            self.assertEqual(many.get(s.pk), bs.card_allowances([s]).get(s.pk))

    def test_cards_page_equals_the_direct_sums(self):
        for s in PaymentSource.objects.filter(location__in=self.x.br.values()):
            op = fs.current_opening(s)
            for day in (self.x.today, self.x.days[10], self.x.days[20]):
                st = fs.source_status(s, day)
                if not (op and day < op.start_date):
                    self.assertEqual((st.inflow, st.expenses, st.exits, st.supplier),
                                     fs.source_totals(s, day, op.start_date if op else None))
                self.assertEqual(st.computed, fs.computed_balance(s, day))
                real = fs.current_real(s, day)
                self.assertEqual(st.real, real.amount if real else None)

    def test_reports_together_equal_the_windows_and_the_stored_rows(self):
        closings = list(CashClosing.objects.filter(is_void=False))
        many = bs.figures_many(closings)
        spans = [(loc, self.x.days[-1], self.x.today) for loc in self.x.br.values()]
        together = cash.cash_windows(spans)
        for loc, first, last in spans:
            alone = cash.CashWindow(loc, first, last)
            for day in self.x.days:
                self.assertEqual(vars(cash.day_total(loc, day, together[loc.pk])),
                                 vars(cash.day_total(loc, day, alone)))
        for c in closings:
            self.assertEqual(many[c.pk], together[c.location_id].figures(c))
            persons = c.person_lines.filter(superseded_at__isnull=True).aggregate(s=Sum("amount"))["s"] or 0
            paid_in = sum(v.amount for v in c.values.select_related("field") if v.field.role in ("pos", "deposit", "cash"))
            self.assertEqual(many[c.pk][1]["total_register"], persons + paid_in, c)

    def test_a_shorter_window_never_shows_days_of_another_branch(self):
        """The windows are read over the longest span: a branch asked for fewer days holds only its own days."""
        a, b = self.x.br["fatemi"], self.x.br["shahin"]
        w = cash.cash_windows([(a, self.x.days[20], self.x.today), (b, self.x.days[2], self.x.days[1])])
        self.assertTrue(w[a.pk].closings(self.x.days[10]))
        self.assertFalse(w[b.pk].closings(self.x.days[10]))
        self.assertIsNone(w[b.pk].file_total(self.x.days[10]))

    def test_expense_flags_leave_central_and_staff_payments_out(self):
        locs = list(self.x.br.values())
        week, history = expense_flags.candidates_and_history(locs, self.x.today, self.x.today)
        ids = {r["id"] for r in week} | {r["id"] for r in history}
        self.assertTrue(ids)
        from apps.branch.models import Expense
        bad = Expense.objects.filter(pk__in=ids)
        self.assertFalse(bad.filter(is_void=True).exists() or bad.filter(employee__isnull=False).exists())
        from apps.central.models import CentralPayment
        self.assertFalse(CentralPayment.objects.filter(expense_id__in=ids).exists())

    def test_the_duplicate_sentence_names_the_newest_earlier_record(self):
        """The rows keep the model's order (newest day first): the sentence reads the first match."""
        from apps.branch.models import Expense
        start, _ = expense_flags.week_of(self.x.today)
        older, day = start - datetime.timedelta(days=2), start - datetime.timedelta(days=1)
        rows = [Expense.objects.create(location=self.x.br["shahin"], expense_date=d, expense_time=datetime.time(9), amount=77 * M,
                                       description="خرید میز فلزی", payment_source=self.x.src["shahin"][0],
                                       created_by=self.x.owner) for d in (older, day, start)]
        flag = next(f for f in expense_flags.week_flags([self.x.br["shahin"]], self.x.today) if f.expense_id == rows[2].pk)
        week, history = expense_flags.candidates_and_history([self.x.br["shahin"]], start, start + datetime.timedelta(days=6))
        for part in (week, history):
            self.assertEqual([r["expense_date"] for r in part], sorted((r["expense_date"] for r in part), reverse=True))
        self.assertTrue(any(r["id"] == rows[2].pk for r in week) and flag)

    def test_goods_prices_and_stock(self):
        items = list(Item.objects.all())
        for day in (self.x.today, self.x.days[4], self.x.days[20]):
            versions, prices = pricing.versions_for(items, day), pricing.reference_prices(items, day)
            for it in items:
                live = [v for v in it.versions.all() if v.effective_date is None or v.effective_date <= day]
                live = max(live, key=lambda v: (v.effective_date or datetime.date.min, v.pk), default=None)
                self.assertEqual(versions[it.pk], live, it)
                self.assertEqual(prices[it.pk], pricing.reference_price(it, day))
        some = stock.stock_items()
        places = [self.x.kitchen, self.x.br["fatemi"], self.x.br["shahin"]]          # Shahrara: not switched on
        reader = stock.Reader(some)
        for place in places:
            shared, alone = reader.load(place), stock.load(place, some)
            for it in some:
                for day in (self.x.today, self.x.days[3], self.x.days[12]):
                    self.assertEqual(vars(shared[it.pk].state(day)), vars(alone[it.pk].state(day)), (place, it))
        groups = swap.groups()
        reports = swap.reports(groups, places)
        self.assertTrue(any(reports.values()))
        for g in groups:
            for place in places:
                one = swap.group_report(place, g)
                self.assertEqual(one and vars(one), reports[g.pk, place.pk] and vars(reports[g.pk, place.pk]))

    def test_goods_with_records(self):
        from apps.central.models import CentralInvoiceLine, CentralReturn
        from apps.finance.models import GoodsExit
        from apps.warehouse import models as wm, models_dishes as md
        ids = list(Item.objects.values_list("pk", flat=True))
        want = set()
        for model, f in ((wm.PurchaseLine, "item"), (CE, "stock_item"), (CentralReturn, "stock_item"), (wm.StockCount, "item"),
                         (wm.StockStart, "item"), (wm.StockWaste, "item"), (GoodsExit, "item"), (CentralInvoiceLine, "item"),
                         (md.DishRow, "item"), (md.KoobidehRow, "item")):
            want |= {i for i in ids if model.objects.filter(**{f: i}).exists()}
        self.assertTrue(want and len(want) < len(ids))
        self.assertEqual(stock.with_records(ids), want)

    def test_the_checks_find_nothing(self):
        for name in ("check_balances", "check_links"):
            out = io.StringIO()
            call_command(name, stdout=out, stderr=out)               # a difference raises CommandError
            self.assertNotIn("DIFFERENT", out.getvalue())


@override_settings(PILOT_SOFT_RULES=True)          # as on the server (D-040)
class NextPageShowsIt(TestCase):
    """LIVE UPDATE EVERYWHERE: after each kind of change the next page of every related place shows the new figure."""

    @classmethod
    def setUpTestData(cls):
        cls.x = build(days=16, employees=2, passwords=False)

    def text(self, user, url):
        self.client.force_login(user)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", " ", r.content.decode())))

    def assertBalance(self, acc, pages):
        pay, inv, _all, off, ret = plain_account(acc)
        op = acc.openings.filter(superseded_at__isnull=True).first()
        opening = {"we_owe": 1, "party_owes": -1, "settled": 0}[op.direction] * op.amount
        balance = opening + inv + off - pay - ret
        self.assertEqual(ps.account(acc).balance, balance)
        for user, url in pages:
            self.assertIn(format_amount(abs(balance)), self.text(user, url), (url, balance))

    def test_debts(self):
        x = self.x
        acc = x.branch_accs["fatemi"][-1]
        pages = [(x.owner, "/owner/"), (x.partner, "/home/"), (x.mgr["fatemi"], "/home/"), (x.owner, "/owner/parties/balances/"),
                 (x.mgr["fatemi"], "/branch/fatemi/suppliers/")]
        ps.set_opening(req(x.owner), acc=acc, direction="we_owe", amount=50 * M + 111, start_date=x.days[9], note="آزمون")
        self.assertBalance(acc, pages)
        e = ps.save_entry(req(x.owner), acc=acc, kind=CE.Kind.INVOICE, entry_date=x.days[1], amount=3 * M + 7, description="نو")
        self.assertBalance(acc, pages)
        ps.save_entry(req(x.owner), acc=acc, entry=e, kind=CE.Kind.INVOICE, entry_date=x.days[1], amount=4 * M + 9, description="ویرایش")
        self.assertBalance(acc, pages)
        ps.save_entry(req(x.owner), acc=acc, entry=e, kind=CE.Kind.INVOICE, entry_date=x.days[12], amount=4 * M + 9, description="قبل از شروع")
        self.assertBalance(acc, pages)                                  # moved before the opening: no longer counted
        ps.save_entry(req(x.owner), acc=acc, entry=e, kind=CE.Kind.INVOICE, entry_date=x.days[0], amount=4 * M + 9, description="برگشت")
        ps.void_entry(req(x.owner), e, "آزمون")
        self.assertBalance(acc, pages)

    def test_central_debts_of_the_accountant(self):
        x, acc = self.x, self.x.central_accs[1]
        pages = [(x.acct, "/accountant/central-debts/"), (x.owner, "/owner/"), (x.partner, "/home/")]
        ps.set_opening(req(x.owner), acc=acc, direction="we_owe", amount=70 * M + 333, start_date=x.days[9], note="آزمون")
        self.assertBalance(acc, pages)
        ps.save_entry(req(x.owner), acc=acc, kind=CE.Kind.INVOICE, entry_date=x.days[1], amount=3 * M + 7, description="نو")
        self.assertBalance(acc, pages)

    def test_branch_and_central(self):
        x, loc = self.x, self.x.br["shahin"]
        pages = [(x.owner, "/owner/"), (x.partner, "/home/"), (x.mgr["shahin"], "/home/"), (x.cm, "/central-office/shahin/"),
                 (x.mgr["shahin"], "/branch/shahin/central/")]

        def shown():
            amount = cs.balance(loc).balance
            for user, url in pages:
                self.assertIn(format_amount(abs(amount)), self.text(user, url), url)
            return amount
        before = shown()
        inv = cs.save_item_invoice(req(x.cm), location=loc, invoice_date=x.days[0], typed_amount=None,
                                   lines=[cs.LineInput(x.items["loin"].pk, 1, D("0.5"))])
        self.assertEqual(shown(), before)                               # waiting for the branch: not counted yet
        cs.confirm_invoice(req(x.mgr["shahin"]), inv)
        inv.refresh_from_db()
        self.assertNotEqual(shown(), before)
        self.assertEqual(abs(shown() - before), inv.amount)
        cs.void_invoice(req(x.owner), inv, "آزمون")
        self.assertEqual(shown(), before)

    def test_warehouse(self):
        x, it = self.x, self.x.items["thigh-boneless"]

        def now():
            q = stock.load(x.kitchen, [it])[it.pk].state(x.today).qty
            return q.total_text, [self.text(u, url) for u, url in ((x.owner, "/warehouse/central_kitchen/stock/?g=cold"),
                                                                  (x.cm, "/warehouse/central_kitchen/stock/?g=cold"), (x.owner, "/warehouse/all/?g=cold"))]
        q0, t0 = now()
        p = wp.save_purchase(req(x.cm), account=x.central_accs[0], day=x.days[0],
                             rows=[wp.RowInput(item_id=it.pk, qty=D(35), price=900_000)])
        q1, t1 = now()
        self.assertNotEqual(q0, q1)
        for text in t1:
            self.assertIn(q1, text)
        wp.void_purchase(req(x.owner), p, "آزمون")
        q2, t2 = now()
        self.assertEqual(q0, q2)
        for text in t2:
            self.assertIn(q0, text)

    def test_cash_report_and_card(self):
        x, loc = self.x, self.x.br["shahrara"]
        s = x.src["shahrara"][0]
        c = CashClosing.objects.filter(location=loc, is_void=False, shift=3).order_by("-business_date").first()
        day = c.business_date
        before = fs.source_status(s, x.today).computed
        sales = bs.figures_many([c])[c.pk][1]["sales"]
        url = reverse("branch:closing_list", args=[loc.code])
        self.assertIn(format_amount(sales), self.text(x.owner, url))
        bs.void_closing(req(x.owner), c, "آزمون")
        self.assertFalse(any(r["day"] == day for r in bs.sales_rows(CashClosing.objects.filter(location=loc))))
        self.assertLess(fs.source_status(s, x.today).computed, before)


PAGES = (                                    # (who, address, the most queries it may need)
    ("acct", "/accountant/", 90), ("owner", "/sales-analysis/", 45), ("partner", "/sales-analysis/part/look/", 45),      # T-110
    ("owner", "/owner/", 150), ("owner", "/warehouse/", 100), ("owner", "/central-office/fatemi/", 95),
    ("owner", "/warehouse/items/", 40), ("owner", "/owner/parties/", 40), ("owner", "/owner/sources/", 60),
    ("partner", "/home/", 115), ("fatemi", "/home/", 75), ("fatemi", "/branch/fatemi/cash/", 85),
    ("fatemi", "/branch/fatemi/closings/", 40), ("fatemi", "/branch/fatemi/central/", 75),
    ("fatemi", "/branch/fatemi/suppliers/", 40), ("cm", "/warehouse/", 105), ("cm", "/central-office/fatemi/", 90),
    ("cm", "/central-office/purchases/", 40), ("acct", "/accountant/central-debts/", 40),
    ("owner", "/warehouse/invoices/", 60), ("fatemi", "/warehouse/fatemi/invoices/", 60),          # T-110
    ("acct", "/warehouse/fatemi/invoices/new/", 60), ("fatemi", "/warehouse/fatemi/invoices/new/", 60),
    ("owner", "/warehouse/packs/", 30), ("owner", "/warehouse/compare/", 110))


@override_settings(PILOT_SOFT_RULES=True)          # as on the server (D-040)
class Ceilings(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.x = build(days=16, employees=2, passwords=False)

    def counts(self):
        who = {"owner": self.x.owner, "partner": self.x.partner, "cm": self.x.cm, "acct": self.x.acct, **self.x.mgr}
        out = {}
        for user, url, _ in PAGES:
            self.client.force_login(who[user])
            self.client.get(url)
            with CaptureQueriesContext(connection) as q:
                self.assertEqual(self.client.get(url).status_code, 200, url)
            out[user, url] = len(q)
        return out

    def test_queries_have_a_ceiling_and_do_not_grow(self):
        first = self.counts()
        self.assertEqual({k: n for (u, url, top), (k, n) in zip(PAGES, first.items()) if n > top}, {})
        self._twenty_more()
        self.assertEqual({k: (first[k], n) for k, n in self.counts().items() if n > first[k]}, {})

    def _twenty_more(self):
        """20 more counterparties per place, 20 more goods with a price and a purchase, 20 more (older) days."""
        x, o = self.x, req(self.x.owner)
        for i in range(20):
            for scope, loc in [("central", None)] + [("branch", b) for b in x.br.values()]:
                cp = ps.create_counterparty(o, name=f"تازه {scope} {loc.code if loc else ''} {i}", scope=scope, location=loc)
                acc = PartyAccount.objects.get(counterparty=cp)
                ps.set_opening(o, acc=acc, direction="we_owe", amount=M + i, start_date=x.days[5], note="آزمون")
                ps.save_entry(o, acc=acc, kind=CE.Kind.INVOICE, entry_date=x.days[i % 5], amount=2 * M + i, description="بار")
            it = ws.save_item(o, None, name=f"کالای تازه {i}", unit="kg", group=x.items["wing"].group, buy_unit="kg")
            ws.add_version(o, it, effective_date=x.days[-1], data={**VERSION, "purchase_price": 500_000 + i}, additive_rows=None)
            wp.save_purchase(req(x.cm), account=x.central_accs[0], day=x.days[i % 5],
                             rows=[wp.RowInput(item_id=it.pk, qty=D(10 + i), price=600_000)])
            old = x.days[-1] - datetime.timedelta(days=i + 1)
            for c, loc in x.br.items():
                like = next(cl for cl in x.closings if cl.location_id == loc.pk and cl.shift == 3)
                bs.save_closing(req(x.owner), location=loc, closing=None, business_date=old, shift=3, new_receivables=[],
                                manual_values={v.field.code: v.amount for v in like.values.select_related("field")},
                                payments=[], note="", person_lines=[])
                inv = cs.save_item_invoice(req(x.cm), location=loc, invoice_date=old, typed_amount=M,
                                           lines=[cs.LineInput(x.items["loin"].pk, 1, D("0.5"))])
                cs.confirm_invoice(req(x.mgr[c]), inv)
