"""T-104 part 3e (owner, D-123): the warning-before-saving mechanism (core.prewarn) — limits, the gate, the window on the
card page and the goods exit, the record of a confirmed warning, the owner's line, hidden figures, and the guard that
every writing page is listed. Invented amounts only."""
from datetime import timedelta
from types import SimpleNamespace

from django.test import SimpleTestCase, override_settings

from apps.core import prewarn
from apps.core.prewarn import LIMITS, Gate, Warn
from apps.core.prewarn_registry import PENDING, REGISTRY, USES, writing_views


class LimitTests(SimpleTestCase):
    def test_usual_needs_five(self):
        self.assertIsNone(prewarn.usual([100] * (LIMITS["min_history"] - 1)))
        self.assertEqual(prewarn.usual([100] * LIMITS["min_history"]), 100)

    def test_at_just_below_and_above_the_limit(self):
        hist = [1_000_000] * 6
        t = LIMITS["times"]
        self.assertIsNotNone(prewarn.far_from_usual(1_000_000 * t, hist))            # at the limit
        self.assertIsNone(prewarn.far_from_usual(1_000_000 * t - 1, hist))           # just below
        self.assertIsNotNone(prewarn.far_from_usual(1_000_000 * t + 1, hist))        # above
        self.assertIsNotNone(prewarn.far_from_usual(1_000_000 // t, hist))           # one tenth side
        self.assertIsNone(prewarn.far_from_usual(1_000_000 // t + 1, hist))
        self.assertIsNone(prewarn.far_from_usual(1_200_000, hist))                   # normal: nothing
        self.assertIsNone(prewarn.far_from_usual(50_000_000, [1_000_000] * 4))       # too little history

    def test_sentence_has_the_figures_or_none_when_hidden(self):
        w = prewarn.far_from_usual(10_000_000, [1_000_000] * 6)
        self.assertIn("۱۰", w.text)
        self.assertIn("تومان", w.text)
        h = prewarn.far_from_usual(10_000_000, [1_000_000] * 6, hidden=True)
        self.assertNotRegex(h.text, r"[0-9۰-۹]")

    def test_old_day(self):
        from django.utils import timezone
        today = timezone.localdate()
        self.assertIsNone(prewarn.old_day(today - timedelta(days=LIMITS["old_days"]), today=today))
        self.assertIsNotNone(prewarn.old_day(today - timedelta(days=LIMITS["old_days"] + 1), today=today))

    def test_edit_warns_only_about_the_changed_field(self):
        ws = [Warn("a", "x", "amount"), Warn("d", "y", "date")]
        self.assertEqual([w.code for w in prewarn.changed({"amount": 1, "date": 2}, {"amount": 1, "date": 3}, ws)],
                         ["d"])


def post(data):
    return SimpleNamespace(method="POST", POST=data)


@override_settings(PREWARN_ENABLED=True)
class GateTests(SimpleTestCase):
    def test_no_warning_passes_and_confirmation_is_for_exactly_these_figures(self):
        self.assertTrue(Gate(post({}), [], {"m": 1}).passed)
        ws = [Warn("amount_far", "متن", "amount")]
        g = Gate(post({}), ws, {"m": 100})
        self.assertFalse(g.passed)
        self.assertTrue(Gate(post({"warn_ok": g.token}), ws, {"m": 100}).passed)
        self.assertFalse(Gate(post({"warn_ok": g.token}), ws, {"m": 101}).passed)       # changed figure: again
        self.assertFalse(Gate(post({"warn_ok": "x"}), ws, {"m": 100}).passed)


class RegistryTests(SimpleTestCase):
    def test_every_writing_page_is_listed(self):
        missing = sorted(set(writing_views()) - set(REGISTRY))
        self.assertEqual(missing, [], "a page that writes data is not in apps/core/prewarn_registry.py — every new "
                                      "form that writes data uses core.prewarn (AGENTS.md §4a)")

    def test_uses_really_call_the_mechanism(self):
        views = writing_views()
        for name, state in REGISTRY.items():
            if state == USES:
                self.assertIn("prewarn", views[name], name)

    def test_nothing_is_pending(self):
        """T-107d (owner): every money and warehouse form is connected; a new one may not be parked as PENDING."""
        self.assertEqual([n for n, s in REGISTRY.items() if s == PENDING], [])

    def test_no_listed_name_is_gone(self):
        self.assertEqual(sorted(set(REGISTRY) - set(writing_views())), [])

    def test_a_new_unconnected_form_is_found(self):
        from apps.core.prewarn_registry import _source

        def new_form(request):
            if request.method == "POST":
                return request.POST["amount"]
        src = _source(new_form)
        self.assertIsNotNone(src)
        self.assertNotIn("prewarn", src)


from apps.parties.tests_t013_flow import Base as FlowBase, D  # noqa: E402


@override_settings(PREWARN_ENABLED=True)
class CardPageTests(FlowBase):
    """The window on the card page: a normal entry gives no window; a far amount asks first, nothing saved until the
    confirmation, saves on confirm, keeps the fact in the log and the mark on its row; balances identical."""
    def setUp(self):
        super().setUp()
        from apps.branch.models import Expense
        from apps.core import jalali
        self.loc = self.locs["shahrara"]
        self.src, _ = self.bank_source(self.loc)
        self.di = jalali.format_input(D)
        self.url = f"/branch/shahrara/cards/{self.src.pk}/save/"
        for k in range(6):                                   # a usual «نان» of 1 000 000 (invented)
            import datetime as _dt
            Expense.objects.create(location=self.loc, expense_date=D - timedelta(days=k + 1), amount=1_000_000,
                                   expense_time=_dt.time(12, 0),
                                   category="نان", description=f"نان {k}", payment_source=self.src,
                                   created_by=self.owner)

    def data(self, amount):
        return {"action": "expense", "date": self.di, "category": "نان", "description": "نان", "amount": amount}

    def count(self):
        from apps.branch.models import Expense
        return Expense.objects.filter(location=self.loc, expense_date=D).count()

    def test_normal_entry_no_window(self):
        self.login(self.mgr["shahrara"])
        self.assertEqual(self.client.post(self.url, self.data("1,100,000")).status_code, 302)
        self.assertEqual(self.count(), 1)

    def test_far_amount_window_confirm_and_mark(self):
        from apps.core.models import AuditLog
        from apps.finance import services as fin
        self.login(self.mgr["shahrara"])
        before = fin.computed_balance(self.src, D)
        r = self.client.post(self.url, self.data("10,000,000"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "برابر همیشه")
        self.assertContains(r, "ثبت با همین مقدار")
        self.assertContains(r, 'value="10,000,000"')                      # nothing typed is lost
        self.assertEqual(self.count(), 0)                                  # nothing saved before the confirmation
        tok = r.context["prewarn"].token
        r2 = self.client.post(self.url, dict(self.data("10,000,001"), warn_ok=tok))   # changed figure → again
        self.assertEqual((r2.status_code, self.count()), (200, 0))
        r3 = self.client.post(self.url, dict(self.data("10,000,000"), warn_ok=tok))
        self.assertEqual((r3.status_code, self.count()), (302, 1))
        self.assertEqual(fin.computed_balance(self.src, D), before - 10_000_000)       # the same as without a warning
        log = AuditLog.objects.get(action=prewarn.ACCEPTED)
        self.assertIn("amount_far", log.after["codes"])
        page = self.client.get(f"/branch/shahrara/cards/{self.src.pk}/?date={self.di}").content.decode()
        self.assertIn("با هشدار", page)                                   # the small mark on its row
        self.assertEqual(prewarn.unseen_count(), 1)                        # the owner's line …
        self.login(self.owner)
        self.assertContains(self.client.get("/owner/warnings/"), "معمول همیشه")
        self.client.post("/owner/warnings/", {"id": log.pk})               # … «دیدم» of this item (T-111)
        self.assertEqual(prewarn.unseen_count(), 0)

    def test_hidden_exit_figures_for_a_manager(self):
        from apps.finance.models import SourceExit
        mgr = self.mgr["shahrara"]
        mgr.exit_access = "full"
        mgr.save()
        for k in range(6):
            SourceExit.objects.create(location=self.loc, source=self.src, exit_date=D - timedelta(days=k + 1),
                                      title="F", amount=3_000_003, created_by=self.owner)
        self.login(mgr)
        r = self.client.post(self.url, {"action": "exit", "date": self.di, "title": "F", "amount": "90,000,000"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "خیلی بیشتر از همیشه")
        self.assertNotContains(r, "۳٬۰۰۰٬۰۰۳")                            # the usual exit of a person: owner only
