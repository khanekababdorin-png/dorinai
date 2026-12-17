"""T-051 (owner, D-061): off / leave entered per DATE (half day allowed); monthly off / leave for the pay math derived
from the dates; two off days never consecutive, off never next to leave — manager refused, owner only with an explicit
confirm (logged); the month page lists the dates with edit / delete. All 3 branches + central. Invented data only."""
from datetime import timedelta
from decimal import Decimal

from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.personnel import services as ps
from apps.personnel.models import Attendance, AttendanceDay
from .tests import Base, data, nid, req

BRANCHES = ("shahin", "shahrara", "fatemi")


class T051Base(Base):
    def setUp(self):
        super().setUp()
        self.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)
        self.d = self.today - timedelta(days=20)          # a past day, inside the employment period
        self.ym = ps.month_of(self.d)

    def add(self, user, e, day, kind, half=False, override=False):
        return ps.save_attendance_day(req(user), employee=e, day=day, kind=kind, is_half=half, override=override)


class DerivedCountsTests(T051Base):
    def test_month_counts_come_from_dates_and_old_counts_stay(self):
        e = self.emp("shahin")
        d = ps.month_bounds(*self.ym)[0] + timedelta(days=5)
        self.add(self.mgr["shahin"], e, d, "leave", half=True)
        self.add(self.mgr["shahin"], e, d + timedelta(days=1), "leave")
        self.add(self.mgr["shahin"], e, d + timedelta(days=4), "off")
        r = ps.month_salary(e, *self.ym)
        self.assertEqual((r.off_used, r.leave_used), (Decimal(1), Decimal("1.5")))
        self.assertEqual(len(r.days), 3)
        # an older count-only month keeps its counts; a mixed month: dates count, the old row is not changed
        prev = ps.shift_month(*self.ym, -1)
        Attendance.objects.create(employee=e, jyear=prev[0], jmonth=prev[1], off_days=2, leave_days=3, absence_days=1,
                                  created_by=self.owner)
        r = ps.month_salary(e, *prev)
        self.assertEqual((r.off_used, r.leave_used, r.absence_days), (2, 3, 1))
        a = Attendance.objects.create(employee=e, jyear=self.ym[0], jmonth=self.ym[1], off_days=4, leave_days=4,
                                      absence_days=2, created_by=self.owner)
        r = ps.month_salary(e, *self.ym)
        self.assertEqual((r.off_used, r.leave_used, r.absence_days), (Decimal(1), Decimal("1.5"), 2))
        a.refresh_from_db()
        self.assertEqual((a.off_days, a.leave_days), (4, 4))
        self.assertTrue(any("شمارش قدیمی" in n for n in r.notes))
        # the absence form keeps the old off / leave counts unchanged
        self.login(self.mgr["shahin"])
        self.client.post(f"/branch/shahin/personnel/{e.pk}/attendance/{self.ym[0]}/{self.ym[1]}/",
                         {"absence_days": "3", "note": ""})
        a.refresh_from_db()
        self.assertEqual((a.off_days, a.leave_days, a.absence_days), (4, 4, 3))


class OffRuleTests(T051Base):
    def test_rules_manager_refused_owner_confirm_logged(self):
        e = self.emp("fatemi")
        mgr = self.mgr["fatemi"]
        self.add(mgr, e, self.d, "off")
        for day, kind in ((self.d + timedelta(days=1), "off"), (self.d - timedelta(days=1), "off"),
                          (self.d + timedelta(days=1), "leave"), (self.d - timedelta(days=1), "leave")):
            with self.assertRaises(ps.OffRuleError, msg=(day, kind)) as cm:
                self.add(mgr, e, day, kind)
            self.assertTrue(cm.exception.reasons)
        # leave next to leave is fine; off two days away is fine
        self.add(mgr, e, self.d + timedelta(days=3), "leave")
        self.add(mgr, e, self.d + timedelta(days=4), "leave")
        self.add(mgr, e, self.d + timedelta(days=2), "leave")      # two days after the off: allowed
        with self.assertRaises(ps.OffRuleError):                    # off the day after the leave of d+4
            self.add(mgr, e, self.d + timedelta(days=5), "off")
        # one row per date
        with self.assertRaises(ps.BusinessError):
            self.add(mgr, e, self.d, "leave")
        # the owner: refused without confirm, saved with it (flag + audit)
        with self.assertRaises(ps.OffRuleError):
            self.add(self.owner, e, self.d + timedelta(days=1), "off")
        row = self.add(self.owner, e, self.d + timedelta(days=1), "off", override=True)
        self.assertTrue(row.rule_override)
        log = AuditLog.objects.filter(action="attendance_day.create", object_id=str(row.pk)).get()
        self.assertIn("تأیید مالک برخلاف قاعده", log.summary)
        # a manager's override flag is ignored
        with self.assertRaises(ps.OffRuleError):
            self.add(mgr, e, self.d - timedelta(days=1), "off", override=True)

    def test_edit_rechecks_rule_excluding_itself(self):
        e = self.emp("shahrara")
        a = self.add(self.mgr["shahrara"], e, self.d, "off")
        ps.save_attendance_day(req(self.mgr["shahrara"]), employee=e, day=self.d, kind="off", is_half=True, row=a)
        self.add(self.mgr["shahrara"], e, self.d + timedelta(days=3), "leave")
        with self.assertRaises(ps.OffRuleError):              # moving the off next to the leave
            ps.save_attendance_day(req(self.mgr["shahrara"]), employee=e, day=self.d + timedelta(days=2), kind="off",
                                   row=a)


class PageTests(T051Base):
    def test_page_every_branch_and_central(self):
        places = [(c, self.mgr[c], lambda c=c: self.emp(c, first=f"ک{c}", national_id=nid("323456789")))
                  for c in BRANCHES]
        places.append((self.kitchen.code, self.central,
                       lambda: ps.create_employee(req(self.owner), location=self.kitchen,
                                                  data=data(first="آشپز", national_id=nid("423456789")))))
        for code, user, make in places:
            e = make()
            self.login(user)
            url = f"/branch/{code}/personnel/{e.pk}/days/{self.ym[0]}/{self.ym[1]}/"
            page = self.client.get(url).content.decode()
            self.assertIn("month-big", page)
            self.assertIn(ps.month_label(*self.ym), page)
            r = self.client.post(url, {"day": jalali.format_input(self.d), "kind": "leave", "portion": "half"})
            self.assertEqual(r.status_code, 302, code)
            row = AttendanceDay.objects.get(employee=e)
            self.assertEqual((row.kind, row.is_half), ("leave", True))
            page = self.client.get(url).content.decode()
            self.assertIn(f"?edit={row.pk}", page)                                   # edit
            self.assertIn(f"/days/{self.ym[0]}/{self.ym[1]}/{row.pk}/void/", page)   # delete
            # manager refused with a Persian reason
            r = self.client.post(url, {"day": jalali.format_input(self.d + timedelta(days=1)), "kind": "off",
                                       "portion": "full"})
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, "روز آف نباید کنار روز مرخصی باشد")
            self.assertNotContains(r, 'name="override"')
            # edit then delete (= void, kept)
            self.client.post(url, {"row": str(row.pk), "day": jalali.format_input(self.d), "kind": "off",
                                   "portion": "full"})
            row.refresh_from_db()
            self.assertEqual((row.kind, row.is_half), ("off", False))
            self.client.post(url + f"{row.pk}/void/")
            row.refresh_from_db()
            self.assertTrue(row.is_void)
            self.assertEqual(ps.month_salary(e, *self.ym).off_used, 0)
        # another branch's manager: 404
        self.login(self.mgr["shahin"])
        e = self.emp("fatemi", first="دیگر", national_id=nid("523456789"))
        self.assertEqual(self.client.get(f"/branch/fatemi/personnel/{e.pk}/days/{self.ym[0]}/{self.ym[1]}/").status_code,
                         404)
        row = self.add(self.owner, e, self.d, "leave")
        r = self.client.post(f"/branch/fatemi/personnel/{e.pk}/days/{self.ym[0]}/{self.ym[1]}/{row.pk}/void/")
        self.assertEqual(r.status_code, 404)
        row.refresh_from_db()
        self.assertFalse(row.is_void)

    def test_owner_sees_confirm_and_can_override(self):
        e = self.emp("shahin")
        self.add(self.owner, e, self.d, "off")
        self.login(self.owner)
        url = f"/branch/shahin/personnel/{e.pk}/days/{self.ym[0]}/{self.ym[1]}/"
        body = {"day": jalali.format_input(self.d + timedelta(days=1)), "kind": "off", "portion": "full"}
        r = self.client.post(url, body)
        self.assertContains(r, 'name="override"')
        self.assertEqual(AttendanceDay.objects.filter(employee=e).count(), 1)
        self.assertEqual(self.client.post(url, {**body, "override": "1"}).status_code, 302)
        self.assertTrue(AttendanceDay.objects.get(employee=e, day=self.d + timedelta(days=1)).rule_override)
