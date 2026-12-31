"""T-107d part 2 (owner, D-129): «کل فیش» and the night's sales file must be exactly equal — a difference is a warning with
one button, never a silent change; typed for ONE shift only → the file's total counts. Invented amounts."""
from django.test import override_settings

from apps.branch import services as bs
from apps.branch.models import CashClosing, CashFieldDef
from apps.core.models import AuditLog
from apps.salesfiles import services as files

from .tests_t107c import BRANCHES, DAY, J, R, TOTAL, FileSlipsBase

WARN = "عدد فایل را بگذار"


class SlipsAndFileTests(FileSlipsBase):
    def note(self, code, user):
        page = self.page(code, user).content.decode()
        return page[page.index('id="slips-note"'):page.index("data-charcoal")]

    def tap(self, code, seen=TOTAL, user=None):
        self.client.force_login(user or self.mgr[code])
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(f"/branch/{code}/cash/day-tools/", {"date": DAY, "file_slips": str(seen)}, follow=True)

    def test_equal_is_silent_and_one_rial_is_a_warning(self):
        for code in BRANCHES:
            self.file(code)
            self.shift(code, 3, 8_000_000, slips=TOTAL)
            for user in (self.mgr[code], self.owner):
                self.assertNotIn("<p", self.note(code, user))
            for typed in (TOTAL - 1, TOTAL + 1):
                self.shift(code, 3, 8_000_000, slips=typed)
                t = self.total(code)
                self.assertEqual((t.slips, t.slips_diff, t.from_file), (typed, typed - TOTAL, False))   # typed still counts
                for user in (self.mgr[code], self.owner):
                    note = self.note(code, user)
                    self.assertIn(">۱</span> ریال اختلاف", note)
                    self.assertIn(WARN, note)
                self.assertIn(WARN, self.note(code, self.partner))              # a partner acts as every branch's manager
                self.assertNotIn(WARN, self.page(code, self.acct).content.decode())                   # read only

    def test_the_button_on_the_whole_day(self):
        self.file("fatemi")
        self.shift("fatemi", 3, 8_000_000, slips=7_900_000)
        before = self.figures("fatemi")
        self.tap("fatemi", seen=1)                                                      # the file changed meanwhile
        self.tap("fatemi", user=self.mgr["shahin"])                                     # another branch: nothing
        self.assertEqual(self.figures("fatemi"), before)
        logs = AuditLog.objects.count()
        self.tap("fatemi")
        got = self.figures("fatemi")
        self.assertEqual((got["slips"], got["over"], got["short"], got["register"]), (TOTAL, -1_000_000, 1_000_000, 8_000_000))
        self.assertEqual((self.total("fatemi").typed, self.total("fatemi").slips_diff), (True, 0))
        self.assertGreater(AuditLog.objects.count(), logs)
        n = AuditLog.objects.count()
        self.tap("fatemi")                                                              # tapped again: nothing to do
        self.assertEqual((self.figures("fatemi"), AuditLog.objects.count()), (got, n))

    def test_the_button_on_two_shifts(self):
        self.file("shahin")
        self.shift("shahin", 1, 3_000_000, slips=3_000_000)
        self.shift("shahin", 2, 5_000_000, slips=5_000_000)
        t = self.total("shahin")
        self.assertEqual((t.slips, t.over_short, t.slips_diff, t.from_file), (8_000_000, 0, -1_000_000, False))
        self.tap("shahin")
        t = self.total("shahin")
        self.assertEqual((t.slips, t.over_short, t.slips_diff, t.from_file, t.register),
                         (TOTAL, -1_000_000, None, True, 8_000_000))
        self.assertEqual(CashClosing.objects.filter(is_void=False).count(), 2)

    def test_the_button_respects_the_edit_window(self):
        self.file("fatemi")
        self.shift("fatemi", 3, 8_000_000, slips=1)
        with override_settings(PILOT_SOFT_RULES=False, BRANCH_BACKFILL_UNTIL=""):
            self.assertNotIn(WARN, self.note("fatemi", self.mgr["fatemi"]))
            self.tap("fatemi")
            self.assertEqual(self.total("fatemi").slips, 1)

    def test_one_shift_only(self):
        for code, one, other in zip(BRANCHES, (1, 2, 1), (2, 1, 2)):
            self.shift(code, one, 3_000_000, slips=2_500_000)
            t = self.total(code)
            self.assertEqual((t.slips, t.over_short, t.complete), (2_500_000, 500_000, False))          # no file: as before
            f = self.file(code)
            t = self.total(code)                                                       # the day is not whole yet
            self.assertEqual((t.slips, t.over_short, t.from_file, t.one_shift), (2_500_000, 500_000, False, one))
            self.assertIn("وقتی کل روز ثبت شود", self.note(code, self.mgr[code]))
            self.shift(code, other, 5_000_000)
            got = self.figures(code)
            self.assertEqual((got["slips"], got["over"], got["short"], got["alert"]), (TOTAL, -1_000_000, 1_000_000, 1_000_000))
            note = self.note(code, self.mgr[code])
            self.assertIn("ناهار" if one == 1 else "شام", note)
            self.assertIn("از فایل فروش حساب شد", note)
            self.assertNotIn(WARN, note)
            over = [c.value for c in self.cells(code, R.OVER_SHORT)]
            self.assertEqual((over[one - 1], over[other - 1], over[2]), (500_000, None, -1_000_000))
            slips = [c.value for c in self.cells(code, R.TOTAL_SLIPS)]
            self.assertEqual((slips[one - 1], slips[other - 1]), (2_500_000, None))
            files.void(self.req(self.owner), f, "آزمون")                     # voided: as with no file
            t = self.total(code)
            self.assertEqual((t.slips, t.over_short, t.from_file, t.one_shift), (2_500_000, 5_500_000, False, 0))
            self.file(code, total=TOTAL + 10)                                          # another file later
            self.assertEqual(self.total(code).over_short, -1_000_010)

    def test_shift_inside_the_whole_day_column(self):
        self.file("fatemi")
        self.shift("fatemi", 1, 3_000_000, slips=2_000_000)
        self.shift("fatemi", 3, 8_000_000)
        self.assertEqual([c.value for c in self.cells("fatemi", R.OVER_SHORT)], [1_000_000, None, -1_000_000])
        self.assertEqual([c.value for c in self.cells("fatemi", R.TOTAL_SLIPS)][:2], [2_000_000, None])
        self.shift("fatemi", 3, 8_000_000, slips=TOTAL)
        self.assertEqual([c.value for c in self.cells("fatemi", R.OVER_SHORT)], [1_000_000, -2_000_000, -1_000_000])

    def test_owners_own_shortage_stays(self):
        self.file("fatemi")
        lunch = self.shift("fatemi", 1, 3_000_000, slips=2_500_000)
        self.shift("fatemi", 2, 5_000_000)
        bs.set_override(self.req(self.owner), lunch, CashFieldDef.objects.get(location=self.locs["fatemi"], role=R.OVER_SHORT), 7)
        self.assertEqual((self.total("fatemi").over_short, self.total("fatemi").from_file), (None, False))

    def test_file_replaced_warns_at_once_and_home_tells_owner_and_manager(self):
        self.shift("fatemi", 3, 8_000_000, slips=TOTAL)
        first = self.file("fatemi")
        self.assertEqual(self.total("fatemi").slips_diff, 0)
        files.void(self.req(self.owner), first, "آزمون")
        self.file("fatemi", total=TOTAL - 1)
        self.assertEqual((self.total("fatemi").slips_diff, self.total("fatemi").slips), (1, TOTAL))
        from datetime import datetime, time, timedelta
        from django.utils import timezone
        from apps.home.services import build
        now = timezone.make_aware(datetime.combine(J(DAY), time(16)))
        for user, n in ((self.owner, 1), (self.mgr["fatemi"], 1), (self.mgr["shahin"], 0), (self.partner, 1)):
            self.assertEqual(len(build(user, now=now)["slips_wrong"]), n, user)
        self.assertEqual(build(self.owner, now=now + timedelta(days=1))["slips_wrong"][0]["diff"], 1)
