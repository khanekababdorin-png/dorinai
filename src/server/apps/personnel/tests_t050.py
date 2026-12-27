"""T-050 (owner, D-060): central personnel reachable from the owner's central dashboard; the person's window lists ALL
payments newest first (working and after leaving); «ترک کار» = «ترک کار — تسویه‌نشده» until the final settlement is
complete, only then «غیرفعال». All three branches + central. Invented test data only."""
from datetime import timedelta

from apps.branch.models import Expense, PaymentSource
from apps.core.models import Location
from apps.personnel import services as ps
from .tests import Base, data, nid, req

BRANCHES = ("shahin", "shahrara", "fatemi")


class T050Base(Base):
    def setUp(self):
        super().setUp()
        self.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)

    def cash(self, code):
        return PaymentSource.objects.get(location=self.locs[code], code="cash")

    def pay(self, e, src, day, amount, kind=Expense.EmployeeKind.ADVANCE, desc="مساعده"):
        return Expense.objects.create(location=src.location, expense_date=day, expense_time="10:00", amount=amount,
                                      description=f"{desc} {e.full_name}", payment_source=src, created_by=self.owner,
                                      employee=e, employee_kind=kind)


class CentralPersonnelTabTests(T050Base):
    def test_owner_and_central_manager_reach_central_personnel(self):
        url = f"/branch/{self.kitchen.code}/personnel/"
        for user in (self.owner, self.central):
            self.login(user)
            page = self.client.get("/central-office/", follow=True).content.decode()
            if user == self.central:                                 # T-099: under the central manager's «بیشتر»
                page = self.client.get("/central-office/more/").content.decode()
            self.assertIn(url, page, user.username)                  # «پرسنل مرکزی» from the central dashboard
            self.assertIn("پرسنل مرکزی", page)
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, "+ کارمند جدید")                  # add / manage
            self.assertEqual(self.client.post(url + "new/", {}).status_code, 200)   # write allowed (form errors)
        self.login(self.owner)                                       # owner: the dashboard's tabs on the staff page
        self.assertContains(self.client.get(url), 'href="/central-office/')


class AllPaymentsTests(T050Base):
    def test_all_payments_newest_first_while_working_and_after_leaving(self):
        for i, code in enumerate(BRANCHES):
            e = self.emp(code, first=f"کارمند{i}", national_id=nid(f"12345678{i}"))
            src = self.cash(code)
            old = self.pay(e, src, self.today - timedelta(days=70), 1_110_000)
            mid = self.pay(e, src, self.today - timedelta(days=35), 2_220_000)
            voided = self.pay(e, src, self.today - timedelta(days=3), 3_330_000)
            Expense.objects.filter(pk=voided.pk).update(is_void=True)
            self.assertEqual([x.pk for x in ps.all_payments(e)], [voided.pk, mid.pk, old.pk])
            self.login(self.mgr[code])
            url = f"/branch/{code}/personnel/{e.pk}/"
            page = self.client.get(url).content.decode()
            sec = page[page.index('id="all-payments"'):]
            self.assertLess(sec.index("۳٬۳۳۰٬۰۰۰") if "۳٬۳۳۰٬۰۰۰" in sec else sec.index("3,330,000"),
                            sec.index("۱٬۱۱۰٬۰۰۰") if "۱٬۱۱۰٬۰۰۰" in sec else sec.index("1,110,000"))
            self.assertIn("باطل‌شده", sec)
            ps.resign_employee(req(self.owner), employee=e, last_day=self.today - timedelta(days=1))
            late = self.pay(e, src, self.today, 4_440_000, Expense.EmployeeKind.SETTLEMENT, "تسویه حقوق")
            self.assertEqual(ps.all_payments(e)[0].pk, late.pk)          # after leaving: still all, newest first
            self.assertEqual(len(ps.all_payments(e)), 4)
            self.assertEqual(self.client.get(url).status_code, 200)


class LeftUnsettledTests(T050Base):
    def test_left_is_unsettled_until_full_settlement_then_inactive(self):
        for i, code in enumerate(BRANCHES):
            e = self.emp(code, first=f"رفته{i}", national_id=nid(f"22345678{i}"))
            ps.resign_employee(req(self.owner), employee=e, last_day=self.today - timedelta(days=1))
            e.refresh_from_db()
            st, fs = ps.employment_status(e)
            self.assertEqual(st, ps.Status.LEFT_UNSETTLED)
            self.assertGreater(fs.remaining, 0)
            self.login(self.mgr[code])
            lst = self.client.get(f"/branch/{code}/personnel/").content.decode()
            self.assertIn("ترک کار — تسویه‌نشده", lst)
            self.assertNotIn("غیرفعال‌ها", lst)                         # not in the inactive group
            self.assertContains(self.client.get(f"/branch/{code}/personnel/{e.pk}/"), "ترک کار — تسویه‌نشده")
            # a partial settlement keeps the status (T-073 note: 100,000 instead of 1,000,000 — when the last day is the
            # 1st of a month (1405/10/02 run) the final month pays one day = 1,000,000 and the old amount settled it fully)
            ps.record_staff_payment(req(self.mgr[code]), location=self.locs[code], employee=e, kind="settlement",
                                    source=self.cash(code), day=self.today, amount=100_000)
            self.assertEqual(ps.employment_status(e)[0], ps.Status.LEFT_UNSETTLED)
            # «تسویه حقوق کامل» -> inactive
            (x,), _ = ps.record_staff_payment(req(self.mgr[code]), location=self.locs[code], employee=e,
                                              kind="settlement_full", source=self.cash(code), day=self.today, amount=None)
            self.assertEqual(ps.employment_status(e)[0], ps.Status.INACTIVE)
            lst = self.client.get(f"/branch/{code}/personnel/").content.decode()
            self.assertIn("غیرفعال‌ها", lst)
            self.assertNotIn("ترک کار — تسویه‌نشده (", lst)
            # voiding the final payment brings the person back to «تسویه‌نشده» (computed, never stored)
            Expense.objects.filter(pk=x.pk).update(is_void=True)
            self.assertEqual(ps.employment_status(e)[0], ps.Status.LEFT_UNSETTLED)

    def test_central_staff_left_unsettled_and_mistake_deactivation_inactive(self):
        e = ps.create_employee(req(self.owner), location=self.kitchen,
                               data=data(first="آشپز", national_id=nid("323456789")))
        ps.resign_employee(req(self.owner), employee=e, last_day=self.today - timedelta(days=1))
        e.refresh_from_db()
        self.assertEqual(ps.employment_status(e)[0], ps.Status.LEFT_UNSETTLED)
        self.login(self.central)
        self.assertContains(self.client.get(f"/branch/{self.kitchen.code}/personnel/"), "ترک کار — تسویه‌نشده")
        other = self.emp("shahin", first="اشتباه", national_id=nid("423456789"))
        ps.deactivate_employee(req(self.owner), employee=other, day=self.today, reason="ثبت اشتباه")
        other.refresh_from_db()
        self.assertEqual(ps.employment_status(other), (ps.Status.INACTIVE, None))
        self.assertEqual(ps.employment_status(self.emp("fatemi", first="فعال", national_id=nid("523456789")))[0],
                         ps.Status.ACTIVE)
