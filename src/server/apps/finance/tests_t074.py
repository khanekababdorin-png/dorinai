"""T-074 (owner, D-093): exit access per user (Fatemi «H», Shahin «O» / none, Shahrara none, owner + partner full) on
every page and save, including direct links; and ONE live «موجودی واقعی» per card per day (database constraint).
Invented data only."""
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import ExitAccess, Role, User
from apps.branch.models import PaymentSource
from apps.branch.tests import PW
from apps.core import jalali
from apps.core.models import Location
from apps.finance import services
from apps.finance.models import SourceExit, SourceRealBalance


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class T074Base(TestCase):
    def setUp(self):
        self.locs = {c: Location.objects.get(code=c) for c in ("shahin", "shahrara", "fatemi")}
        self.owner = User.objects.create_user("t_owner74", password=PW, role=Role.OWNER)
        self.partner = User.objects.create_user("t_partner74", password=PW, role=Role.PARTNER)
        mk = lambda name, code, access=ExitAccess.NONE, letter="": User.objects.create_user(     # noqa: E731
            name, password=PW, role=Role.BRANCH_MANAGER, location=self.locs[code], exit_access=access, exit_letter=letter)
        self.fatemi = mk("t_fatemi74", "fatemi", ExitAccess.OWN, "H")
        self.shahin_o = mk("t_shahin_o74", "shahin", ExitAccess.OWN, "O")
        self.shahin_none = mk("t_shahin_n74", "shahin")
        self.shahrara = mk("t_shahrara74", "shahrara")
        self.today = timezone.localdate()
        self.src = {c: PaymentSource.objects.filter(location=l, is_active=True).exclude(exit_titles="")
                    .exclude(kind=PaymentSource.Kind.OTHER).order_by("sort_order", "id").first()
                    for c, l in self.locs.items()}
        # the owner records one exit of every title the source allows (amounts are all different)
        self.ex = {}
        amount = 1_000_000
        for code, src in self.src.items():
            for t in src.exit_titles:
                if t in (self.locs[code].exit_titles or ""):
                    amount += 111_000
                    self.ex[(code, t)] = services.save_exit(req(self.owner), location=self.locs[code], source=src,
                                                            day=self.today, title=t, amount=amount, note=f"یادداشت {t}")

    def login(self, user):
        self.client.logout()
        self.assertTrue(self.client.login(username=user.username, password=PW))

    def card(self, code):
        return self.client.get(reverse("finance:card", args=[code, self.src[code].pk])).content.decode()

    def hidden_sum(self, code, visible):
        return sum(x.amount for (c, t), x in self.ex.items() if c == code and t not in visible)


class ScopeRuleTests(T074Base):
    def test_scope_per_user(self):
        self.assertIsNone(services.exit_scope(self.owner))
        self.assertIsNone(services.exit_scope(self.partner))
        self.assertEqual(services.exit_scope(self.fatemi), frozenset({"H", "C"}))
        self.assertEqual(services.exit_scope(self.shahin_o), frozenset({"O", "C"}))
        self.assertEqual(services.exit_scope(self.shahin_none), frozenset())
        self.assertEqual(services.exit_scope(self.shahrara), frozenset())
        self.assertEqual(User._meta.get_field("exit_access").default, ExitAccess.NONE)   # a new manager sees nothing
        full = User.objects.create_user("t_full74", password=PW, role=Role.BRANCH_MANAGER, location=self.locs["fatemi"],
                                        exit_access=ExitAccess.FULL)
        self.assertIsNone(services.exit_scope(full))

    def test_exit_titles_filtered(self):
        loc, src = self.locs["fatemi"], self.src["fatemi"]
        self.assertEqual({c for c, _ in services.exit_titles(loc, source=src, user=self.fatemi)},
                         {"H", "C"} & set(src.exit_titles))
        self.assertEqual(services.exit_titles(self.locs["shahrara"], source=self.src["shahrara"], user=self.shahrara), [])
        self.assertEqual(len(services.exit_titles(loc, source=src, user=self.partner)),
                         len(services.exit_titles(loc, source=src)))


class CardPageTests(T074Base):
    def test_fatemi_sees_own_H_and_one_total(self):
        self.login(self.fatemi)
        page = self.card("fatemi")
        self.assertIn("خروج H", page)
        for t in "AFM":
            self.assertNotIn(f"خروج {t}", page)
            self.assertNotIn(f"یادداشت {t}", page)
        self.assertIn("خروج درین", page)
        hidden = self.hidden_sum("fatemi", {"H", "C"})
        from apps.finance import cards
        entries = cards.entries(
            self.locs["fatemi"], self.src["fatemi"], self.today, "/", user=self.fatemi)
        tot = [e for e in entries if e.kind == "exit_total"]
        self.assertEqual(len(tot), 1)
        self.assertEqual(tot[0].amount, hidden)
        self.assertEqual(tot[0].edit_url, "")
        # the form offers only H (and «خروج مرکزی» where configured)
        self.assertNotIn('<option value="A"', page)

    def test_balance_same_for_everyone(self):
        fig = services.card_day(self.src["fatemi"], self.today)
        all_exits = sum(x.amount for (c, _), x in self.ex.items() if c == "fatemi")
        self.assertEqual(fig.exits, all_exits)                   # computed figures include every exit
        from apps.core.templatetags.fa import rial
        for u in (self.owner, self.partner, self.fatemi):
            self.login(u)
            self.assertIn(str(rial(fig.computed)), self.card("fatemi"))

    def test_none_managers_see_no_exit(self):
        for user, code in ((self.shahrara, "shahrara"), (self.shahin_none, "shahin")):
            self.login(user)
            page = self.card(code)
            self.assertNotIn("خروج درین", page)
            self.assertNotIn("+ خروج", page)
            for t in "AFMOH":
                self.assertNotIn(f"خروج {t}", page)
            src_page = self.client.get(reverse("finance:sources", args=[code])).content.decode()
            self.assertNotIn("خروج‌های این روز", src_page)
            self.assertNotIn("خروج شرکا", src_page)

    def test_shahin_o_manager(self):
        self.login(self.shahin_o)
        page = self.card("shahin")
        self.assertIn("خروج O", page)
        self.assertIn("خروج درین", page)
        self.assertNotIn("خروج A", page)

    def test_partner_and_owner_see_every_exit(self):
        for u in (self.owner, self.partner):
            self.login(u)
            page = self.card("fatemi")
            for t in "AFMH":
                self.assertIn(f"خروج {t}", page)
            self.assertNotIn("خروج درین", page)
            self.assertIn("خروج شرکا", self.client.get(reverse("finance:sources", args=["fatemi"])).content.decode())


class DirectLinkTests(T074Base):
    def test_hidden_exit_links_refused(self):
        a = self.ex[("fatemi", "A")]
        self.login(self.fatemi)
        self.assertEqual(self.client.get(reverse("finance:exit_edit", args=["fatemi", a.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("finance:exit_void", args=["fatemi", a.pk])).status_code, 404)
        r = self.client.post(reverse("finance:exit_void", args=["fatemi", a.pk]), {"reason": "آزمون ابطال"})
        self.assertEqual(r.status_code, 404)
        a.refresh_from_db()
        self.assertFalse(a.is_void)
        self.assertIn(self.client.get(reverse("record_edit", args=["exit", a.pk])).status_code, (403, 404))
        # own exit H still works
        h = self.ex[("fatemi", "H")]
        self.assertEqual(self.client.get(reverse("finance:exit_edit", args=["fatemi", h.pk])).status_code, 200)

    def test_none_manager_links_refused(self):
        for user, code in ((self.shahrara, "shahrara"), (self.shahin_none, "shahin")):
            self.login(user)
            x = next(v for (c, _), v in self.ex.items() if c == code)
            self.assertEqual(self.client.get(reverse("finance:exit_new", args=[code, self.src[code].pk])).status_code, 404)
            self.assertEqual(self.client.get(reverse("finance:exit_edit", args=[code, x.pk])).status_code, 404)
            self.assertEqual(self.client.get(reverse("finance:exit_void", args=[code, x.pk])).status_code, 404)
            self.assertIn(self.client.get(reverse("record_edit", args=["exit", x.pk])).status_code, (403, 404))

    def test_post_hidden_title_not_saved(self):
        before = SourceExit.objects.count()
        for user, code, title in ((self.fatemi, "fatemi", "A"), (self.shahrara, "shahrara", "A"),
                                  (self.shahin_none, "shahin", "O"), (self.shahin_o, "shahin", "F")):
            self.login(user)
            self.client.post(reverse("finance:card_save", args=[code, self.src[code].pk]),
                             {"action": "exit", "date": jalali.format_input(self.today), "title": title,
                              "amount": "500000"})
            with self.assertRaises(services.BusinessError):
                services.save_exit(req(user), location=self.locs[code], source=self.src[code], day=self.today,
                                   title=title, amount=500_000)
        self.assertEqual(SourceExit.objects.count(), before)

    def test_own_letter_saved(self):
        self.login(self.fatemi)
        n = SourceExit.objects.filter(title="H").count()
        from apps.core import jalali
        self.client.post(reverse("finance:card_save", args=["fatemi", self.src["fatemi"].pk]),
                         {"action": "exit", "date": jalali.format_input(self.today), "title": "H", "amount": "500000"})
        self.assertEqual(SourceExit.objects.filter(title="H").count(), n + 1)

    def test_suggestions_never_show_hidden_notes(self):
        self.login(self.fatemi)
        r = self.client.get(reverse("core:suggest", args=["fatemi", "exit.note"]), {"q": "یادداشت"}).json()
        self.assertIn("یادداشت H", r["suggestions"])
        self.assertFalse({"یادداشت A", "یادداشت F", "یادداشت M", "یادداشت O"} & set(r["suggestions"]))
        self.login(self.owner)
        r = self.client.get(reverse("core:suggest", args=["fatemi", "exit.note"]), {"q": "یادداشت"}).json()
        self.assertGreater(len(r["suggestions"]), 1)


class UserFormTests(T074Base):
    def test_owner_sets_access_and_letter_checked(self):
        self.login(self.owner)
        url = reverse("accounts:user_edit", args=[self.shahin_none.pk])
        base = {"display_name": "", "role": Role.BRANCH_MANAGER, "location": self.locs["shahin"].pk}
        r = self.client.post(url, {**base, "exit_access": "own", "exit_letter": "H"})      # H is not a Shahin exit
        self.assertEqual(r.status_code, 200)
        self.shahin_none.refresh_from_db()
        self.assertEqual(self.shahin_none.exit_access, ExitAccess.NONE)
        r = self.client.post(url, {**base, "exit_access": "own", "exit_letter": "O"})
        self.assertEqual(r.status_code, 302)
        self.shahin_none.refresh_from_db()
        self.assertEqual((self.shahin_none.exit_access, self.shahin_none.exit_letter), ("own", "O"))
        # a manager can not reach the user form
        self.login(self.fatemi)
        self.assertIn(self.client.get(url).status_code, (403, 404, 302))


class RealBalanceTests(T074Base):
    def test_one_live_value_per_day(self):
        src = self.src["fatemi"]
        services.save_real_balance(req(self.fatemi), source=src, day=self.today, amount=5_000_000)
        services.save_real_balance(req(self.fatemi), source=src, day=self.today, amount=5_000_000)   # double click
        services.save_real_balance(req(self.owner), source=src, day=self.today, amount=6_000_000)
        live = SourceRealBalance.objects.filter(source=src, day=self.today, superseded_at__isnull=True)
        self.assertEqual(live.count(), 1)
        self.assertEqual(live.get().amount, 6_000_000)
        self.assertEqual(SourceRealBalance.objects.filter(source=src, day=self.today).count(), 3)   # history kept

    def test_database_refuses_second_live_row(self):
        src = self.src["shahin"]
        SourceRealBalance.objects.create(source=src, day=self.today, amount=1, created_by=self.owner)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SourceRealBalance.objects.create(source=src, day=self.today, amount=2, created_by=self.owner)
        # a superseded row may share the day
        SourceRealBalance.objects.filter(source=src, day=self.today).update(superseded_at=timezone.now())
        SourceRealBalance.objects.create(source=src, day=self.today, amount=3, created_by=self.owner)

    def test_manager_edit_replaces_old_value(self):
        src = self.src["shahrara"]
        self.login(self.shahrara)
        from apps.core import jalali
        for amount in ("1000000", "2000000"):
            self.client.post(reverse("finance:card_save", args=["shahrara", src.pk]),
                             {"action": "real", "date": jalali.format_input(self.today), "amount": amount})
        live = SourceRealBalance.objects.filter(source=src, day=self.today, superseded_at__isnull=True)
        self.assertEqual(list(live.values_list("amount", flat=True)), [2_000_000])
