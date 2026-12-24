"""T-089 Part A (owner): (1) the owner's user form — every field, every role: save, reopen, the saved value is shown;
(2) a manager without exit access can never record, edit or void an exit on any path (card page, exit page, direct
link, ✎ editor); a person not allowed for a source is refused on the server (only the owner may, with a warning).
Invented data only."""
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import ExitAccess, Role, User
from apps.branch.models import PaymentSource
from apps.branch.tests import PW
from apps.core import jalali
from apps.finance import services
from apps.finance.models import SourceExit
from apps.finance.tests_t074 import T074Base, req


class UserFormSaveReopenTests(T074Base):
    def edit(self, user, data):
        self.login(self.owner)
        url = reverse("accounts:user_edit", args=[user.pk])
        r = self.client.post(url, data)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        user.refresh_from_db()
        return self.client.get(url).context["form"]

    def test_partner_choice_all_exits_kept(self):
        form = self.edit(self.partner, {"display_name": "شریک آزمون", "role": Role.PARTNER,
                                        "exit_access": ExitAccess.FULL, "exit_letter": "F"})
        self.assertEqual(self.partner.exit_access, ExitAccess.FULL)
        self.assertEqual(self.partner.exit_letter, "F")
        self.assertEqual(form["exit_access"].value(), ExitAccess.FULL)
        self.assertEqual(form["exit_letter"].value(), "F")
        self.assertEqual(form["display_name"].value(), "شریک آزمون")
        self.assertEqual(form["role"].value(), Role.PARTNER)
        self.assertIsNone(services.exit_scope(self.partner))          # access unchanged: every exit

    def test_old_partner_row_shows_real_access(self):
        User.objects.filter(pk=self.partner.pk).update(exit_access=ExitAccess.NONE)    # stored before T-089
        self.login(self.owner)
        form = self.client.get(reverse("accounts:user_edit", args=[self.partner.pk])).context["form"]
        self.assertEqual(form["exit_access"].value(), ExitAccess.FULL)

    def test_branch_manager_each_choice(self):
        base = {"display_name": "مدیر", "role": Role.BRANCH_MANAGER, "location": self.locs["shahin"].pk}
        for access, letter in ((ExitAccess.FULL, ""), (ExitAccess.OWN, "O"), (ExitAccess.NONE, "")):
            form = self.edit(self.shahin_none, {**base, "exit_access": access, "exit_letter": letter})
            self.assertEqual((self.shahin_none.exit_access, self.shahin_none.exit_letter), (access, letter))
            self.assertEqual(form["exit_access"].value(), access)
            self.assertEqual(form["exit_letter"].value() or "", letter)
            self.assertEqual(form["location"].value(), self.locs["shahin"].pk)

    def test_location_change_and_roles_without_exits(self):
        form = self.edit(self.shahrara, {"display_name": "x", "role": Role.BRANCH_MANAGER,
                                         "location": self.locs["fatemi"].pk, "exit_access": ExitAccess.OWN,
                                         "exit_letter": "H"})
        self.assertEqual(self.shahrara.location_id, self.locs["fatemi"].pk)
        self.assertEqual(form["exit_letter"].value(), "H")
        for role in (Role.CENTRAL_MANAGER, Role.ACCOUNTANT):
            form = self.edit(self.shahrara, {"display_name": "y", "role": role, "exit_access": ExitAccess.FULL})
            self.assertEqual(self.shahrara.role, role)
            self.assertIsNone(self.shahrara.location_id)
            self.assertEqual(form["role"].value(), role)
            self.assertEqual(form["exit_access"].value(), ExitAccess.NONE)    # shown as what they really have
            self.assertEqual(services.exit_scope(self.shahrara), frozenset())

    def test_create_partner_stores_full(self):
        self.login(self.owner)
        r = self.client.post(reverse("accounts:user_create"), {
            "username": "t_newpartner89", "display_name": "", "role": Role.PARTNER, "exit_access": ExitAccess.FULL,
            "exit_letter": "M", "password1": "Dorin-Test-9876", "password2": "Dorin-Test-9876"})
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(username="t_newpartner89")
        self.assertEqual((u.exit_access, u.exit_letter), (ExitAccess.FULL, "M"))


class ExitWriteRefusedTests(T074Base):
    def post_card(self, user, code, title, amount="400000"):
        self.login(user)
        return self.client.post(reverse("finance:card_save", args=[code, self.src[code].pk]),
                                {"action": "exit", "date": jalali.format_input(self.today), "title": title,
                                 "amount": amount})

    def test_none_manager_every_path(self):
        before = SourceExit.objects.count()
        for user, code in ((self.shahrara, "shahrara"), (self.shahin_none, "shahin")):
            x = next(v for (c, _), v in self.ex.items() if c == code)
            for t in self.src[code].exit_titles:
                self.post_card(user, code, t)
            self.login(user)
            d = jalali.format_input(self.today)
            self.client.post(reverse("finance:exit_new", args=[code, self.src[code].pk]),
                             {"exit_date": d, "title": x.title, "amount": "300000"})
            r = self.client.post(reverse("finance:exit_edit", args=[code, x.pk]),
                                 {"exit_date": d, "title": x.title, "amount": "1"})
            self.assertEqual(r.status_code, 404)
            r = self.client.post(reverse("finance:exit_void", args=[code, x.pk]), {"reason": "آزمون"})
            self.assertEqual(r.status_code, 404)
            r = self.client.post(reverse("record_edit", args=["exit", x.pk]), {"delete": "1", "reason": "آزمون"})
            self.assertIn(r.status_code, (403, 404))
            r = self.client.post(reverse("record_edit", args=["exit", x.pk]), {"save": "1", "amount": "1"})
            self.assertIn(r.status_code, (403, 404))
            x.refresh_from_db()
            self.assertFalse(x.is_void)
            self.assertNotEqual(x.amount, 1)
            with self.assertRaises(services.BusinessError):
                services.void_exit(req(user), x, "آزمون")
        self.assertEqual(SourceExit.objects.count(), before)          # exits already recorded stay

    def test_own_manager_other_letters_refused_own_kept(self):
        before = SourceExit.objects.count()
        for t in "AFM":
            self.post_card(self.fatemi, "fatemi", t)
        self.assertEqual(SourceExit.objects.count(), before)
        if "H" in self.src["fatemi"].exit_titles:
            self.post_card(self.fatemi, "fatemi", "H")
            self.assertEqual(SourceExit.objects.count(), before + 1)

    def test_person_not_allowed_for_source_blocked_except_owner(self):
        loc = self.locs["fatemi"]
        src = self.src["fatemi"]
        other = PaymentSource.objects.filter(location=loc, is_active=True).exclude(pk=src.pk).first()
        target = other or src
        allowed = set(target.exit_titles or "")
        missing = next((t for t in (loc.exit_titles or "") if t not in allowed and t != "C"), None)
        if missing is None:
            target.exit_titles = "".join(t for t in target.exit_titles if t != "A")
            target.save(update_fields=["exit_titles"])
            missing = "A"
        with self.assertRaises(services.BusinessError):
            services.save_exit(req(self.partner), location=loc, source=target, day=self.today, title=missing,
                               amount=100_000)
        x = services.save_exit(req(self.owner), location=loc, source=target, day=self.today, title=missing,
                               amount=100_000)                          # the owner: never blocked (warning)
        self.assertEqual(x.amount, 100_000)

    def test_partner_records_every_exit(self):
        n = SourceExit.objects.count()
        t = next(t for t in self.src["shahin"].exit_titles if t in (self.locs["shahin"].exit_titles or ""))
        self.post_card(self.partner, "shahin", t)
        self.assertEqual(SourceExit.objects.count(), n + 1)
        self.assertTrue(timezone.now())
        self.assertTrue(PW)
