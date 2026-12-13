"""T-006a (owner decision 1405/09/23, D-025): the owner's «طرف‌حساب جدید» form on the owner page uses the same REQUIRED
choice «طرف حساب مرکزی / طرف حساب خود شعبه» as the branch form; the old checkbox is gone; existing records unchanged."""
from django.test import TestCase
from django.urls import reverse

from apps.branch.services import BusinessError
from apps.branch.tests import PW, make_users
from apps.core.models import Location
from apps.parties import services as ps
from apps.parties.models import Counterparty, PartyAccount

URL = "/owner/parties/new/"


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class OwnerNewCounterpartyChoiceTests(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.other, self.shahin, self.fatemi = make_users()
        self.client.post(reverse("accounts:login"), {"username": self.owner.username, "password": PW})

    def accounts(self, name):
        return list(PartyAccount.objects.filter(counterparty__name=name).values_list("location_id", flat=True))

    def test_form_shows_the_required_choice_not_the_old_checkbox(self):
        page = self.client.get(URL)
        self.assertContains(page, "طرف حساب مرکزی")
        self.assertContains(page, "طرف حساب خود شعبه")
        self.assertContains(page, 'name="scope"')
        self.assertNotContains(page, 'name="central"')
        self.assertNotContains(page, "تأمین‌کننده‌ی مرکزی است")

    def test_central_choice_opens_only_a_central_account(self):
        self.assertEqual(self.client.post(URL, {"name": "قصابی نمونه", "note": "", "scope": "central",
                                                "branch": self.fatemi.pk}).status_code, 302)
        self.assertEqual(self.accounts("قصابی نمونه"), [None])     # a branch picked with «مرکزی» is ignored

    def test_branch_choice_opens_only_an_account_with_that_branch(self):
        self.assertEqual(self.client.post(URL, {"name": "تره‌بار نمونه", "note": "", "scope": "branch",
                                                "branch": self.fatemi.pk}).status_code, 302)
        self.assertEqual(self.accounts("تره‌بار نمونه"), [self.fatemi.pk])

    def test_choice_is_required_and_branch_needs_a_branch(self):
        before = Counterparty.objects.count()
        self.assertEqual(self.client.post(URL, {"name": "بدون نوع", "note": ""}).status_code, 200)
        self.assertEqual(self.client.post(URL, {"name": "بدون شعبه", "note": "", "scope": "branch"}).status_code, 200)
        self.assertEqual(self.client.post(URL, {"name": "تیک قدیمی", "note": "", "central": "on"}).status_code, 200)
        self.assertEqual(Counterparty.objects.count(), before)        # nothing created without a valid choice

    def test_service_rules(self):
        kitchen = Location.objects.exclude(kind=Location.Kind.BRANCH).first()
        with self.assertRaises(BusinessError):
            ps.create_counterparty(req(self.owner), name="الف", scope="")
        with self.assertRaises(BusinessError):
            ps.create_counterparty(req(self.owner), name="ب", scope="branch")
        if kitchen:
            with self.assertRaises(BusinessError):
                ps.create_counterparty(req(self.owner), name="ج", scope="branch", location=kitchen)
        self.assertFalse(Counterparty.objects.filter(name__in=["الف", "ب", "ج"]).exists())

    def test_branch_manager_is_forbidden(self):
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"username": self.mgr.username, "password": PW})
        self.assertEqual(self.client.post(URL, {"name": "x", "scope": "central"}).status_code, 403)
        self.assertFalse(Counterparty.objects.filter(name="x").exists())

    def test_existing_records_unchanged(self):
        snapshot = list(PartyAccount.objects.order_by("pk").values_list("pk", "counterparty_id", "location_id", "is_active"))
        self.client.post(URL, {"name": "جدید", "note": "", "scope": "central"})
        after = list(PartyAccount.objects.order_by("pk").values_list("pk", "counterparty_id", "location_id", "is_active"))
        self.assertEqual(after[:len(snapshot)], snapshot)
        self.assertEqual(len(after), len(snapshot) + 1)
