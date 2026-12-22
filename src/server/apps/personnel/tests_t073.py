"""T-073 (owner, D-092): «علت ترک کار» (per employment period, kept after reactivation), «وضعیت تأهل» / «بیمه»
(information only), and owner approval of manager / partner bonuses (pending = not counted; settled month = the
bonus stays in its month and re-opens it until paid). All three branches + central. Invented data only."""
from datetime import timedelta

from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch.models import PaymentSource
from apps.branch.tests import PW
from apps.core.models import AuditLog
from apps.personnel import services as ps
from apps.personnel.models import Employee, SalaryAdjustment
from .tests import data, nid, post_data, req
from .tests_t057 import BRANCHES, T057Base

A = SalaryAdjustment.Approval


class T073Base(T057Base):
    def setUp(self):
        super().setUp()
        self.partner = User.objects.create_user("t_partner73", password=PW, role=Role.PARTNER, display_name="شریک آزمون")

    def cash(self, code):
        return PaymentSource.objects.get(location=self.locs[code], code="cash")


class InfoFieldsTests(T073Base):
    def test_marital_and_insurance_optional_shown_no_pay_effect(self):
        for i, code in enumerate(BRANCHES):
            old = self.emp(code, first=f"قدیمی{i}", national_id=nid(f"41234567{i}"))
            self.assertEqual((old.marital_status, old.insurance), ("", ""))
            self.login(self.mgr[code])
            page = self.client.get(f"/branch/{code}/personnel/{old.pk}/").content.decode()
            self.assertIn("وضعیت تأهل", page)
            self.assertEqual(page.count("ثبت نشده</dd>"), 2)
            base = ps.month_salary(old, *self.ym).remaining
            r = self.client.post(f"/branch/{code}/personnel/{old.pk}/edit/",
                                 post_data(first=f"قدیمی{i}", national_id=nid(f"41234567{i}"),
                                           marital_status="married", insurance="yes"))
            self.assertEqual(r.status_code, 302, r.content.decode()[:500])
            old.refresh_from_db()
            self.assertEqual((old.marital_status, old.insurance), ("married", "yes"))
            self.assertEqual(ps.month_salary(old, *self.ym).remaining, base)        # information only
            page = self.client.get(f"/branch/{code}/personnel/{old.pk}/").content.decode()
            self.assertIn("متأهل", page)
            self.assertIn("دارد", page)
            log = AuditLog.objects.filter(action="employee.update", object_id=str(old.pk)).latest("pk")
            self.assertEqual(log.after["marital_status"], "married")

    def test_central_staff_and_invalid_value(self):
        e = ps.create_employee(req(self.central), location=self.kitchen,
                               data=data(first="آشپز", national_id=nid("512345678"), marital_status="single",
                                         insurance="no"))
        self.assertEqual((e.get_marital_status_display(), e.get_insurance_display()), ("مجرد", "ندارد"))
        with self.assertRaises(ps.BusinessError):
            ps.create_employee(req(self.owner), location=self.locs["shahin"],
                               data=data(first="بد", national_id=nid("612345678"), insurance="maybe"))


class LeaveReasonTests(T073Base):
    def test_reason_saved_with_period_shown_and_kept_after_reactivation(self):
        e = self.emp("shahrara", first="رونده", national_id=nid("712345678"))
        mgr = self.mgr["shahrara"]
        self.login(mgr)
        self.assertContains(self.client.get(f"/branch/shahrara/personnel/{e.pk}/resign/"), "علت ترک کار")
        ps.resign_employee(req(mgr), employee=e, last_day=self.today - timedelta(days=2), reason="مهاجرت")
        p1 = e.periods.get()
        self.assertEqual(p1.end_reason, "مهاجرت")
        page = self.client.get(f"/branch/shahrara/personnel/{e.pk}/").content.decode()
        self.assertIn("علت ترک کار: <bdi>مهاجرت</bdi>", page)
        e.refresh_from_db()
        ps.reactivate_employee(req(mgr), employee=e, start_date=self.today)
        p1.refresh_from_db()
        self.assertEqual(p1.end_reason, "مهاجرت")                       # kept on the old period
        self.assertContains(self.client.get(f"/branch/shahrara/personnel/{e.pk}/"), "علت ترک کار: <bdi>مهاجرت</bdi>")

    def test_left_without_reason_shows_nothing_wrong(self):
        e = self.emp("fatemi", first="بی‌علت", national_id=nid("812345678"))
        ps.resign_employee(req(self.owner), employee=e, last_day=self.today - timedelta(days=1))
        self.login(self.mgr["fatemi"])
        page = self.client.get(f"/branch/fatemi/personnel/{e.pk}/").content.decode()
        self.assertNotIn("علت ترک کار:", page)
        self.assertIn("ترک کار", page)


class BonusApprovalTests(T073Base):
    def test_manager_partner_central_bonus_pending_not_counted_until_owner_approves(self):
        cases = [(self.locs[c], self.mgr[c]) for c in BRANCHES] + [(self.locs["fatemi"], self.partner),
                                                                     (self.kitchen, self.central)]
        for i, (loc, user) in enumerate(cases):
            e = ps.create_employee(req(self.owner), location=loc, data=data(last=f"پاداشی {i}"))
            base = ps.month_salary(e, *self.ym).remaining
            b = self.adj(user, e, "bonus", 3_000_000, "کار خوب")
            self.assertEqual(b.approval, A.PENDING)
            r = ps.month_salary(e, *self.ym)
            self.assertEqual((r.bonus, r.bonus_pending, r.remaining), (0, 3_000_000, base))
            ps.decide_bonus(req(self.owner), row=b, approve=True)
            r = ps.month_salary(e, *self.ym)
            self.assertEqual((r.bonus, r.bonus_pending, r.remaining), (3_000_000, 0, base + 3_000_000))
            self.assertTrue(AuditLog.objects.filter(action="salary_adjustment.approve", object_id=str(b.pk)).exists())

    def test_owner_bonus_approved_at_once_penalty_never_pending(self):
        e = self.emp("shahin")
        b = self.adj(self.owner, e, "bonus", 1_000_000, "عید")
        self.assertEqual((b.approval, b.decided_by), (A.APPROVED, self.owner))
        p = self.adj(self.mgr["shahin"], e, "penalty", 500_000, "تأخیر")
        self.assertEqual(p.approval, A.APPROVED)
        r = ps.month_salary(e, *self.ym)
        self.assertEqual((r.bonus, r.penalty), (1_000_000, 500_000))

    def test_existing_bonus_rows_stay_counted(self):
        e = self.emp("fatemi")
        old = SalaryAdjustment.objects.create(employee=e, kind="bonus", day=self.d, salary_jyear=self.ym[0],
                                              salary_jmonth=self.ym[1], amount=2_000_000, description="قدیمی",
                                              created_by=self.mgr["fatemi"])
        self.assertEqual((old.approval, old.decided_at), (A.APPROVED, None))     # migration default
        self.assertEqual(ps.month_salary(e, *self.ym).bonus, 2_000_000)

    def test_reject_kept_not_counted_not_editable(self):
        e = self.emp("shahrara")
        mgr = self.mgr["shahrara"]
        b = self.adj(mgr, e, "bonus", 4_000_000, "پیشنهاد")
        ps.decide_bonus(req(self.owner), row=b, approve=False)
        b.refresh_from_db()
        self.assertEqual(b.approval, A.REJECTED)
        r = ps.month_salary(e, *self.ym)
        self.assertEqual((r.bonus, r.bonus_pending), (0, 0))
        with self.assertRaises(ps.BusinessError):
            ps.save_adjustment(req(mgr), employee=e, kind="bonus", day=self.d, salary_month=self.ym,
                               amount=5_000_000, description="دوباره", row=b)
        with self.assertRaises(ps.BusinessError):                     # decided once
            ps.decide_bonus(req(self.owner), row=b, approve=True)
        self.login(mgr)
        page = self.client.get(f"/branch/shahrara/personnel/{e.pk}/adjustments/{self.ym[0]}/{self.ym[1]}/").content.decode()
        self.assertIn("رد شده", page)
        self.assertNotIn(f"?edit={b.pk}", page)
        self.assertTrue(AuditLog.objects.filter(action="salary_adjustment.reject", object_id=str(b.pk)).exists())

    def test_manager_edit_of_approved_bonus(self):
        e = self.emp("shahin")
        mgr = self.mgr["shahin"]
        b = self.adj(self.owner, e, "bonus", 2_000_000, "خوب")

        def edit(user, **kw):
            v = {"kind": "bonus", "day": b.day, "salary_month": (b.salary_jyear, b.salary_jmonth),
                 "amount": b.amount, "description": b.description, **kw}
            return ps.save_adjustment(req(user), employee=e, row=b, **v)
        edit(mgr, description="خیلی خوب")                             # text only -> stays approved
        self.assertEqual(b.approval, A.APPROVED)
        edit(mgr, amount=2_500_000)                                   # amount -> pending again
        self.assertEqual(b.approval, A.PENDING)
        self.assertEqual(ps.month_salary(e, *self.ym).bonus, 0)
        ps.decide_bonus(req(self.owner), row=b, approve=True)
        b.refresh_from_db()
        other = ps.shift_month(*self.ym, -1)
        edit(mgr, salary_month=other)                                 # salary month -> pending again
        self.assertEqual(b.approval, A.PENDING)
        # a penalty turned into a bonus by a manager is a new bonus -> pending
        p = self.adj(mgr, e, "penalty", 300_000, "اشتباه")
        p = ps.save_adjustment(req(mgr), employee=e, kind="bonus", day=p.day, salary_month=self.ym, amount=300_000,
                               description="پاداش", row=p)
        self.assertEqual(p.approval, A.PENDING)
        log = AuditLog.objects.filter(action="salary_adjustment.update", object_id=str(b.pk)).latest("pk")
        self.assertEqual((log.before["approval"], log.after["approval"]), ("approved", "pending"))

    def test_only_owner_decides(self):
        e = self.emp("fatemi")
        b = self.adj(self.mgr["fatemi"], e, "bonus", 1_000_000, "خوب")
        for u in (self.mgr["fatemi"], self.partner, self.central):
            with self.assertRaises(ps.BusinessError):
                ps.decide_bonus(req(u), row=b, approve=True)
            self.login(u)
            self.client.post(reverse("owner:bonus_decide", args=[b.pk]), {"decision": "approve"})
            b.refresh_from_db()
            self.assertEqual(b.approval, A.PENDING)

    def test_owner_dashboard_lists_and_one_click_approve(self):
        e = self.emp("shahin", first="داشبوردی", national_id=nid("912345678"))
        b = self.adj(self.partner, e, "bonus", 6_000_000, "فروش عالی")
        self.login(self.owner)
        page = self.client.get(reverse("owner:dashboard")).content.decode()
        self.assertIn("پاداش‌های در انتظار تأیید شما", page)
        self.assertIn("فروش عالی", page)
        self.assertIn("(شریک)", page)
        r = self.client.post(reverse("owner:bonus_decide", args=[b.pk]), {"decision": "approve", "next": "https://evil.example/"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith(reverse("owner:dashboard")))
        b.refresh_from_db()
        self.assertEqual(b.approval, A.APPROVED)
        self.assertNotIn("فروش عالی", self.client.get(reverse("owner:dashboard")).content.decode())
        # the manager sees the status on the person's pages
        b2 = self.adj(self.mgr["shahin"], e, "bonus", 1_000_000, "دوم")
        self.login(self.mgr["shahin"])
        self.assertContains(self.client.get(f"/branch/shahin/personnel/{e.pk}/"), "در انتظار تأیید مالک")
        self.assertEqual(b2.approval, A.PENDING)


class SettledMonthTests(T073Base):
    def test_bonus_approved_after_full_settlement_stays_in_month_and_reopens_it(self):
        code = "shahin"
        e = self.emp(code)
        pm = ps.shift_month(*self.ym, -1)
        ps.record_staff_payment(req(self.owner), location=self.locs[code], employee=e, kind="settlement_full",
                                source=self.cash(code), day=self.today, amount=None, salary_month=pm)
        r = ps.month_salary(e, *pm)
        self.assertTrue(r.settled)
        day = ps.month_bounds(*pm)[1]
        ps.save_adjustment(req(self.owner), employee=e, kind="bonus", day=day, salary_month=pm, amount=2_000_000,
                           description="پاداش دیرهنگام")
        r = ps.month_salary(e, *pm)
        self.assertEqual((r.bonus_unpaid, r.remaining), (2_000_000, 2_000_000))
        self.assertFalse(r.settled)
        self.assertTrue(any("پاداش تأییدشده‌ی پرداخت‌نشده" in w for w in r.warnings))
        self.assertEqual(ps.month_salary(e, *self.ym).bonus, 0)              # nothing moved to the current month
        ps.record_staff_payment(req(self.owner), location=self.locs[code], employee=e, kind="settlement",
                                source=self.cash(code), day=self.today, amount=2_000_000, salary_month=pm)
        r = ps.month_salary(e, *pm)
        self.assertEqual((r.bonus_unpaid, r.remaining), (0, 0))
        self.assertTrue(r.settled)

    def test_edited_bonus_after_full_settlement_counts_only_the_difference(self):
        code = "shahrara"
        e = self.emp(code)
        pm = ps.shift_month(*self.ym, -1)
        day = ps.month_bounds(*pm)[1]
        b = ps.save_adjustment(req(self.owner), employee=e, kind="bonus", day=day, salary_month=pm, amount=2_000_000,
                               description="پاداش")
        ps.record_staff_payment(req(self.owner), location=self.locs[code], employee=e, kind="settlement_full",
                                source=self.cash(code), day=self.today, amount=None, salary_month=pm)
        self.assertTrue(ps.month_salary(e, *pm).settled)
        SalaryAdjustment.objects.filter(pk=b.pk).update(amount=2_500_000, approval=A.PENDING)   # manager edit
        b.refresh_from_db()
        ps.decide_bonus(req(self.owner), row=b, approve=True)
        r = ps.month_salary(e, *pm)
        self.assertEqual((r.remaining, r.bonus_unpaid), (500_000, 500_000))      # only the difference, not 2.5M
        self.assertFalse(r.settled)

    def test_left_person_final_settlement_reopens(self):
        code = "fatemi"
        e = self.emp(code, first="رفته", national_id=nid("102345678"))
        ps.resign_employee(req(self.owner), employee=e, last_day=self.today - timedelta(days=1))
        e.refresh_from_db()
        ps.record_staff_payment(req(self.owner), location=self.locs[code], employee=e, kind="settlement_full",
                                source=self.cash(code), day=self.today, amount=None)
        self.assertEqual(ps.employment_status(e)[0], ps.Status.INACTIVE)
        period = e.periods.get()
        b = self.adj(self.mgr[code], e, "bonus", 1_500_000, "پایان کار", day=period.end_date,
                     month=ps.month_of(period.end_date))
        self.assertEqual(ps.employment_status(e)[0], ps.Status.INACTIVE)     # pending: not counted
        ps.decide_bonus(req(self.owner), row=b, approve=True)
        st, fs = ps.employment_status(e)
        self.assertEqual(st, ps.Status.LEFT_UNSETTLED)
        self.assertEqual(fs.final.bonus_unpaid, 1_500_000)
