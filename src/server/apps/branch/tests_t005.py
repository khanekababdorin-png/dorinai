"""
T-005 (owner decision 1405/09/22): owner controls. Temporary test database only.

1-2. Owner edits / creates a cash closing of ANY branch on ANY past date; the branch manager's window is unchanged and
     the manager then sees and edits an owner-created report within that window.
3.   Owner review of partner exits: CONTROL ONLY — balances, caps and partner_exits never read the review status.
4-5. Supplier / counterparty accounts: opening, activating / deactivating and opening balances are OWNER ONLY; the
     owner's form has a required choice «طرف حساب مرکزی» / «طرف حساب خود شعبه».
"""
import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.branch.models import CashClosing, CashClosingValue, PaymentSource
from apps.branch.services import BusinessError, closing_figures
from apps.branch.tests import PW, closing_post, make_users
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.finance import services as fs
from apps.finance.models import ExitReview, SourceExit
from apps.parties import services as ps
from apps.parties.models import Counterparty, PartyAccount

D = datetime.timedelta


def req(user):
    return type("R", (), {"user": user, "META": {}})()


class Base(TestCase):
    def setUp(self):
        self.owner, self.mgr, self.fatemi_mgr, self.shahin, self.fatemi = make_users()
        self.shahrara = Location.objects.get(code="shahrara")
        self.shahrara_mgr = User.objects.create_user("t_shahrara", password=PW, role=Role.BRANCH_MANAGER,
                                                     location=self.shahrara, exit_access="full")   # T-074: pre-D-093 access
        self.today = timezone.localdate()

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"), {"username": user.username, "password": PW}).status_code, 302)

    def src(self, loc, code="cash"):
        return PaymentSource.objects.get(location=loc, code=code)


# ------------------------------------------------------------------ 1-2: cash closings

def shahrara_post(day, shift=3, cash="500000"):
    return {"business_date": jalali.format_input(day), "shift": str(shift), "f_pos_pm": "8,000,000",
            "f_deposit_bs": "1000000", "f_cash_received": cash, "f_returned_receipts": "0",
            "f_total_receipts": "9500000", "note": ""}


class OwnerClosingTests(Base):
    def test_owner_creates_before_manager_then_manager_edits_in_window(self):
        y = self.today - D(days=1)
        self.login(self.owner)
        r = self.client.post("/branch/shahrara/closings/new/?shift=3", shahrara_post(y))
        self.assertEqual(r.status_code, 302)
        c = CashClosing.objects.get(location=self.shahrara, business_date=y, shift=3)
        self.assertEqual(c.created_by, self.owner)
        # the manager sees it and edits it within the normal window
        self.login(self.shahrara_mgr)
        self.assertContains(self.client.get(f"/branch/shahrara/closings/{c.pk}/"), "ویرایش")
        self.assertEqual(self.client.get(f"/branch/shahrara/closings/{c.pk}/edit/").status_code, 200)
        r = self.client.post(f"/branch/shahrara/closings/{c.pk}/edit/", shahrara_post(y, cash="700000"))
        self.assertEqual(r.status_code, 302)
        log = AuditLog.objects.filter(action="closing.update", object_id=str(c.pk)).get()
        self.assertEqual((log.actor, log.before["amounts"]["cash_received"], log.after["amounts"]["cash_received"]),
                         (self.shahrara_mgr, 500000, 700000))
        # T-024: beside «کل شیفت» one shift may be entered (the other is calculated), but not a second report of it
        r = self.client.post("/branch/shahrara/closings/new/?shift=3", shahrara_post(y))
        self.assertEqual(CashClosing.objects.filter(location=self.shahrara, business_date=y).count(), 1)

    def test_owner_creates_any_old_date_any_branch_manager_cannot(self):
        old = self.today - D(days=60)
        self.login(self.shahrara_mgr)
        self.client.post("/branch/shahrara/closings/new/?shift=3", shahrara_post(old))
        self.assertFalse(CashClosing.objects.filter(business_date=old).exists())          # window unchanged
        self.login(self.owner)
        self.assertEqual(self.client.post("/branch/shahrara/closings/new/?shift=3", shahrara_post(old)).status_code, 302)
        self.assertEqual(self.client.post("/branch/shahin/closings/new/?shift=3",
                                          closing_post(jalali.format_input(old), 3)).status_code, 302)
        self.assertEqual(CashClosing.objects.filter(business_date=old, created_by=self.owner).count(), 2)
        self.assertEqual(AuditLog.objects.filter(action="closing.create", actor=self.owner).count(), 2)

    def test_owner_edits_old_manager_closing_manager_blocked(self):
        self.login(self.mgr)
        self.client.post("/branch/shahin/closings/new/?shift=1", closing_post(jalali.format_input(self.today), 1))
        c = CashClosing.objects.get(location=self.shahin, shift=1)
        old = self.today - D(days=45)
        CashClosing.objects.filter(pk=c.pk).update(business_date=old)       # the report is now 45 days old
        d = jalali.format_input(old)
        # manager: no edit outside the window (page redirects, POST changes nothing)
        self.assertEqual(self.client.get(f"/branch/shahin/closings/{c.pk}/edit/").status_code, 302)
        self.client.post(f"/branch/shahin/closings/{c.pk}/edit/", closing_post(d, 1, f_cash_received="9000000"))
        self.assertEqual(CashClosingValue.objects.get(closing=c, field__code="cash_received").amount, 3000000)
        # owner: any date, audited with before / after
        self.login(self.owner)
        self.assertEqual(self.client.get(f"/branch/shahin/closings/{c.pk}/edit/").status_code, 200)
        r = self.client.post(f"/branch/shahin/closings/{c.pk}/edit/", closing_post(d, 1, f_cash_received="4000000"))
        self.assertEqual(r.status_code, 302)
        c.refresh_from_db()
        self.assertEqual(c.updated_by, self.owner)
        log = AuditLog.objects.filter(action="closing.update", object_id=str(c.pk)).get()
        self.assertEqual((log.actor, log.before["amounts"]["cash_received"], log.after["amounts"]["cash_received"]),
                         (self.owner, 3000000, 4000000))
        self.assertEqual(closing_figures(c)[1]["sales"], 38000000)


# ------------------------------------------------------------------ 3: owner review of exits (control only)

class ExitReviewTests(Base):
    def setUp(self):
        super().setUp()
        self.cash = self.src(self.shahin)
        fs.set_opening(req(self.owner), source=self.cash, amount=10_000_000,
                       start_date=jalali.month_start(self.today) - D(days=40), note="شمارش")

    def mgr_exit(self, amount=1_000_000, title="A"):
        self.login(self.mgr)
        r = self.client.post(f"/branch/shahin/sources/{self.cash.pk}/exit/", {
            "exit_date": jalali.format_input(self.today), "title": title, "amount": str(amount), "note": "آزمون"})
        self.assertEqual(r.status_code, 302)
        return SourceExit.objects.latest("pk")

    def figures(self):
        _, boxes, total = fs.partner_exits(self.today, [self.shahin])
        return fs.computed_balance(self.cash, self.today), boxes[0].by_title, total.by_title

    def test_manager_exit_pending_owner_exit_not_required(self):
        ex = self.mgr_exit()
        self.assertEqual(ex.review.status, ExitReview.Status.PENDING)
        own = fs.save_exit(req(self.owner), location=self.shahin, source=self.cash, day=self.today, title="F",
                           amount=200_000)
        # T-036 (owner, supersedes T-005 «ثبت مالک بدون نیاز به بررسی»): an owner exit is pending too
        self.assertEqual(own.review.status, ExitReview.Status.PENDING)
        self.assertEqual(fs.pending_exit_count(), 2)
        self.login(self.owner)
        self.assertContains(self.client.get("/owner/"), "بررسی همه‌ی خروج‌های منتظر (۲)")     # T-084: home exits window
        page = self.client.get("/owner/exit-reviews/")
        self.assertContains(page, "در انتظار تأیید مالک")
        self.assertContains(page, "بررسی خروج‌ها (۲)")       # menu shows the count

    def test_decisions_never_change_any_total(self):
        before = self.figures()
        ex = self.mgr_exit()
        after_record = self.figures()
        self.assertEqual(after_record[0], before[0] - 1_000_000)             # recorded at once, never waits
        self.assertEqual(after_record[1]["A"], 1_000_000)
        self.login(self.owner)
        for decision, status in (("rejected", "rejected"), ("approved", "approved")):
            r = self.client.post(f"/owner/exit-reviews/{ex.review.pk}/decide/", {"decision": decision, "note": "بررسی"})
            self.assertEqual(r.status_code, 302)
            ex.review.refresh_from_db()
            self.assertEqual(ex.review.status, status)
            self.assertEqual(self.figures(), after_record)                   # balance, boxes, combined: unchanged
            ex.refresh_from_db()
            self.assertFalse(ex.is_void)
        self.assertEqual(AuditLog.objects.filter(action="exit_review.decide").count(), 2)
        log = AuditLog.objects.filter(action="exit_review.decide").latest("pk")
        self.assertEqual((log.actor, log.before["status"], log.after["status"]), (self.owner, "rejected", "approved"))
        # a rejected exit still counts against the balance (the review never changes a figure)
        self.client.post(f"/owner/exit-reviews/{ex.review.pk}/decide/", {"decision": "rejected"})
        before = fs.computed_balance(self.cash, self.today)
        fs.save_exit(req(self.mgr), location=self.shahin, source=self.cash, day=self.today, title="A",
                     amount=9_500_000)                       # D-034 (T-016a): never blocked
        self.assertEqual(fs.computed_balance(self.cash, self.today), before - 9_500_000)

    def test_manager_edit_resets_decision_owner_only_decides(self):
        ex = self.mgr_exit()
        rv = ex.review
        with self.assertRaises(BusinessError):
            fs.decide_exit(req(self.mgr), rv, "approved")
        self.assertEqual(self.client.post(f"/owner/exit-reviews/{rv.pk}/decide/", {"decision": "approved"}).status_code, 403)
        self.assertEqual(self.client.get("/owner/exit-reviews/").status_code, 403)
        fs.decide_exit(req(self.owner), rv, "approved")
        fs.save_exit(req(self.mgr), location=self.shahin, source=self.cash, exit_obj=ex, day=self.today, title="A",
                     amount=1_500_000)
        rv.refresh_from_db()
        self.assertEqual(rv.status, ExitReview.Status.PENDING)
        self.assertTrue(AuditLog.objects.filter(action="exit_review.reset", object_id=str(rv.pk)).exists())
        with self.assertRaises(BusinessError):
            fs.decide_exit(req(self.owner), rv, "standing")                    # only تأیید / عدم تأیید

    def test_old_exits_without_review_still_count(self):
        ex = SourceExit.objects.create(location=self.shahin, source=self.cash, exit_date=self.today, title="M",
                                       amount=300_000, created_by=self.mgr)       # as before T-005: no review row
        self.assertFalse(ExitReview.objects.filter(exit=ex).exists())
        self.assertEqual(self.figures()[1]["M"], 300_000)
        self.login(self.owner)
        self.assertContains(self.client.get("/owner/exit-reviews/?status=none"), "بدون بررسی")


# ------------------------------------------------------------------ 4-5: supplier / counterparty accounts

class AccountOwnerOnlyTests(Base):
    def setUp(self):
        super().setUp()
        self.veg = Counterparty.objects.create(name="تره‌بار آزمون")
        self.acc = ps.open_branch_account(req(self.owner), location=self.shahin, counterparty=self.veg)

    def test_manager_blocked_from_create_toggle_opening(self):
        self.login(self.mgr)
        base = f"/branch/shahin/suppliers/{self.acc.pk}/"
        self.assertEqual(self.client.get("/branch/shahin/suppliers/new/").status_code, 403)
        self.assertEqual(self.client.post("/branch/shahin/suppliers/new/", {"scope": "branch", "new_name": "x"}).status_code, 403)
        self.assertEqual(self.client.post(base + "opening/", {"direction": "settled", "start_date": jalali.format_input(self.today),
                                                              "note": "x"}).status_code, 403)
        self.assertEqual(self.client.post(base + "toggle/", {"reason": "x"}).status_code, 403)
        self.assertFalse(PartyAccount.objects.filter(counterparty__name="x").exists())
        self.acc.refresh_from_db()
        self.assertTrue(self.acc.is_active)
        self.assertIsNone(ps.current_opening(self.acc))
        for f in (lambda: ps.open_branch_account(req(self.mgr), location=self.shahin, name="y"),
                  lambda: ps.open_account_from_branch(req(self.mgr), location=self.shahin, scope="central", name="y"),
                  lambda: ps.set_account_active(req(self.mgr), acc=self.acc, active=False, reason="r"),
                  lambda: ps.set_opening(req(self.mgr), acc=self.acc, direction="settled", amount=0,
                                         start_date=self.today, note="r")):
            with self.assertRaises(BusinessError):
                f()
        # buttons are gone for the manager; recording invoices stays as before
        self.assertNotContains(self.client.get("/branch/shahin/suppliers/"), "+ طرف حساب جدید")
        page = self.client.get(base).content.decode()
        self.assertIn("+ فاکتور", page)
        self.assertNotIn("مبلغ افتتاحیه</a>", page)
        self.assertNotIn("غیرفعال‌کردن این حساب", page)
        self.assertEqual(self.client.post(base + "entry/", {"kind": "invoice", "entry_date": jalali.format_input(self.today),
                                                            "amount": "250000", "description": "بار"}).status_code, 302)
        self.assertEqual(ps.account(self.acc).invoices, 250_000)

    def test_owner_sees_buttons_and_manages(self):
        self.login(self.owner)
        self.assertContains(self.client.get("/branch/shahin/suppliers/"), "+ طرف حساب جدید")
        base = f"/branch/shahin/suppliers/{self.acc.pk}/"
        self.assertContains(self.client.get(base), "غیرفعال‌کردن این حساب")
        self.assertEqual(self.client.post(base + "opening/", {"direction": "settled", "start_date": jalali.format_input(self.today),
                                                              "note": "شروع"}).status_code, 302)
        self.assertIsNotNone(ps.current_opening(self.acc))
        self.assertEqual(self.client.post(base + "toggle/", {"reason": "پایان همکاری"}).status_code, 302)
        self.acc.refresh_from_db()
        self.assertFalse(self.acc.is_active)
        self.assertTrue(PartyAccount.objects.filter(pk=self.acc.pk).exists())           # never deleted

    def test_owner_choice_central_or_branch_is_required_and_saved(self):
        self.login(self.owner)
        url = "/branch/fatemi/suppliers/new/"
        r = self.client.post(url, {"counterparty": "", "new_name": "قصابی آزمون"})        # no choice -> error
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Counterparty.objects.filter(name="قصابی آزمون").exists())
        self.assertContains(self.client.get(url), "طرف حساب مرکزی")
        self.assertContains(self.client.get(url), "طرف حساب خود شعبه")
        # «طرف حساب خود شعبه» -> account with Fatemi
        self.assertEqual(self.client.post(url, {"scope": "branch", "counterparty": "", "new_name": "قصابی آزمون"}).status_code, 302)
        cp = Counterparty.objects.get(name="قصابی آزمون")
        self.assertTrue(PartyAccount.objects.filter(counterparty=cp, location=self.fatemi).exists())
        self.assertIsNone(ps.central_account(cp))
        # «طرف حساب مرکزی» for the same identity -> its central account (location NULL), kept separate
        self.assertEqual(self.client.post(url, {"scope": "central", "counterparty": cp.pk, "new_name": ""}).status_code, 302)
        self.assertIsNotNone(ps.central_account(cp))
        self.assertEqual(PartyAccount.objects.filter(counterparty=cp).count(), 2)
        r = self.client.post(url, {"scope": "central", "counterparty": cp.pk, "new_name": ""})   # only one central account
        self.assertContains(r, "حساب مرکزی دارد")
        self.assertEqual(AuditLog.objects.filter(action="party_account.create", summary__contains=cp.name).count(), 2)
