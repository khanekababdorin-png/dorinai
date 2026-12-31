"""T-110 part B: missing invoice numbers — one rule, one effect, nothing shown. Invented data."""
from datetime import timedelta
from decimal import Decimal as D

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core import jalali
from apps.core.models import AuditLog, Location
from apps.warehouse import dishes, use
from apps.warehouse.models import Item, ItemGroup
from apps.salesfiles import gaps
from apps.salesfiles.models import GapAnswer, Kind, Layout, SalesFile, SalesRow


class Rule(SimpleTestCase):
    def test_find(self):
        for numbers, missing, broken in (
                (["5", "6", "7"], [], False), (["5", "7", "7"], [6], False), (["۱۰", "14"], [11, 12, 13], False), ([], [], False),
                (["", None], [], False), (["1", "202"], [], True), (["1", "201"], list(range(2, 201)), False),
                (["1", "3", "A-9"], [2], True), (["1.5", "2"], [], True), (["1", "3", "900"], [2], True)):
            g = gaps.find(numbers)
            self.assertEqual((g.missing, g.broken), (missing, broken), numbers)


@override_settings(PILOT_SOFT_RULES=True)
class Answers(TestCase):
    @classmethod
    def setUpTestData(cls):
        def user(name, role, loc=None):
            return User.objects.create(username=name, role=role, location=loc)
        cls.loc, cls.other = Location.objects.get(code="fatemi"), Location.objects.get(code="shahin")
        cls.owner, cls.mgr = user("g_owner", Role.OWNER), user("g_mgr", Role.BRANCH_MANAGER, cls.loc)
        cls.far, cls.partner = user("g_far", Role.BRANCH_MANAGER, cls.other), user("g_partner", Role.PARTNER)
        cls.acct, cls.cm = user("g_acct", Role.ACCOUNTANT), user("g_cm", Role.CENTRAL_MANAGER)
        cls.day = timezone.localdate() - timedelta(days=2)
        group = ItemGroup.objects.create(code="gap-goods", name="گروه آزمایشی")
        cls.item = Item.objects.create(group=group, name="کالای آزمایشی", unit=Item.Unit.KG)
        dishes.save_dish(cls.req(cls.owner), "9001", name="غذای آزمایشی", rows=[dishes.RowIn(item=cls.item, unit="gram", qty=D(700))])
        dishes.DishVersion.objects.update(effective_from=None)
        cls.file = cls.night(cls.day, [1, 2, 4, 6])

    @staticmethod
    def req(user):
        return type("R", (), {"user": user, "META": {}})()

    @classmethod
    def night(cls, day, numbers, loc=None, live=True):
        f = SalesFile.objects.create(location=loc or cls.loc, kind=Kind.DAY, period_start=day, original_name="n.xlsx", file="x.xlsx",
                                     size=1, sha256=f"{SalesFile.objects.count():064d}", layout=Layout.INVOICE, row_count=len(numbers),
                                     invoice_count=len(numbers), total=0, created_by=cls.mgr, is_live=live)
        SalesRow.objects.bulk_create([SalesRow(file=f, line=i, code="9001", name="غذای آزمایشی", invoice_no=str(n), unit_price=0,
                                               quantity=1, amount=0, discount=0, service=0, tax=0, total=0) for i, n in enumerate(numbers, 1)])
        return f

    def used(self, day=None):
        day = day or self.day
        return sum(m.loose for _, m in use.moves(self.loc, day, day, [self.item.pk]))

    def cook(self, number=3, qty=2, who=None):
        return gaps.answer(self.req(who or self.mgr), self.loc, self.day, number, "cooked", [("9001", D(qty))])

    def test_both_answers_and_once(self):
        self.assertEqual(self.used(), D("2.8"))
        gaps.answer(self.req(self.mgr), self.loc, self.day, 5, "wrong")
        self.assertEqual(self.used(), D("2.8"))
        for _ in range(2):
            self.cook()
            self.assertEqual(self.used(), D("4.2"))
        self.assertEqual(GapAnswer.objects.count(), 2)
        self.assertEqual(gaps.night(self.loc, self.day).open, [])
        self.cook(qty=1)
        self.assertEqual((self.used(), GapAnswer.objects.filter(is_void=True).count()), (D("3.5"), 1))
        gaps.answer(self.req(self.mgr), self.loc, self.day, 3, "")
        self.assertEqual((self.used(), GapAnswer.objects.count()), (D("2.8"), 3))

    def test_file_replaced_voided_redated(self):
        self.cook()
        F = SalesFile.objects
        F.filter(pk=self.file.pk).update(is_live=False)                         # voided: nothing of that night counts
        self.assertEqual(self.used(), 0)
        new = self.night(self.day, [1, 2, 4])                                   # replaced, the number is still missing
        self.assertEqual(self.used(), D("3.5"))
        SalesRow.objects.filter(file=new, invoice_no="4").update(invoice_no="3")          # now it is in the file
        self.assertEqual(self.used(), D("2.1"))
        F.filter(pk=new.pk).update(is_live=False)
        F.filter(pk=self.file.pk).update(is_live=True)                          # restored
        self.assertEqual(self.used(), D("4.2"))
        moved = self.day - timedelta(days=1)
        F.filter(pk=self.file.pk).update(period_start=moved)                    # another date: the answer goes with its file
        self.night(self.day, [1, 2, 4])
        self.assertEqual((self.used(moved), self.used()), (D("4.2"), D("2.1")))

    def test_no_numbers_no_line(self):
        SalesFile.objects.filter(pk=self.file.pk).update(layout=Layout.ITEMS if hasattr(Layout, "ITEMS") else "short")
        self.assertIsNone(gaps.night(self.loc, self.day))

    def test_access(self):
        url, own = reverse("sales:gaps", args=["fatemi"]), reverse("sales:gaps_owner")
        for who, codes in ((self.owner, (200, 200)), (self.mgr, (200, 403)), (self.far, (404, 403)), (self.partner, (404, 403)),
                           (self.acct, (404, 404)), (self.cm, (404, 404))):
            self.client.force_login(who)
            self.assertEqual((self.client.get(url).status_code, self.client.get(own).status_code), codes, who.username)
        self.client.force_login(self.partner)
        self.assertIn(self.client.post(url, {"what": "wrong"}).status_code, (403, 404))

    def test_page_saves_without_an_amount(self):
        self.client.force_login(self.mgr)
        url, d = reverse("sales:gaps", args=["fatemi"]), jalali.format_input(self.day)
        r = self.client.post(url, {"day": d, "number": "3", "what": "cooked", "dish": ["9001", ""], "qty": ["2", ""]}, follow=True)
        self.assertContains(r, "ثبت شد.")
        log = AuditLog.objects.filter(action="sales.gap_answer").get()
        for text in (r.content.decode(), str(log.after), log.summary):
            for amount in ("700", "0.7", "1.4", "۷۰۰", "۱٫۴", "کالای آزمایشی"):
                self.assertNotIn(amount, text)
        for bad in ({"number": "4"}, {"what": "cooked", "dish": ["x"], "qty": ["1"]}, {"what": "cooked"}, {"what": "z"}, {"number": "۳x"}):
            r = self.client.post(url, {"day": d, "number": "5", "what": "wrong", **bad})
            self.assertEqual(r.status_code, 200, bad)
        self.assertEqual(GapAnswer.objects.filter(is_void=False).count(), 1)

    def test_box_line_and_owner_counts(self):
        self.client.force_login(self.mgr)
        r = self.client.get(reverse("branch:cash", args=["fatemi"]) + "?date=" + jalali.format_input(self.day))
        self.assertContains(r, "برای کامل شدن حساب انبار")
        self.cook()
        rows = [m for m in gaps.by_month(self.loc) if m["nights"]]
        self.assertEqual([(m["missing"], m["cooked"], m["wrong"], m["open"]) for m in rows], [(2, 1, 0, 1)])
