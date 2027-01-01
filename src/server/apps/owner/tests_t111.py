"""T-111 part 1 (owner, request 38): «ثبت با وجود هشدار» — every item says what was recorded and the figures behind the
warning, opens its record, is seen one by one, and says when the record changed later. Invented data."""
from datetime import timedelta
from unittest import mock

from django.apps import apps
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.branch.models import Expense
from apps.core import audit, jalali, prewarn
from apps.core.models import AuditLog, WarningDetail
from apps.core.prewarn import LIMITS, Warn
from apps.core.testing import ask_then_confirm
from apps.core.tests_t109_data import build, req
from apps.finance import services as finance
from apps.finance.models import SourceExit
from apps.parties.tests_t013_flow import D, Base as FlowBase

from . import warned

M = 1_000_000
DI = jalali.format_input(D)
URL = "/owner/warnings/"


def saved(user, obj, warns, **kw):
    """What a form does after «ثبت با همین مقدار»."""
    r = req(user)
    r.method, r.POST = "GET", {}
    gate = prewarn.Gate(r, warns, {"pk": obj.pk, "n": AuditLog.objects.count()})
    gate.record(r, obj, kw.pop("location", None), **kw)
    return AuditLog.objects.filter(action=prewarn.ACCEPTED).order_by("-id").first()


@override_settings(PREWARN_ENABLED=True)
class WarningPage(FlowBase):
    def setUp(self):
        super().setUp()
        self._old = dict(LIMITS)
        LIMITS["old_days"] = 100_000                      # the scenario day is fixed
        self.addCleanup(LIMITS.update, self._old)
        self.loc = self.locs["fatemi"]
        self.src, _ = self.bank_source(self.loc)
        finance.set_opening(req(self.owner), source=self.src, amount=2 * M, start_date=D, note="آزمون")

    def card(self, code="fatemi", src=None):
        return f"/branch/{code}/cards/{(src or self.src).pk}/save/"

    def exit(self, amount="5,000,000"):
        self.login(self.mgr["fatemi"])
        title = finance.exit_titles(self.loc, source=self.src)[0][0]
        said, r = ask_then_confirm(self.client, self.card(), {"action": "exit", "date": DI, "title": title, "amount": amount})
        self.assertEqual(r.status_code, 302)
        return SourceExit.objects.latest("id"), AuditLog.objects.get(action=prewarn.ACCEPTED)

    def page(self, q=""):
        self.login(self.owner)
        r = self.client.get(URL + q)
        self.assertEqual(r.status_code, 200)
        return r

    def test_exit_shows_what_was_entered_beside_the_balance(self):
        x, log = self.exit()
        self.assertEqual(log.after["warnings"], ["بیشتر از موجودی منبع بود."])            # the log: still no figure
        r = self.page()
        for text in ("خروج", x.get_title_display(), "۵٬۰۰۰٬۰۰۰", self.src.card_label, "در آن لحظه", "۲٬۰۰۰٬۰۰۰ ریال",
                     "بیشتر از موجودی", "۳٬۰۰۰٬۰۰۰ ریال", "شعبه " + self.loc.name, self.mgr["fatemi"].label, "درست است، دیدم",
                     "هیچ عددی را تغییر نمی‌دهد"):
            self.assertContains(r, text)
        self.assertNotContains(r, "مورد تازه")

    def test_all_branches(self):
        for code in ("shahrara", "shahin"):
            loc = self.locs[code]
            src, _ = self.bank_source(loc)
            finance.set_opening(req(self.owner), source=src, amount=M, start_date=D, note="آزمون")
            self.login(self.mgr[code])
            ask_then_confirm(self.client, self.card(code, src), {"action": "expense", "date": DI, "description": "نان", "amount": "4,000,000"})
        r = self.page()
        self.assertContains(r, "شعبه " + self.locs["shahrara"].name)
        self.assertContains(r, "شعبه " + self.locs["shahin"].name)
        self.assertEqual(len(r.context["rows"]), 2)
        self.assertEqual({x["kind"] for x in r.context["rows"]}, {"هزینه"})

    def test_only_the_owner(self):
        x, log = self.exit()
        for u in (self.mgr["fatemi"], self.cm):
            self.login(u)
            for path in (URL, URL + "?seen=1", f"{URL}{log.pk}/open/"):
                self.assertIn(self.client.get(path).status_code, (403, 404), path)
            self.assertIn(self.client.post(URL, {"id": log.pk}).status_code, (403, 404))
        self.assertEqual(prewarn.unseen_count(), 1)

    def test_open_goes_to_the_day_and_back(self):
        x, log = self.exit()
        self.page()
        r = self.client.get(f"{URL}{log.pk}/open/")
        from urllib.parse import unquote
        self.assertEqual(unquote(r.url), f"/branch/fatemi/cards/{self.src.pk}/?date={DI}#entries")
        back = f'href="{URL}#w-{log.pk}"'
        self.assertContains(self.client.get(r.url), back)
        self.assertContains(self.client.get(f"/branch/fatemi/exits/{x.pk}/edit/"), back)             # also on the next page
        self.client.get(URL)
        self.assertNotContains(self.client.get(r.url), back)

    def test_seen_one_by_one_and_history(self):
        x, log = self.exit()
        other = saved(self.owner, x, [Warn("old_day", "این تاریخ بیش از ۳۰ روز پیش است؛ تاریخ درست است؟")])
        balance = finance.computed_balance(self.src, D)
        self.login(self.owner)
        self.client.post(URL, {"id": log.pk})
        self.client.post(URL, {"id": log.pk})                                                     # a second tap
        self.assertEqual([r.pk for r in prewarn.unseen()], [other.pk])
        self.assertEqual(AuditLog.objects.filter(action=prewarn.SEEN).count(), 1)
        self.assertEqual(finance.computed_balance(self.src, D), balance)
        self.assertEqual([r["pk"] for r in self.page().context["rows"]], [other.pk])
        self.assertEqual([r["pk"] for r in self.page("?seen=1").context["rows"]], [log.pk])
        self.assertNotContains(self.client.get(URL + "?seen=1"), "درست است، دیدم")
        for bad in ("", "x", "²", "999999"):
            self.assertEqual(self.client.post(URL, {"id": bad}).status_code, 302)
        self.assertEqual(prewarn.unseen_count(), 1)

    def test_the_former_seen_of_the_whole_list_still_counts(self):
        x, log = self.exit()
        audit.log(req(self.owner), prewarn.SEEN, after={"upto": log.pk}, summary="هشدارهای ثبت‌شده دیده شد")
        self.assertEqual(prewarn.unseen_count(), 0)
        self.assertEqual([r.pk for r in prewarn.seen()], [log.pk])
        new = saved(self.owner, x, [Warn("old_day", "متن")])
        self.assertEqual([r.pk for r in prewarn.unseen()], [new.pk])

    def test_edited_then_voided_later(self):
        x, log = self.exit()
        self.assertEqual(self.page().context["rows"][0]["later"], [])
        self._edit_exit(x)
        row = self.page().context["rows"][0]
        self.assertEqual(row["amount"], 5 * M)                                                     # what was entered then
        self.assertIn("بعداً اصلاح شد", row["later"][0]["text"])
        self.assertIn("۳٬۰۰۰٬۰۰۰ ریال", row["later"][0]["now"])
        x = SourceExit.objects.get(pk=x.pk)
        finance.void_exit(req(self.owner), x, "اشتباه بود")
        text = " ".join(l["text"] for l in self.page().context["rows"][0]["later"])
        self.assertIn("باطل شد", text)
        self.assertIn("اشتباه بود", text)

    def _edit_exit(self, x):
        with override_settings(PREWARN_ENABLED=False):                   # no second warning of its own
            self.login(self.owner)
            r = self.client.post(f"/branch/fatemi/exits/{x.pk}/edit/", {"exit_date": DI, "title": x.title, "amount": "3,000,000", "note": ""})
        self.assertEqual(r.status_code, 302)

    def test_deleted_by_the_owner(self):
        from .delete import delete_record
        x, log = self.exit()
        delete_record(req(self.owner), x)
        self.assertIn("بعداً حذف شد", self.page().context["rows"][0]["later"][0]["text"])
        self.assertEqual(self.client.get(f"{URL}{log.pk}/open/").status_code, 302)

    def test_old_item_never_guesses(self):
        """An item saved before T-111: no detail row."""
        x, log = self.exit()
        WarningDetail.objects.all().delete()
        row = self.page().context["rows"][0]
        self.assertEqual((row["amount"], row["day"]), (5 * M, D))                                  # unchanged since: the record
        self.assertTrue(row["warnings"][0]["missing"])
        self.assertContains(self.client.get(URL), "عددهای این هشدار آن زمان ثبت نشده است.")
        self._edit_exit(x)
        row = self.page().context["rows"][0]
        self.assertEqual(row["amount"], 5 * M)                                                     # kept by the edit log
        with mock.patch.object(warned, "_before_edit", return_value=(None, None)):
            self.assertContains(self.client.get(URL), "مبلغ: آن زمان ثبت نشده")

    def test_a_description_never_stops_the_saving(self):
        with mock.patch.object(warned, "describe", side_effect=ValueError("x")), self.assertLogs("apps.owner.warned", "ERROR"):
            x, log = self.exit()
        self.assertEqual(WarningDetail.objects.get(log=log).record, {})

    def test_hidden_figures_reach_only_the_owner(self):
        """The usual exit of a person: not in the manager's window, not in the log, shown to the owner."""
        mgr = self.mgr["fatemi"]
        title = finance.exit_titles(self.loc, source=self.src)[0][0]
        for k in range(6):
            SourceExit.objects.create(location=self.loc, source=self.src, exit_date=D - timedelta(days=k + 1), title=title,
                                      amount=3_000_003, created_by=self.owner)
        self.login(mgr)
        r = self.client.post(self.card(), {"action": "exit", "date": DI, "title": title, "amount": "90,000,000"})
        self.assertNotContains(r, "۳٬۰۰۰٬۰۰۳")
        r = self.client.post(self.card(), {"action": "exit", "date": DI, "title": title, "amount": "90,000,000"}, headers={"X-Prewarn-Check": "1"})
        self.assertNotIn("۳٬۰۰۰٬۰۰۳", r.content.decode())
        x, log = self.exit("90,000,000")
        self.assertNotIn("۳٬۰۰۰٬۰۰۳", str(log.after) + log.summary)
        self.assertNotContains(self.client.get(f"/branch/fatemi/exits/{x.pk}/edit/"), "۳٬۰۰۰٬۰۰۳")
        self.assertContains(self.page(), "۳٬۰۰۰٬۰۰۳")

    def test_proposal_shows_the_proposed_figure(self):
        from apps.central import services as central
        inv = central.save_central_invoice(req(self.cm), location=self.loc, data={
            "invoice_date": D, "amount": 10 * M, "external_ref": "F-1", "note": ""})
        central.confirm_invoice(req(self.mgr["fatemi"]), inv)
        ch = central.propose_change(req(self.cm), inv, {"amount": 90 * M})
        saved(self.cm, inv, [Warn("amount_far", "متن ۹")], entered=ch, location=self.loc)
        row = self.page().context["rows"][0]
        self.assertEqual((row["kind"], row["amount"]), ("پیشنهاد اصلاح فاکتور مرکزی", 90 * M))
        self.assertIn(ch.get_status_display(), row["later"][0]["text"])


@override_settings(PREWARN_ENABLED=True, PILOT_SOFT_RULES=True)
class EveryKind(TestCase):
    """Every kind of record: described, with a page that opens for the owner."""
    @classmethod
    def setUpTestData(cls):
        cls.x = build(days=16, employees=2, passwords=False)

    def test_every_record_of_the_test_data(self):
        self.client.force_login(self.x.owner)
        done = []
        for label in warned.DESCRIBE:
            obj = apps.get_model(label).objects.order_by("-pk").first()
            if obj is None:
                continue
            done.append(label)
            log = saved(self.x.owner, obj, [Warn("similar", "متن")])
            self.assertTrue(WarningDetail.objects.get(log=log).record["kind"], label)
            url = warned.url_of(obj)
            self.assertTrue(url, label)
            r = self.client.get(f"{URL}{log.pk}/open/", follow=True)
            self.assertEqual(r.status_code, 200, (label, url))
            self.assertContains(r, f"#w-{log.pk}", msg_prefix=label)
        self.assertEqual(self.client.get(URL).status_code, 200)
        self.assertGreater(len(done), 20, done)

    def test_the_other_kinds(self):
        from decimal import Decimal
        from apps.branch.models import Receivable, ReceivablePayment
        from apps.central.models import CentralInvoice, CentralInvoiceChange
        from apps.finance.models import ShareGroup, ShareOpening
        GoodsLoan, GoodsLoanChange = apps.get_model("loans.goodsloan"), apps.get_model("loans.goodsloanchange")
        from apps.salesfiles.models import GapAnswer, SalesFile
        from apps.warehouse import bought
        from apps.warehouse.models import Item, ItemGroup, PackVersion
        x, o = self.x, self.x.owner
        day = x.days[1]
        item = Item.objects.create(group=ItemGroup.objects.create(code="t111-goods", name="گروه آزمون"), name="لیموی آزمون", unit="kg")
        inv = CentralInvoice.objects.filter(is_void=False).first()
        loan = GoodsLoan.objects.filter(status="approved").first()
        file = SalesFile.objects.first()
        made = [
            ReceivablePayment.objects.create(receivable=Receivable.objects.first(), amount=5, paid_on=day, created_by=o),
            ShareOpening.objects.create(group=ShareGroup.objects.first(), start_date=day, created_by=o),
            GapAnswer.objects.create(file=file, day=file.period_start, number=7, what=GapAnswer.What.values[0], created_by=o),
            PackVersion.objects.create(part="bag", created_by=o),
            bought.save(req(x.mgr["fatemi"]), x.br["fatemi"], choice="unpaid", account_id=x.branch_accs["fatemi"][-1].pk, day=day,
                        rows=[bought.RowIn(item_id=item.pk, loose=Decimal(3), price=M)])]
        self.client.force_login(o)
        for obj in made:
            log = saved(o, obj, [Warn("similar", "متن")])
            self.assertTrue(WarningDetail.objects.get(log=log).record["kind"], obj)
            r = self.client.get(f"{URL}{log.pk}/open/", follow=True)
            self.assertEqual(r.status_code, 200, obj._meta.label)
            self.assertContains(r, f"#w-{log.pk}", msg_prefix=obj._meta.label)
        change = GoodsLoanChange.objects.create(loan=loan, kind="edit", data={"loan_date": day.isoformat(), "quantity": "9"}, created_by=o)
        self.assertIn("۹", warned.describe(change)["qty"])
        ch = CentralInvoiceChange(invoice=inv, amount=7 * M, invoice_date=day, description="متن")
        self.assertEqual(warned.describe(ch)["amount"], 7 * M)
        saved(o, loan, [Warn("qty_far", "متن")], entered=change)
        self.assertEqual(self.client.get(URL).context["rows"][0]["qty"], warned.describe(change)["qty"])

    def test_every_described_model_exists_and_class_names_are_unique(self):
        for label in {*warned.DESCRIBE, *warned.OPEN}:
            apps.get_model(label)
        names = [m.__name__ for m in apps.get_models() if m.__module__.startswith("apps.")]
        self.assertEqual(len(names), len(set(names)))

    def test_every_saved_record_type_is_described(self):
        """The ✎ editor's records too."""
        from .record_edit import REGISTRY
        missing = {f"{a}.{m}".lower() for a, m in REGISTRY.values()} - set(warned.DESCRIBE)
        self.assertEqual(missing, {"branch.personaccount", "files.attachment"})               # no amount: the plain name

    def test_query_count_does_not_explode(self):
        e = Expense.objects.filter(is_void=False).first()
        for _ in range(12):
            saved(self.x.owner, e, [Warn("balance", "x", "amount", (("a", "b"),))])
        self.client.force_login(self.x.owner)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection, ) as q:
            self.client.get(URL)
        self.assertLess(len(q), 120)
