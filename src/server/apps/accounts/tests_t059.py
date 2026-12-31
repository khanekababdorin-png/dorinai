"""T-059 (owner, D-071): role «شریک» — EXACTLY the branch manager's pages and rights in Shahrara, Fatemi and Shahin and
the central manager's on the central side; NO owner page, alert, user management or owner-only action; personnel data
masked as for managers; every write logged with the partner's username and role; «ارسال فایل» / message reaches the
owner with the partner's name. Permission matrix for all 4 locations. Invented data only."""
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.models import Expense
from apps.branch.tests import PW
from apps.central.models import CentralInvoice
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.files.models import Message
from apps.finance import cards
from apps.personnel import services as ps
from apps.personnel.tests import data, req

BRANCHES = ("shahin", "shahrara", "fatemi")


class T059Base(TestCase):
    def setUp(self):
        self.locs = {c: Location.objects.get(code=c) for c in BRANCHES}
        self.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)
        self.owner = User.objects.create_user("t_owner", password=PW, role=Role.OWNER)
        self.partner = User.objects.create_user("t_partner", password=PW, role=Role.PARTNER, display_name="شریک آزمون")
        self.mgr = {c: User.objects.create_user(f"t_{c}", password=PW, role=Role.BRANCH_MANAGER, location=l)
                    for c, l in self.locs.items()}
        self.today = timezone.localdate()

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"),
                                          {"username": user.username, "password": PW}).status_code, 302)


class PermissionMatrixTests(T059Base):
    def test_every_branch_page_like_its_manager(self):
        self.login(self.partner)
        for code in BRANCHES:
            for name in ("branch:cash", "finance:cards", "central:home", "parties:suppliers", "personnel:list",
                         "files:branch_list"):
                r = self.client.get(reverse(name, args=[code]), follow=True)
                self.assertEqual(r.status_code, 200, (code, name))
            self.assertTrue(self.partner.can_write_location(self.locs[code]))
            self.assertTrue(self.partner.manages_branch(self.locs[code]))
        # a branch manager still sees only their own branch
        self.login(self.mgr["fatemi"])
        self.assertEqual(self.client.get(reverse("branch:cash", args=["shahin"])).status_code, 404)

    def test_central_side_like_central_manager(self):
        self.login(self.partner)
        self.assertEqual(self.client.get(reverse("office:home"), follow=True).status_code, 200)
        for code in BRANCHES:
            self.assertEqual(self.client.get(reverse("office:branch", args=[code])).status_code, 200)
        self.assertEqual(self.client.get(reverse("personnel:list", args=[self.kitchen.code])).status_code, 200)

    def test_owner_pages_denied(self):
        self.login(self.partner)
        for name in ("owner:dashboard", "owner:audit_log", "owner:cash", "owner:central", "owner:files",
                     "owner:messages", "owner:sources", "owner:personnel", "owner:parties", "owner:restart_list",
                     "accounts:user_list", "accounts:user_create"):
            self.assertIn(self.client.get(reverse(name)).status_code, (403, 404), name)
        e = Expense.objects.create(location=self.locs["shahin"], expense_date=self.today, amount=1000,
                                   expense_time=timezone.localtime().time(),
                                   payment_source=cards.card_sources(self.locs["shahin"])[0],
                                   description="آزمون", created_by=self.mgr["shahin"])
        # the ✎ editor: like the branch's manager (D-051) for a branch expense; owner-only records stay denied
        self.assertEqual(self.client.get(f"/owner/record/expense/{e.pk}/").status_code, 200)
        from apps.parties.models import Counterparty
        cp = Counterparty.objects.first()
        self.assertIn(self.client.get(f"/owner/record/counterparty/{cp.pk}/").status_code, (403, 404))
        self.assertIn(self.client.get(reverse("accounts:user_edit", args=[self.mgr["shahin"].pk])).status_code,
                      (403, 404))

    def test_home_switcher_and_menu(self):
        self.login(self.partner)
        r = self.client.get("/")
        self.assertEqual(r.status_code, 302)
        page = self.client.get(reverse("branch:cash", args=["fatemi"])).content.decode()
        self.assertIn('nav--switch', page)
        for code in BRANCHES:
            self.assertIn(reverse("branch:cash", args=[code]), page)
        self.assertIn(reverse("office:home"), page)
        self.assertIn(reverse("finance:cards", args=["fatemi"]), page)        # the branch's own 6 items
        self.assertNotIn(reverse("owner:dashboard") + '"', page)


class WritesAndAuditTests(T059Base):
    def test_expense_in_every_branch_logged_as_partner(self):
        self.login(self.partner)
        for code in BRANCHES:
            loc = self.locs[code]
            src = cards.card_sources(loc)[0]
            r = self.client.post(f"/branch/{code}/cards/{src.pk}/save/", {
                "action": "expense", "date": jalali.format_input(self.today), "category": "", "description": "نان",
                "amount": "120,000", "confirm_duplicate": "1"})
            self.assertEqual(r.status_code, 302, code)
            e = Expense.objects.get(location=loc, created_by=self.partner)
            log = AuditLog.objects.filter(action="expense.create", object_id=str(e.pk)).get()
            self.assertEqual((log.actor_username, log.actor_role, log.actor_role_label),
                             ("t_partner", "partner", "شریک"))
        mgr_log = None
        self.login(self.mgr["shahin"])
        src = cards.card_sources(self.locs["shahin"])[0]
        self.client.post(f"/branch/shahin/cards/{src.pk}/save/", {
            "action": "expense", "date": jalali.format_input(self.today), "category": "", "description": "سبزی",
            "amount": "90,000", "confirm_duplicate": "1"})
        mgr_log = AuditLog.objects.filter(action="expense.create", actor_username="t_shahin").get()
        self.assertEqual(mgr_log.actor_role_label, "مدیر شعبه")
        self.login(self.owner)
        page = self.client.get(reverse("owner:audit_log")).content.decode()
        self.assertIn("شریک", page)

    def test_message_reaches_owner_with_partner_name(self):
        self.login(self.partner)
        r = self.client.post(reverse("msgs:new"), {"to": [self.owner.pk], "text": "پیام آزمون شریک"})   # T-093c
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Message.objects.get().sender, self.partner)
        self.login(self.owner)
        page = self.client.get(reverse("msgs:inbox")).content.decode()
        self.assertIn("شریک آزمون", page)

    def test_personnel_masked_like_manager(self):
        e = ps.create_employee(req(self.owner), location=self.locs["shahin"], data=data())
        self.login(self.partner)
        page = self.client.get(reverse("personnel:list", args=["shahin"])).content.decode()
        self.assertNotIn(e.card_number, page)
        page = self.client.get(reverse("personnel:detail", args=["shahin", e.pk])).content.decode()
        self.assertEqual(self.client.get(reverse("personnel:detail", args=["shahin", e.pk])).status_code, 200)
        self.login(self.mgr["shahin"])
        mgr_page = self.client.get(reverse("personnel:list", args=["shahin"])).content.decode()
        self.assertEqual(e.card_number in mgr_page, False)

    def test_central_invoice_sides_and_no_self_confirm(self):
        # (Superseded T-107b, D-127: the page offers a plain invoice to the owner only — recorded here by the service)
        from apps.central import services as cs
        self.partner.acting_as = "central"
        cs.save_central_invoice(req(self.partner), location=self.locs["shahrara"], data={
            "invoice_date": self.today, "amount": 5_000_000, "external_ref": "", "note": ""})
        self.login(self.partner)
        inv = CentralInvoice.objects.get(location=self.locs["shahrara"])
        self.assertEqual((inv.created_side, inv.created_by), (CentralInvoice.Side.CENTRAL, self.partner))
        # the partner (also the branch side) may not confirm their own invoice; the branch's manager may
        r = self.client.post(reverse("central:invoice_confirm", args=["shahrara", inv.pk]))
        inv.refresh_from_db()
        self.assertEqual(inv.status, CentralInvoice.Status.PENDING)
        self.login(self.mgr["shahrara"])
        self.client.post(reverse("central:invoice_confirm", args=["shahrara", inv.pk]))
        inv.refresh_from_db()
        self.assertEqual(inv.status, CentralInvoice.Status.CONFIRMED)


class UserFormTests(T059Base):
    def test_owner_creates_and_edits_partner(self):
        self.login(self.owner)
        page = self.client.get(reverse("accounts:user_create")).content.decode()
        self.assertIn('value="partner"', page)
        r = self.client.post(reverse("accounts:user_create"), {
            "username": "new_partner", "display_name": "شریک تازه", "role": "partner", "location": "",
            "password1": "Xy7!longpass-2026", "password2": "Xy7!longpass-2026"})
        self.assertEqual(r.status_code, 302, r.content.decode()[:500])
        u = User.objects.get(username="new_partner")
        self.assertEqual((u.role, u.location_id), (Role.PARTNER, None))
        # a manager turned into a partner on the edit form (branch cleared)
        m = self.mgr["fatemi"]
        r = self.client.post(reverse("accounts:user_edit", args=[m.pk]), {"display_name": "", "role": "partner",
                                                                           "location": self.locs["fatemi"].pk})
        self.assertEqual(r.status_code, 302)
        m.refresh_from_db()
        self.assertEqual((m.role, m.location_id), (Role.PARTNER, None))


class ReviewerFindingsTests(T059Base):
    def test_edit_on_one_side_then_confirm_on_the_other_is_refused(self):
        from apps.central import services as cs          # the branch's manager records it on the branch side
        m = self.mgr["fatemi"]
        m.acting_as = "branch"
        inv = cs.save_invoice(req(m), location=self.locs["fatemi"], invoice=None, data={
            "invoice_date": self.today, "category": CentralInvoice.Category.OTHER, "description": "خرید آزمون",
            "amount": 2_000_000, "note": "", "external_ref": ""})
        p = User.objects.get(pk=self.partner.pk)
        p.acting_as = "branch"                      # step 1: the partner edits it on the branch side
        cs.save_invoice(req(p), location=self.locs["fatemi"], invoice=inv, data={
            "invoice_date": self.today, "category": CentralInvoice.Category.OTHER, "description": "خرید آزمون",
            "amount": 9_000_000, "note": "", "external_ref": ""})
        inv.refresh_from_db()
        p.acting_as = "central"                     # step 2: … and may NOT confirm it on the central side
        self.assertFalse(cs.can_review(p, inv))
        with self.assertRaises(cs.BusinessError):
            cs.confirm_invoice(req(p), inv)

    def test_no_record_editor_on_central_kitchen_records(self):
        e = ps.create_employee(req(self.owner), location=self.kitchen, data=data())
        self.login(self.partner)
        self.assertIn(self.client.get(f"/owner/record/employee/{e.pk}/").status_code, (403, 404))
        b = ps.create_employee(req(self.owner), location=self.locs["shahin"], data=data(last="شعبه"))
        self.assertEqual(self.client.get(f"/owner/record/employee/{b.pk}/").status_code, 200)    # like the manager
