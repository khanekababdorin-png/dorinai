"""T-025 display tweaks (UI only): debt cards on the branch and owner dashboards, larger cash-report key rows and the
shared date banner. Nothing is calculated anew: the cards read THE ONE balance functions. Temporary test DB only."""
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.central import services as central_services
from apps.central.models import CentralInvoice
from apps.core.models import Location
from apps.parties import services as party_services

PW = "Test-pass-12345"


class T025Tests(TestCase):
    def setUp(self):
        self.branches = list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))
        self.owner = User.objects.create_user("t_owner", password=PW, role=Role.OWNER)
        self.cm = User.objects.create_user("t_cm", password=PW, role=Role.CENTRAL_MANAGER)
        self.mgr = {b.code: User.objects.create_user(f"t_{b.code}", password=PW, role=Role.BRANCH_MANAGER, location=b)
                    for b in self.branches}
        self.today = timezone.localdate()

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW}).status_code, 302)

    def invoice(self, loc, amount, status=CentralInvoice.Status.CONFIRMED):
        return CentralInvoice.objects.create(location=loc, invoice_date=self.today, description="تست", amount=amount,
                                             created_by=self.owner, status=status)

    def test_branch_card_shows_own_debt_in_every_branch(self):
        for i, loc in enumerate(self.branches):
            self.invoice(loc, 1_000_000 * (i + 1))
            self.invoice(loc, 9_999_999, status=CentralInvoice.Status.PENDING)     # pending: never counted
            self.login(self.mgr[loc.code])
            r = self.client.get(f"/branch/{loc.code}/")
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, 'id="central-debt"')
            self.assertEqual(r.context["central_balance"].balance, central_services.balance(loc).balance)
            self.assertEqual(r.context["central_balance"].balance, 1_000_000 * (i + 1))

    def test_owner_cards_per_branch_and_total(self):
        for i, loc in enumerate(self.branches):
            self.invoice(loc, 2_000_000 * (i + 1))
        self.login(self.owner)
        r = self.client.get(reverse("owner:dashboard"))      # T-086: the new home (the former page is removed)
        rows = r.context["accounts"]                          # «حساب شعب با مرکزی» = central.services.branches_debt
        self.assertEqual([loc for loc, _ in rows], self.branches)
        self.assertEqual([b.balance for _, b in rows], [central_services.balance(loc).balance for loc in self.branches])
        self.assertEqual(central_services.branches_debt(self.branches, self.today).total,
                         sum(central_services.balance(loc).balance for loc in self.branches))
        sup = next(p for p in r.context["party_lists"] if p.key == "central").rows
        for a in sup:
            self.assertEqual(a.balance, party_services.account(a.acc, self.today).balance)

    def test_missing_openings_marked_incomplete(self):
        from apps.central.models import CentralOpening
        from apps.parties.models import Counterparty, CounterpartyOpening, PartyAccount
        CentralOpening.objects.all().delete()                  # test DB only
        cp = Counterparty.objects.create(name="تأمین‌کننده‌ی آزمایشی")
        acc = PartyAccount.objects.create(counterparty=cp, location=None)
        CounterpartyOpening.objects.filter(account=acc).delete()
        self.login(self.owner)
        r = self.client.get(reverse("owner:dashboard"))      # T-086: the new home (the former page is removed)
        self.assertTrue(central_services.branches_debt(self.branches, self.today).missing)
        self.assertTrue(all(b.opening_obj is None for _, b in r.context["accounts"]))     # no opening: «ناقص» on the home
        sup = next(p for p in r.context["party_lists"] if p.key == "central").rows
        self.assertIn(acc, [a.acc for a in sup if a.balance is None])
        self.assertContains(r, "افتتاحیه ثبت نشده")                       # shown on the page, never as 0
        loc = self.branches[0]
        self.login(self.mgr[loc.code])
        self.assertContains(self.client.get(f"/branch/{loc.code}/"), "مانده افتتاحیه ثبت نشده")

    def test_central_manager_still_sees_no_balances(self):
        self.login(self.cm)
        self.assertIn(self.client.get(reverse("owner:dashboard")).status_code, (403, 404))
        for loc in self.branches:
            self.assertEqual(self.client.get(f"/branch/{loc.code}/").status_code, 404)
            r = self.client.get(f"/central-office/{loc.code}/")
            self.assertNotContains(r, 'id="central-debt"', status_code=r.status_code)
            self.assertNotContains(r, "debt-list", status_code=r.status_code)

    def test_cash_report_key_rows_marked(self):
        loc = self.branches[0]
        self.login(self.mgr[loc.code])
        r = self.client.get(f"/branch/{loc.code}/closings/new/?shift=1")
        self.assertEqual(r.status_code, 200)
        for role in ("total_register", "total_slips", "over_short"):
            self.assertContains(r, f"cf--{role}")

    def test_date_banner_script_present(self):
        js = open(finders.find("js/app.js"), encoding="utf-8").read()
        css = open(finders.find("css/app.css"), encoding="utf-8").read()
        self.assertIn("enhanceDateBanners();", js)
        self.assertIn(".date-banner--warn", css)
