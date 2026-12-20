"""T-066 (owner answers 1405/09/29), all three branches. Invented amounts only.
(3) D-086: «گزارش صندوق» day tools — move a saved column (ناهار / شام / جمع) to either other column in one click
    (swap when that one is saved too; the same records, nothing retyped, nothing counted twice); «پاک کردن این روز»
    (soft delete, logged) and «برگشت»; manager and owner; another branch = 404.
(4) the column heads «ناهار / شام / جمع کل» are the bold heads.
(1) D-085: the manager sees no shortage warning / colour (tests in branch.tests_t054, finance.tests_t060 / t061,
    core.tests_t063)."""
from apps.core import jalali
from apps.core.models import AuditLog
from apps.finance.tests_t037 import field_code, grid_post
from apps.parties.tests_t013_flow import BRANCHES, D, Base
from . import cash, services
from .models import CashClosing, CashFieldDef

R = CashFieldDef.Role


class CashDayToolsTests(Base):
    def save(self, code, user=None, **typed):
        loc = self.locs[code]
        self.login(user or self.mgr[code])
        r = self.client.post(f"/branch/{code}/cash/save/", grid_post(loc, D, **typed))
        self.assertEqual(r.status_code, 302, code)

    def pos(self, code, col, amount, **extra):
        self.save(code, **{f"c{col}_f_{field_code(self.locs[code], R.POS)}": amount}, **extra)

    def tool(self, code, **data):
        return self.client.post(f"/branch/{code}/cash/day-tools/", {"date": jalali.format_input(D), **data})

    def live(self, code):
        return {c.shift: c for c in CashClosing.objects.filter(location=self.locs[code], business_date=D, is_void=False)}

    def test_move_lunch_to_dinner_then_to_total_every_branch(self):
        for code in BRANCHES:
            self.pos(code, 1, "1,000,000")
            pk = self.live(code)[1].pk
            page = self.client.get(f"/branch/{code}/cash/?date={jalali.format_input(D)}").content.decode()
            self.assertIn('name="move" value="1-2"', page)
            self.assertIn('name="move" value="1-3"', page)
            self.assertEqual(self.tool(code, move="1-2").status_code, 302)
            self.assertEqual({s: c.pk for s, c in self.live(code).items()}, {2: pk})     # same record, new column
            self.assertEqual(self.tool(code, move="2-3").status_code, 302)
            self.assertEqual({s: c.pk for s, c in self.live(code).items()}, {3: pk})
            t = cash.day_total(self.locs[code], D)
            self.assertTrue(t.complete)                                                  # now the whole day
            self.assertEqual(AuditLog.objects.filter(action="cash.move_column", object_id=str(pk)).count(), 2)
            self.tool(code, move="3-1")                                                  # undo = the move back
            self.assertEqual(set(self.live(code)), {1})

    def test_swap_lunch_and_dinner_keeps_the_day_total(self):
        code = "shahin"
        self.pos(code, 1, "1,000,000")
        self.pos(code, 2, "3,000,000")
        before = cash.day_total(self.locs[code], D)
        lunch, dinner = self.live(code)[1].pk, self.live(code)[2].pk
        self.tool(code, move="1-2")
        self.assertEqual({s: c.pk for s, c in self.live(code).items()}, {1: dinner, 2: lunch})
        after = cash.day_total(self.locs[code], D)
        self.assertEqual((after.register, after.over_short), (before.register, before.over_short))   # counted once

    def test_move_dinner_into_calculated_total(self):
        """ناهار + شام saved (جمع calculated); the dinner numbers were really the whole day -> «شام → جمع کل»."""
        code = "fatemi"
        self.pos(code, 1, "1,000,000")
        self.pos(code, 2, "5,000,000")
        self.tool(code, move="2-3")
        self.assertEqual(set(self.live(code)), {1, 3})
        grid = cash.cash_grid(self.locs[code], D)
        self.assertEqual(grid.derived, 2)                                    # dinner = جمع − ناهار
        self.assertTrue(self.live(code)[1].covered)                          # lunch inside the day: counted once

    def test_refused_when_money_would_hide_inside_the_total(self):
        code = "shahrara"
        self.pos(code, 3, "2,000,000", rc_name="مشتری آزمون", rc_a3="500,000")   # «وجه مانده» on جمع
        self.pos(code, 1, "400,000")
        r = self.tool(code, move="3-1")                                     # would put the «وجه مانده» inside جمع
        self.assertEqual(r.status_code, 302)
        self.assertEqual({s: c.shift for s, c in self.live(code).items()}, {1: 1, 3: 3})   # nothing moved
        self.assertFalse(AuditLog.objects.filter(action="cash.move_column").exists())

    def test_clear_day_logged_and_undo_every_branch(self):
        for code in BRANCHES:
            self.pos(code, 1, "1,000,000")
            self.pos(code, 2, "2,000,000")
            before = cash.day_total(self.locs[code], D)
            self.assertEqual(self.tool(code, clear="1").status_code, 302)
            self.assertEqual(self.live(code), {})
            self.assertFalse(cash.day_total(self.locs[code], D).has_report)   # «داده ثبت نشده», never 0
            self.assertEqual(CashClosing.objects.filter(location=self.locs[code], business_date=D).count(), 2)
            self.assertTrue(AuditLog.objects.filter(action="cash.clear_day", location=self.locs[code]).exists())
            page = self.client.get(f"/branch/{code}/cash/?date={jalali.format_input(D)}").content.decode()
            self.assertIn("برگشت پاک کردن این روز", page)
            self.assertEqual(self.tool(code, undo="1").status_code, 302)
            self.assertEqual(set(self.live(code)), {1, 2})
            after = cash.day_total(self.locs[code], D)
            self.assertEqual((after.register, after.over_short), (before.register, before.over_short))

    def test_owner_may_use_tools_other_branch_manager_may_not(self):
        self.pos("shahin", 1, "1,000,000")
        self.login(self.mgr["fatemi"])
        self.assertEqual(self.tool("shahin", move="1-2").status_code, 404)
        self.assertEqual(set(self.live("shahin")), {1})
        self.login(self.owner)
        self.tool("shahin", move="1-2")
        self.assertEqual(set(self.live("shahin")), {2})
        with self.assertRaises(services.BusinessError):
            services.move_cash_column(None, self.locs["shahin"], D, 1, 2)    # nothing saved in ناهار any more

    def test_bold_column_heads(self):
        self.login(self.mgr["shahin"])
        page = self.client.get(f"/branch/shahin/cash/?date={jalali.format_input(D)}").content.decode()
        self.assertEqual(page.count('class="dg-colhead__name"'), 3)
        self.assertIn(">جمع کل</span>", page)

    # ---- finance-reviewer WARNs (T-066): automatic barats follow a move; undo is all-or-none and only once
    def test_central_pos_barat_follows_the_moved_report_every_branch(self):
        for code in BRANCHES:
            loc = self.locs[code]
            c = self.save_closing(loc, self.ghasemi_pos(loc))                 # «جمع» with a central «پوز قاسمی» row
            debt = self.branch_debt(loc)
            self.login(self.mgr[code])
            self.tool(code, move="3-1")
            self.assertEqual(self.branch_debt(loc), debt, code)               # same barat, counted once
            self.tool(code, move="1-2")
            self.assertEqual(self.branch_debt(loc), debt, code)
            self.assertEqual({s: x.pk for s, x in self.live(code).items()}, {2: c.pk})

    def test_undo_refused_when_the_column_has_a_new_report_and_only_once(self):
        code = "shahin"
        self.pos(code, 1, "1,000,000")
        self.pos(code, 2, "2,000,000")
        self.tool(code, clear="1")
        self.pos(code, 1, "700,000")                                         # a new lunch report after the clear
        self.tool(code, undo="1")
        self.assertEqual(set(self.live(code)), {1})                          # nothing restored (all or none)
        self.assertEqual(len(services.cleared_closings(self.locs[code], D)), 2)
        self.tool(code, clear="1")
        self.tool(code, undo="1")
        self.assertEqual(set(self.live(code)), {1})                          # the new lunch is back
        self.assertEqual(services.cleared_closings(self.locs[code], D), [])  # finished: no second undo
