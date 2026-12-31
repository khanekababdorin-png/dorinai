"""T-100 (owner): goods exits, the share balance of exits, messages for partners, the cash report «توضیحات», the
central-expenses window. Invented data only."""
import datetime
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.models import CashDayNote, Expense, PaymentSource
from apps.branch.services import BusinessError
from apps.central import services as central
from apps.core import jalali
from apps.core.models import AuditLog, DeletedRecord
from apps.owner import delete as od
from apps.warehouse import services as wsvc
from apps.warehouse.models import Item
from apps.warehouse.tests_t093a import PW, req
from apps.warehouse.tests_t093b import Base as StockBase
from . import goods, services as fin, shares
from .models import ExitReview, GoodsExit, ShareGroup, ShareOpening, SourceExit


def jd(y, m, d):
    return jalali.parse(f"{y}/{m:02d}/{d:02d}")


class T100Base(StockBase):
    def setUp(self):
        super().setUp()
        self.shahin, self.fatemi = self.br["shahin"], self.br["fatemi"]
        self.partner.exit_letter = "A"
        self.partner.save()
        self.partner_f = User.objects.create_user("t_pf100", password=PW, role=Role.PARTNER, exit_letter="F")
        self.o_mgr = self.mgr["shahin"]
        self.o_mgr.exit_access, self.o_mgr.exit_letter = "own", "O"
        self.o_mgr.save()
        self.h_mgr = self.mgr["fatemi"]
        self.h_mgr.exit_access, self.h_mgr.exit_letter = "own", "H"
        self.h_mgr.save()
        self.g1 = ShareGroup.objects.get(code="dorin")
        self.g2 = ShareGroup.objects.get(code="branch-o")
        self.g3 = ShareGroup.objects.get(code="branch-h")

    def src(self, loc):
        return (PaymentSource.objects.filter(location=loc, is_active=True).exclude(kind=PaymentSource.Kind.OTHER)
                .order_by("sort_order", "id").first())

    def ex(self, loc, title, amount, day=None, **kw):
        return SourceExit.objects.create(location=loc, source=self.src(loc), exit_date=day or self.today, title=title,
                                         amount=amount, created_by=self.owner, **kw)

    def side(self, group, letters):
        return group.sides.get(letters=letters)

    def open_at(self, group, start, amounts=None):
        amounts = amounts or {}
        return shares.set_opening(req(self.owner), group, start_date=start,
                                  amounts={s.pk: amounts.get(s.letters, 0) for s in group.sides.all()})

    def rows(self, group, day=None):
        v = shares.view(group, day or self.today)
        return v, {r.side.letters: r for r in v.rows}


class ShareBalanceTests(T100Base):
    def test_groups_and_weights_are_settings(self):
        self.assertEqual([(s.letters, s.weight) for s in self.g1.sides.all()], [("A", 1), ("F", 2), ("M", 3)])
        self.assertEqual([(s.letters, s.weight) for s in self.g2.sides.all()], [("O", 25), ("AFM", 75)])
        self.assertEqual([(s.letters, s.weight) for s in self.g3.sides.all()], [("H", 15), ("AFM", 85)])
        self.assertEqual((self.g2.location, self.g3.location), (self.shahin, self.fatemi))

    def test_group1_example(self):
        """M 300, F 150, A 40 → per share 100, 75, 40; M red, F needs 50 more, A 60 more (over all branches)."""
        start = jalali.month_start(self.today)
        self.open_at(self.g1, start)
        self.ex(self.shahin, "M", 200)
        self.ex(self.fatemi, "M", 100)
        self.ex(self.br["shahrara"], "F", 150)
        self.ex(self.fatemi, "A", 40)
        v, r = self.rows(self.g1)
        self.assertEqual([(r[c].total, r[c].per_share, r[c].red, r[c].need) for c in "AFM"],
                         [(40, 40, False, 60), (150, 75, False, 50), (300, 100, True, 0)])
        self.assertFalse(v.level)

    def test_group2_and_group3_examples(self):
        start = jalali.month_start(self.today)
        self.open_at(self.g2, start)
        self.open_at(self.g3, start)
        self.ex(self.shahin, "O", 100)
        self.ex(self.shahin, "A", 100)
        self.ex(self.shahin, "F", 100)
        self.ex(self.shahin, "M", 100)                     # Dorin = A + F + M in Shahin = 300 → level
        self.ex(self.fatemi, "M", 999)                     # another branch: not in group 2
        v, r = self.rows(self.g2)
        self.assertTrue(v.level)
        self.assertEqual((r["O"].total, r["AFM"].total), (100, 300))
        self.assertFalse(any(x.red for x in v.rows))
        self.ex(self.fatemi, "H", 15)
        v, r = self.rows(self.g3)                          # Dorin in Fatemi = 999 vs H 15 → Dorin red
        self.assertTrue(r["AFM"].red)
        self.assertEqual(r["H"].need, round(D(999) / 85 * 15 - 15))

    def test_not_counted_central_void_rejected_and_goods_only_in_group1(self):
        start = jalali.month_start(self.today)
        for g in (self.g1, self.g2):
            self.open_at(g, start)
        self.ex(self.fatemi, "C", 5000)                                   # «خروج مرکزی»
        self.ex(self.shahin, "A", 700, is_void=True)                      # deleted / voided
        rej = self.ex(self.shahin, "F", 800)
        ExitReview.objects.create(exit=rej, location=self.shahin, status=ExitReview.Status.REJECTED)
        GoodsExit.objects.create(location=self.kitchen, title="A", item=self.plain, exit_date=self.today, unit="kg",
                                 qty=D(1), unit_price=50, value=50, created_by=self.owner)
        GoodsExit.objects.create(location=self.kitchen, title="M", item=self.plain, exit_date=self.today, unit="kg",
                                 qty=D(1), created_by=self.owner)          # no price: never zero, «ناقص»
        v, r = self.rows(self.g1)
        self.assertEqual((r["A"].total, r["F"].total, r["M"].total), (50, 0, 0))
        self.assertEqual(r["M"].unpriced, 1)
        v2, r2 = self.rows(self.g2)
        self.assertEqual(r2["AFM"].total, 0)                              # goods from central: group 1 only

    def test_no_opening_shows_withdrawals_only(self):
        self.ex(self.shahin, "M", 300)
        v, r = self.rows(self.g1)
        self.assertFalse(v.balanced)
        self.assertEqual(r["M"].month, 300)
        self.assertIsNone(r["M"].total)
        self.assertFalse(any(x.red for x in v.rows))

    def test_month_change_carries_and_opening_amounts(self):
        this = jalali.month_start(self.today)
        prev_month_day = this - datetime.timedelta(days=5)
        start = jalali.month_start(prev_month_day)
        self.open_at(self.g1, start, {"A": 10, "F": 0, "M": 0})
        self.ex(self.shahin, "M", 300, day=prev_month_day)                # last month
        self.ex(self.shahin, "F", 50)                                     # this month
        v, r = self.rows(self.g1)
        self.assertEqual((r["M"].before, r["M"].month, r["M"].total), (300, 0, 300))
        self.assertEqual((r["A"].before, r["A"].total), (10, 10))
        self.assertEqual((r["F"].before, r["F"].month, r["F"].total), (0, 50, 50))
        self.assertTrue(r["M"].red)
        self.assertEqual(r["F"].need, 150)                                # 100 × 2 − 50
        v0, r0 = self.rows(self.g1, prev_month_day)                       # the month before: only that month
        self.assertEqual((r0["M"].before, r0["M"].month), (0, 300))

    def test_opening_edit_logged_and_undo(self):
        a = self.open_at(self.g1, jalali.month_start(self.today), {"A": 5})
        b = self.open_at(self.g1, jalali.month_start(self.today), {"A": 7})
        a.refresh_from_db()
        self.assertIsNotNone(a.superseded_at)
        self.assertEqual(shares.current_opening(self.g1).amount_of(self.side(self.g1, "A")), 7)
        shares.undo_opening(req(self.owner), self.g1)
        cur = shares.current_opening(self.g1)
        self.assertTrue(cur.is_undo)
        self.assertEqual(cur.amount_of(self.side(self.g1, "A")), 5)
        shares.undo_opening(req(self.owner), self.g1)
        self.assertIsNone(shares.current_opening(self.g1))
        self.assertEqual(AuditLog.objects.filter(action__startswith="share.opening").count(), 4)
        self.assertEqual(ShareOpening.objects.count(), 3)                # nothing deleted
        with self.assertRaises(PermissionDenied):
            shares.set_opening(req(self.partner), self.g1, start_date=self.today, amounts={})
        with self.assertRaises(PermissionDenied):
            shares.set_weights(req(self.partner), self.g1, {})
        del b

    def test_weights_owner_only(self):
        s = self.side(self.g1, "A")
        shares.set_weights(req(self.owner), self.g1, {s.pk: 2})
        s.refresh_from_db()
        self.assertEqual(s.weight, 2)
        self.assertTrue(AuditLog.objects.filter(action="share.weights").exists())
        with self.assertRaises(BusinessError):
            shares.set_weights(req(self.owner), self.g1, {s.pk: 0})

    def test_access_per_role(self):
        self.assertEqual(len(shares.groups_for(self.owner)), 3)
        self.assertEqual(len(shares.groups_for(self.partner)), 3)
        self.assertEqual([g.code for g in shares.groups_for(self.o_mgr)], ["branch-o"])
        self.assertEqual([g.code for g in shares.groups_for(self.h_mgr)], ["branch-h"])
        for u in (self.cm, self.acct, self.mgr["shahrara"]):
            self.assertEqual(shares.groups_for(u), [])
        url = reverse("exits:shares")
        self.open_at(self.g2, jalali.month_start(self.today))
        self.ex(self.shahin, "A", 110)
        self.ex(self.shahin, "F", 230)
        self.login(self.o_mgr)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual([v.group.code for v in r.context["views"]], ["branch-o"])
        labels = [x.label for x in r.context["views"][0].rows]
        self.assertEqual(labels, [labels[0], "درین"])                     # Dorin = ONE sum, never A / F / M
        html = r.content.decode()
        self.assertNotIn("۳۴۰", html)                                     # T-104 (D-123): real amounts = owner only
        self.assertIn("۵", html)                                          # Dorin 340 ÷ 75 = 4.5 → 5 (per share)
        self.assertNotIn("۱۱۰", html)
        self.assertNotIn("۲۳۰", html)
        self.assertEqual(self.client.get(reverse("exits:share_settings", args=["branch-o"])).status_code, 404)
        for u in (self.cm, self.acct, self.mgr["shahrara"]):
            self.login(u)
            self.assertEqual(self.client.get(url).status_code, 404)
        self.login(self.partner)
        self.assertEqual(len(self.client.get(url).context["views"]), 3)
        self.assertEqual(self.client.post(reverse("exits:share_settings", args=["dorin"]),
                                          {"form": "weights"}).status_code, 404)
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse("exits:share_settings", args=["dorin"])).status_code, 200)


class GoodsExitTests(T100Base):
    def setUp(self):
        super().setUp()
        self.purchase(self.d[5], 100)                     # a purchase → a price exists
        self.cnt(self.d[4], 5)                            # a complete count: 50 kg at central (the stock base)
        self.before_money = self.money()

    def test_partner_takes_from_central_stock_down_value_stored(self):
        price = goods.unit_price(self.plain, self.today)
        self.assertIsNotNone(price)
        before = self.total()
        g = goods.save(req(self.partner), letter="A", item=self.plain, day=self.today, qty=D("2.5"))
        self.assertEqual(g.location, self.kitchen)
        self.assertEqual((g.unit_price, g.value), (price, round(D("2.5") * price)))
        self.assertEqual(self.total(), before - D("2.5"))
        self.assertEqual(self.money(), self.before_money)          # no debt, no balance changed
        self.assertTrue(AuditLog.objects.filter(action="goods_exit.create").exists())
        ex = fin.home_exits(self.owner, self.today, [self.shahin, self.fatemi, self.br["shahrara"]])
        a = next(p for p in ex.people if p[0] == "A")
        self.assertEqual(a[2], g.value)
        self.assertTrue(any(getattr(x, "is_goods", False) for x in a[3]))

    def test_no_price_saved_without_value(self):
        new = wsvc.save_item(req(self.owner), None, name="کالای بدون قیمت", unit=Item.Unit.KG, group=Item.Group.COLD)
        g = goods.save(req(self.partner), letter="F", item=new, day=self.today, qty=D(1))
        self.assertIsNone(g.value)
        ex = fin.home_exits(self.owner, self.today, [self.shahin, self.fatemi, self.br["shahrara"]])
        self.assertEqual(ex.unpriced, 1)
        self.assertEqual(next(p for p in ex.people if p[0] == "F")[2], 0)        # never counted as a number
        self.login(self.owner)
        self.assertIn("بدون قیمت", self.client.get(reverse("exits:goods")).content.decode())

    def test_who_records(self):
        self.assertEqual([c for c, _ in goods.choices_for(self.owner)], ["A", "F", "M", "O", "H"])
        self.assertEqual([c for c, _ in goods.choices_for(self.partner)], ["A", "F", "M", "O", "H"])
        self.assertEqual([c for c, _ in goods.choices_for(self.o_mgr)], ["O"])
        self.assertEqual([c for c, _ in goods.choices_for(self.h_mgr)], ["H"])
        for u in (self.acct, self.mgr["shahrara"]):
            self.assertEqual(goods.choices_for(u), [])
        # T-104 part 3b (owner, D-123): the central manager now records A / F / M from central (tests_t104)
        self.assertEqual([c for c, _ in goods.choices_for(self.cm)], ["A", "F", "M"])
        with self.assertRaises(BusinessError):
            goods.save(req(self.o_mgr), letter="A", item=self.plain, day=self.today, qty=D(1))
        with self.assertRaises(BusinessError):
            goods.save(req(self.o_mgr), letter="H", item=self.plain, day=self.today, qty=D(1))
        with self.assertRaises(BusinessError):
            goods.save(req(self.cm), letter="O", item=self.plain, day=self.today, qty=D(1))

    def test_branch_person_from_own_branch_no_central_debt(self):
        g = goods.save(req(self.h_mgr), letter="H", item=self.plain, day=self.today, qty=D(1))
        self.assertEqual(g.location, self.fatemi)
        self.assertEqual(self.money(), self.before_money)
        from apps.warehouse import stock
        s = stock.load(self.fatemi, [self.plain])[self.plain.pk]       # Fatemi's stock is on (warehouse/0007)
        self.assertTrue(any(m.kind == "goods" and m.pk == g.pk for m in s.moves))
        self.assertEqual(self.total(), self.s().state(self.today).total)      # central unchanged by a branch exit
        seen_o = goods.visible(self.o_mgr, GoodsExit.objects.all())
        self.assertFalse(seen_o.exists())                                      # another branch's person

    def test_delete_restore_and_void(self):
        before = self.total()
        g = goods.save(req(self.partner), letter="M", item=self.plain, day=self.today, qty=D(3))
        batch = od.delete_record(req(self.owner), g)
        self.assertEqual(self.total(), before)
        ex = fin.home_exits(self.owner, self.today, [self.shahin])
        self.assertEqual(next(p for p in ex.people if p[0] == "M")[2], 0)
        od.restore(req(self.owner), batch)
        self.assertEqual(self.total(), before - 3)
        self.assertTrue(DeletedRecord.objects.filter(batch=batch, restored_at__isnull=False).exists())
        with self.assertRaises(BusinessError):
            goods.void(req(self.partner_f), g, "اشتباه")          # not its writer
        goods.void(req(self.partner), g, "اشتباه")
        self.assertEqual(self.total(), before)
        self.assertEqual(self.money(), self.before_money)

    def test_existing_figures_identical(self):
        """Real flows first (an item invoice, partner exits, «خروج مرکزی»), then every T-100 action: every debt and
        balance stays identical; only the stock moves, by exactly the goods taken."""
        from apps.finance.services import computed_balance
        self.sell(self.d[3], 1)                                          # an item invoice → Fatemi owes central
        self.ex(self.fatemi, "A", 400_000)
        self.ex(self.fatemi, "C", 250_000)
        srcs = list(PaymentSource.objects.filter(location__in=[self.fatemi, self.shahin]))

        def figures():
            return (self.money(), [computed_balance(s, self.today) for s in srcs],
                    [central.balance(b).balance for b in self.br.values()])
        before, stock_before = figures(), self.total()
        self.assertNotEqual(before[0][-2:], [0, 0])                       # real debts are compared
        goods.save(req(self.partner), letter="A", item=self.plain, day=self.today, qty=D(2))
        goods.save(req(self.h_mgr), letter="H", item=self.plain, day=self.today, qty=D(1))
        self.open_at(self.g1, jalali.month_start(self.today))
        shares.set_weights(req(self.owner), self.g1, {self.side(self.g1, "A").pk: 1})
        self.login(self.h_mgr)
        self.client.post(reverse("branch:cash_note", args=["fatemi"]), {"date": jalali.format_input(self.today),
                                                                        "text": "آزمون"})
        self.assertEqual(figures(), before)
        self.assertEqual(self.total(), stock_before - 2)

    def test_stock_history_hides_the_person_from_others(self):
        """finance review: the stock timeline names the person only for users who see that person's exits."""
        from apps.core.names import letter_name
        from apps.warehouse import stock
        goods.save(req(self.partner), letter="M", item=self.plain, day=self.today, qty=D(1))
        goods.save(req(self.h_mgr), letter="H", item=self.plain, day=self.today, qty=D(1))

        def goods_rows(place, user):
            s = stock.load(place, [self.plain])[self.plain.pk]
            return [r for r in stock.history(s, user) if r["kind"] == "goods"]
        r = goods_rows(self.kitchen, self.acct)[0]
        self.assertEqual((r["what"], r["note"], r["by"]), ("برداشت کالا", "", None))
        # T-104 part 3b (D-123): the central manager now sees who took central goods (same visibility as the list)
        self.assertEqual(goods_rows(self.kitchen, self.cm)[0]["note"], letter_name("M"))
        r = goods_rows(self.kitchen, self.owner)[0]
        self.assertEqual(r["note"], letter_name("M"))
        mgr = self.mgr["fatemi"]
        mgr.exit_access, mgr.exit_letter = "none", ""
        mgr.save()
        r = goods_rows(self.fatemi, mgr)[0]
        self.assertEqual((r["note"], r["by"]), ("", None))
        self.assertEqual(r["text"], stock.amount_text(D(1), sign="−"))        # the amount stays

    def test_goods_page_post(self):
        self.login(self.partner)
        r = self.client.post(reverse("exits:goods"), {"title": "A", "item": self.plain.pk, "qty": "۱٫۵",
                                                      "exit_date": jalali.format_input(self.today), "client_token": "x1"})
        self.assertEqual(r.status_code, 302)
        self.client.post(reverse("exits:goods"), {"title": "A", "item": self.plain.pk, "qty": "1.5",
                                                  "exit_date": jalali.format_input(self.today), "client_token": "x1"})
        self.assertEqual(GoodsExit.objects.count(), 1)                         # a double submit = one record


class MessagesTests(T100Base):
    def test_partner_sees_all_with_replies_without_touching_unread(self):
        from apps.files import messaging
        from apps.files.models import MessageRecipient
        m = messaging.send(type("R", (), {"user": self.cm, "META": {}})(), to=[self.owner], text="سلام از مرکزی")
        reply = messaging.reply(type("R", (), {"user": self.owner, "META": {}})(), m, text="پاسخ مالک")
        self.login(self.partner)
        r = self.client.get(reverse("msgs:all"))
        self.assertEqual(r.status_code, 200)
        r = self.client.get(reverse("msgs:detail", args=[m.pk]))
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("پاسخ مالک", html)
        self.assertIn("سلام از مرکزی", html)
        self.assertTrue(MessageRecipient.objects.get(message=reply, user=self.cm).read_at is None)   # still unread
        self.assertTrue(MessageRecipient.objects.get(message=m, user=self.owner).read_at is not None)  # replied
        for u in (self.mgr["fatemi"], self.acct):
            self.login(u)
            self.assertEqual(self.client.get(reverse("msgs:detail", args=[m.pk])).status_code, 404)
            self.assertEqual(self.client.get(reverse("msgs:all")).status_code, 404)
        self.login(self.cm)
        self.assertEqual(self.client.get(reverse("msgs:detail", args=[m.pk])).status_code, 200)   # its own


class CashNoteTests(T100Base):
    def test_note_saved_versioned_visible_no_amounts(self):
        url = reverse("branch:cash", args=["fatemi"])
        q = jalali.format_input(self.yday)
        before = self.money()
        self.login(self.h_mgr)
        self.client.post(reverse("branch:cash_note", args=["fatemi"]), {"date": q, "text": "برق قطع بود"})
        self.client.post(reverse("branch:cash_note", args=["fatemi"]), {"date": q, "text": "برق دو ساعت قطع بود"})
        self.assertEqual(CashDayNote.objects.filter(location=self.fatemi, business_date=self.yday).count(), 2)
        self.assertEqual(CashDayNote.objects.get(location=self.fatemi, business_date=self.yday,
                                                 superseded_at__isnull=True).text, "برق دو ساعت قطع بود")
        for u in (self.owner, self.partner, self.h_mgr):
            self.login(u)
            self.assertIn("برق دو ساعت قطع بود", self.client.get(f"{url}?date={q}").content.decode())
        self.login(self.acct)
        self.assertNotIn("برق دو ساعت قطع بود", self.client.get(f"{url}?date={q}").content.decode())
        self.assertEqual(self.client.post(reverse("branch:cash_note", args=["fatemi"]),
                                          {"date": q, "text": "x"}).status_code, 403)
        self.assertEqual(self.money(), before)
        self.assertEqual(AuditLog.objects.filter(action="cash_note.save").count(), 2)
        self.login(self.o_mgr)                                                   # another branch: 404
        self.assertEqual(self.client.post(reverse("branch:cash_note", args=["fatemi"]),
                                          {"date": q, "text": "x"}).status_code, 404)


class CentralCostsTests(T100Base):
    def test_every_kind_once_balance_unchanged(self):
        from apps.central.models import CentralPayment
        from apps.home.services import central_costs
        fat = self.fatemi
        bal_before = central.balance(fat).balance
        src = self.src(fat)
        self.ex(fat, "C", 1000)                                                   # «خروج مرکزی»
        rent = Expense.objects.create(location=fat, expense_date=self.today, amount=5000, payment_source=src,
                                      description="اجاره مرکزی", category="متفرقه", created_by=self.owner,
                                      expense_time="12:00")
        CentralPayment.objects.create(location=fat, paid_on=self.today, amount=5000, source_kind="expense",
                                      expense=rent, created_by=self.owner)
        direct = Expense.objects.create(location=fat, expense_date=self.today, amount=9000, payment_source=src,
                                        description="واریز", category=central.DIRECT_CATEGORY, created_by=self.owner,
                                        expense_time="12:00")
        CentralPayment.objects.create(location=fat, paid_on=self.today, amount=9000, source_kind="expense",
                                      expense=direct, auto_expense=True, created_by=self.owner)
        cc = {c.location.code: c for c in central_costs(self.today, [fat, self.shahin])}
        self.assertEqual(cc["fatemi"].total, 6000)                     # rent + «خروج مرکزی»; never the direct payment
        # the debt moved exactly as before (the window only reads); nothing new in the balance
        self.assertEqual(central.balance(fat).balance, bal_before - 1000 - 5000 - 9000)
