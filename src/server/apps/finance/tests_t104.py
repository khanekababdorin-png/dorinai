"""T-104 (owner, 1405/10/09 (2026-12-30), D-123) — part 1: real exit amounts of persons only for the owner; everyone
else ÷ the share; the comparison (red, «برای برابر شدن») unchanged. Part 3b: goods exits from central by the central
manager. Invented amounts only (chosen so that the real figure and the per-share figure differ)."""
from decimal import Decimal as D

from django.urls import reverse

from apps.branch.services import BusinessError
from apps.core import jalali
from apps.core.templatetags.fa import rial as rial_filter
from apps.warehouse.tests_t093a import req
from . import exitshare, goods, services as fin, shares
from .models import GoodsExit
from .tests_t100 import T100Base

M_REAL, F_REAL, O_REAL, H_REAL = 9_000_009, 4_000_004, 2_500_025, 1_500_015
M_OPEN = 60_000_006                       # M's withdrawals before the start (an «earlier months» figure)


def forms_of(n):
    """Every way a figure could be written into a page."""
    return {str(n), f"{n:,}", str(rial_filter(n))}


class Base(T100Base):
    def setUp(self):
        super().setUp()
        self.start = jalali.month_start(self.today)
        self.ex(self.shahin, "M", M_REAL)
        self.ex(self.br["shahrara"], "F", F_REAL)
        self.ex(self.shahin, "O", O_REAL)
        self.ex(self.fatemi, "H", H_REAL)
        self.open_at(self.g1, self.start, {"M": M_OPEN})
        self.open_at(self.g2, self.start)
        self.open_at(self.g3, self.start)

    def page(self, user, url):
        self.login(user)
        r = self.client.get(url, follow=True)
        return r.status_code, r.content.decode()

    def assert_hidden(self, body, *figures):
        for n in figures:
            for t in forms_of(n):
                self.assertNotIn(t, body, f"real figure {n} written as {t!r}")


class UnitTests(Base):
    def test_units_are_the_share_weights(self):
        u = exitshare.Units()
        self.assertEqual([u.unit(c) for c in "AFM"], [1, 2, 3])
        self.assertEqual(u.unit("AFM"), 6)
        self.assertEqual((u.unit("O"), u.unit("H")), (25, 15))
        self.assertEqual((u.unit("AFM", self.shahin), u.unit("AFMO", self.shahin)), (75, 100))
        self.assertEqual((u.unit("AFM", self.fatemi), u.unit("AFMH", self.fatemi)), (85, 100))
        self.assertEqual(u.unit("M", self.shahin), 3)                       # one partner: their own share
        self.assertEqual(u.per_share(300, "M"), 100)                         # the owner's example
        self.assertIsNone(u.unit("C"))                                       # no share → never shown

    def test_comparison_is_identical_for_owner_and_others(self):
        for g in (self.g1, self.g2, self.g3):
            v = shares.view(g, self.today)
            p = shares.public_view(v)
            self.assertEqual([(r.red, r.need) for r in v.rows], [(r.red, r.need) for r in p.rows])
            self.assertEqual([r.month_share for r in p.rows],
                             [shares._rial(__import__("fractions").Fraction(r.month, r.weight)) for r in v.rows])

    def test_red_because_of_earlier_months(self):
        """F takes more per share THIS month than M; M is red only because of the earlier months (the opening); others
        still see M red with «بیشترین برداشت، با ماه‌های قبل»."""
        self.ex(self.shahin, "F", 10_000_010)                  # F this month 14 000 014 → ÷2 = 7 000 007 > M 3 000 003
        v = shares.view(self.g1, self.today)
        r = {x.side.letters: x for x in v.rows}
        self.assertGreater(r["F"].month / 2, r["M"].month / 3)
        self.assertTrue(r["M"].red)                                          # because of the opening
        status, body = self.page(self.partner, reverse("exits:shares"))
        self.assertIn("بیشترین برداشت، با ماه‌های قبل", body)


class SharesPageTests(Base):
    def test_partner_and_branch_persons_see_only_per_share(self):
        for user, figures in ((self.partner, (M_REAL, F_REAL, O_REAL, H_REAL, M_OPEN, M_OPEN + M_REAL)),
                              (self.partner_f, (M_REAL, F_REAL, M_OPEN)),
                              (self.o_mgr, (O_REAL, M_REAL)),
                              (self.h_mgr, (H_REAL,))):
            with self.subTest(user=user.username):
                status, body = self.page(user, reverse("exits:shares"))
                self.assertEqual(status, 200)
                self.assert_hidden(body, *figures)
                for word in ("جمع برداشت", "برداشت ماه‌های قبل", "هر سهم"):
                    self.assertNotIn(word, body)
                self.assertIn("برداشت این ماه (به نسبت سهم)", body)
        status, body = self.page(self.partner, reverse("exits:shares"))
        for n in (M_REAL // 3, F_REAL // 2, O_REAL // 25, H_REAL // 15):
            self.assertIn(str(rial_filter(n)), body)

    def test_owner_sees_everything_and_the_records(self):
        status, body = self.page(self.owner, reverse("exits:shares"))
        self.assertEqual(status, 200)
        for n in (M_REAL, M_OPEN, M_OPEN + M_REAL):
            self.assertIn(str(rial_filter(n)), body)
        self.assertIn("جمع برداشت", body)
        self.assertIn("برداشت‌های این ماه", body)                            # the records on tap

    def test_central_manager_and_accountant_and_others_404(self):
        for u in (self.cm, self.acct, self.mgr["shahrara"]):
            self.assertEqual(self.page(u, reverse("exits:shares"))[0], 404)

    def test_settings_note_beside_month_first(self):
        start = self.start + __import__("datetime").timedelta(days=3)
        self.ex(self.shahin, "A", 111, day=self.start)
        self.open_at(self.g1, start)
        status, body = self.page(self.owner, reverse("exits:share_settings", args=["dorin"]))
        self.assertIn("فقط وقتی این خروج‌ها در مبلغ‌ها نیامده‌اند", body)


class HomeWindowTests(Base):
    def test_home_window_per_share_for_everyone_but_the_owner(self):
        locs = [self.shahin, self.fatemi, self.br["shahrara"]]
        hx = fin.home_exits(self.partner, self.today, locs)
        self.assertTrue(hx.per_share)
        self.assertTrue(all(x.amount is None for x in hx.rows))              # dropped from the object
        m = next(x for x in hx.rows if x.title == "M")
        self.assertEqual(m.shown, M_REAL // 3)
        o = next(x for x in hx.rows if x.title == "O")
        self.assertEqual(o.shown, O_REAL // 25)
        own = fin.home_exits(self.o_mgr, self.today, [self.shahin])
        self.assertEqual(own.total, O_REAL // 25)
        self.assertEqual(own.others_total, round(D(M_REAL) / 75))            # «خروج درین» ÷ Dorin's 75
        owner = fin.home_exits(self.owner, self.today, locs)
        self.assertFalse(owner.per_share)
        self.assertEqual(next(p for p in owner.people if p[0] == "M")[2], M_REAL)

    def test_home_page_never_sends_the_real_amounts(self):
        for user, figures in ((self.partner, (M_REAL, F_REAL, O_REAL, H_REAL)), (self.o_mgr, (O_REAL, M_REAL)),
                              (self.h_mgr, (H_REAL,))):
            with self.subTest(user=user.username):
                status, body = self.page(user, "/home/")
                self.assertEqual(status, 200)
                self.assert_hidden(body, *figures)
        status, body = self.page(self.owner, "/home/")
        self.assertIn(str(rial_filter(M_REAL)), body)

    def test_full_access_manager_per_share(self):
        u = self.mgr["shahrara"]
        u.exit_access = "full"
        u.save()
        hx = fin.home_exits(u, self.today, [self.br["shahrara"]])
        self.assertEqual(hx.total, F_REAL // 6 + (1 if F_REAL % 6 * 2 >= 6 else 0))     # A + F + M ÷ 6
        status, body = self.page(u, "/home/")
        self.assert_hidden(body, F_REAL)

    def test_live_change_shows_at_once(self):
        """A new, edited, voided exit: the per-share figure follows on the next read (nothing stored)."""
        e = self.ex(self.shahin, "M", 300)
        rows = {r.label: r for r in shares.public_view(shares.view(self.g1, self.today)).rows}
        m_label = shares.side_label(self.g1.sides.get(letters="M"))
        self.assertEqual(rows[m_label].month_share, (M_REAL + 300) // 3)
        e.amount = 600
        e.save()
        rows = {r.label: r for r in shares.public_view(shares.view(self.g1, self.today)).rows}
        self.assertEqual(rows[m_label].month_share, (M_REAL + 600) // 3)
        e.is_void = True
        e.save()
        rows = {r.label: r for r in shares.public_view(shares.view(self.g1, self.today)).rows}
        self.assertEqual(rows[m_label].month_share, M_REAL // 3)
        e.is_void = False
        e.save()
        rows = {r.label: r for r in shares.public_view(shares.view(self.g1, self.today)).rows}
        self.assertEqual(rows[m_label].month_share, (M_REAL + 600) // 3)


class GoodsPerShareTests(Base):
    def setUp(self):
        super().setUp()
        self.purchase(self.d[5], 100)
        self.cnt(self.d[4], 5)

    def test_goods_value_only_for_the_owner(self):
        g = goods.save(req(self.partner), letter="M", item=self.plain, day=self.today, qty=D(2))   # not 3: 3 kg ÷ 3 = 1 kg price
        self.assertIsNotNone(g.value)
        status, body = self.page(self.partner, reverse("exits:goods"))
        self.assert_hidden(body, g.value, g.unit_price)
        self.assertIn("به نسبت سهم", body)
        status, body = self.page(self.owner, reverse("exits:goods"))
        self.assertIn(str(rial_filter(g.value)), body)


class CentralManagerGoodsTests(Base):
    """Part 3b (owner approved): the central manager records A / F / M goods from central — never O / H, never a value."""
    def setUp(self):
        super().setUp()
        self.purchase(self.d[5], 100)
        self.cnt(self.d[4], 5)

    def test_records_a_f_m_only_from_central(self):
        self.assertEqual([c for c, _ in goods.choices_for(self.cm)], ["A", "F", "M"])
        before = self.total()
        for c in "AFM":
            g = goods.save(req(self.cm), letter=c, item=self.plain, day=self.today, qty=D(1))
            self.assertEqual(g.location, self.kitchen)
        self.assertEqual(self.total(), before - 3)                            # central stock goes down
        for c in "OH":
            with self.assertRaises(BusinessError):
                goods.save(req(self.cm), letter=c, item=self.plain, day=self.today, qty=D(1))

    def test_no_future_day_and_window(self):
        import datetime
        with self.assertRaises(BusinessError):
            goods.save(req(self.cm), letter="A", item=self.plain, day=self.today + datetime.timedelta(days=1), qty=D(1))

    def test_void_own_only_owner_any(self):
        own = goods.save(req(self.cm), letter="A", item=self.plain, day=self.today, qty=D(1))
        other = goods.save(req(self.partner), letter="F", item=self.plain, day=self.today, qty=D(1))
        self.assertTrue(goods.can_void(self.cm, own))
        self.assertFalse(goods.can_void(self.cm, other))
        with self.assertRaises(BusinessError):
            goods.void(req(self.cm), other, "اشتباه")
        goods.void(req(self.cm), own, "اشتباه")
        self.assertTrue(goods.can_void(self.owner, other))

    def test_sees_central_goods_without_any_value_and_nothing_else(self):
        g = goods.save(req(self.partner), letter="M", item=self.plain, day=self.today, qty=D(2))
        status, body = self.page(self.cm, reverse("exits:goods"))
        self.assertEqual(status, 200)
        self.assertIn(self.plain.name, body)
        self.assert_hidden(body, g.value, g.unit_price, g.value // 3)
        for url in (reverse("exits:shares"),):
            self.assertEqual(self.page(self.cm, url)[0], 404)
        self.assertIsNone(fin.home_exits(self.cm, self.today, [self.shahin]))
        branch_goods = GoodsExit.objects.create(location=self.fatemi, title="H", item=self.plain,
                                                exit_date=self.today, unit="kg", qty=1, created_by=self.owner)
        self.assertFalse(goods.visible(self.cm, GoodsExit.objects.filter(pk=branch_goods.pk)).exists())

    def test_direct_post_for_o_is_refused(self):
        self.login(self.cm)
        r = self.client.post(reverse("exits:goods"), {"title": "O", "item": self.plain.pk,
                                                     "exit_date": jalali.format_input(self.today), "qty": "1"})
        self.assertFalse(GoodsExit.objects.filter(title="O").exists())
        self.assertIn(r.status_code, (200, 404))

    def test_accountant_and_branch_managers_unchanged(self):
        self.assertEqual(goods.choices_for(self.acct), [])
        self.assertEqual(goods.choices_for(self.mgr["shahrara"]), [])
        self.assertEqual([c for c, _ in goods.choices_for(self.o_mgr)], ["O"])
        self.assertEqual([c for c, _ in goods.choices_for(self.h_mgr)], ["H"])

    def test_link_on_the_warehouse_page(self):
        from apps.warehouse.home_views import exit_links
        self.assertTrue(any(x["url"] == reverse("exits:goods") for x in exit_links(self.cm)))
        self.assertFalse(any(x["url"] == reverse("exits:shares") for x in exit_links(self.cm)))
