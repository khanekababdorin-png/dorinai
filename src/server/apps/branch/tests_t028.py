"""T-028: «گزارش صندوق» page (one box per day like docs/forms/cash.jpg), the 6-item branch menu, the owner's branch
picker, «ثبت نهایی» (display only), the edit log, the past-days list and the Shahin source migration.
Grid tests reused from the paused T-026. Temporary test DB only; all amounts are invented."""
import importlib
from datetime import timedelta

from django.apps import apps as django_apps
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core import jalali
from apps.core.models import AuditLog, Location
from . import cash, services
from .models import CashClosing, CashClosingPersonLine, CashFieldDef, Expense, PaymentSource, Receivable

PW = "Test-pass-12345"
MENU = ["گزارش صندوق", "کارت‌ها", "حساب با مرکزی", "بیشتر"]     # T-086 (owner): suppliers / personnel / files under «بیشتر»


class T028CashReportTests(TestCase):
    def setUp(self):
        self.branches = list(Location.objects.filter(kind=Location.Kind.BRANCH, is_active=True, branch_ops_enabled=True))
        self.owner = User.objects.create_user("t_owner", password=PW, role=Role.OWNER)
        self.cm = User.objects.create_user("t_cm", password=PW, role=Role.CENTRAL_MANAGER)
        self.mgr = {b.code: User.objects.create_user(f"t_{b.code}", password=PW, role=Role.BRANCH_MANAGER, location=b)
                    for b in self.branches}
        self.today = timezone.localdate()
        self.d = jalali.format_input(self.today)

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("accounts:login"),
                                          {"username": user.username, "password": PW}).status_code, 302)

    def url(self, name, loc, *args):
        return reverse(f"branch:{name}", args=[loc.code, *args])

    def fields(self, loc, role):
        return list(CashFieldDef.objects.filter(location=loc, is_active=True, kind="manual", role=role))

    def cash_post(self, loc, col, pos=10_000_000, cash_=2_000_000, returned=0, slips=None, day=None):
        data = {"date": jalali.format_input(day) if day else self.d}
        p = self.fields(loc, "pos")[0]
        c = self.fields(loc, "cash")[0]
        data[f"c{col}_f_{p.code}"] = f"{pos:,}"
        data[f"c{col}_f_{c.code}"] = str(cash_)
        for f in self.fields(loc, "returned"):
            data[f"c{col}_f_{f.code}"] = str(returned)
        for f in self.fields(loc, "total_slips"):
            data[f"c{col}_f_{f.code}"] = str(slips if slips is not None else pos + cash_)
        return data

    # ------------------------------------------------------------------ access, menu, landing

    def test_menu_six_items_every_branch_and_landing(self):
        for b in self.branches:
            self.login(self.mgr[b.code])
            self.assertRedirects(self.client.get("/"), "/home/")        # T-084: the new home (cash report one tap away)
            r = self.client.get(self.url("cash", b))
            self.assertEqual(r.status_code, 200)
            self.assertEqual([n["label"] for n in r.context["nav_items"]], ["داشبورد", *MENU[:-1], "انبار", MENU[-1]])   # T-084: + «داشبورد»; T-099: + «انبار»
            self.assertTrue(r.context["nav_items"][1]["active"])
            other = next(x for x in self.branches if x != b)
            self.assertEqual(self.client.get(self.url("cash", other)).status_code, 404)
            self.assertIn(self.client.post(self.url("cash_save", other), self.cash_post(other, 1)).status_code,
                          (403, 404))
            self.assertFalse(CashClosing.objects.filter(location=other).exists())
        self.login(self.cm)
        self.assertEqual(self.client.get(self.url("cash", self.branches[0])).status_code, 404)

    def test_old_pages_kept_but_cash_entry_only_here(self):
        b = self.branches[0]
        self.login(self.mgr[b.code])
        self.client.post(self.url("cash_save", b), self.cash_post(b, 1))
        c = CashClosing.objects.get(location=b)
        for name, args in (("dashboard", []), ("closing_list", []), ("receivable_list", []), ("closing_detail", [c.pk]),
                           ("closing_edit", [c.pk])):
            self.assertEqual(self.client.get(self.url(name, b, *args)).status_code, 200, name)
        page = self.client.get(self.url("closing_list", b)).content.decode()
        self.assertNotIn("closings/new/", page)
        self.assertIn(self.url("cash", b), page)
        page = self.client.get(self.url("closing_detail", b, c.pk)).content.decode()
        self.assertNotIn(f"closings/{c.pk}/edit/", page)
        for name in ("expense_list",):
            self.assertNotIn("closings/new/", self.client.get(self.url(name, b)).content.decode())
        r = self.client.get(reverse("finance:sources", args=[b.code]))
        self.assertEqual([n["label"] for n in r.context["nav_items"] if n["active"]], ["کارت‌ها"])

    # ------------------------------------------------------------------ grid (T-026 rules kept)

    def test_lunch_and_total_columns_cumulative(self):
        for b in self.branches:
            self.login(self.mgr[b.code])
            data = self.cash_post(b, 1, pos=10_000_000, cash_=1_000_000)
            data.update(self.cash_post(b, 3, pos=25_000_000, cash_=3_000_000))
            self.assertEqual(self.client.post(self.url("cash_save", b), data).status_code, 302)
            by = {c.shift: c for c in CashClosing.objects.filter(location=b, business_date=self.today, is_void=False)}
            self.assertEqual(set(by), {1, 3})
            self.assertEqual(services.day_summary(b, self.today).sales, 28_000_000)     # counted once (T-024)
            grid = self.client.get(self.url("cash", b)).context["grid"]
            self.assertEqual(grid.derived, 2)
            reg = next(r for r in grid.rows if r.role == "total_after_returns")
            self.assertEqual([c.value for c in reg.cells], [11_000_000, 17_000_000, 28_000_000])
            self.assertFalse(any(c.editable for row in grid.rows for c in row.cells if c.col == 2))

    def test_rows_exactly_the_paper_rows_no_extra(self):
        """Rows = the branch's active fields (sources, «پوز X», receivables, returns, totals); no sales line etc."""
        for b in self.branches:
            self.login(self.mgr[b.code])
            grid = self.client.get(self.url("cash", b)).context["grid"]
            labels = [r.label for r in grid.rows if r.kind not in ("person", "group")]   # T-036: + group headers
            # T-029 (D-044): a row that feeds a source is named after it («پوز GF», «نقدی»)
            expected = [f.source.cash_label if f.source_id else f.label
                        for f in CashFieldDef.objects.filter(location=b, is_active=True).exclude(kind="person_lines")]
            self.assertEqual(labels, expected)
            self.assertEqual([c["label"] for c in grid.columns], ["ناهار", "شام", "جمع"])

    def test_pos_x_rows_become_person_lines(self):
        b = next(x for x in self.branches if services.active_persons(x))
        self.login(self.mgr[b.code])
        grid = self.client.get(self.url("cash", b)).context["grid"]
        prow = next(r for r in grid.rows if r.kind == "person")
        data = self.cash_post(b, 1)
        data[prow.cells[0].name] = "1,500,000"
        self.assertEqual(self.client.post(self.url("cash_save", b), data).status_code, 302)
        lines = CashClosingPersonLine.objects.filter(closing__location=b, superseded_at__isnull=True)
        self.assertEqual([l.amount for l in lines], [1_500_000])

    def test_invalid_amount_saves_nothing_and_row_stays_open(self):
        b = self.branches[0]
        self.login(self.mgr[b.code])
        data = self.cash_post(b, 1)
        bad = next(k for k in data if k.startswith("c1_f_"))
        data[bad] = "abc"
        r = self.client.post(self.url("cash_save", b), data)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(CashClosing.objects.filter(location=b).exists())
        self.assertIn("f_" + bad.split("_f_", 1)[1], r.context["editing"])

    def test_receivable_entry_has_its_own_row(self):
        b = self.branches[0]
        self.login(self.mgr[b.code])
        data = self.cash_post(b, 1)
        # T-037: «وجه مانده» is a row of the table, one amount per column
        data.update({"rc_name": ["مشتری آزمایشی"], "rc_phone": [""], "rc_a1": ["300000"], "rc_a2": [""], "rc_a3": [""]})
        self.assertEqual(self.client.post(self.url("cash_save", b), data).status_code, 302)
        r = Receivable.objects.get()
        page = self.client.get(self.url("cash", b))
        self.assertEqual([x.pk for x in page.context["rc_entries"]], [r.pk])
        self.assertContains(page, self.url("receivable_detail", b, r.pk))
        self.assertContains(page, "مشتری آزمایشی")

    def test_receivable_on_covered_shift_refused(self):
        b = self.branches[0]
        self.login(self.mgr[b.code])
        self.assertEqual(self.client.post(self.url("cash_save", b), self.cash_post(b, 3)).status_code, 302)
        data = self.cash_post(b, 1)
        data.update({"rc_name": [""], "rc_phone": [""], "rc_a1": ["100000"], "rc_a2": [""], "rc_a3": [""]})   # T-037
        self.assertEqual(self.client.post(self.url("cash_save", b), data).status_code, 200)
        self.assertFalse(Receivable.objects.exists())

    def test_future_date_refused(self):
        """T-040 (owner, D-050): a future day = owner only — the manager is refused, the owner saves."""
        b = self.branches[0]
        future = self.today + timedelta(days=1)
        self.login(self.mgr[b.code])
        self.client.post(self.url("cash_save", b), self.cash_post(b, 1, day=future))
        self.assertFalse(CashClosing.objects.exists())
        self.login(self.owner)
        self.client.post(self.url("cash_save", b), self.cash_post(b, 1, day=future))
        self.assertTrue(CashClosing.objects.filter(business_date=future).exists())

    # ------------------------------------------------------------------ per-row edit, «ثبت نهایی», edit log

    def test_row_edit_buttons_and_final_is_display_only(self):
        b = self.branches[0]
        self.login(self.mgr[b.code])
        r = self.client.get(self.url("cash", b))
        self.assertTrue(r.context["grid"].empty)                     # empty day: every row open for entry
        self.assertNotContains(r, "data-dg-edit")
        data = self.cash_post(b, 1)
        data["final"] = "1"
        self.assertEqual(self.client.post(self.url("cash_save", b), data).status_code, 302)
        mark = AuditLog.objects.get(action="cash.final", location=b)
        self.assertEqual(mark.object_id, self.today.isoformat())
        r = self.client.get(self.url("cash", b))
        self.assertEqual(r.context["final"].pk, mark.pk)
        self.assertFalse(r.context["changed_after_final"])
        self.assertContains(r, "ثبت نهایی")
        f = self.fields(b, "cash")[0]
        self.assertContains(r, f'data-dg-edit="f_{f.code}"')        # edit button per row, also after final
        r = self.client.get(self.url("cash", b) + f"?edit=f_{f.code}")
        self.assertIn(f"f_{f.code}", r.context["editing"])
        # no lock: the manager still edits the day after «ثبت نهایی»
        data = self.cash_post(b, 1)
        data[f"c1_f_{f.code}"] = "4,000,000"
        self.assertEqual(self.client.post(self.url("cash_save", b), data).status_code, 302)
        c = CashClosing.objects.get(location=b)
        self.assertEqual(services.closing_figures(c)[0][f.code], 4_000_000)
        r = self.client.get(self.url("cash", b))
        self.assertTrue(r.context["changed_after_final"])
        # edit log: who / when / what — T-089 (owner): kept (cash.edit_log / audit log), no longer shown on this page
        from apps.branch import cash as cash_mod
        upd = next(h for h in cash_mod.edit_log(b, timezone.localdate()) if h.action == "closing.update")
        self.assertEqual(upd.actor, self.mgr[b.code])
        self.assertIn((f.label, 2_000_000, 4_000_000), upd.changes)
        self.assertNotContains(r, "سابقه‌ی ویرایش این روز")

    def test_final_on_empty_day_refused(self):
        b = self.branches[0]
        self.login(self.mgr[b.code])
        self.client.post(self.url("cash_save", b), {"date": self.d, "final": "1"})
        self.assertFalse(AuditLog.objects.filter(action="cash.final").exists())

    # ------------------------------------------------------------------ past days

    def test_past_days_list_and_past_day_edit(self):
        b = self.branches[0]
        past = self.today - timedelta(days=3)
        self.login(self.mgr[b.code])
        self.assertEqual(self.client.post(self.url("cash_save", b),
                                          self.cash_post(b, 1, pos=5_000_000, cash_=0, day=past)).status_code, 302)
        r = self.client.get(self.url("cash", b))
        days = {d.day: d for d in r.context["days"]}
        self.assertEqual(days[self.today].has_report, False)
        self.assertEqual((days[past].register, days[past].over_short, days[past].complete), (5_000_000, 0, False))
        self.assertContains(r, f"?date={jalali.format_input(past)}")
        # the manager edits that past day (pilot: any day); the list follows (read, nothing stored)
        data = self.cash_post(b, 2, pos=1_000_000, cash_=0, slips=900_000, day=past)
        data.update({k: v for k, v in self.cash_post(b, 1, pos=5_000_000, cash_=0, day=past).items() if k != "date"})
        self.assertEqual(self.client.post(self.url("cash_save", b), data).status_code, 302)
        t = cash.day_total(b, past)
        self.assertEqual((t.register, t.over_short, t.complete), (6_000_000, 100_000, True))
        self.assertEqual(t.register, services.day_summary(b, past).sales)

    def test_day_total_full_shift_counts_once(self):
        b = self.branches[0]
        self.login(self.owner)
        data = self.cash_post(b, 1, pos=4_000_000, cash_=0)
        data.update(self.cash_post(b, 3, pos=9_000_000, cash_=0))
        self.client.post(self.url("cash_save", b), data)
        t = cash.day_total(b, self.today)
        self.assertEqual((t.register, t.complete), (9_000_000, True))

    # ------------------------------------------------------------------ owner

    def test_owner_menu_pick_branch_and_edit_any_day(self):
        self.login(self.owner)
        r = self.client.get(reverse("owner:cash"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("گزارش صندوق", [n["label"] for n in r.context["nav_items"]])
        for b in self.branches:
            self.assertContains(r, self.url("cash", b))
        past = self.today - timedelta(days=40)
        for b in self.branches:
            self.assertEqual(self.client.post(self.url("cash_save", b), self.cash_post(b, 3, day=past)).status_code, 302)
            r = self.client.get(self.url("cash", b) + "?date=" + jalali.format_input(past))
            self.assertTrue(r.context["can_edit_day"])
            self.assertContains(r, 'class="pencil"')
            self.assertEqual([n["label"] for n in r.context["nav_items"] if n["active"]], ["گزارش صندوق"])
            self.assertEqual([t["label"] for t in r.context["branch_tabs"]], MENU)


class T028ShahinSourceMigrationTests(TestCase):
    """The data migration is idempotent and keeps history: run it again on a drifted database."""

    def test_migration_fixes_drift_and_keeps_history(self):
        mig = importlib.import_module("apps.branch.migrations.0021_t028_shahin_cash_source")
        shahin = Location.objects.get(code="shahin")
        owner = User.objects.create_user("t_owner_m", password=PW, role=Role.OWNER)
        other = PaymentSource.objects.get(location=shahin, code="other")
        cash_src = PaymentSource.objects.get(location=shahin, code="cash")
        PaymentSource.objects.filter(pk=other.pk).update(is_active=True)            # drift on a live server
        PaymentSource.objects.filter(pk=cash_src.pk).update(is_active=False)
        CashFieldDef.objects.filter(source=cash_src).update(is_active=False)
        e = Expense.objects.create(location=shahin, expense_date=timezone.localdate(), expense_time="10:00",
                                   amount=1000, description="قدیمی", payment_source=other, created_by=owner)
        mig.forward(django_apps, None)
        other.refresh_from_db()
        cash_src.refresh_from_db()
        self.assertFalse(other.is_active)
        self.assertTrue(cash_src.is_active)
        self.assertTrue(CashFieldDef.objects.get(source=cash_src).is_active)
        self.assertTrue(Expense.objects.filter(pk=e.pk, payment_source=other, is_void=False).exists())   # kept
        n = AuditLog.objects.count()
        self.assertGreaterEqual(n, 3)
        mig.forward(django_apps, None)                                                  # idempotent
        self.assertEqual(AuditLog.objects.count(), n)
        self.assertEqual(PaymentSource.objects.filter(location=shahin, kind="cash").count(), 1)
        other_branches = PaymentSource.objects.exclude(location=shahin)
        self.assertTrue(other_branches.filter(code="petty_transfer", is_active=True).exists())
