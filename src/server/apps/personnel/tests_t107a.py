"""T-107a (owner, D-126). Part 1: «تسویه حقوق کامل» — the amount is shown before saving, may be changed, and the payment
is edited / voided on one small page. Invented test data only (salary 30,000,000 → a closed month pays 32,000,000)."""
from datetime import timedelta

from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.branch import services as bs
from apps.branch.models import Expense, PaymentSource
from apps.branch.tests import PW
from apps.central import services as central
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.finance import cards
from apps.finance import services as finance
from apps.personnel import payments
from apps.personnel import services as ps

from .tests import nid, req
from .tests_t042 import BRANCHES, T042Base

FULL = 32_000_000


class T107Base(T042Base):
    def setUp(self):
        super().setUp()
        self.partner = User.objects.create_user("t_partner107", password=PW, role=Role.PARTNER)
        self.accountant = User.objects.create_user("t_acc107", password=PW, role=Role.ACCOUNTANT)
        self.kitchen = Location.objects.get(kind=Location.Kind.KITCHEN)
        self.n = 0

    def person(self, loc, **over):
        from .tests import data
        self.n += 1
        over.setdefault("national_id", nid(f"6{self.n:02d}456789"[:9]))
        over.setdefault("first", f"کس{self.n}")
        return ps.create_employee(req(self.owner), location=loc, data=data(**over))

    def places(self):
        """(paying branch code, person): each branch's own staff, and central staff paid from Fatemi."""
        return [(c, self.person(self.locs[c])) for c in BRANCHES] + [("fatemi", self.person(self.kitchen))]

    def card(self, code):
        return next(s for s in cards.card_sources(self.locs[code]) if s.is_active and s.code != "cash"
                    and not s.requires_note)

    def month(self, m=None):
        return "%d/%02d" % (m or self.prev)

    def quote(self, code, e, month=None, day=None):
        r = self.client.get(reverse("branch:staff_full_quote", args=[code]), {
            "employee": e.pk, "salary_month": self.month(month), "date": jalali.format_input(day or self.today)})
        self.assertEqual(r.status_code, 200)
        return r.json()

    def save_card(self, code, e, amount, shown, src=None, **over):
        d = {"action": "staff", "date": self.day, "employee": str(e.pk), "kind": "settlement_full",
             "salary_month": self.month(), "amount": str(amount), "shown": str(shown)}
        d.update(over)
        return self.client.post(reverse("finance:card_save", args=[code, (src or self.cash(code)).pk]), d)

    def save_person(self, code, e, amount, shown, **over):
        d = {"date": self.day, "kind": "settlement_full", "source": str(self.cash(code).pk),
             "salary_month": self.month(), "amount": str(amount), "shown": str(shown)}
        d.update(over)
        return self.client.post(reverse("personnel:pay", args=[code, e.pk]), d)

    def edit(self, x, amount=None, source=None, day=None, note="", next_="/x/"):
        x.refresh_from_db()
        return self.client.post(reverse("branch:staff_payment", args=[x.location.code, x.pk]), {
            "amount": str(amount if amount is not None else x.amount), "source": str((source or x.payment_source).pk),
            "date": jalali.format_input(day or x.expense_date), "note": note, "next": next_})

    def picture(self, code, e):
        """Every figure a staff payment reaches."""
        loc = self.locs[code]
        r = ps.month_salary(e, *self.prev)
        t = self.today
        return {"cash": [finance.computed_balance(self.cash(code), t + timedelta(days=d)) for d in (-2, -1, 0, 1)],
                "card": [finance.computed_balance(self.card(code), t + timedelta(days=d)) for d in (-2, -1, 0, 1)],
                "month": (r.remaining, r.settled, r.settlements), "person": ps.employee_balance(e).amount,
                "debt": central.balance(loc).balance, "day": vars(bs.day_summary(loc, t)).get("expenses")}


class QuoteTests(T107Base):
    def test_shown_is_saved_every_place_and_both_forms(self):
        for code, e in self.places():
            self.login(self.mgr[code])
            q = self.quote(code, e)
            self.assertEqual((q["ok"], q["amount"]), (True, FULL), code)
            self.assertEqual(bool(q["parts"]), e.location_id != self.kitchen.pk)
            r = self.save_card(code, e, q["amount"], q["amount"])
            self.assertEqual(r.status_code, 302)
            x = Expense.objects.get(employee=e)
            self.assertEqual((x.amount, x.salary_full, x.location.code), (q["amount"], True, code))
            again = self.quote(code, e)
            self.assertFalse(again["ok"])
            self.assertIn("کامل", again["reason"])
        e = self.person(self.locs["shahin"])
        self.login(self.mgr["shahin"])
        self.assertEqual(self.save_person("shahin", e, FULL, FULL).status_code, 302)
        self.assertTrue(Expense.objects.get(employee=e).salary_full)

    def test_parts_sum_and_change_with_month(self):
        e = self.person(self.locs["fatemi"])
        ps.record_staff_payment(req(self.owner), location=self.locs["fatemi"], employee=e, kind="settlement",
                                source=self.cash("fatemi"), day=self.today, amount=2_000_000, salary_month=self.prev)
        q = ps.full_settlement(e, self.today, self.prev)
        self.assertEqual((q.amount, sum(v for _, v in q.parts)), (FULL - 2_000_000, FULL - 2_000_000))
        older = ps.shift_month(*self.prev, -1)
        self.login(self.mgr["fatemi"])
        self.assertEqual(self.quote("fatemi", e, older)["amount"], ps.month_salary(e, *older).remaining)

    def test_lower_equal_higher(self):
        loc = self.locs["shahrara"]
        self.login(self.mgr["shahrara"])
        low, high = self.person(loc), self.person(loc)
        self.save_card("shahrara", low, 20_000_000, FULL)
        x = Expense.objects.get(employee=low)
        self.assertEqual((x.amount, x.salary_full, x.staff_kind_label), (20_000_000, False, "تسویه حقوق"))
        r = ps.month_salary(low, *self.prev)
        self.assertEqual((r.remaining, r.settled), (FULL - 20_000_000, False))
        self.save_card("shahrara", high, FULL + 3_000_000, FULL)
        got = list(Expense.objects.filter(employee=high).order_by("pk").values_list("employee_kind", "amount"))
        self.assertEqual(got, [("settlement", FULL), ("advance", 3_000_000)])
        self.assertTrue(ps.month_salary(high, *self.prev).settled)

    def test_stale_figure_saves_nothing_and_shows_the_new_one(self):
        code = "fatemi"
        e = self.person(self.locs[code])
        self.login(self.mgr[code])
        self.pay(code, e, "settlement", 4_000_000, month=self.prev)      # changed after the form was opened
        for r in (self.save_card(code, e, FULL, FULL), self.save_person(code, e, FULL, FULL)):
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, 'name="shown" value="28000000"')
            self.assertContains(r, 'value="28000000"')
        r = self.save_card(code, e, 5_000_000, FULL)                    # a lower amount the person typed is kept
        self.assertContains(r, 'autocomplete="off" value="5000000"')
        self.assertEqual(Expense.objects.filter(employee=e).count(), 1)
        for r in (self.save_card(code, e, "", ""), self.save_person(code, e, 7, "")):     # figure never seen
            self.assertEqual(r.status_code, 200)
        self.assertEqual(Expense.objects.filter(employee=e).count(), 1)

    def test_person_who_left_and_reasons(self):
        code = "shahin"
        e = self.person(self.locs[code])
        ps.resign_employee(req(self.owner), employee=e, last_day=self.today - timedelta(days=1))
        self.login(self.mgr[code])
        e.refresh_from_db()
        fs = ps.final_settlement(e, ps.departed_period(e))
        q = self.quote(code, e)
        self.assertEqual(q["amount"], fs.remaining)
        self.save_person(code, e, q["amount"], q["amount"])
        x = Expense.objects.get(employee=e)
        self.assertEqual((x.amount, x.salary_full), (fs.remaining, True))
        self.assertIn("نمانده", self.quote(code, e)["reason"])
        payments.void_payment(req(self.mgr[code]), x, "آزمون")
        self.save_card(code, e, 1_000_000, q["amount"])                      # lower: the rest stays open
        x = Expense.objects.get(employee=e, is_void=False)
        self.assertFalse(x.salary_full)
        self.assertEqual(ps.employment_status(e)[0], ps.Status.LEFT_UNSETTLED)
        none = self.person(self.locs[code], monthly_salary=None)
        self.assertIn("محاسبه نمی‌شود", self.quote(code, none)["reason"])

    def test_roles(self):
        e = self.person(self.locs["fatemi"])
        url = reverse("branch:staff_full_quote", args=["fatemi"])
        for user, ok in ((self.owner, True), (self.partner, True), (self.mgr["fatemi"], True), (self.mgr["shahin"], False),
                         (self.central, False), (self.accountant, False)):
            self.login(user)
            r = self.client.get(url, {"employee": e.pk, "salary_month": self.month(), "date": self.day})
            self.assertEqual(r.status_code == 200 and r.json()["ok"], ok, user.username)
            self.assertEqual("32" in r.content.decode() and r.status_code == 200 and ok, ok)
        self.login(self.mgr["shahin"])                 # another branch's person through my own address
        r = self.client.get(reverse("branch:staff_full_quote", args=["shahin"]), {"employee": e.pk})
        self.assertFalse(r.json()["ok"])


class EditTests(T107Base):
    def test_lower_equal_higher_after_saving_every_place(self):
        for code, e in self.places():
            self.login(self.mgr[code])
            start = self.picture(code, e)
            x = self.pay(code, e, "settlement_full", month=self.prev)[0][0]
            paid = self.picture(code, e)
            self.assertEqual(self.edit(x, 20_000_000).status_code, 302)
            x.refresh_from_db()
            r = ps.month_salary(e, *self.prev)
            self.assertEqual((x.salary_full, r.settled, r.remaining), (False, False, FULL - 20_000_000), code)
            self.assertEqual(x.description, f"تسویه حقوق {e.payee_label}")
            self.edit(x, FULL)                                             # back to all of it: settled again
            self.assertEqual(self.picture(code, e), paid)
            Expense.objects.filter(pk=x.pk).update(is_void=True)
            y = self.pay(code, e, "settlement_full", month=self.prev)[0][0]
            self.edit(y, FULL + 1_000_000)                                 # higher: ONE record, warning
            y.refresh_from_db()
            self.assertTrue(y.salary_full)
            self.assertEqual(Expense.objects.filter(employee=e, is_void=False).count(), 1)
            self.client.post(reverse("branch:expense_void", args=[code, y.pk]), {"reason": "اشتباه", "next": "/"})
            self.assertEqual(self.picture(code, e), start, code)

    def test_source_and_day_there_and_back(self):
        for code, e in self.places():
            self.login(self.mgr[code])
            x = self.pay(code, e, "settlement_full", month=self.prev)[0][0]
            a = self.picture(code, e)
            self.edit(x, source=self.card(code))
            b = self.picture(code, e)
            self.assertEqual([v - w for v, w in zip(b["cash"], a["cash"])], [0, 0, FULL, FULL])
            self.assertEqual([v - w for v, w in zip(b["card"], a["card"])], [0, 0, -FULL, -FULL])
            self.assertEqual({k: b[k] for k in ("month", "person", "debt", "day")},
                             {k: a[k] for k in ("month", "person", "debt", "day")})
            self.edit(x, source=self.cash(code), day=self.today - timedelta(days=1))
            c = self.picture(code, e)
            self.assertEqual([v - w for v, w in zip(c["cash"], a["cash"])], [0, -FULL, 0, 0])
            self.edit(x, day=self.today)
            self.assertEqual(self.picture(code, e), a)
            x.refresh_from_db()
            self.assertTrue(x.salary_full)

    def test_later_bonus_keeps_todays_rule(self):
        code = "fatemi"
        e = self.person(self.locs[code])
        x = self.pay(code, e, "settlement_full", month=self.prev)[0][0]
        from .models import SalaryAdjustment
        day = ps.month_bounds(*self.prev)[0] + timedelta(days=3)
        SalaryAdjustment.objects.create(employee=e, kind="bonus", salary_jyear=self.prev[0], salary_jmonth=self.prev[1], day=day, amount=1_000_000, description="آزمون",
                                        approval="approved", created_by=self.owner, decided_by=self.owner,
                                        decided_at=x.created_at + timedelta(minutes=1))
        self.login(self.mgr[code])
        self.edit(x, note="یادداشت")                                       # the amount is not touched
        x.refresh_from_db()
        self.assertEqual((x.salary_full, x.source_note), (True, "یادداشت"))
        r = ps.month_salary(e, *self.prev)
        self.assertEqual((r.settled, r.remaining), (False, 1_000_000))     # as before T-107a (T-073)

    def test_split_pair_is_one_payment(self):
        code = "shahin"
        e = self.person(self.locs[code])
        self.login(self.mgr[code])
        start = self.picture(code, e)
        a, b = self.pay(code, e, "advance", FULL + 5_000_000)[0]
        self.edit(b, source=self.card(code), day=self.today - timedelta(days=1))
        for x in (a, b):
            x.refresh_from_db()
            self.assertEqual((x.payment_source, x.expense_date), (self.card(code), self.today - timedelta(days=1)))
        page = self.client.get(reverse("branch:staff_payment", args=[code, a.pk]))
        self.assertContains(page, "۵٬۰۰۰٬۰۰۰")
        self.assertContains(page, "هر دو ردیف با هم باطل می‌شوند")
        page = self.client.get(reverse("branch:expense_void", args=[code, a.pk]))
        self.assertContains(page, "هر دو ردیف")
        self.client.post(reverse("branch:expense_void", args=[code, b.pk]), {"reason": "اشتباه بود", "next": "/"})
        self.assertEqual(set(Expense.objects.filter(employee=e).values_list("is_void", "void_reason")),
                         {(True, "اشتباه بود")})
        self.assertEqual(self.picture(code, e), start)
        self.assertEqual(AuditLog.objects.filter(action="expense.void").count(), 2)

    def test_who_may(self):
        for code, e in self.places():
            x = self.pay(code, e, "settlement_full", month=self.prev)[0][0]
            other = next(c for c in BRANCHES if c != code)
            url, void = (reverse(n, args=[code, x.pk]) for n in ("branch:staff_payment", "branch:expense_void"))
            for user in (self.mgr[other], self.central, self.accountant):
                self.login(user)
                self.assertIn(self.client.get(url).status_code, (302, 403, 404), user.username)
                self.assertIn(self.edit(x, 1_000).status_code, (302, 403, 404))
                self.client.post(void, {"reason": "نه"})
                x.refresh_from_db()
                self.assertEqual((x.amount, x.is_void), (FULL, False), user.username)
                self.assertNotEqual(self.client.get(url).status_code, 200)
            self.login(self.mgr[other])                                # my address, another branch's payment
            self.assertEqual(self.client.get(reverse("branch:staff_payment", args=[other, x.pk])).status_code, 404)
            for i, user in enumerate((self.mgr[code], self.partner, self.owner)):
                self.login(user)
                self.assertEqual(self.client.get(url).status_code, 200, user.username)
                self.edit(x, FULL - 1_000_000 * (i + 1))
                x.refresh_from_db()
                self.assertEqual(x.amount, FULL - 1_000_000 * (i + 1))

    def test_pencils_lead_to_the_one_page_without_raw_fields(self):
        code = "fatemi"
        e = self.person(self.locs[code])
        x = self.pay(code, e, "settlement_full", month=self.prev)[0][0]
        url = reverse("branch:staff_payment", args=[code, x.pk])
        for user in (self.mgr[code], self.owner, self.partner):
            self.login(user)
            person = self.client.get(reverse("personnel:detail", args=[code, e.pk]) + "?month=" + self.month())
            self.assertContains(person, url)
            self.assertNotContains(person, f"/record/expense/{x.pk}/")
            self.assertContains(person, self.cash(code).name)
            card = self.client.get(reverse("finance:card", args=[code, self.cash(code).pk]) + f"?date={self.day}")
            self.assertContains(card, url)
            self.assertIn(url, self.client.get(reverse("branch:expense_edit", args=[code, x.pk]))["Location"])
            r = self.client.get(url)
            self.assertNotContains(r, "salary_full")
            self.assertNotContains(r, "staff_split")
        r = self.client.get(f"/record/expense/{x.pk}/")
        self.assertIn(url, r["Location"])

    def test_old_general_edit_paths_follow_the_same_rule(self):
        code = "shahrara"
        e = self.person(self.locs[code])
        x = self.pay(code, e, "settlement_full", month=self.prev)[0][0]
        self.login(self.mgr[code])
        self.client.post(reverse("branch:expense_edit", args=[code, x.pk]), {
            "expense_date": self.day, "expense_time": "12:00", "amount": "10,000,000", "description": x.description,
            "payment_source": str(x.payment_source_id), "salary_month": self.month(), "source_note": ""})
        x.refresh_from_db()
        self.assertEqual((x.amount, x.salary_full), (10_000_000, False))
        self.assertFalse(ps.month_salary(e, *self.prev).settled)

    def test_refused_values_save_nothing(self):
        code = "shahin"
        e = self.person(self.locs[code])
        x = self.pay(code, e, "settlement_full", month=self.prev)[0][0]
        self.login(self.mgr[code])
        for kw in ({"amount": 0}, {"source": self.cash("fatemi")}, {"day": self.today + timedelta(days=2)}):
            self.assertEqual(self.edit(x, **kw).status_code, 200, kw)
            x.refresh_from_db()
            self.assertEqual((x.amount, x.payment_source, x.expense_date), (FULL, self.cash(code), self.today))
        real = finance.save_real_balance(req(self.owner), source=self.cash(code), day=self.today, amount=5)
        self.edit(x, 1_000_000)
        self.assertEqual(finance.current_real(self.cash(code), self.today).amount, 5)      # never touched


class ReviewTests(T107Base):
    """Findings of the finance review of parts 1 to 4."""

    def ordinary(self, code, amount):
        return cards.create_expense(req(self.owner), self.locs[code], source=self.card(code), day=self.today,
                                    amount=amount, category="متفرقه", description="متفرقه")

    def test_ordinary_expense_edited_into_a_full_settlement(self):
        self.login(self.owner)
        for code, e in self.places():
            for amount, full in ((1_000_000, False), (FULL, True)):
                x = self.ordinary(code, amount)
                r = self.client.post(reverse("branch:expense_edit", args=[code, x.pk]), {
                    "expense_date": jalali.format_input(self.today), "expense_time": "12:00", "amount": str(amount),
                    "description": f"تسویه حقوق کامل {e.payee_label}", "payment_source": x.payment_source_id,
                    "salary_month": self.month()})
                self.assertEqual(r.status_code, 302)
                x.refresh_from_db()
                m = ps.month_salary(e, *self.prev)
                self.assertEqual((x.employee_id, x.salary_full, m.settled), (e.pk, full, full), (code, amount))
                ps_void = Expense.objects.filter(pk=x.pk)
                ps_void.update(is_void=True)

    def test_unknown_pay_is_never_full(self):
        e = self.person(self.locs["shahin"])
        type(e).objects.filter(pk=e.pk).update(hire_date=None)
        e.refresh_from_db()
        x = self.ordinary("shahin", 500_000)
        stored = Expense.objects.get(pk=x.pk)
        x.description = f"تسویه حقوق کامل {e.payee_label}"
        ps.link_expense(x, self.prev, stored=stored)
        self.assertEqual((x.employee_id, x.salary_full), (e.pk, False))

    def test_used_form_with_another_text_person_or_month_is_not_lost(self):
        self.login(self.owner)
        url, a, b = reverse("finance:card_save", args=["fatemi", self.card("fatemi").pk]), *(
            self.person(self.locs["fatemi"]) for _ in range(2))
        base = {"date": jalali.format_input(self.today), "amount": "700000"}
        forms = [(url, {**base, "action": "expense", "category": "x", "description": "نان"}, {"description": "سبزی"}),
                 (url, {**base, "action": "expense", "category": "x", "description": f"مساعده {a.payee_label}"},
                  {"description": f"مساعده {b.payee_label}"}),
                 (url, {**base, "action": "staff", "employee": a.pk, "kind": "settlement", "salary_month": self.month()},
                  {"salary_month": self.month(ps.shift_month(*self.prev, -1))}),
                 (reverse("branch:expense_create", args=["fatemi"]),
                  {"expense_date": base["date"], "expense_time": "12:00", "amount": "710000", "description": "نان",
                   "payment_source": self.card("fatemi").pk}, {"description": "سبزی"})]
        for i, (u, post, change) in enumerate(forms):
            post["client_token"] = f"rev{i}"
            self.assertEqual(self.client.post(u, post).status_code, 302)
            n = Expense.objects.count()
            self.assertEqual(self.client.post(u, post).status_code, 302)              # the same tap again
            self.assertEqual(Expense.objects.count(), n)
            r = self.client.post(u, {**post, **change})
            self.assertEqual(r.status_code, 200, i)                                   # said, with a fresh form
            self.assertContains(r, "قبلاً یک بار ثبت شده است")
            self.assertEqual(Expense.objects.count(), n)

    def test_half_of_a_split_payment_is_never_edited_alone(self):
        e = self.person(self.locs["shahin"])
        out, _ = ps.record_staff_payment(req(self.owner), location=self.locs["shahin"], employee=e, kind="advance",
                                         source=self.card("shahin"), day=self.today, amount=FULL + 1_000_000)
        self.assertEqual(len(out), 2)
        self.login(self.owner)
        before = [x.snapshot() for x in out]
        for u in (reverse("branch:expense_edit", args=["shahin", out[0].pk]), f"/owner/record/expense/{out[0].pk}/"):
            self.client.post(u, {"expense_date": jalali.format_input(self.today), "expense_time": "12:00", "amount": "5",
                                 "description": out[0].description, "payment_source": out[0].payment_source_id,
                                 "salary_month": self.month(), "action": "save", "reason": "x"})
        self.assertEqual([Expense.objects.get(pk=x.pk).snapshot() for x in out], before)

    def test_pay_sheet_of_central_staff_is_not_given_to_a_branch_manager(self):
        e, own = self.person(self.kitchen), self.person(self.locs["fatemi"])
        self.login(self.mgr["fatemi"])
        q = self.quote("fatemi", e)
        self.assertEqual((q["amount"], q["parts"]), (FULL, []))
        self.assertTrue(self.quote("fatemi", own)["parts"])
        for user in (self.owner, self.partner):
            self.login(user)
            self.assertTrue(self.quote("fatemi", e)["parts"])


class RoundingTests(T107Base):
    """Part 2: the month's final payable is rounded UP to 50,000 toman, once, from the salary month Dey 1405."""
    DEY = (1405, 10)

    def setUp(self):
        super().setUp()
        from django.utils import timezone

        from apps.core.models import AppSetting
        self.since = AppSetting.objects.filter(key="salary_rounding_since")
        self.assertEqual(self.since.count(), 1)                         # written by the migration
        self.now = timezone.now()

    def adj(self, e, kind, amount, month=None):
        from .models import SalaryAdjustment
        m = month or self.DEY
        return SalaryAdjustment.objects.create(employee=e, kind=kind, salary_jyear=m[0], salary_jmonth=m[1],
                                               day=ps.month_bounds(*m)[0], amount=amount, description="آزمون",
                                               approval="approved", created_by=self.owner)

    def test_rule(self):
        self.assertEqual([ps.salary_rounding(v, *self.DEY) for v in (500_000, 500_001, 999_999, 1, 0, -7)],
                         [0, 499_999, 1, 499_999, 0, 0])
        self.assertEqual(ps.salary_rounding(500_001, 1405, 9), 0)
        self.assertEqual(ps.salary_rounding(500_001, 1406, 1), 499_999)

    def test_month_every_place(self):
        for code, e in self.places():
            base = ps.month_salary(e, *self.DEY)
            self.assertEqual((base.payable, base.rounding), (FULL, 0))          # exact multiple
            self.adj(e, "bonus", 1)
            r = ps.month_salary(e, *self.DEY)
            self.assertEqual((r.payable, r.rounding), (FULL + 500_000, 499_999))
            self.assertEqual((r.salary, r.daily, r.base, r.bonus), (30_000_000, 1_000_000, 30_000_000, 1))
            self.adj(e, "penalty", 600_002)
            r = ps.month_salary(e, *self.DEY)
            self.assertEqual((r.payable, r.rounding), (31_500_000, 100_001))
            self.adj(e, "bonus", 1, self.prev if self.prev < self.DEY else (1405, 9))
            self.assertEqual(ps.month_salary(e, 1405, 9).payable, FULL + 1)     # Azar: never
            # before subtracting advances
            Expense.objects.create(location=self.locs[code], expense_date=ps.month_bounds(*self.DEY)[0],
                                   expense_time="10:00", amount=40_000_003, description="مساعده", employee=e,
                                   employee_kind="advance", payment_source=self.cash(code), created_by=self.owner)
            r = ps.month_salary(e, *self.DEY)
            self.assertEqual((r.payable, r.rounding), (31_500_000 - 40_000_003, 100_001))

    def test_shown_amount_and_final_settlement_round_once(self):
        e = self.person(self.locs["fatemi"], hire_date=ps.month_bounds(*self.DEY)[0])
        self.adj(e, "bonus", 123)
        q = ps.full_settlement(e, self.today, self.DEY)
        self.assertEqual((q.amount, q.amount % 500_000), (sum(v for _, v in q.parts), 0))
        self.assertIn("گرد کردن", [label for label, _ in q.parts])
        last = ps.month_bounds(*self.DEY)[0] + timedelta(days=6)
        ps.resign_employee(req(self.owner), employee=e, last_day=last)
        e.refresh_from_db()
        r = ps.month_salary(e, *self.DEY)
        fs = ps.final_settlement(e, ps.departed_period(e))
        self.assertEqual(fs.remaining, r.payable)
        self.assertEqual((r.payable % 500_000, 0 < r.rounding < 500_000), (0, True))
        self.assertEqual(ps.full_settlement(e, self.today).amount, fs.remaining)

    def test_late_bonus_after_a_rounded_full_settlement_includes_the_rounding(self):
        from django.utils import timezone
        for code, e in self.places():
            self.adj(e, "bonus", 300_000)
            pay = ps.month_salary(e, *self.DEY).payable
            self.assertEqual(pay, FULL + 500_000)
            def paid(amount, full):
                return Expense.objects.create(location=self.locs[code], expense_date=self.today, expense_time="12:00",
                                              amount=amount, description="آزمون", payment_source=self.card(code),
                                              employee=e, employee_kind="settlement", salary_full=full,
                                              salary_jyear=self.DEY[0], salary_jmonth=self.DEY[1], created_by=self.owner)
            paid(pay, True)
            self.assertTrue(ps.month_salary(e, *self.DEY).settled)
            late = self.adj(e, "bonus", 300_000)
            type(late).objects.filter(pk=late.pk).update(decided_at=timezone.now())
            r = ps.month_salary(e, *self.DEY)
            self.assertEqual((r.remaining, r.bonus_unpaid, r.settled), (500_000, 500_000, False))
            paid(300_000, False)
            r = ps.month_salary(e, *self.DEY)
            self.assertEqual((r.remaining, r.bonus_unpaid, r.settled), (200_000, 200_000, False))
            paid(200_000, False)
            self.assertTrue(ps.month_salary(e, *self.DEY).settled)

    def test_settled_before_the_update_stays_closed(self):
        from io import StringIO

        from django.core.management import call_command

        from .management.commands import staff_settlement_report as rep
        full, part, late = (self.person(self.locs["shahin"]) for _ in range(3))
        for e in (full, part, late):
            self.adj(e, "bonus", 100)
        kw = dict(location=self.locs["shahin"], expense_date=self.today, expense_time="10:00", description="تسویه",
                  employee_kind="settlement", salary_jyear=1405, salary_jmonth=10, created_by=self.owner,
                  payment_source=self.cash("shahin"), amount=FULL + 100)
        Expense.objects.create(employee=full, salary_full=True, **kw)
        Expense.objects.create(employee=part, **kw)
        self.since.update(value=(self.now + timedelta(hours=1)).isoformat())      # both paid before the update
        for e in (full, part):
            r = ps.month_salary(e, *self.DEY)
            self.assertEqual((r.settled, r.remaining, r.rounding, r.rounding_kept), (True, 0, 0, True))
        self.assertEqual({e.pk for e, m in rep.kept_months(ps.month_bounds(*self.DEY)[1])}, {full.pk, part.pk})
        out = StringIO()
        call_command("staff_settlement_report", stdout=out)
        self.assertNotIn(full.full_name, out.getvalue())
        self.since.update(value=(self.now - timedelta(hours=1)).isoformat())      # paid after it: the rounded month counts
        Expense.objects.create(employee=late, **kw)
        r = ps.month_salary(late, *self.DEY)
        self.assertEqual((r.settled, r.remaining), (False, 499_900))

    def test_left_and_settled_before_the_update_stays_closed(self):
        code = "shahrara"
        e = self.person(self.locs[code], hire_date=ps.month_bounds(1405, 9)[0])
        first = ps.month_bounds(1405, 9)[0]
        Expense.objects.create(location=self.locs[code], expense_date=first, expense_time="10:00", amount=FULL + 1_000_000,
                               description="مساعده", employee=e, employee_kind="advance", created_by=self.owner,
                               payment_source=self.cash(code))                    # Azar ends 1,000,000 below zero
        ps.resign_employee(req(self.owner), employee=e, last_day=ps.month_bounds(*self.DEY)[0] + timedelta(days=6))
        e.refresh_from_db()
        self.adj(e, "bonus", 77)
        r = ps.month_salary(e, *self.DEY)
        due = r.payable - r.rounding - 1_000_000
        Expense.objects.create(location=self.locs[code], expense_date=self.today, expense_time="10:00", amount=due,
                               description="تسویه", employee=e, employee_kind="settlement", salary_jyear=1405,
                               salary_jmonth=10, created_by=self.owner, payment_source=self.cash(code))
        self.assertEqual(ps.employment_status(e)[0], ps.Status.LEFT_UNSETTLED)     # paid after the update
        self.since.update(value=(self.now + timedelta(hours=1)).isoformat())
        self.assertEqual(ps.employment_status(e)[0], ps.Status.INACTIVE)

    def test_lowered_old_settlements_are_only_listed(self):
        from .management.commands.staff_settlement_report import lowered_full_payments
        a, b = self.person(self.locs["fatemi"]), self.person(self.locs["fatemi"])
        x = self.pay("fatemi", a, "settlement_full", month=self.prev)[0][0]
        self.pay("fatemi", b, "settlement_full", month=self.prev)
        self.assertEqual(lowered_full_payments(), [])
        Expense.objects.filter(pk=x.pk).update(amount=1_000)                       # as the old editor left it
        self.assertEqual(lowered_full_payments(), [x])
        self.assertTrue(ps.month_salary(a, *self.prev).settled)                    # nothing is changed by itself


class OnceTests(T107Base):
    """Part 3: one form = one record (apps/core/once.py)."""

    def urls(self, code="fatemi"):
        return reverse("finance:card_save", args=[code, self.cash(code).pk])

    def forms(self, code="fatemi", token="tok"):
        """[(url, post, model)] of every form with a token (each with its own token)."""
        from apps.finance.models import SourceExit
        e, e2 = self.person(self.locs[code]), self.person(self.locs[code])
        title = finance.exit_titles(self.locs[code], source=self.cash(code), user=self.owner)[0][0]
        card = self.urls(code)
        return [
            (card, {"action": "expense", "date": self.day, "amount": "1200000", "category": "نان", "client_token": token + "1"}, Expense),
            (card, {"action": "exit", "date": self.day, "amount": "1300000", "title": title, "client_token": token + "2"}, SourceExit),
            (card, {"action": "staff", "date": self.day, "employee": e.pk, "kind": "settlement_full", "amount": FULL,
                    "shown": FULL, "salary_month": self.month(), "client_token": token + "3"}, Expense),
            (reverse("personnel:pay", args=[code, e2.pk]),
             {"date": self.day, "kind": "advance", "amount": FULL + 1_000_000, "source": self.cash(code).pk,
              "client_token": token + "4"}, Expense),                                                   # split: two rows
            (reverse("branch:expense_create", args=[code]),
             {"expense_date": self.day, "expense_time": "12:00", "amount": str(1_400_000 + Expense.objects.count()), "description": "آزمون",
              "payment_source": self.cash(code).pk, "client_token": token + "5"}, Expense)]

    def test_double_tap_one_record_same_message(self):
        from django.contrib.messages import get_messages
        for user in (self.mgr["fatemi"], self.owner):
            self.login(user)
            for url, post, model in self.forms(token=user.username):
                if post.get("action") == "exit" and user != self.owner:
                    continue                                   # this manager may not record an exit (D-093)
                got = []
                for _ in range(3):
                    r = self.client.post(url, post)
                    self.assertEqual(r.status_code, 302, (url, post, r.content.decode()[:0]))
                    got.append((model.objects.count(), AuditLog.objects.filter(action__endswith=".create").count(),
                                [str(m) for m in get_messages(r.wsgi_request)][-1:] and r["Location"]))
                self.assertEqual(got[0], got[1])
                self.assertEqual(got[1], got[2])
        self.assertEqual(Expense.objects.filter(staff_split__gt="").count(), 4)      # 2 people × 2 rows

    @override_settings(PREWARN_ENABLED=True)
    def test_through_the_warning_window(self):
        self.login(self.owner)
        url, post, model = self.forms()[0]
        self.client.post(url, dict(post, client_token="first"))                      # the same amount, another form
        held = self.client.post(url, post)
        self.assertEqual((held.status_code, model.objects.count()), (200, 1))        # today's duplicate warning
        self.assertContains(held, f'name="client_token" value="{post["client_token"]}"')
        ok = dict(post, warn_ok=held.context["prewarn"].token)
        for _ in range(2):
            self.assertEqual(self.client.post(url, ok).status_code, 302)
        self.assertEqual(self.client.post(url, post).status_code, 302)               # a late first tap: no second window
        self.assertEqual(model.objects.count(), 2)                                   # on purpose = two records

    def test_second_waits_for_the_lock_and_finds_the_first(self):
        """The simultaneous case, step by step: the second request passed every check, then waits for the branch lock;
        meanwhile the first one is saved. It must return that record."""
        from unittest import mock

        from apps.core import db
        self.login(self.owner)
        real, state = db.lock_location, {"busy": False}
        for url, post, model in self.forms()[:4]:
            before = model.objects.count()

            def lock(loc):
                if not state["busy"]:
                    state["busy"] = True
                    self.assertEqual(self.client.post(url, post).status_code, 302)     # the first request, complete
                return real(loc)
            state["busy"] = False
            with mock.patch("apps.finance.cards.lock_location", lock), \
                    mock.patch("apps.finance.services.lock_location", lock), \
                    mock.patch("apps.personnel.services.lock_location", lock):
                self.assertEqual(self.client.post(url, post).status_code, 302, post)
            self.assertTrue(state["busy"])
            self.assertEqual(model.objects.count() - before, 2 if post.get("kind") == "advance" else 1)

    def test_goods_exit(self):
        from unittest import mock

        from apps.core import db
        from apps.finance import goods
        from apps.finance.models import GoodsExit
        item = goods.items().first()
        letter = next(x for x in ("A", "F", "M") if goods.can_record(self.owner, x, goods.place_for(x)))
        self.login(self.owner)
        post = {"title": letter, "item": item.pk, "qty": "1.5", "exit_date": self.day, "client_token": "goods1"}
        real, state = db.lock_location, {"busy": False}

        def lock(loc):
            if not state["busy"]:
                state["busy"] = True
                goods.save(req(self.owner), letter=letter, item=item, day=self.today, qty="1.5", client_token="goods1")
            return real(loc)
        with mock.patch("apps.finance.goods.lock_location", lock):
            self.assertEqual(self.client.post(reverse("exits:goods"), post).status_code, 302)
        self.assertEqual(self.client.post(reverse("exits:goods"), post).status_code, 302)
        self.assertEqual(GoodsExit.objects.count(), 1)
        r = self.client.post(reverse("exits:goods"), dict(post, qty="2"))            # used before, other figures
        self.assertContains(r, "قبلاً یک بار ثبت شده")
        self.assertNotContains(r, 'value="goods1"')
        self.assertEqual(GoodsExit.objects.count(), 1)

    def test_used_form_with_other_figures_is_not_lost(self):
        self.login(self.owner)
        for url, post, model in self.forms():
            self.client.post(url, post)
            n = model.objects.count()
            r = self.client.post(url, dict(post, amount="7700000", shown=""))
            if post.get("kind") == "settlement_full":
                continue                                                      # the month is settled: its own message
            self.assertEqual(r.status_code, 200, post)
            self.assertContains(r, "قبلاً یک بار ثبت شده")
            self.assertNotContains(r, f'value="{post["client_token"]}"')
            self.assertEqual(model.objects.count(), n)


class ParallelTests(TransactionTestCase):
    """Real threads. Needs a database that several connections may write (PostgreSQL, or SQLite in a file)."""
    serialized_rollback = True

    def test_two_threads_one_record(self):
        from threading import Barrier, Thread

        from django.db import connection
        from django.test import Client

        from apps.finance.models import GoodsExit, SourceExit
        if connection.vendor == "sqlite" and "memory" in str(connection.settings_dict["NAME"]):
            self.skipTest("in-memory SQLite: one writer only")
        t = OnceTests("urls")
        T107Base.setUp(t)
        from apps.finance import goods
        forms = t.forms() + [(reverse("exits:goods"), {"title": "A", "item": goods.items().first().pk, "qty": "1",
                                                       "exit_date": t.day, "client_token": "g"}, GoodsExit)]
        for url, post, model in forms:
            clients = [Client(), Client(), Client()]
            for c in clients:
                c.force_login(t.owner)
            before, gate, out = model.objects.count(), Barrier(3), []

            def go(c):
                gate.wait()
                try:
                    out.append(c.post(url, post).status_code)
                finally:
                    connection.close()
            threads = [Thread(target=go, args=(c,)) for c in clients]
            [x.start() for x in threads]
            [x.join() for x in threads]
            self.assertEqual(out, [302] * 3, post)
            self.assertEqual(model.objects.count() - before, 2 if post.get("kind") == "advance" else 1, post)
        self.assertEqual(SourceExit.objects.count(), 1)
