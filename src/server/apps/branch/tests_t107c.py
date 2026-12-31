"""T-107c part 2 (owner, D-128): «کل فیش» of the whole day read live from the counted sales file when nobody typed one.
INVENTED files and figures only. The main check everywhere: the day's figures are IDENTICAL to typing the same figure."""
import io
import re
from unittest import mock

from django.core.management import call_command

from apps.branch import cash
from apps.branch import services as bs
from apps.branch.models import CashClosing, CashClosingValue, CashFieldDef, CashShortageAlert, ClosingOverride
from apps.core import appsettings, jalali
from apps.core.models import AppSetting, Location
from apps.salesfiles import dating, services
from apps.salesfiles.models import Kind, SalesFile
from apps.salesfiles.tests import BRANCHES, _tehran, book
from apps.salesfiles.tests_t105 import T105, night

J = jalali.parse
K, R = CashFieldDef.Kind, CashFieldDef.Role
DAY, NEXT = "1405/10/04", "1405/10/05"
TOTAL = 9_000_000


class FileSlipsBase(T105):
    def setUp(self):
        super().setUp()
        AppSetting.objects.filter(key=appsettings.FILE_SLIPS_SINCE).update(value=J("1405/10/03").isoformat())
        for loc in self.locs.values():
            bs.set_allowance(self.req(self.owner), loc, None, 0)               # every shortage raises the alert here

    def shift(self, code, shift, register, slips=0, day=DAY):
        loc = self.locs[code]
        fields = CashFieldDef.objects.filter(location=loc, is_active=True, kind=K.MANUAL)
        manual = {f.code: 0 for f in fields}
        manual[fields.filter(role=R.CASH).first().code] = register
        manual[fields.filter(role=R.TOTAL_SLIPS).first().code] = slips
        old = CashClosing.objects.filter(location=loc, business_date=J(day), shift=shift, is_void=False).first()
        with self.captureOnCommitCallbacks(execute=True):
            return bs.save_closing(self.req(self.owner), location=loc, closing=old, business_date=J(day), shift=shift,
                                   manual_values=manual, new_receivables=[], payments=[], note="", person_lines=[])

    def file(self, code, total=TOTAL, day=DAY, data=None, kind=Kind.DAY):
        return self.save(code, data or night(total), J(day), kind=kind)

    def total(self, code, day=DAY):
        """Both ways of reading a day must agree (one day, and the window of a page)."""
        loc, d = self.locs[code], J(day)
        a, b = cash.day_total(loc, d), cash.day_total(loc, d, cash.CashWindow(loc, d, d))
        self.assertEqual(a, b)
        return a

    def figures(self, code, day=DAY):
        """What every reader of the shortage sees."""
        loc, d = self.locs[code], J(day)
        t = self.total(code, day)
        alert = CashShortageAlert.objects.filter(location=loc, business_date=d, source=None).values_list("amount", flat=True).first()
        m = bs.cash_month_to_date(loc, d)
        return {"slips": t.slips, "over": t.over_short, "register": t.register, "sales": t.sales, "complete": t.complete,
                "short": bs.day_shortage(loc, d), "alert": alert or 0, "month": (m.total, m.counted, m.missing),
                "past": [(x.slips, x.over_short, x.sales) for x in cash.past_days(loc, d, 3)],
                "summary": bs.day_summary(loc, d).sales}

    def cells(self, code, role, day=DAY, user=None):
        g = cash.cash_grid(self.locs[code], J(day))
        row = next(r for r in g.rows if r.role == role)
        return row.cells

    def page(self, code, user, day=DAY):
        self.client.force_login(user)
        return self.client.get(f"/branch/{code}/cash/?date={day}")


class SameAsByHandTests(FileSlipsBase):
    def test_every_branch_and_both_ways_of_entering_the_day(self):
        for code in BRANCHES:
            for shifts in ({3: 8_000_000}, {1: 3_000_000, 2: 5_000_000}):
                for order in ("file first", "file later"):
                    CashClosing.objects.filter(location=self.locs[code]).update(is_void=True)
                    if order == "file first":
                        f = self.file(code)
                    for s, reg in shifts.items():
                        self.shift(code, s, reg)
                    if order == "file later":
                        before = self.figures(code)
                        self.assertEqual((before["slips"], before["short"]), (0, None))
                        f = self.file(code)
                    got = self.figures(code)
                    self.assertTrue(self.total(code).from_file)
                    self.assertEqual((got["slips"], got["over"], got["short"], got["alert"]),
                                     (TOTAL, -1_000_000, 1_000_000, 1_000_000), (code, shifts, order))
                    services.void(self.req(self.owner), f, "آزمون")
                    self.assertEqual(self.total(code).slips, 0)
                    last = max(shifts)
                    self.shift(code, last, shifts[last], slips=TOTAL)                        # the same figure by hand
                    self.assertEqual(self.figures(code), got, (code, shifts, order))

    def test_nothing_is_stored_and_no_report_is_created(self):
        self.file("fatemi")
        self.assertFalse(CashClosing.objects.exists())
        t = self.total("fatemi")
        self.assertEqual((t.has_report, t.slips, t.over_short, t.from_file), (False, 0, None, False))
        self.shift("fatemi", 3, 8_000_000)
        rows = list(CashClosingValue.objects.order_by("pk").values())
        self.page("fatemi", self.mgr["fatemi"])
        self.assertEqual(list(CashClosingValue.objects.order_by("pk").values()), rows)
        self.assertFalse(CashClosingValue.objects.filter(origin="file").exists())
        self.assertFalse(CashClosingValue.objects.filter(field__role=R.TOTAL_SLIPS).exclude(amount=0).exists())

    def test_other_figures_never_move(self):
        self.shift("shahin", 1, 3_000_000)
        self.shift("shahin", 2, 5_000_000)
        keep = ("register", "sales", "complete", "summary")
        before = {k: self.figures("shahin")[k] for k in keep}
        grid = {r.key: [c.value for c in r.cells] for r in cash.cash_grid(self.locs["shahin"], J(DAY)).rows
                if r.role not in (R.TOTAL_SLIPS, R.OVER_SHORT)}
        self.file("shahin")
        self.assertEqual({k: self.figures("shahin")[k] for k in keep}, before)
        self.assertEqual({r.key: [c.value for c in r.cells] for r in cash.cash_grid(self.locs["shahin"], J(DAY)).rows
                          if r.role not in (R.TOTAL_SLIPS, R.OVER_SHORT)}, grid)


class TypedWinsTests(FileSlipsBase):
    def test_typed_first_later_and_cleared(self):
        for code in BRANCHES:
            self.shift(code, 3, 8_000_000, slips=7_900_000)
            f = self.file(code)
            t = self.total(code)
            self.assertEqual((t.slips, t.over_short, t.from_file, t.slips_diff), (7_900_000, 100_000, False, -1_100_000))
            self.assertContains(self.page(code, self.mgr[code]), "عدد فایل را بگذار")
            self.shift(code, 3, 8_000_000)                                              # cleared: the file is back
            self.assertEqual((self.total(code).slips, self.total(code).from_file), (TOTAL, True))
            self.assertNotContains(self.page(code, self.mgr[code]), "عدد فایل را بگذار")
            self.shift(code, 3, 8_000_000, slips=TOTAL)                                 # typed later, equal: no line
            t = self.total(code)
            self.assertEqual((t.slips, t.from_file, t.slips_diff), (TOTAL, False, 0))
            self.assertNotContains(self.page(code, self.mgr[code]), "slips-note\">کل")
            services.void(self.req(self.owner), f, "x")
            self.assertEqual(self.total(code).slips, TOTAL)                             # a typed figure needs no file

    def test_typed_for_one_shift_only_is_not_the_day(self):              # T-107d (owner, D-129): was «any shift wins»
        self.shift("fatemi", 1, 3_000_000, slips=2_000_000)
        self.shift("fatemi", 2, 5_000_000)
        self.file("fatemi")
        t = self.total("fatemi")
        self.assertEqual((t.slips, t.over_short, t.from_file, t.one_shift), (TOTAL, -1_000_000, True, 1))
        self.shift("fatemi", 3, 8_000_000)                                      # the shifts are inside «کل شیفت» now
        t = self.total("fatemi")
        self.assertEqual((t.slips, t.over_short, t.typed, t.from_file), (TOTAL, -1_000_000, False, True))
        self.assertEqual(self.cells("fatemi", R.OVER_SHORT)[0].value, 1_000_000)      # lunch keeps its typed figures
        self.assertEqual(self.cells("fatemi", R.OVER_SHORT)[2].value, -1_000_000)
        full = CashClosing.objects.get(location=self.locs["fatemi"], shift=3)
        self.assertEqual(cash.closing_view(full)[1]["over_short"], -1_000_000)
        self.assertContains(self.page("fatemi", self.mgr["fatemi"]), "۲٬۰۰۰٬۰۰۰")

    def test_saving_the_page_never_turns_the_file_into_a_typed_figure(self):
        self.file("fatemi")
        self.shift("fatemi", 3, 8_000_000)
        page = self.page("fatemi", self.mgr["fatemi"]).content.decode()
        data = {}
        for tag in re.findall(r"<input[^>]*>", page[page.index("cash/save/"):page.index("data-charcoal")]):
            name, value = re.search(r'name="([^"]+)"', tag), re.search(r'value="([^"]*)"', tag)
            if name:
                data[name.group(1)] = value.group(1) if value else ""
        slip = next(f.code for f in CashFieldDef.objects.filter(location=self.locs["fatemi"], role=R.TOTAL_SLIPS))
        self.assertEqual(data[f"c3_f_{slip}"], "")
        cash_code = CashFieldDef.objects.filter(location=self.locs["fatemi"], role=R.CASH, kind=K.MANUAL).first().code
        data[f"c3_f_{cash_code}"] = "8500000"
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post("/branch/fatemi/cash/save/", data).status_code, 302)
        t = self.total("fatemi")
        self.assertEqual((t.register, t.slips, t.over_short, t.from_file, t.typed), (8_500_000, TOTAL, -500_000, True, False))


class NoSplitTests(FileSlipsBase):
    def test_columns(self):
        self.file("shahrara")
        self.shift("shahrara", 1, 3_000_000)                                    # lunch only: the day is not whole yet
        t = self.total("shahrara")
        self.assertEqual((t.slips, t.over_short, t.from_file, bs.day_shortage(self.locs["shahrara"], J(DAY))), (0, None, False, None))
        self.assertContains(self.page("shahrara", self.mgr["shahrara"]), "وقتی کل روز ثبت شود")
        self.shift("shahrara", 2, 5_000_000)
        slips, over = self.cells("shahrara", R.TOTAL_SLIPS), self.cells("shahrara", R.OVER_SHORT)
        self.assertEqual([(c.value, c.raw, c.file_total) for c in slips], [(None, "", None), (None, "", None), (None, "", TOTAL)])
        self.assertEqual([c.value for c in over], [None, None, -1_000_000])
        CashClosing.objects.filter(shift=2).update(is_void=True)
        self.shift("shahrara", 3, 8_000_000)                                    # «جمع» + lunch: dinner is calculated
        self.assertEqual([c.value for c in self.cells("shahrara", R.OVER_SHORT)], [None, None, -1_000_000])
        self.assertEqual([c.from_file for c in self.cells("shahrara", R.TOTAL_SLIPS)], [False, False, True])
        for user in (self.owner, self.partner, self.mgr["shahrara"], self.acct):
            r = self.page("shahrara", user)
            self.assertContains(r, "از فایل فروش</small>")
            self.assertContains(r, "۹٬۰۰۰٬۰۰۰")
        self.client.force_login(self.owner)
        full, lunch = CashClosing.objects.get(shift=3), CashClosing.objects.get(shift=1)
        r = self.client.get(f"/branch/shahrara/closings/{full.pk}/")
        self.assertContains(r, "از فایل فروش")
        self.assertContains(r, "۱٬۰۰۰٬۰۰۰")
        self.assertNotContains(self.client.get(f"/branch/shahrara/closings/{lunch.pk}/"), "از فایل فروش")

    def test_the_old_one_shift_form_knows_the_file(self):
        self.file("fatemi")
        lunch = self.shift("fatemi", 1, 3_000_000)
        self.client.force_login(self.owner)
        url = f"/branch/fatemi/closings/{lunch.pk}/edit/"
        self.assertContains(self.client.get(url), f'data-file-slips="{TOTAL}"')
        self.shift("fatemi", 2, 5_000_000, slips=4_000_000)                    # one shift only: the file still counts (T-107d)
        self.assertContains(self.client.get(url), f'data-file-slips="{TOTAL}"')
        self.shift("fatemi", 3, 8_000_000, slips=8_000_000)                    # the whole day typed elsewhere
        self.assertNotContains(self.client.get(url), "data-file-slips")

    def test_an_automatic_report_is_not_a_whole_day(self):
        c = self.shift("fatemi", 3, 1_000)
        CashClosing.objects.filter(pk=c.pk).update(auto_created=True)
        self.file("fatemi")
        t = self.total("fatemi")
        self.assertEqual((t.slips, t.from_file, t.over_short), (0, False, None))

    def test_the_owners_own_figure_stays(self):
        full = self.shift("fatemi", 3, 8_000_000)
        self.file("fatemi")
        f = CashFieldDef.objects.get(location=self.locs["fatemi"], role=R.OVER_SHORT)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(self.override_url(full, f)), "۱٬۰۰۰٬۰۰۰")       # calculated with the file
        bs.set_override(self.req(self.owner), full, f, -5)
        self.assertEqual(ClosingOverride.objects.get().calculated, -1_000_000)
        t = self.total("fatemi")
        self.assertEqual((t.slips, t.over_short, t.from_file), (TOTAL, -5, True))
        self.assertEqual(self.cells("fatemi", R.OVER_SHORT)[2].value, -5)
        # on ONE of two shifts: the whole day cannot be worked out from it, so nothing is counted
        CashClosing.objects.update(is_void=True)
        lunch = self.shift("fatemi", 1, 3_000_000)
        self.shift("fatemi", 2, 5_000_000)
        bs.set_override(self.req(self.owner), lunch, f, 7)
        t = self.total("fatemi")
        self.assertEqual((t.slips, t.over_short, t.from_file), (0, None, False))

    def override_url(self, closing, field):
        from django.urls import reverse
        return reverse("owner:closing_override", args=[closing.pk, field.pk])


class FileChangesTests(FileSlipsBase):
    def test_replace_void_restore_redate_and_held(self):
        for code in BRANCHES:
            for d in (DAY, NEXT):
                self.shift(code, 3, 8_000_000, day=d)
            f = self.file(code)
            self.assertEqual(self.figures(code)["alert"], 1_000_000)
            new = self.file(code, total=8_500_000)                                          # replaced
            self.assertEqual((self.figures(code)["over"], self.figures(code)["alert"]), (-500_000, 500_000))
            services.void(self.req(self.owner), new, "x")
            self.assertEqual((self.figures(code)["slips"], self.figures(code)["alert"]), (0, 0))
            services.restore(self.req(self.owner), new)
            self.assertEqual(self.figures(code)["alert"], 500_000)
            services.set_date(self.req(self.owner), new, J(NEXT))                           # re-dated
            self.assertEqual((self.figures(code)["slips"], self.figures(code)["alert"]), (0, 0))
            self.assertEqual((self.figures(code, NEXT)["slips"], self.figures(code, NEXT)["alert"]), (8_500_000, 500_000))
            SalesFile.objects.filter(pk=new.pk).update(held=True)
            self.assertEqual(self.total(code, NEXT).slips, 0)                               # waiting for the owner
            services.set_date(self.req(self.owner), new, J(NEXT))
            self.assertEqual(self.total(code, NEXT).slips, 8_500_000)
            f.refresh_from_db()
            self.assertFalse(f.is_live)

    def test_an_upload_changes_the_page_at_once_and_a_held_file_found_later(self):
        self.shift("fatemi", 3, 8_000_000)
        self.send("fatemi", (night(TOTAL), "fatemi-1405-10-04.xlsx"))
        self.assertEqual(self.total("fatemi").slips, TOTAL)
        self.assertEqual(CashShortageAlert.objects.get().amount, 1_000_000)

    def test_short_layout_month_file_other_branch_and_older_days(self):
        self.shift("fatemi", 3, 8_000_000)
        self.file("fatemi", data=book([["کد", "کالا", "تعداد"], [7, "x", 3]]))
        self.file("shahin")
        self.assertEqual(self.total("fatemi").slips, 0)
        self.file("fatemi", kind=Kind.MONTH)
        self.assertEqual((self.total("fatemi").slips, self.total("fatemi").file_total), (0, None))
        self.shift("fatemi", 3, 8_000_000, day="1405/10/02")
        self.shift("fatemi", 3, 8_000_000, day="1405/10/03")
        before = self.figures("fatemi", "1405/10/02")
        self.file("fatemi", day="1405/10/02", total=1_000)
        self.assertEqual(self.figures("fatemi", "1405/10/02"), before)                      # the day before the update
        self.file("fatemi", day="1405/10/03", total=2_000)
        self.assertEqual(self.total("fatemi", "1405/10/03").slips, 2_000)                   # the day of the update
        AppSetting.objects.filter(key=appsettings.FILE_SLIPS_SINCE).delete()
        self.assertEqual(self.total("fatemi", "1405/10/03").slips, 0)

    def test_never_proof_of_its_own_date(self):
        self.shift("fatemi", 3, TOTAL)
        self.file("fatemi")
        self.assertTrue(self.total("fatemi").from_file)
        x = dating.cash_days(self.locs["fatemi"], J(DAY), J(DAY))[J(DAY)]
        self.assertEqual((x.slips, x.register), (None, TOTAL))

    def test_home_and_readonly_list_of_older_days(self):
        self.shift("fatemi", 3, 8_000_000)
        self.shift("fatemi", 3, 8_000_000, day="1405/10/01")
        self.shift("shahin", 3, 8_000_000, slips=5, day="1405/10/01")
        self.file("fatemi")
        Location.objects.filter(pk__in=[x.pk for x in self.locs.values()]).update(branch_ops_enabled=True)
        for user in (self.owner, self.partner):                    # the home tiles read the same day figures
            with mock.patch("django.utils.timezone.now", return_value=_tehran(DAY, 23, 0)):
                self.client.force_login(user)
                self.assertRegex(self.client.get("/", follow=True).content.decode(), r"pill--bad\">کسر <span[^>]*>۱٬۰۰۰٬۰۰۰")
        out = io.StringIO()
        n = CashClosingValue.objects.count()
        call_command("days_without_slips", stdout=out)
        self.assertIn("fatemi: 1", out.getvalue())
        self.assertIn("shahin: 0", out.getvalue())
        self.assertEqual(CashClosingValue.objects.count(), n)
