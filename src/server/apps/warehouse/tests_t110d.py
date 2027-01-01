"""T-110 part D (D-130): «تحلیل فروش». Invented data, every result worked out by hand. (Here, not in salesfiles: the skewers need
the dish analysis.)"""
from datetime import timedelta
from decimal import Decimal as D
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core import jalali
from apps.core.models import AppSetting, AuditLog, Location
from apps.salesfiles import report, sections as one, sections_more as more, sums
from apps.salesfiles.models import Kind, Layout, SalesFile, SalesItemSum, SalesRow
from apps.warehouse import dishes
from apps.warehouse.models import Item, ItemGroup
from apps.warehouse.models_dishes import Dish, DishVersion

M = 10_000_000                       # rial = 1 million toman


class Rules(SimpleTestCase):
    def test_small_rules(self):
        self.assertEqual([report.median(v) for v in ([3, 1, 2], [1, 2], [1, 2, 4, 9], [])], [2, 2, 3, None])
        self.assertEqual((report.half_up(5, 2), report.half_up(4, 3)), (3, 1))
        self.assertEqual([report.is_side(c) for c in ("209", "300", "5", "105", "2000")], [True, True, False, False, False])
        self.assertEqual(report.common({5: D(1), 9: D(1), 7: D(0)}), 9)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        def user(name, role, loc=None):
            return User.objects.create(username=name, role=role, location=loc)
        cls.locs = {c: Location.objects.get(code=c) for c in ("shahrara", "fatemi", "shahin")}
        cls.fa, cls.sh = cls.locs["fatemi"], cls.locs["shahin"]
        cls.owner, cls.partner = user("d_owner", Role.OWNER), user("d_partner", Role.PARTNER)
        cls.others = [user("d_mgr", Role.BRANCH_MANAGER, cls.fa), user("d_cm", Role.CENTRAL_MANAGER), user("d_acct", Role.ACCOUNTANT)]
        cls.today = timezone.localdate()
        cls.n1 = cls.today - timedelta(days=1)

    @staticmethod
    def req(u):
        return type("R", (), {"user": u, "META": {}})()

    def file(self, loc, day, rows, *, layout=Layout.INVOICE, kind=Kind.DAY, **kw):
        """rows = (receipt, code, price, quantity[, total[, more]]); price 0 = staff; total 0 = 100 % discount."""
        f = SalesFile.objects.create(location=loc, kind=kind, period_start=day, original_name="n.xlsx", file="x.xlsx", size=1, layout=layout,
                                     row_count=len(rows), invoice_count=1, total=0, created_by=self.owner, sha256=f"{SalesFile.objects.count():064d}", **kw)
        made = []
        for i, (no, code, price, q, *rest) in enumerate(rows):
            amount = int(price * q)
            total = rest[0] if rest and rest[0] is not None else amount
            made.append(SalesRow(file=f, line=i + 2, invoice_no=str(no or ""), code=str(code), name=f"غذای {code}", unit_price=price, quantity=D(str(q)),
                                 amount=amount, discount=amount - total, service=0, tax=0, total=total,
                                 is_free=layout != Layout.SHORT and amount == 0 and total == 0, **(rest[1] if len(rest) > 1 else {})))
        SalesRow.objects.bulk_create(made)
        SalesFile.objects.filter(pk=f.pk).update(total=sum(r.total for r in made))
        f.refresh_from_db()
        sums.write(f, made)
        return f

    def data(self, period="day", day=None, locs=None):
        return report.Data(locs or list(self.locs.values()), period, day or self.n1, self.today)

    def table(self, s, title):
        return next(t.rows for t in s.tables if t.title.startswith(title))

    def texts(self, s):
        """Every text of a section, for a simple «is it said?»."""
        out = [s.sentence]

        def walk(blocks):
            for b in blocks:
                out.append(b.title)
                for r in b.rows if b.kind == "rows" else []:
                    out.extend([r.label, r.value, r.sub, *(f"{a} {v}" for a, v in r.lines)])
                walk(b.blocks)
        walk(s.blocks)
        return " | ".join(map(str, out))


class SectionTests(Base):
    def test_sales_receipts_and_what_is_no_sale(self):
        f = self.file(self.fa, self.n1, [(1, 105, M, 2), (1, 300, M // 10, 1), (2, 105, M, 1), (3, 106, M, 1, 0), (4, 500, 0, 3), (5, 105, M, 1, 0), (5, 300, M, 1)])
        d = self.data()
        self.assertEqual((d.total(self.fa), d.total(self.sh)), (41 * M // 10, None))
        self.assertEqual(sum(t for *_, t in d.receipts([f])), f.total)
        self.assertEqual(sum(t for *_, t in d.by_item([f])), f.total)
        self.assertEqual({r[1] for r in d.receipts([f])}, {"1", "2", "5"})
        row = next(r for r in self.table(one.receipts(d), "فیش") if r[0] == self.fa.name)
        self.assertEqual(row[1:4], ["۳", one.rial(13_666_667), one.rial(M)])
        none = next(r for r in self.table(one.receipts(d), "فیش") if r[0] == self.sh.name)
        self.assertEqual(none[1], "داده ثبت نشده")
        self.assertNotIn("106", {c for _, c, *_ in d.by_item([f])})

    def test_a_receipt_that_cancels_out_is_no_sale(self):
        f = self.file(self.fa, self.n1, [(1, 105, M, 1), (1, 106, M, -1), (2, 107, M, 1)])
        d = self.data()
        self.assertEqual([r[1] for r in d.receipts([f])], ["2"])
        self.assertEqual({c for _, c, *_ in d.by_item([f])}, {"107"})

    def test_big_order_is_above_the_limit(self):
        self.file(self.fa, self.n1, [(1, 105, M, 10), (2, 106, M, 10.5), (3, 105, M, 1)])
        d = self.data()
        self.assertEqual([r[1] for r in d.big_receipts()], ["2"])
        self.assertIn("۱ سفارش", one.big(d).sentence)
        report.save_settings(self.req(self.owner), set(), 5 * M)
        self.assertEqual(len(self.data().big_receipts()), 2)

    def test_equal_numbers_of_two_branches_are_two_receipts(self):
        for l in (self.fa, self.sh):
            self.file(l, self.n1, [(7, 105, 6 * M, 1), (7, 300, M, 1)])
        d = self.data()
        self.assertEqual((len(d.receipts(d.files())), len(d.big_receipts())), (2, 0))

    def test_week_compares_only_nights_that_exist_on_both_sides(self):
        for back, price in ((1, 3), (2, 5), (8, 2)):                     # the night 9 days ago is missing
            self.file(self.fa, self.today - timedelta(days=back), [(1, 105, price * M, 1)])
        d = self.data("week")
        self.assertEqual((d.first, d.last, d.total(self.fa)), (self.n1 - timedelta(days=6), self.n1, 8 * M))
        self.assertEqual([(a.total, b.total) for a, b in d.pairs(self.fa)], [(3 * M, 2 * M)])
        self.assertIn("۵۰٪ بیشتر", one.nights(d).sentence)
        chart = next(b.data for b in one.nights(d).blocks if b.kind == "columns")
        self.assertEqual((len(chart.bars), len(chart.marks)), (2, 1))                   # gaps, never zero bars
        self.assertIn("۵ شب بدون فایل", self.texts(one.nights(d)))

    def test_month_file_and_night_files_are_never_added(self):
        month = jalali.month_start(self.today) - timedelta(days=1)
        first = jalali.month_start(month)
        self.file(self.fa, month, [(1, 105, M, 1)])
        self.file(self.fa, first, [(1, 105, M, 9)], kind=Kind.MONTH)
        self.file(self.sh, month, [(1, 105, M, 2)])
        d = self.data("month", month)
        self.assertEqual((d.total(self.fa), d.total(self.sh)), (9 * M, 2 * M))
        self.assertEqual([f.pk for f in d.files(self.fa)], [SalesFile.objects.get(kind="day", location=self.fa).pk])
        rows = {r[1]: r for r in self.table(one.top(d), "همه")}
        self.assertEqual(rows["۱۰۵"][2], "۱۱")
        for key, _, fn in more.ALL:
            fn(d)

    def test_layouts_without_money_or_receipts(self):
        self.file(self.fa, self.n1, [(0, 105, 0, 4)], layout=Layout.SHORT)
        self.file(self.sh, self.n1, [(0, 105, M, 3)], layout=Layout.ITEMS)
        d = self.data()
        self.assertEqual((d.total(self.fa), d.total(self.sh)), (None, 3 * M))
        self.assertEqual(sum(q for *_, q, _ in d.by_item(d.files())), 7)
        self.assertEqual(one.receipts(d).sentence, one.NO_RECEIPTS)
        self.assertIn("گروه ندارند", more.groups(d).sentence)
        for key, _, fn in more.ALL:
            self.assertNotIn("None", self.texts(fn(d)), key)

    def test_growth_is_price_and_quantity(self):
        for l, now, old in ((self.fa, (12, 3), (10, 2)), (self.sh, (20, 1), (20, 2))):
            self.file(l, self.n1, [(1, 105, now[0] * M, now[1])])
            self.file(l, self.n1 - timedelta(days=7), [(1, 105, old[0] * M, old[1])])
        rows = {r[0]: r for r in self.table(one.growth(self.data()), "رشد")}
        self.assertEqual(rows[self.fa.name][1:], [one.rial(20 * M), one.rial(36 * M), one.rial(6 * M), one.rial(10 * M), "۱۰۰٪"])
        self.assertEqual(rows[self.sh.name][3:5], [one.rial(0), one.rial(-20 * M)])

    def test_growth_says_what_could_not_be_compared(self):
        self.file(self.fa, self.n1, [(1, 105, M, 1), (1, 900, M, 3)])
        self.file(self.fa, self.n1 - timedelta(days=7), [(1, 105, M, 1)])
        row = next(r for r in self.table(one.growth(self.data()), "رشد") if r[0] == self.fa.name)
        self.assertEqual((row[3], row[5]), (one.rial(0), "۲۵٪"))

    def test_things_to_look_at(self):
        twin = lambda no: [(no, 105, M, 1), (no, 300, M, 2)]
        rows = [*twin(1), *twin(3), *twin(9), (10, 105, M, 1), (11, 105, M, 1), (12, 300, M, 15), (13, 106, M, 1, 0), (14, 107, M, 1), (14, 107, 2 * M, 1)]
        for no, codes in ((20, (1, 2, 3)), (26, (1, 2, 4)), (40, (1, 2, 3))):
            rows += [(no, c, 5 * M, 1) for c in codes]
        self.file(self.fa, self.n1, rows)
        self.file(self.sh, self.n1, [(1, 105, M, 1, None, {"note": ""}), (1, 500, 0, 1)])
        SalesItemSum.objects.filter(file__location=self.sh, code="105").update(name="چیز دیگر کاملاً جدا")
        kinds = {r[0]: r[1] for r in self.table(one.look(self.data()), "تعداد")}
        self.assertEqual(kinds, {"شماره‌ی فاکتور کم": "۱", "فیش با تخفیف ۱۰۰٪": "۱", "دو فیش کاملاً یکسان و نزدیک هم": "۱",
                                 "دو سفارش بزرگ نزدیک و خیلی شبیه": "۱", "نوشیدنی و مخلفات زیاد بدون غذای اصلی": "۱", "شب بدون غذای پرسنل": "۱",
                                 "یک کالا با دو قیمت در یک شب": "۱", "یک کد با نام‌های متفاوت": "۱"})

    def test_along_pairs_sizes_groups_notes(self):
        rice = {"group": "چلوکباب‌ها", "note": "بدون  پیاز"}
        rows = [r for no in range(1, 6) for r in ((no, 105, M, 1, None, rice), (no, 300, M // 10, 1))] + [(n, 15, M // 2, 1, None, {"group": "بال"}) for n in range(6, 11)]
        self.file(self.fa, self.n1, rows)
        d = self.data()
        rows = {r[0]: r for r in self.table(one.along(d), "درصد")}
        at = 1 + list(self.locs.values()).index(self.fa)
        self.assertEqual([rows[k][at] for k in ("نوشیدنی", "هر نوع برنج", "برنج جدا")], ["۵۰٪", "۵۰٪", "۰٪"])
        pair, = self.table(more.together(d), "جفت")
        self.assertEqual(pair[2:], ["۵", "۲"])                       # 5 receipts; 5 x 10 / (5 x 5) = 2 times more than by chance
        self.assertIn("از هر ۱۰ خریدار غذای 105، ۱۰ نفر غذای 300", self.texts(more.together(d)))
        size = self.table(more.sizes(d), "اندازه")
        self.assertEqual([r[1] for r in size], ["۵", "۰", "۵", "۰", "۰", "۰", "۰"])
        self.assertIn("۲ کالا از ۳ کالا", more.sizes(d).sentence)                   # 50 + 25 of 80 = 94 %
        self.assertIn("چلوکباب‌ها", more.groups(d).sentence)
        self.assertEqual(self.table(more.notes(d), "توضیح")[0][0], "بدون پیاز")

    def test_slow_prices_and_staff(self):
        self.file(self.fa, self.today - timedelta(days=9), [(1, 77, M, 1)])
        self.file(self.fa, self.n1, [(1, 105, 3 * M, 9), (1, 5, M, 2), (2, 500, 0, 4), (2, 599, 0, 1)])
        self.file(self.sh, self.n1, [(1, 105, 2 * M, 1)])
        d = self.data("week")
        s = more.slow(d)                                                     # one night: at most ceil(10 / 7) = 2
        self.assertEqual([r[1] for r in self.table(s, "کم")], ["۵"])
        self.assertIn("غذای 77", self.texts(s))
        self.assertIn("یک شب", more.slow(self.data()).sentence)
        self.assertEqual(len(self.table(more.prices(d), "قیمت")), 1)
        rows = {r[1]: r for r in self.table(more.staff(d), "غذای")}
        self.assertEqual((rows["۵۰۰"][2:], rows["۵۹۹"][3]), (["۴", f"{one.rial(4 * M)} ریال"], "—"))

    def test_files_follow_every_change(self):
        f = self.file(self.fa, self.n1, [(1, 105, M, 1)])
        total = lambda day=self.n1: self.data(day=day).total(self.fa)
        self.assertEqual(total(), M)
        SalesFile.objects.filter(pk=f.pk).update(held=True)
        self.assertIsNone(total())
        self.assertIn("منتظر تاریخ", self.texts(more.files(self.data())))
        SalesFile.objects.filter(pk=f.pk).update(held=False, period_start=self.n1 - timedelta(days=1))
        self.assertEqual((total(), total(self.n1 - timedelta(days=1))), (None, M))
        SalesFile.objects.filter(pk=f.pk).update(is_live=False)
        self.assertIsNone(total(self.n1 - timedelta(days=1)))
        self.file(self.fa, self.n1, [(1, 105, M, 5)])
        for key, _, fn in more.ALL:
            fn(self.data())
        self.assertEqual(total(), 5 * M)


class SumTests(Base):
    def test_stored_sums_equal_the_rows_and_a_file_without_them_still_counts(self):
        f = self.file(self.fa, self.n1, [(1, 105, M, 2), (2, 106, M, 1, 0), (3, 500, 0, 1)])
        with_sums = [sorted(x) for x in (sums.items([f]), sums.receipts([f]))]
        SalesFile.objects.filter(pk=f.pk).update(summed=False)
        SalesItemSum.objects.all().delete()
        f.refresh_from_db()
        self.assertEqual([sorted(x) for x in (sums.items([f]), sums.receipts([f]))], with_sums)
        f.receipt_sums.all().delete()
        out = StringIO()
        call_command("sales_sums", "--write", stdout=out)
        self.assertIn("0 different, 1 filled, 0 without", out.getvalue())
        SalesItemSum.objects.update(total=1)
        with self.assertRaises(Exception):
            call_command("sales_sums", stdout=StringIO())

    def test_the_migration_writes_the_same_sums(self):
        from importlib import import_module
        from django.apps import apps as django_apps
        f = self.file(self.fa, self.n1, [(1, 105, M, 2), (1, 105, 2 * M, 1), (2, 106, M, 1, 0), (3, 7, M, 1), (3, 8, M, -1)])
        g = self.file(self.sh, self.n1, [(0, 105, 0, 4)], layout=Layout.SHORT)
        m = import_module("apps.salesfiles.migrations.0009_t110_fill_sums")
        m.empty(django_apps, None)
        m.fill(django_apps, None)
        self.assertTrue(all(sums.compare(x) for x in (f, g)))


class SkewerTests(Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        group = ItemGroup.objects.create(code="t110d", name="گروه آزمایشی")
        cls.secret = Item.objects.create(key="t110d-1", group=group, name="ماده‌ی محرمانه‌ی آزمایشی", unit=Item.Unit.KG)
        cls.item = Item.objects.create(key="t110d-2", group=group, name="کالای آزمایشی", unit=Item.Unit.KG)
        cls.koob = {c: Dish.objects.get_or_create(code=c, defaults={"secret": True})[0] for c in ("5", "30", "4")}

    def dish(self, code, *parts):
        """parts = (inner dish code, count); always one plain item too."""
        rows = [dishes.RowIn(item=self.item, unit="gram", qty=D(10))]
        rows += [dishes.RowIn(sub=Dish.objects.get(code=c), unit="portion", qty=D(str(q))) for c, q in parts]
        v = dishes.save_dish(self.req(self.owner), code, name=f"غذای {code}", rows=rows)
        DishVersion.objects.filter(pk=v.pk).update(effective_from=None)

    def test_skewers_of_every_level(self):
        for code, parts in (("105", [("5", 2)]), ("106", [("5", 1)]), ("104", [("4", 1)]), ("401", [("106", 1)]), ("300", [])):
            self.dish(code, *parts)
        self.file(self.fa, self.n1, [(1, 105, M, 3), (1, 106, M, 1), (2, 104, M, 2), (3, 401, 11 * M, 1), (3, 30, M, 1), (3, 999, M, 1), (4, 105, 0, 1)])
        s = one.prepare(self.data())
        self.assertIn("۱۱۰ گرمی ۸، ۱۵۰ گرمی ۱، ۱۸۰ گرمی ۲", s.sentence)                 # 3x2 + 1 + 1; staff apart
        said = self.texts(s)
        self.assertIn("سیخ غذای پرسنل (جدا): ۱۱۰ گرمی ۲", said)
        self.assertIn("غذای 999", said)
        row = next(r for r in s.tables[0].rows if r[0] == f"۱۱۰ — {self.fa.name}")
        self.assertEqual(row[1:], ["۸", "۸", "۸", "۷، ۷، ۷", "۰٫۸۸"])                 # without the big receipt 3

    def test_only_the_analysis_of_that_night(self):
        self.dish("105", ("5", 2))
        dishes.save_dish(self.req(self.owner), "105", name="غذای 105", rows=[dishes.RowIn(sub=self.koob["5"], unit="portion", qty=D(1))])      # from today on
        self.file(self.fa, self.n1, [(1, 105, M, 1)])
        self.assertIn("۱۱۰ گرمی ۲،", one.prepare(self.data()).sentence)

    def test_nothing_of_koobideh_leaves(self):
        v = DishVersion.objects.create(dish=self.koob["5"])
        v.rows.create(item=self.secret, unit="gram", qty=D("73.125"))
        self.dish("105", ("5", 2))
        self.file(self.fa, self.n1, [(1, 105, M, 1), (1, 5, M, 1)])
        self.client.force_login(self.owner)
        day = jalali.format_input(self.n1)
        for key in [k for k, *_ in more.ALL] + ["trend"]:
            html = self.client.get(reverse("sales:analysis_part", args=[key]), {"period": "day", "date": day}).content.decode()
            for text in (self.secret.name, "73.125", "73٫125", "۷۳٫۱۲", "۷۳٫۱۳", "146.25", "۱۴۶٫۲۵"):
                self.assertNotIn(text, html, key)


class PageTests(Base):
    def setUp(self):
        self.file(self.fa, self.n1, [(1, 105, M, 1), (1, 300, M, 1)])
        self.q = {"period": "week", "date": jalali.format_input(self.n1)}

    def part(self, key, **h):
        return self.client.get(reverse("sales:analysis_part", args=[key]), self.q, headers=h)

    def test_every_role_by_address(self):
        urls = [reverse("sales:analysis"), *(reverse("sales:analysis_part", args=[k]) for k, *_ in more.ALL)]
        for u, code in [(self.owner, 200), (self.partner, 200), *((x, 404) for x in self.others)]:
            self.client.force_login(u)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, code, (u.username, url))
            if u != self.owner:
                self.assertIn(self.client.post(reverse("sales:analysis_settings"), {"limit": "1"}).status_code, (403, 404), u.username)
        self.assertFalse(AppSetting.objects.filter(key__startswith="sales_").exists())

    def test_the_page_opens_on_seven_nights_with_four_sections(self):
        self.client.force_login(self.partner)
        r = self.client.get(reverse("sales:analysis"))
        self.assertEqual((r.context["period"], [k for k, *_ in r.context["shown"]], len(r.context["closed"])), ("week", ["nights", "receipts", "top", "prepare"], 12))
        self.assertNotIn(" style=", r.content.decode().split("<main", 1)[1])
        self.assertNotContains(r, reverse("sales:analysis_settings"))
        self.assertTrue(self.part("big", **{"X-Part": "1"}).content.decode().strip().startswith("<div"))
        self.assertContains(self.part("big"), "همه‌ی بخش‌ها")                                       # without a script: a page of its own

    def test_switches(self):
        self.client.force_login(self.owner)
        every = [k for k, *_ in more.ALL]
        for key in every:
            self.client.post(reverse("sales:analysis_settings"), {"on": [k for k in every if k != key], "limit": "10,000,000"})
            self.assertEqual(report.off_keys(), {key})
            self.assertEqual(self.part(key).status_code, 404, key)
            r = self.client.get(reverse("sales:analysis"), self.q)
            self.assertNotIn(key, [x[0] for x in [*r.context["shown"], *r.context["closed"]]])
            if key == "top":
                self.assertEqual(self.part("trend").status_code, 404)
        self.client.post(reverse("sales:analysis_settings"), {"on": every, "limit": "۵,۰۰۰,۰۰۰"})
        self.assertEqual((report.off_keys(), report.big_limit()), (set(), 50_000_000))
        self.assertEqual(self.part("files").status_code, 200)
        self.assertEqual(AuditLog.objects.filter(action="sales.analysis_settings").count(), 17)
        self.client.post(reverse("sales:analysis_settings"), {"on": every, "limit": "x"})
        self.assertEqual(report.big_limit(), 50_000_000)

    def test_queries_do_not_grow_with_the_nights(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.client.force_login(self.owner)

        def count():
            out = {}
            for key, *_ in more.ALL:
                with CaptureQueriesContext(connection) as c:
                    self.part(key, **{"X-Part": "1"})
                out[key] = len(c)
            return out
        self.file(self.fa, self.n1 - timedelta(days=7), [(1, 105, M, 1)])
        count()
        few = count()
        for back in (2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13):
            for l in self.locs.values():
                self.file(l, self.today - timedelta(days=back), [(1, 105, M, 1), (2, 300, M, 1), (3, 500, 0, 1)])
        for key, n in count().items():
            self.assertLessEqual(n, few[key] + 4, key)
