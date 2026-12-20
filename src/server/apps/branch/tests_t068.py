"""T-068 (owner, D-089): «مصرف ذغال» row below the cash box — ناهار / شام / جمع کل in kilograms (whole or decimal);
two of three filled → the third is calculated; stored only, never part of any money figure; editable, audited.
All three branches, manager + owner. Invented values only."""
from decimal import Decimal

from apps.core import jalali
from apps.core.models import AuditLog
from apps.finance.tests_t037 import field_code, grid_post
from apps.parties.tests_t013_flow import BRANCHES, D, Base
from . import services
from .models import CashFieldDef, CharcoalUsage

R = CashFieldDef.Role
K = Decimal


class CharcoalRuleTests(Base):
    def test_two_of_three_and_parsing(self):
        c = services.charcoal_complete
        self.assertEqual(c(K("12.5"), K("20"), None), (K("12.5"), K("20"), K("32.5")))
        self.assertEqual(c(None, K("20"), K("32.5")), (K("12.5"), K("20"), K("32.5")))
        self.assertEqual(c(K("12.5"), None, K("32.5")), (K("12.5"), K("20"), K("32.5")))
        self.assertEqual(c(K("7"), None, None), (K("7"), None, None))            # one value: nothing guessed
        with self.assertRaises(services.BusinessError):
            c(K("10"), K("10"), K("25"))                                         # three that disagree
        with self.assertRaises(services.BusinessError):
            c(K("30"), None, K("20"))                                            # total below lunch
        p = services.parse_kg
        self.assertEqual(p("۱۲٫۵"), K("12.5"))
        self.assertEqual(p("12/5"), K("12.5"))
        self.assertEqual(p(" 8 "), K("8"))
        self.assertIsNone(p(""))
        for bad in ("-1", "abc", "1.234", "100000"):
            with self.assertRaises(services.BusinessError, msg=bad):
                p(bad)


class CharcoalPageTests(Base):
    def post(self, code, user=None, **extra):
        loc = self.locs[code]
        self.login(user or self.mgr[code])
        data = grid_post(loc, D, **{f"c1_f_{field_code(loc, R.POS)}": "1,000,000"})
        data.update(extra)
        return self.client.post(f"/branch/{code}/cash/save/", data)

    def page(self, code):
        return self.client.get(f"/branch/{code}/cash/?date={jalali.format_input(D)}").content.decode()

    def test_saved_with_the_box_third_calculated_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            self.assertEqual(self.post(code, cc_1="۱۲٫۵", cc_2="20", cc_3="").status_code, 302, code)
            row = CharcoalUsage.objects.get(location=loc, business_date=D)
            self.assertEqual(row.values(), (K("12.5"), K("20"), K("32.5")))
            page = self.page(code)
            self.assertIn("مصرف ذغال", page)
            self.assertIn('name="cc_3" value="۳۲٫۵"', page)
            # right below the cash box: after the box table, before the save buttons
            self.assertLess(page.index('class="daygrid" data-show'), page.index("data-charcoal"))
            self.assertLess(page.index("data-charcoal"), page.index('name="final"'))

    def test_never_changes_money_figures(self):
        code = BRANCHES[0]
        self.post(code)
        before = services.day_summary(self.locs[code], D)
        self.post(code, cc_1="10", cc_2="", cc_3="30")
        after = services.day_summary(self.locs[code], D)
        self.assertEqual((before.sales, before.expenses), (after.sales, after.expenses))
        self.assertEqual(CharcoalUsage.objects.get(location=self.locs[code]).dinner_kg, K("20"))

    def test_edit_audited_owner_too_and_bad_input_saves_nothing(self):
        code = BRANCHES[1]
        self.post(code, cc_1="10", cc_2="5")
        self.post(code, user=self.owner, cc_1="10", cc_2="6", cc_3="")              # owner edits
        row = CharcoalUsage.objects.get(location=self.locs[code], business_date=D)
        self.assertEqual(row.total_kg, K("16"))
        logs = AuditLog.objects.filter(action="charcoal.save", object_id=str(row.pk)).order_by("id")
        self.assertEqual(logs.count(), 2)
        self.assertEqual((logs[1].before["dinner_kg"], logs[1].after["dinner_kg"]), ("5", "6"))
        self.assertIn("ثبت / اصلاح مصرف ذغال", self.page(code))                     # in the day's edit log
        r = self.post(code, cc_1="10", cc_2="10", cc_3="99")                       # disagree → nothing saved
        self.assertEqual(r.status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.total_kg, K("16"))
        # saving again unchanged adds no log row
        self.post(code, cc_1="10", cc_2="6", cc_3="16")
        self.assertEqual(AuditLog.objects.filter(action="charcoal.save", object_id=str(row.pk)).count(), 2)

    def test_owner_old_day_and_unchanged_save_needs_no_edit_window(self):
        from datetime import timedelta
        from unittest import mock
        code, old = BRANCHES[2], D - timedelta(days=60)
        self.login(self.owner)
        loc = self.locs[code]
        data = grid_post(loc, old, **{f"c1_f_{field_code(loc, R.POS)}": "1,000,000"})
        data.update(cc_1="4", cc_3="9")
        self.assertEqual(self.client.post(f"/branch/{code}/cash/save/", data).status_code, 302)
        self.assertEqual(CharcoalUsage.objects.get(location=loc, business_date=old).dinner_kg, K("5"))
        with mock.patch.object(services, "check_edit_day", side_effect=AssertionError("called")):
            self.assertFalse(services.save_charcoal(type("R", (), {"user": self.owner, "META": {}})(),
                                                    loc, old, (K("4"), K("5"), K("9"))))   # unchanged: no check

    def test_other_branch_cannot_save(self):
        r = self.post(BRANCHES[0], user=self.mgr[BRANCHES[1]], cc_1="5", cc_2="5")
        self.assertIn(r.status_code, (403, 404))
        self.assertFalse(CharcoalUsage.objects.exists())
    def test_inputs_not_hidden_and_value_alone_is_saved(self):
        """T-069 (bug on the server, v1.5): the «مصرف ذغال» inputs carried the class .dg-in, which app.css hides in
        every row that is not .is-editing — after the first save nobody (manager or owner) could type a value. Now:
        own class; a value typed into the charcoal row ALONE (box unchanged) is saved, manager + owner, every branch."""
        import re
        for code in BRANCHES:
            loc = self.locs[code]
            self.post(code)                                                    # the box is saved first (not empty)
            for user, vals in ((self.mgr[code], ("8", "4")), (self.owner, ("9", "5"))):
                self.login(user)
                page = self.page(code)
                inputs = re.findall(r'<input[^>]*name="cc_\d"[^>]*>', page)
                self.assertEqual(len(inputs), 3, code)
                for i in inputs:
                    self.assertNotIn("dg-in", i)                               # the CSS-hidden class
                    self.assertNotIn("readonly", i)
                    self.assertNotIn("disabled", i)
                self.post(code, user=user, cc_1=vals[0], cc_2=vals[1], cc_3="")
                row = CharcoalUsage.objects.get(location=loc, business_date=D)
                self.assertEqual(row.values(), (K(vals[0]), K(vals[1]), K(vals[0]) + K(vals[1])), code)
                self.assertIn(f'name="cc_1" value="{jalali.to_fa_digits(vals[0])}"', self.page(code))
