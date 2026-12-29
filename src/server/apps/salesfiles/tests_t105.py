"""T-105 (owner, D-121): the app finds the sales date of a sales file itself; tidy names by sales date; backup mirror.
INVENTED files and figures only (apps/salesfiles/tests.py builds the .xlsx files)."""
import io
import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import TestCase

from apps.branch import services as bs
from apps.branch.models import CashClosing, CashClosingValue, CashFieldDef
from apps.core import jalali
from apps.core.models import AuditLog
from apps.salesfiles import analysis, dating, names, services
from apps.salesfiles.models import DateSource, Kind, SalesFile
from apps.salesfiles.tests import BRANCHES, Base, _tehran, inv, invoice_book, items_book, up

J = jalali.parse
K, R = CashFieldDef.Kind, CashFieldDef.Role


def night(total, first_inv=None, n_inv=3):
    """A night file with exactly `total` rial: items layout, or invoice layout with invoices first_inv … (n_inv)."""
    if first_inv is None:
        return items_book(("7", "کالا", total, 1))
    part = total // n_inv
    rows = [inv(101, first_inv + i, "کالا", part if i < n_inv - 1 else total - part * (n_inv - 1), 1) for i in range(n_inv)]
    return invoice_book(*rows)


class T105(Base):
    def setUp(self):
        super().setUp()
        self.k = 0

    @contextmanager
    def at(self, jdate, hh=13, mm=0):
        with mock.patch("django.utils.timezone.now", return_value=_tehran(jdate, hh, mm)):
            yield

    def send(self, code, *files, when=("1405/10/08", 13, 0), user=None):
        """files = (data, name) …; uploaded together by the branch manager at `when` (Tehran)."""
        with self.at(*when), self.captureOnCommitCallbacks(execute=True):
            return services.upload(self.req(user or self.mgr[code]), location=self.locs[code],
                                   files=[up(d, n) for d, n in files])

    def closing(self, code, day, register, slips=0, origin="person"):
        loc = self.locs[code]
        fields = CashFieldDef.objects.filter(location=loc, is_active=True, kind=K.MANUAL)
        manual = {f.code: 0 for f in fields}
        cash_f = fields.filter(role=R.CASH).first()
        slip_f = fields.filter(role=R.TOTAL_SLIPS).first()
        manual[cash_f.code], manual[slip_f.code] = register, slips
        old = CashClosing.objects.filter(location=loc, business_date=J(day), shift=3, is_void=False).first()
        with self.captureOnCommitCallbacks(execute=True):
            c = bs.save_closing(self.req(self.owner), location=loc, closing=old, business_date=J(day), shift=3,
                                manual_values=manual, new_receivables=[], payments=[], note="", person_lines=[])
        if origin == "file":
            CashClosingValue.objects.filter(closing=c, field=slip_f).update(origin="file")
        return c

    def day_of(self, s):
        s.refresh_from_db()
        return jalali.to_ascii_digits(jalali.format_input(s.period_start))

    def by_total(self, total):
        return SalesFile.objects.get(total=total, is_live=True)


# ------------------------------------------------------------------ rules a and b
class TimeRuleTests(TestCase):
    def test_working_day_runs_until_noon(self):
        for hh, mm, want in ((23, 50, "1405/10/04"), (1, 0, "1405/10/03"), (11, 0, "1405/10/03"), (13, 0, "1405/10/04")):
            self.assertEqual(dating.working_day(_tehran("1405/10/04", hh, mm)), J(want), (hh, mm))

    def test_name_with_and_without_a_date(self):
        cases = {
            "InvoiceSalesItem - 1405_10_06 19_08.xlsx": (None, J("1405/10/06"), None),
            "14051003 - 0130.xlsx": (None, J("1405/10/02"), None),        # 01:30 = still the night before
            "14051003 - 2215.xlsx": (None, J("1405/10/03"), None),
            "shahin-1405-10-02.xlsx": (J("1405/10/02"), None, None),
            "14051005 - 1405_10_06 18_22.xlsx": (J("1405/10/05"), J("1405/10/06"), None),
            "fatemi-1405-08.xlsx": (None, None, J("1405/08/01")),
            "فروش.xlsx": (None, None, None),
        }
        for name, want in cases.items():
            self.assertEqual(dating.name_clues(name), want, name)


class UploadTimeTests(T105):
    def test_no_date_is_ever_asked(self):
        self.login(self.mgr["fatemi"])
        page = self.client.get("/branch/fatemi/sales-files/").content.decode()
        self.assertNotIn("jdate", page)
        self.assertNotIn('name="day', page)
        self.assertNotIn('name="kind', page)

    def test_upload_at_2350_0100_1100_1300(self):
        for i, (jd, hh, want) in enumerate((("1405/10/04", 23, "1405/10/04"), ("1405/10/06", 1, "1405/10/05"),
                                            ("1405/10/07", 11, "1405/10/06"), ("1405/10/08", 13, "1405/10/08"))):
            self.send("shahin", (night(1_000_000 + i), "sales.xlsx"), when=(jd, hh, 50 if hh == 23 else 0))
            s = self.by_total(1_000_000 + i)
            self.assertEqual((self.day_of(s), s.held, s.date_source), (want, False, DateSource.AUTO))

    def test_name_date_wins_over_the_upload_time(self):
        self.send("fatemi", (night(2_000_000), "fatemi-1405-10-02.xlsx"))
        self.assertEqual(self.day_of(self.by_total(2_000_000)), "1405/10/02")


# ------------------------------------------------------------------ the main proof
class MainProofTests(T105):
    def test_five_days_uploaded_together_in_mixed_order(self):
        totals = {f"1405/10/0{d}": 1_000_000 * d + 123 for d in range(1, 6)}
        for day, t in totals.items():
            self.closing("shahrara", day, register=t + 50_000, slips=t)           # surplus / shortage never matters
        files = [(night(totals[f"1405/10/0{d}"]), f"s{d}.xlsx") for d in (4, 1, 5, 3, 2)]
        res = self.send("shahrara", *files)
        self.assertEqual(len(res.saved), 5)
        for day, t in totals.items():
            s = self.by_total(t)
            self.assertEqual((self.day_of(s), s.held), (day, False))
            self.assertIn("کل فیش", s.date_note)
            self.assertEqual(s.file.name, f"sales/shahrara/{day.replace('/', '-')}.xlsx")

    def test_exact_match_wins_over_the_time(self):
        self.closing("shahin", "1405/10/02", 9_000_000, slips=8_765_432)
        self.send("shahin", (night(8_765_432), "InvoiceSalesItem - 1405_10_06 19_08.xlsx"))
        self.assertEqual(self.day_of(self.by_total(8_765_432)), "1405/10/02")

    def test_two_days_with_equal_totals(self):
        for day in ("1405/10/01", "1405/10/02"):
            self.closing("fatemi", day, 5_000_000, slips=5_000_000)
        self.send("fatemi", (night(5_000_000), "a.xlsx"))
        s = self.by_total(5_000_000)
        self.assertTrue(s.held)
        self.assertEqual({d for d, _ in services.near_days(s)}, {J("1405/10/01"), J("1405/10/02")})

    def test_equal_totals_decided_by_invoice_numbers(self):
        self.save("fatemi", night(1_000, 1, 3), J("1405/09/30"))
        self.save("fatemi", night(2_000, 200, 3), J("1405/10/02"))
        for day in ("1405/10/01", "1405/10/03"):
            self.closing("fatemi", day, 5_000_000, slips=5_000_000)
        self.send("fatemi", (night(5_000_000, 100, 3), "a.xlsx"))
        s = self.by_total(5_000_000)
        self.assertEqual((self.day_of(s), s.held), ("1405/10/01", False))

    def test_small_difference_is_never_exact(self):
        self.closing("shahin", "1405/10/03", 4_100_000, slips=4_000_000)
        self.send("shahin", (night(3_950_000), "InvoiceSalesItem - 1405_10_03 22_00.xlsx"))   # time agrees
        s = self.by_total(3_950_000)
        self.assertEqual((self.day_of(s), s.held), ("1405/10/03", False))
        self.assertIn("اختلاف", s.date_note)
        self.assertNotIn("دقیقاً", s.date_note)
        self.closing("fatemi", "1405/10/03", 4_100_000, slips=4_000_000)
        self.send("fatemi", (night(3_960_000), "InvoiceSalesItem - 1405_10_06 22_00.xlsx"))  # time disagrees
        t = self.by_total(3_960_000)
        self.assertTrue(t.held)
        self.assertEqual(services.near_days(t)[0], (J("1405/10/03"), 40_000))

    def test_a_kol_fish_that_came_from_a_file_is_never_proof(self):
        self.closing("shahin", "1405/10/02", 3_000_000, slips=7_000_000, origin="file")
        self.send("shahin", (night(7_000_000), "a.xlsx"), when=("1405/10/05", 13, 0))
        s = self.by_total(7_000_000)
        self.assertEqual((self.day_of(s), s.held), ("1405/10/05", False))
        self.assertNotIn("کل فیش", s.date_note)

    def test_missing_cash_reports_entered_later_place_held_files(self):
        self.send("shahin", (night(3_000_111), "a.xlsx"), (night(4_000_222), "b.xlsx"), when=("1405/10/07", 1, 0))
        a, b = self.by_total(3_000_111), self.by_total(4_000_222)
        self.assertTrue(a.held and b.held)                         # two files for one working day, nothing to prove it
        self.assertFalse(services.night_rows(self.locs["shahin"], J("1405/09/01"), J("1405/10/09")).exists())
        self.closing("shahin", "1405/10/05", 3_100_000, slips=3_000_111)
        self.closing("shahin", "1405/10/06", 4_100_000, slips=4_000_222)
        a.refresh_from_db(), b.refresh_from_db()
        self.assertEqual((self.day_of(a), a.held, self.day_of(b), b.held), ("1405/10/05", False, "1405/10/06", False))
        self.assertTrue(AuditLog.objects.filter(action="sales.auto_date").exists())
        self.assertEqual(a.file.name, "sales/shahin/1405-10-05.xlsx")

    def test_edited_cash_report_contradiction_goes_to_the_owner(self):
        self.send("fatemi", (night(6_000_000), "a.xlsx"), when=("1405/10/06", 23, 0))
        s = self.by_total(6_000_000)
        self.closing("fatemi", "1405/10/06", 6_100_000, slips=6_000_000)          # entered later: agrees
        s.refresh_from_db()
        self.assertEqual((s.flag, s.held), ("", False))
        self.closing("fatemi", "1405/10/06", 9_100_000, slips=9_000_000)          # edited: now it disagrees
        s.refresh_from_db()
        self.assertEqual((self.day_of(s), s.held), ("1405/10/06", False))      # never changed by itself
        self.assertTrue(s.flag)
        self.assertIn(s, services.owner_waiting())

    def test_owner_confirmed_date_never_changes_by_itself(self):
        self.send("fatemi", (night(6_500_000), "a.xlsx"), when=("1405/10/06", 23, 0))
        s = self.by_total(6_500_000)
        services.set_date(self.req(self.owner), s, J("1405/10/04"))
        self.closing("fatemi", "1405/10/06", 6_500_000, slips=6_500_000)
        s.refresh_from_db()
        self.assertEqual((self.day_of(s), s.flag, s.date_source), ("1405/10/04", "", DateSource.OWNER))

    def test_cash_report_is_never_changed(self):
        c = self.closing("shahin", "1405/10/03", 4_100_000, slips=4_000_000)
        before = bs.closing_snapshot(c)
        self.send("shahin", (night(4_000_000), "a.xlsx"))
        c.refresh_from_db()
        self.assertEqual(bs.closing_snapshot(c), before)


class CollectedMoneyTests(T105):
    def test_clear_nearest_day_and_the_time_agrees(self):
        self.closing("shahrara", "1405/10/02", 10_000_000)
        self.closing("shahrara", "1405/10/03", 20_000_000)
        self.send("shahrara", (night(19_800_000), "a.xlsx"), when=("1405/10/03", 23, 0))
        s = self.by_total(19_800_000)
        self.assertEqual((self.day_of(s), s.held), ("1405/10/03", False))

    def test_clear_nearest_but_the_time_disagrees_is_doubtful(self):
        self.closing("shahrara", "1405/10/02", 10_000_000)
        self.closing("shahrara", "1405/10/03", 20_000_000)
        self.send("shahrara", (night(19_800_000), "a.xlsx"), when=("1405/10/05", 10, 0))
        s = self.by_total(19_800_000)
        self.assertTrue(s.held)
        self.assertEqual([d for d, _ in services.near_days(s)][:2], [J("1405/10/03"), J("1405/10/02")])

    def test_unclear_nearest_day_is_doubtful_never_the_smaller_shortage(self):
        self.closing("shahrara", "1405/10/02", 19_700_000)
        self.closing("shahrara", "1405/10/03", 20_000_000)
        self.send("shahrara", (night(19_850_000), "a.xlsx"), when=("1405/10/03", 23, 0))
        s = self.by_total(19_850_000)
        self.assertTrue(s.held)
        self.assertEqual(len(services.near_days(s)), 2)


# ------------------------------------------------------------------ rule c, groups, late files, duplicates
class InvoiceTests(T105):
    def test_three_nights_uploaded_together(self):
        self.save("shahin", night(1_000, 1, 3), J("1405/10/01"))
        files = [(night(3_000_003, 300, 3), "c.xlsx"), (night(1_000_001, 100, 3), "a.xlsx"), (night(2_000_002, 200, 3), "b.xlsx")]
        self.send("shahin", *files, when=("1405/10/05", 10, 0))
        got = [(self.day_of(self.by_total(t)), self.by_total(t).held) for t in (1_000_001, 2_000_002, 3_000_003)]
        self.assertEqual(got, [("1405/10/02", False), ("1405/10/03", False), ("1405/10/04", False)])

    def test_a_late_file_finds_its_night_by_invoice_numbers(self):
        self.save("shahin", night(1_000, 1, 3), J("1405/10/01"))
        self.save("shahin", night(3_000, 200, 3), J("1405/10/03"))
        self.send("shahin", (night(2_222_222, 150, 3), "late.xlsx"), when=("1405/10/06", 20, 0))
        s = self.by_total(2_222_222)
        self.assertEqual((self.day_of(s), s.held), ("1405/10/02", False))
        self.assertIn("شماره فاکتور", s.date_note)

    def test_invoice_numbers_that_contradict_the_date(self):
        self.save("shahin", night(3_000, 200, 3), J("1405/10/03"))
        self.send("shahin", (night(555_555, 50, 3), "shahin-1405-10-04.xlsx"))
        s = self.by_total(555_555)
        self.assertTrue(s.held)
        self.assertIn("شماره فاکتور", s.date_note)

    def test_duplicate_content_is_never_stored_or_deducted_twice(self):
        rows = [inv(101, 1, "کالا", 1000, 2), inv(102, 2, "دیگر", 500, 1)]
        self.send("fatemi", (invoice_book(*rows), "a.xlsx"))
        res = self.send("fatemi", (invoice_book(*rows, shared=True), "b.xlsx"))        # other bytes, same sales
        self.assertEqual((len(res.saved), len(res.duplicates)), (0, 1))
        self.assertEqual(SalesFile.objects.count(), 1)
        q = sum(r.quantity for r in services.night_rows(self.locs["fatemi"], J("1405/09/01"), J("1405/10/09")))
        self.assertEqual(q, 3)

    def test_doubtful_file_has_no_stock_effect_until_the_owner_confirms(self):
        self.save("fatemi", night(9_999, 1, 3), J("1405/10/04"))
        with self.at("1405/10/04", 23, 50), self.captureOnCommitCallbacks(execute=True):
            services.upload(self.req(self.mgr["fatemi"]), location=self.locs["fatemi"], files=[up(night(8_888, 500, 2), "x.xlsx")])
        s = SalesFile.objects.get(held=True)
        rng = (J("1405/10/01"), J("1405/10/09"))
        self.assertFalse(services.night_rows(self.locs["fatemi"], *rng).filter(file=s).exists())
        self.assertNotIn(s, list(services.live_files(self.locs["fatemi"])))              # nor in «تحلیل فروش»
        self.assertNotEqual(analysis.latest_night([self.locs["fatemi"]], J("1405/10/09")), None)
        self.assertEqual(s.file.name, "sales/fatemi/1405-10-04-2.xlsx")
        services.set_date(self.req(self.owner), s, J("1405/10/05"))
        s.refresh_from_db()
        self.assertEqual((s.held, s.file.name, s.date_source), (False, "sales/fatemi/1405-10-05.xlsx", DateSource.OWNER))
        self.assertTrue(services.night_rows(self.locs["fatemi"], *rng).filter(file=s).exists())


# ------------------------------------------------------------------ names, void, restore, failure halfway
class NameTests(T105):
    def test_any_name_date_change_replace_void_restore_same_date_twice_month(self):
        self.send("shahin", (night(1_111), "هر نامی.xlsx"), when=("1405/10/02", 22, 0))
        a = self.by_total(1_111)
        self.assertEqual(a.file.name, "sales/shahin/1405-10-02.xlsx")
        self.assertEqual(a.original_name, "هر نامی.xlsx")                                 # the upload name stays
        self.assertTrue(AuditLog.objects.filter(action="sales.upload", summary__contains="هر نامی").exists())
        services.set_date(self.req(self.owner), a, J("1405/10/03"))                      # date change → name at once
        a.refresh_from_db()
        self.assertEqual(a.file.name, "sales/shahin/1405-10-03.xlsx")
        self.assertTrue(os.path.exists(names._abs(a.file.name)))
        self.assertFalse(os.path.exists(names._abs("sales/shahin/1405-10-02.xlsx")))
        self.send("shahin", (night(2_222), "x.xlsx"), when=("1405/10/03", 23, 0), user=self.owner)   # same night: held -2
        b = self.by_total(2_222)
        b.refresh_from_db()
        self.assertTrue(b.held)
        self.assertEqual(b.file.name, "sales/shahin/1405-10-03-2.xlsx")
        services.void(self.req(self.owner), a, "اشتباه")                                  # voided: leaves the name
        a.refresh_from_db(), b.refresh_from_db()
        self.assertEqual(a.file.name, f"sales/shahin/old/1405-10-03_f{a.pk}.xlsx")
        self.assertEqual(b.file.name, "sales/shahin/1405-10-03.xlsx")                    # never kept by a voided file
        services.restore(self.req(self.owner), a)                       # restore: the night has no counted file
        a.refresh_from_db(), b.refresh_from_db()
        self.assertEqual((a.is_live, a.held, a.file.name), (True, False, "sales/shahin/1405-10-03.xlsx"))
        self.assertEqual(b.file.name, "sales/shahin/1405-10-03-2.xlsx")                  # the held one: -2 again
        services.set_date(self.req(self.owner), b, J("1405/10/03"))                       # owner confirms b: replaces a
        a.refresh_from_db(), b.refresh_from_db()
        self.assertEqual((b.file.name, a.is_live, a.file.name), ("sales/shahin/1405-10-03.xlsx", False,
                                                                 f"sales/shahin/old/1405-10-03_f{a.pk}.xlsx"))
        with self.assertRaises(services.BusinessError):                                   # a replaced file stays history
            services.restore(self.req(self.owner), a)
        services.void(self.req(self.owner), b, "اشتباه")
        services.restore(self.req(self.owner), b)
        b.refresh_from_db()
        self.assertEqual((b.is_live, b.held, b.file.name), (True, False, "sales/shahin/1405-10-03.xlsx"))
        m = self.save("shahin", items_book(("7", "کالا", 1000, 4)), J("1405/08/20"), kind=Kind.MONTH)
        self.assertEqual(m.file.name, "sales/shahin/1405-08.xlsx")
        for s in SalesFile.objects.all():                                                 # database = disk, always
            self.assertTrue(os.path.exists(names._abs(s.file.name)), s.file.name)
        self.assertEqual(sorted(self.stored()), sorted(SalesFile.objects.values_list("file", flat=True)))

    def test_failure_halfway_puts_everything_back(self):
        self.send("fatemi", (night(1_234), "a.xlsx"), when=("1405/10/02", 22, 0))
        s = self.by_total(1_234)
        before = (s.file.name, self.stored())
        with mock.patch("apps.salesfiles.services.audit.log", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                services.set_date(self.req(self.owner), s, J("1405/10/01"))
        s.refresh_from_db()
        self.assertEqual((s.file.name, self.stored()), before)
        self.assertEqual(s.period_start, J("1405/10/02"))
        with mock.patch("apps.salesfiles.services.audit.log", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.send("fatemi", (night(5_678), "b.xlsx"))
        self.assertEqual(self.stored(), before[1])                                      # no new file left behind
        self.assertEqual(SalesFile.objects.count(), 1)

    def test_owner_actions_are_owner_only(self):
        self.send("fatemi", (night(4_321), "a.xlsx"))
        s = self.by_total(4_321)
        for u in (self.mgr["fatemi"], self.partner, self.cm):
            self.login(u)
            self.assertEqual(self.client.post(f"/sales-files/{s.pk}/date/", {"date": "1405/10/01"}).status_code, 404)
            self.assertEqual(self.client.post(f"/sales-files/{s.pk}/restore/").status_code, 404)
        self.login(self.mgr["fatemi"])
        page = self.client.get(f"/branch/fatemi/sales-files/{s.pk}/").content.decode()
        self.assertNotIn("تاریخ فروش", page)                                              # managers never see a doubt
        self.login(self.owner)
        page = self.client.get(f"/branch/fatemi/sales-files/{s.pk}/").content.decode()
        self.assertIn("تأیید این روز", page)
        r = self.client.post(f"/sales-files/{s.pk}/date/", {"date": "1405/10/01", "next": "/#sales-dates"})
        self.assertEqual(r.status_code, 302)
        s.refresh_from_db()
        self.assertEqual(s.period_start, J("1405/10/01"))

    def test_owner_waiting_line_on_the_home_page(self):
        self.save("shahin", night(9_999), J("1405/10/04"))
        with self.at("1405/10/04", 23, 50), self.captureOnCommitCallbacks(execute=True):
            services.upload(self.req(self.mgr["shahin"]), location=self.locs["shahin"], files=[up(night(1_111), "x.xlsx")])
        self.login(self.owner)
        page = self.client.get("/", follow=True).content.decode()
        self.assertIn("تاریخ فایل فروش", page)
        self.assertIn('id="sales-dates"', page)
        self.login(self.mgr["shahin"])
        self.assertNotIn('id="sales-dates"', self.client.get("/", follow=True).content.decode())

    def test_files_whose_date_does_not_change_read_the_same(self):
        s = self.save("fatemi", invoice_book(inv(1, 1, "الف", 1000, 3)), J("1405/10/05"))
        rows = list(services.night_rows(self.locs["fatemi"], J("1405/10/05"), J("1405/10/05")).values("code", "quantity"))
        call_command("sales_files_tidy", "--apply", stdout=io.StringIO())
        s.refresh_from_db()
        self.assertEqual(s.period_start, J("1405/10/05"))
        self.assertEqual(list(services.night_rows(self.locs["fatemi"], J("1405/10/05"), J("1405/10/05"))
                              .values("code", "quantity")), rows)


class TidyDatesTests(T105):
    def test_rehearsal_lists_dates_and_apply_only_marks_them(self):
        s = self.save("shahin", night(7_777_777), J("1405/10/01"), user=self.mgr["shahin"])   # chosen by a person
        self.closing("shahin", "1405/10/02", 7_800_000, slips=7_777_777)
        out = io.StringIO()
        call_command("sales_files_tidy", stdout=out)
        text = out.getvalue()
        self.assertIn(f"date #{s.pk} shahin", text)
        self.assertIn("now 1405/10/01, suggested 1405/10/02", text)
        s.refresh_from_db()
        self.assertEqual((s.flag, s.period_start), ("", J("1405/10/01")))
        call_command("sales_files_tidy", "--apply", stdout=io.StringIO())
        call_command("sales_files_tidy", "--apply", stdout=io.StringIO())              # twice: the same
        s.refresh_from_db()
        self.assertEqual(s.period_start, J("1405/10/01"))                              # never changed without the owner
        self.assertTrue(s.flag)
        self.assertEqual(services.suggested_day(s), J("1405/10/02"))


# ------------------------------------------------------------------ backup: server mirror (bash) and PC pull (PowerShell)
ROOT = Path(__file__).resolve().parents[4]


class BackupMirrorTests(TestCase):
    def bash(self):
        exe = shutil.which("bash")
        if not exe and os.name == "nt":                           # Git for Windows, not on PATH for Python
            exe = next((p for p in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe")
                        if os.path.exists(p)), None)
        if not exe:
            self.skipTest("no bash")
        try:
            ok = subprocess.run([exe, "-c", "find --version && sha256sum --version"], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            self.skipTest("bash not usable")
        if ok.returncode or "GNU" not in ok.stdout:
            self.skipTest("no GNU find")
        return exe

    def test_server_mirror_follows_renames_and_never_loses_a_file(self):
        exe = self.bash()
        tmp = Path(tempfile.mkdtemp(prefix="dorin-mirror-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        src = (ROOT / "scripts/server/dorin-backup.sh").read_text(encoding="utf-8")
        fn = src.split("# >>> sales_mirror", 1)[1].split("\n", 1)[1].split("# <<< sales_mirror", 1)[0]
        script = tmp / "m.sh"
        script.write_text("set -Eeuo pipefail\n" + fn + '\nsales_mirror "$1" "$2" "$3"\n', encoding="utf-8", newline="\n")
        app, store, orph = tmp / "app", tmp / "store", tmp / "orph"
        (app / "shahin/1405-10").mkdir(parents=True)
        (app / "shahin/1405-10/shahin_1405-10-02.xlsx").write_bytes(b"night-2")
        (app / "shahin/.new").mkdir()
        (app / "shahin/.new/tmp.xlsx").write_bytes(b"half")                       # hidden work folder: skipped

        def run():
            r = subprocess.run([exe, script.as_posix(), app.as_posix(), store.as_posix(), orph.as_posix()],
                               capture_output=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr.decode(errors="replace"))
            return r.stdout.decode().split()

        def files(p):
            return sorted(x.relative_to(p).as_posix() for x in p.rglob("*") if x.is_file()) if p.exists() else []

        self.assertEqual(run(), ["1", "0", "0"])
        (app / "shahin/1405-10/shahin_1405-10-02.xlsx").rename(app / "shahin/1405-10-02.xlsx")   # the T-105 tidy
        (store / "shahin/lost.xlsx").write_bytes(b"only-here")                    # a store file found nowhere else
        self.assertEqual(run(), ["1", "1", "1"])
        self.assertEqual(files(store), ["shahin/1405-10-02.xlsx"])                # no duplicate under the old name
        self.assertEqual(files(orph), ["shahin/lost.xlsx"])                       # kept, never deleted
        self.assertEqual(run(), ["0", "0", "0"])                                  # twice: nothing
        (app / "shahin/1405-10-02.xlsx").write_bytes(b"other")                    # a name gets other bytes
        (app / "shahin/old").mkdir()
        (app / "shahin/old/1405-10-02_f1.xlsx").write_bytes(b"night-2")           # the old bytes moved to old/
        run()
        self.assertEqual((store / "shahin/1405-10-02.xlsx").read_bytes(), b"other")
        self.assertEqual((store / "shahin/old/1405-10-02_f1.xlsx").read_bytes(), b"night-2")
        self.assertEqual(files(orph), ["shahin/lost.xlsx"])

    def test_pc_pull_renames_by_sha_without_duplicates(self):
        ps = shutil.which("powershell") or shutil.which("pwsh")
        if not ps or os.name != "nt":
            self.skipTest("no Windows PowerShell")
        import hashlib
        tmp = Path(tempfile.mkdtemp(prefix="dorin-pull-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        store, day = tmp / "sales-files", tmp / "day/sales"
        (store / "shahin/1405-10").mkdir(parents=True)
        (store / "shahin/1405-10/shahin_1405-10-02.xlsx").write_bytes(b"night-2")   # kept under the T-093f name
        (store / "shahin/1405-10/keep-me.xlsx").write_bytes(b"not-on-server")
        (day / "shahin").mkdir(parents=True)
        (day / "shahin/1405-10-03.xlsx").write_bytes(b"night-3")                     # sent (recent)
        listing = "".join(f"{hashlib.sha256(b).hexdigest()}  ./{rel}\n" for b, rel in (
            (b"night-2", "shahin/1405-10-02.xlsx"), (b"night-3", "shahin/1405-10-03.xlsx"), (b"gone", "shahin/1405-10-04.xlsx")))
        (tmp / "SALES.sha256").write_text(listing, encoding="ascii", newline="\n")
        cmd = (f". '{(ROOT / 'scripts/sales-sync.ps1').as_posix()}'; "
               f"$r = Sync-SalesFiles -DaySales '{day.as_posix()}' -SalesList '{(tmp / 'SALES.sha256').as_posix()}' "
               f"-Store '{store.as_posix()}'; \"$($r.All) $($r.New) $($r.Renamed) $($r.Removed) $($r.Aside) $($r.Missing -join ',')\"")
        r = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr.decode(errors="replace"))
        self.assertEqual(r.stdout.decode().split(), ["2", "1", "1", "1", "1", "shahin/1405-10-04.xlsx"])
        got = sorted(x.relative_to(store).as_posix() for x in store.rglob("*") if x.is_file())
        self.assertEqual(got, ["_not-on-server/shahin/1405-10/keep-me.xlsx", "shahin/1405-10-02.xlsx", "shahin/1405-10-03.xlsx"])
        self.assertEqual((day / "shahin/1405-10-02.xlsx").read_bytes(), b"night-2")       # the night folder is complete
        r = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr.decode(errors="replace"))             # twice: no duplicate
        got2 = sorted(x.relative_to(store).as_posix() for x in store.rglob("*") if x.is_file())
        self.assertEqual(got2, got)
