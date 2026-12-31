"""T-110 part C (D-130): marks, questions, dashboard; nothing of anybody else changes. Invented data."""
from datetime import timedelta

from django.apps import apps as django_apps
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.middleware import ACCOUNTANT_POSTS
from apps.branch.models import CashClosing, Expense
from apps.central.models import CentralInvoice
from apps.core import jalali
from apps.core.tests_t109_data import build, req
from apps.files.models import Message
from apps.finance.cards import create_expense
from apps.finance.models import SourceExit
from apps.parties.models import CounterpartyEntry
from . import checks, questions
from .models import Check, Question

OWN = {"accountant.Check", "accountant.Question", "core.AuditLog", "core.AppSetting", "files.Message", "files.MessageRecipient",
       "accounts.User", "sessions.Session"}


@override_settings(PILOT_SOFT_RULES=True)
class AccountantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.x = x = build(passwords=False)
        cls.loc, cls.day, cls.src = x.br["fatemi"], x.days[2], x.src["fatemi"][0]
        checks.set_start(req(x.acct), x.days[9])

    def figures(self):
        return {m._meta.label: list(m.objects.order_by("pk").values()) for m in django_apps.get_models() if m._meta.label not in OWN}

    def mark(self, kind="expenses", day=None):
        return checks.mark(req(self.x.acct), self.loc, kind, day=day or self.day)

    def state(self, kind="expenses"):
        return checks.mark_of(self.loc, self.day, kind)

    def spend(self, amount=1_234_000, day=None):
        return create_expense(req(self.x.mgr["fatemi"]), self.loc, source=self.src, day=day or self.day, amount=amount, category="",
                              description="دستمال آزمایشی")

    def test_late_entry_edit_void_and_undo(self):
        self.mark()
        self.assertEqual(self.state().state, "ok")
        e = self.spend()
        c, = self.state().changes
        self.assertEqual((c.old, c.new, c.by), (None, 1_234_000, self.x.mgr["fatemi"].label))
        again = self.mark()
        self.assertEqual((self.state().state, Check.objects.filter(is_void=True).count()), ("ok", 1))
        Expense.objects.filter(pk=e.pk).update(amount=2_000_000, updated_by=self.x.owner, updated_at=timezone.now())
        c, = self.state().changes
        self.assertEqual((c.old, c.new, c.by), (1_234_000, 2_000_000, self.x.owner.label))
        Expense.objects.filter(pk=e.pk).update(is_void=True)
        c, = self.state().changes
        self.assertEqual((c.old, c.new), (1_234_000, None))
        checks.unmark(req(self.x.acct), again)
        self.assertEqual(self.state().state, "open")

    def test_cash_and_cards_follow_the_report(self):
        for k in ("cash", "cards"):
            self.mark(k)
            self.assertEqual(self.state(k).state, "ok", k)
        c = CashClosing.objects.filter(location=self.loc, business_date=self.day, is_void=False).first()
        v = c.values.filter(field__source__isnull=False, amount__gt=0).first()
        type(v).objects.filter(pk=v.pk).update(amount=v.amount + 5_000)
        self.assertIn((v.amount, v.amount + 5_000), [(x.old, x.new) for x in self.state("cash").changes])
        self.assertIn(5_000, [x.new - x.old for x in self.state("cards").changes])

    def test_a_day_before_the_card_start_keeps_its_movements(self):
        from apps.finance.services import current_opening
        self.spend()
        self.mark("cards")
        o = current_opening(self.src)
        type(o).objects.filter(pk=o.pk).update(start_date=self.day + timedelta(days=1))
        self.assertEqual(self.state("cards").state, "ok")                # a new start is no change of a checked day
        self.spend(5_000)
        self.assertEqual(self.state("cards").state, "changed")

    def test_a_changed_exit_shows_no_detail(self):
        self.mark("cards")
        SourceExit.objects.create(location=self.loc, source=self.src, exit_date=self.day, title="F", amount=7_654_321, note="راز",
                                  created_by=self.x.partner)
        c, = self.state("cards").changes
        self.assertEqual((c.plain, c.old, c.new, c.by, c.at), (True, None, None, "", None))
        self.client.force_login(self.x.acct)
        html = self.client.get(reverse("finance:card", args=["fatemi", self.src.pk]) + "?date=" + jalali.format_input(self.day)).content.decode()
        part = html[html.index("acct-mark"):html.index("box--card")]
        for text in ("7,654", "۷٬۶۵۴", self.x.partner.label, "راز", "("):
            self.assertNotIn(text, part.split("acct-changes")[1])

    def test_pages_and_marks_for_every_role(self):
        self.mark()
        page = reverse("branch:expense_list", args=["fatemi"]) + "?date=" + jalali.format_input(self.day)
        for who, sees, button in ((self.x.acct, True, True), (self.x.owner, True, False), (self.x.partner, True, False),
                                  (self.x.mgr["fatemi"], False, False)):
            self.client.force_login(who)
            r = self.client.get(page)
            self.assertEqual(r.status_code, 200)
            self.assertEqual("acct-mark" in r.content.decode(), sees, who.username)
            self.assertEqual("سؤال دارم" in r.content.decode(), button, who.username)
        inv = CentralInvoice.objects.filter(is_void=False, location=self.loc).first()
        gets = [reverse("accountant:home"), reverse("accountant:browse"), reverse("accountant:days", args=["fatemi"]),
                reverse("accountant:invoices") + "?show=open", reverse("accountant:invoices") + "?show=wait"]
        posts = [(reverse("accountant:mark", args=["fatemi"]), {"kind": "cash", "date": jalali.format_input(self.day), "act": "mark"}),
                 (reverse("accountant:mark_invoice", args=[inv.pk]), {"act": "mark"}), (reverse("accountant:start"), {"date": "1405/01/01"}),
                 (reverse("accountant:ask"), {"on": "day", "ref": "fatemi/1405-10-01", "text": "?"})]
        n = Check.objects.count()
        for who in (self.x.owner, self.x.partner, self.x.cm, *self.x.mgr.values()):
            self.client.force_login(who)
            for u in gets:
                self.assertEqual(self.client.get(u).status_code, 200 if who == self.x.owner else 404, (who.username, u))
            for u, d in posts:
                self.assertIn(self.client.post(u, d).status_code, (403, 404), (who.username, u))
        self.assertEqual((Check.objects.count(), Question.objects.count()), (n, 0))
        self.client.force_login(self.x.acct)
        for u in gets:
            self.assertEqual(self.client.get(u).status_code, 200, u)

    def test_no_path_changes_anybodys_record(self):
        """Every existing POST address: refused outside the list; the listed ones change only the accountant's own tables."""
        from apps.core.tests_t093c_names import url_patterns
        import re
        inv = CentralInvoice.objects.filter(is_void=False, location=self.loc, status="confirmed").first()
        before = self.figures()
        self.client.force_login(self.x.acct)
        refused = 0
        for name, pattern in sorted(set(url_patterns())):
            if name in ACCOUNTANT_POSTS or name.startswith(("admin:", "accounts:log")):
                continue
            url = "/" + re.sub(r"<\w+:location_code>|<\w+:code>", "fatemi", re.sub(r"<int:\w+>", "1", pattern)).lstrip("/")
            if "<" in url:
                continue
            self.assertIn(self.client.post(url, {}).status_code, (403, 404, 405), name)
            refused += 1
        self.assertGreater(refused, 100)
        d = jalali.format_input(self.day)
        for k in ("cash", "cards", "expenses"):
            self.client.post(reverse("accountant:mark", args=["fatemi"]), {"kind": k, "date": d, "act": "mark"})
        self.client.post(reverse("accountant:mark_invoice", args=[inv.pk]), {"act": "mark"})
        self.client.post(reverse("accountant:ask"), {"on": "day", "ref": f"fatemi/{d}", "text": "این روز درست است؟"})
        self.assertEqual((Check.objects.count(), Question.objects.count()), (4, 1))
        self.assertEqual(self.figures(), before)

    def test_invoice_mark(self):
        inv = CentralInvoice.objects.filter(is_void=False, location=self.loc, status="confirmed", no_charge=False).first()
        c = checks.mark(req(self.x.acct), self.loc, "invoice", inv=inv)
        self.assertEqual(checks.invoice_mark(inv, c).state, "ok")
        inv.amount += 10
        x, = checks.invoice_mark(inv, c).changes
        self.assertEqual(x.new - x.old, 10)
        inv.is_void = True
        self.assertEqual(checks.invoice_mark(inv, c).state, "changed")

    def test_question_goes_to_the_right_person(self):
        e = self.spend()
        q = questions.ask(req(self.x.acct), "expense", e.pk, "فیش این هزینه کجاست؟")
        m = q.message
        self.assertEqual([r.user for r in m.recipients.all()], [self.x.mgr["fatemi"]])
        self.assertEqual(questions.waiting_for(self.x.mgr["fatemi"]), [q])
        for who, code in ((self.x.mgr["fatemi"], 200), (self.x.mgr["shahin"], 404), (self.x.cm, 404), (self.x.owner, 200),
                          (self.x.partner, 200), (self.x.acct, 200)):
            self.client.force_login(who)
            self.assertEqual(self.client.get(reverse("msgs:detail", args=[m.pk])).status_code, code, who.username)
        self.assertEqual(questions.link_for(self.x.mgr["shahin"], q), "")
        self.client.force_login(self.x.mgr["fatemi"])
        self.assertEqual(self.client.get(questions.link_for(self.x.mgr["fatemi"], q)).status_code, 200)
        self.assertContains(self.client.get(reverse("home:dashboard")), "سؤالی درباره‌ی")
        self.assertEqual(questions.with_state([q])[0].state, "waiting")
        self.client.post(reverse("msgs:detail", args=[m.pk]), {"text": "فردا می‌فرستم"})
        self.assertEqual(questions.with_state([q])[0].state, "answered")
        self.assertEqual(questions.waiting_for(self.x.mgr["fatemi"]), [])
        self.assertIn(self.client.post(reverse("accountant:question_close", args=[q.pk])).status_code, (403, 404))
        self.client.force_login(self.x.acct)
        self.client.post(reverse("accountant:question_close", args=[q.pk]))
        self.assertEqual(questions.with_state([Question.objects.get()])[0].state, "closed")

    def test_central_question_and_late_line(self):
        entry = CounterpartyEntry.objects.filter(account__location__isnull=True, is_void=False, kind="invoice").first()
        q = questions.ask(req(self.x.acct), "entry", entry.pk, "شماره‌ی این فاکتور؟")
        self.assertEqual([r.user for r in q.message.recipients.all()], [self.x.cm])
        self.assertEqual(questions.late(), [])
        Message.objects.filter(pk=q.message_id).update(created_at=timezone.now() - timedelta(days=3))
        self.assertEqual(questions.late(), [q])
        self.client.force_login(self.x.cm)
        self.assertContains(self.client.get(reverse("office:home"), follow=True), "سؤالی درباره‌ی")
        self.client.force_login(self.x.owner)
        self.assertContains(self.client.get(reverse("owner:dashboard"), follow=True), "سؤال بی‌جواب")

    def test_an_exit_can_not_be_asked_about(self):
        self.client.force_login(self.x.acct)
        for on in ("exit", "source_exit", "", "x"):
            self.assertEqual(self.client.get(reverse("accountant:ask"), {"on": on, "ref": "1"}).status_code, 404)

    def test_dashboard_counts_are_the_lists(self):
        self.mark("cash"), self.mark("cards"), self.mark("expenses")
        self.spend()
        self.client.force_login(self.x.acct)
        r = self.client.get(reverse("accountant:home"))
        for t in r.context["tiles"]:
            rows = self.client.get(reverse("accountant:days", args=[t["loc"].code])).context["rows"]
            self.assertEqual(t["days"], len(rows))
            self.assertLessEqual(max((x.day for x in rows), default=self.day), self.x.days[1])
            self.assertGreaterEqual(min((x.day for x in rows), default=self.x.days[9]), self.x.days[9])
        self.assertTrue(any("بعد از بررسی تغییر کرد" in x["label"] for x in r.context["todo"]))
        for key, show in (("waiting", "wait"), ("open", "open")):
            page = self.client.get(reverse("accountant:invoices") + "?show=" + show)
            self.assertEqual(len(page.context["invoices"]), r.context["central"][key])


class EmptyTests(TestCase):
    def test_dashboard_without_any_data(self):
        from apps.accounts.models import Role, User
        self.client.force_login(User.objects.create(username="t110_acct", role=Role.ACCOUNTANT))
        r = self.client.get(reverse("accountant:home"))
        self.assertContains(r, "از چه روزی بررسی می‌کنید؟")
        self.assertEqual({t["days"] for t in r.context["tiles"]}, {0})
