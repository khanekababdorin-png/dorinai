"""T-093c part D (owner, D-111): the Sepidz sales files — INVENTED files only, built here with the standard library."""
import io
import re
import shutil
import tempfile
import zipfile
from datetime import date, timedelta
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

from django.apps import apps as django_apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from apps.accounts.models import Role, User
from apps.branch.services import BusinessError
from apps.branch.tests import PW
from apps.core import disk, jalali
from apps.core.models import AuditLog, Location
from apps.salesfiles import analysis, sepidz, services
from apps.salesfiles.models import Kind, Layout, SalesDraft, SalesFile, SalesRow

BRANCHES = ("shahin", "shahrara", "fatemi")
INV_HEAD = ["کد کالا", "شماره فاکتور", "شماره روزانه", "عنوان کالا", "عنوان گروه کالا", "مخلفات/توضیحات", "قیمت واحد",
            "تعداد", "جمع کالا", "تخفیف", "سرویس", "مالیات", "جمع کل"]
ITEM_HEAD = ["کد", "کالا", "قیمت پیشفرض", "جمع کالا", "تعداد کالا", "جمع سرویس", "جمع مالیات", "جمع تخفیف",
             "اعتبار مصرفی باشگاه", "جمع کل"]
D5 = jalali.parse("1405/10/05")


def _ref(i):
    return chr(65 + i)


def book(rows, *, shared=False, extra=None, sheet_xml=None):
    """A minimal .xlsx: numbers as numbers, texts as inline or shared strings."""
    strings, out = [], []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, v in enumerate(row):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                cells.append(f'<c r="{_ref(c)}{r}"><v>{v}</v></c>')
            elif shared:
                strings.append(v)
                cells.append(f'<c r="{_ref(c)}{r}" t="s"><v>{len(strings) - 1}</v></c>')
            else:
                cells.append(f'<c r="{_ref(c)}{r}" t="inlineStr"><is><t>{escape(v)}</t></is></c>')
        out.append(f'<row r="{r}">{"".join(cells)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="http://x/r"><sheets><sheet name="S" sheetId="1" r:id="rId1"/>'
                                      '</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                                                 '</Relationships>')
        if shared:
            z.writestr("xl/sharedStrings.xml", f'<sst {ns}>{"".join(f"<si><t>{escape(s)}</t></si>" for s in strings)}</sst>')
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml or f'<worksheet {ns}><sheetData>{"".join(out)}</sheetData></worksheet>')
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return buf.getvalue()


def inv(code, no, name, price, qty, *, discount=0, service=0, tax=0, note=""):
    amount = price * qty
    return [code, no, no, name, "گروه آزمون", note, price, qty, amount, discount, service, tax, amount - discount + service + tax]


def invoice_book(*rows, **kw):
    return book([INV_HEAD, *rows], **kw)


def items_book(*rows, **kw):
    return book([ITEM_HEAD, *[[c, n, p, p * q, q, 0, 0, 0, 0, p * q] for c, n, p, q in rows]], **kw)


def up(data, name="fatemi-1405-10-05.xlsx"):
    return SimpleUploadedFile(name, data)


def _tehran(jdate, hh, mm):
    """T-105: an aware moment in Asia/Tehran (to stand the clock on an upload time)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.combine(jalali.parse(jdate), datetime.min.time()).replace(hour=hh, minute=mm, tzinfo=ZoneInfo("Asia/Tehran"))


BASIC = [inv(101, 1, "کالای یک", 1_000_000, 2), inv(102, 1, "کالای دو", 500_000, 1, tax=50_000),
         inv(101, 2, "کالای یک", 1_200_000, 1), inv(900, 3, "غذای پرسنل آزمون", 0, 3)]
BASIC_TOTAL = 2_000_000 + 550_000 + 1_200_000


class Base(TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="dorin-sales-")
        self.addCleanup(shutil.rmtree, self.root, True)
        s = override_settings(MEDIA_ROOT=self.root)
        s.enable()
        self.addCleanup(s.disable)
        mk = User.objects.create_user
        self.owner = mk("s_owner", password=PW, role=Role.OWNER)
        self.partner = mk("s_partner", password=PW, role=Role.PARTNER)
        self.cm = mk("s_central", password=PW, role=Role.CENTRAL_MANAGER)
        self.acct = mk("s_acct", password=PW, role=Role.ACCOUNTANT)
        self.locs = {c: Location.objects.get(code=c) for c in BRANCHES}
        self.mgr = {c: mk(f"s_{c}", password=PW, role=Role.BRANCH_MANAGER, location=l) for c, l in self.locs.items()}

    def login(self, user):
        self.client.logout()
        self.assertEqual(self.client.post("/accounts/login/", {"username": user.username, "password": PW}).status_code, 302)

    def req(self, user):
        return type("R", (), {"user": user, "META": {}})()

    def save(self, code, data, day, kind=Kind.DAY, user=None):
        user = user or self.owner
        with self.captureOnCommitCallbacks(execute=True):
            d = services.add_draft(self.req(user), location=self.locs[code], f=up(data))
            return services.confirm(self.req(user), location=self.locs[code], choices=[(d.pk, kind, day)])[0]

    def stored(self):
        return sorted(p.relative_to(self.root).as_posix() for p in Path(self.root).rglob("*") if p.is_file())


class ReaderTests(TestCase):
    def parse(self, data):
        return sepidz.parse(io.BytesIO(data))

    def test_invoice_layout(self):
        for shared in (False, True):
            p = self.parse(invoice_book(*BASIC, shared=shared))
            self.assertEqual((p.layout, len(p.rows), p.invoice_count, p.total), (Layout.INVOICE, 4, 3, BASIC_TOTAL))
            r = p.rows[1]
            self.assertEqual((r["code"], r["invoice_no"], r["unit_price"], r["tax"], r["total"]), ("102", "1", 500_000, 50_000, 550_000))
            self.assertEqual([r["is_free"] for r in p.rows], [False, False, False, True])

    def test_invoice_layout_with_the_titles_of_the_real_export(self):
        real = {"مخلفات/توضیحات": "مخلفات / توضیحات", "تخفیف": "جمع تخفیف", "سرویس": "جمع سرویس", "مالیات": "جمع مالیات"}
        p = self.parse(book([[real.get(h, h) for h in INV_HEAD], *BASIC]))
        self.assertEqual((p.layout, p.total, sum(r["tax"] for r in p.rows)), (Layout.INVOICE, BASIC_TOTAL, 50_000))

    def test_items_layout(self):
        p = self.parse(items_book(("7", "کالای هفت", 300_000, 4), ("8", "پرسنل", 0, 2)))
        self.assertEqual((p.layout, len(p.rows), p.invoice_count, p.total), (Layout.ITEMS, 2, None, 1_200_000))

    def test_header_found_by_text_in_any_order_and_spelling(self):
        head = [h.replace("ی", "ي").replace("ک", "ك").replace(" ", "‌") for h in reversed(INV_HEAD)]
        p = self.parse(book([["گزارش فروش"], [], head, list(reversed(BASIC[0]))]))
        self.assertEqual((p.rows[0]["code"], p.total), ("101", 2_000_000))

    def test_numbers_as_text(self):
        row = ["۱۰۱", "۵", "۵", "کالا", "", "", "۱٬۰۰۰٬۰۰۰", "1.5", "1,500,000", "", None, "0", "1500000.4"]
        r = self.parse(book([INV_HEAD, row])).rows[0]
        self.assertEqual((r["code"], r["invoice_no"], str(r["quantity"]), r["amount"], r["service"], r["total"]),
                         ("101", "5", "1.500", 1_500_000, 0, 1_500_000))

    def test_wrong_and_damaged_files_have_a_clear_message(self):
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        good = invoice_book(*BASIC)
        bomb = f'<!DOCTYPE x [<!ENTITY a "aaaa">]><worksheet {ns}><sheetData/></worksheet>'
        for data, text in ((b"PK\x03\x04 broken", "خوانده نشد"), (good[:len(good) // 2], "خوانده نشد"),
                           (b"", "خوانده نشد"), (book([["الف", "ب"], [1, 2]]), "سپیدز"),
                           (book([INV_HEAD[:-1], BASIC[0][:-1]]), "سپیدز"), (book([INV_HEAD]), "هیچ ردیف"),
                           (invoice_book(sheet_xml=bomb), "خوانده نشد"),
                           (book([INV_HEAD, [None, *BASIC[0][1:]]]), "کد کالا خالی"),
                           (book([INV_HEAD, [*BASIC[0][:7], "دو", *BASIC[0][8:]]]), "عدد نیست"),
                           (book([INV_HEAD, [*BASIC[0][:12], "NaN"]]), "عدد نیست")):
            with self.assertRaises(BusinessError) as cm:
                self.parse(data)
            self.assertIn(text, str(cm.exception))

    def test_an_empty_amount_is_refused_never_read_as_zero(self):
        for col in ("جمع کالا", "جمع کل"):
            row = inv(101, 1, "کالا", 1000, 2)
            row[INV_HEAD.index(col)] = None
            with self.assertRaisesMessage(BusinessError, f"«{col}» خالی است"):
                self.parse(invoice_book(row))
        row = inv(101, 1, "کالا", 1000, 2)
        row[INV_HEAD.index("تخفیف")] = None
        self.assertEqual(self.parse(invoice_book(row)).total, 2000)

    def test_unpacked_size_is_limited(self):
        with mock.patch("apps.salesfiles.xlsx.MAX_XML", 5000), self.assertRaises(BusinessError):
            self.parse(invoice_book(*[inv(1, i, "x" * 50, 1000, 1) for i in range(500)]))

    def test_date_from_the_file_name(self):
        day, month = (Kind.DAY, D5), (Kind.MONTH, jalali.parse("1405/08/01"))
        for name, want in (("fatemi-1405-10-05.xlsx", day), ("fatemi-1405-08.xlsx", month), ("fatemi-1405-10-05 (1).xlsx", day),
                           ("۱۴۰۵-۱۰-۰۵.xlsx", day), ("14051005.xlsx", day), ("fatemi 1405_10_05.xlsx", day),
                           ("14051005 - 1405_10_06 18_22.xlsx", day),       # the time of the export is not the night
                           ("InvoiceSalesItem - 1405_10_06 19_08.xlsx", (None, None)),
                           ("فروش.xlsx", (None, None)), ("fatemi-1405-13-05.xlsx", (None, None))):
            self.assertEqual(sepidz.guess_period(name), want, name)


class UploadTests(Base):
    def url(self, code, tail=""):
        return f"/branch/{code}/sales-files/{tail}"

    def test_whole_flow_for_every_branch(self):
        """T-105: no check page and no date field — the files are saved at once with the date the app found."""
        for code in BRANCHES:
            self.login(self.mgr[code])
            with self.captureOnCommitCallbacks(execute=True):
                r = self.client.post(self.url(code), {"files": [up(invoice_book(*BASIC), f"{code}-1405-10-04.xlsx"),
                                                                up(items_book(("7", "کالا", 1000, 4)), f"{code}-1405-08.xlsx")]})
            self.assertRedirects(r, self.url(code), fetch_redirect_response=False)
            files = SalesFile.objects.filter(location=self.locs[code])
            self.assertEqual({f.file.name for f in files}, {f"sales/{code}/1405-10-04.xlsx", f"sales/{code}/1405-08.xlsx"})
            self.assertFalse(files.filter(held=True).exists())
            self.assertEqual({(f.kind, f.period_start) for f in files},
                             {("day", jalali.parse("1405/10/04")), ("month", jalali.parse("1405/08/01"))})
            self.assertEqual(files.get(kind="day").rows.count(), 4)
            s = files.get(kind="day")
            self.assertIn("۳٬۷۵۰٬۰۰۰", self.client.get(self.url(code, f"{s.pk}/")).content.decode())
            r = self.client.get(self.url(code, f"{s.pk}/download/"))
            self.assertEqual(b"".join(r.streaming_content)[:2], b"PK")
        self.assertFalse(SalesDraft.objects.exists())
        self.assertEqual({p.split("/")[0] for p in self.stored()}, {"sales"})                   # no temporary file left
        self.assertEqual(AuditLog.objects.filter(action="sales.upload").count(), 6)

    def test_the_branch_is_the_users_never_the_file_names(self):
        self.login(self.mgr["shahin"])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url("shahin"), {"files": [up(invoice_book(*BASIC), "fatemi-1405-10-04.xlsx")]})
        self.assertEqual(SalesFile.objects.get().location, self.locs["shahin"])

    def test_same_night_again_replaces_and_is_never_counted_twice(self):
        """T-105: a corrected re-upload of the same night (same working day of upload) replaces it, as before."""
        first = self.save("fatemi", invoice_book(*BASIC), D5)
        self.login(self.mgr["fatemi"])
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(self.url("fatemi"), {"files": [up(items_book(("7", "کالا", 1000, 4)), "fatemi 1405-10-05.xlsx")]})
        self.assertEqual(r.status_code, 302)
        live = SalesFile.objects.get(is_live=True)
        first.refresh_from_db()
        self.assertEqual((first.is_live, first.replaced_by, first.rows.count()), (False, live, 4))      # kept, not counted
        self.assertEqual(sum(r.total for r in services.night_rows(self.locs["fatemi"], D5, D5)), 4000)
        self.assertEqual((live.file.name, first.file.name), ("sales/fatemi/1405-10-05.xlsx", f"sales/fatemi/old/1405-10-05_f{first.pk}.xlsx"))
        self.assertEqual(len([p for p in self.stored()]), 2)                                    # both originals stay
        with self.assertRaises(IntegrityError), transaction.atomic():
            SalesFile.objects.filter(pk=first.pk).update(is_live=True)

    def test_the_same_file_again_is_never_stored_twice(self):
        """T-105: the same content again is a duplicate (no second record, no second stock deduction)."""
        data = invoice_book(*BASIC)
        first = self.save("fatemi", data, D5)
        self.login(self.mgr["fatemi"])
        r = self.client.post(self.url("fatemi"), {"files": [up(data, "fatemi-1405-10-04.xlsx")]}, follow=True)
        self.assertContains(r, "قبلاً ثبت شده بود")
        self.assertEqual(list(SalesFile.objects.all()), [first])
        self.assertFalse(SalesDraft.objects.exists())
        self.login(self.mgr["shahin"])                                       # another branch: its own file
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url("shahin"), {"files": [up(data, "shahin-1405-10-04.xlsx")]})
        self.assertEqual(SalesFile.objects.filter(location=self.locs["shahin"]).count(), 1)

    def test_bad_files_change_nothing(self):
        self.login(self.mgr["shahin"])
        for f in (up(b"PK\x03\x04 x"), up(b"hello"), up(b"%PDF-1.7 x", "a.xls"), up(b"MZ", "a.exe"),       # T-107c: the content decides
                  up(b"", "a.xlsx"), up(book([["x"]]))):
            r = self.client.post(self.url("shahin"), {"files": [f]})
            self.assertEqual(r.status_code, 200, f.name)
            self.assertContains(r, "msg--error")
        self.assertContains(self.client.post(self.url("shahin"), {}), "فایلی انتخاب نشده است")
        with override_settings(UPLOAD_MAX_MB=0):
            self.assertContains(self.client.post(self.url("shahin"), {"files": [up(invoice_book(*BASIC))]}), "حجم فایل")
        self.assertFalse(SalesDraft.objects.exists() or SalesFile.objects.exists() or self.stored())

    def test_bad_dates_and_two_files_of_one_night_save_nothing(self):
        r, loc = self.req(self.owner), self.locs["shahin"]
        a, b = (services.add_draft(r, location=loc, f=up(invoice_book(*BASIC))) for _ in range(2))
        tomorrow = date.today() + timedelta(days=2)
        for choices in ([(a.pk, "day", None)], [(a.pk, "x", D5)], [(a.pk, "day", tomorrow)], [],
                        [(a.pk, "day", D5), (b.pk, "day", D5)], [(a.pk, "day", D5), (99999, "day", D5 - timedelta(days=1))],
                        [(a.pk, "month", D5), (b.pk, "month", D5 - timedelta(days=2))]):
            with self.assertRaises(BusinessError):
                services.confirm(r, location=loc, choices=choices)
        self.assertFalse(SalesFile.objects.exists() or SalesRow.objects.exists())
        self.assertEqual({p.split("/")[0] for p in self.stored()}, {"sales-draft"})
        services.drop_draft(a)
        SalesDraft.objects.update(created_at=b.created_at - timedelta(days=3))
        services.drop_old_drafts()
        self.assertEqual(self.stored(), [])

    def test_void_keeps_the_file_and_stops_counting(self):
        s = self.save("shahrara", invoice_book(*BASIC), D5)
        self.login(self.mgr["shahrara"])
        self.assertEqual(self.client.post(self.url("shahrara", f"{s.pk}/void/"), {"reason": ""}).status_code, 200)
        self.client.post(self.url("shahrara", f"{s.pk}/void/"), {"reason": "شب اشتباه"})
        s.refresh_from_db()
        self.assertEqual((s.is_live, s.void_reason, s.rows.count()), (False, "شب اشتباه", 4))
        self.assertFalse(services.night_rows(self.locs["shahrara"], D5, D5).exists())
        self.assertEqual(len(self.stored()), 1)

    def test_missing_nights_reminder(self):
        loc, today = self.locs["fatemi"], jalali.parse("1405/10/06")
        self.assertEqual(services.START, jalali.parse("1405/10/01"))
        self.assertEqual(len(services.missing_nights(loc, today)), 5)
        self.save("fatemi", invoice_book(*BASIC), jalali.parse("1405/10/02"))
        self.save("fatemi", invoice_book(*BASIC), jalali.parse("1405/10/02"), kind=Kind.MONTH)      # a month fills no night
        self.assertEqual([jalali.to_jalali(d)[2] for d in services.missing_nights(loc, today)], [5, 4, 3, 1])
        self.assertEqual(services.missing_nights(loc, jalali.parse("1405/10/01")), [])
        self.login(self.mgr["fatemi"])
        page = self.client.get("/", follow=True).content.decode()
        self.assertIn('href="/branch/fatemi/sales-files/"', page)
        self.assertNotIn("/sales-analysis/", page)


class AccessTests(Base):
    def test_every_role_by_direct_address(self):
        s = {c: self.save(c, invoice_book(*BASIC), D5) for c in BRANCHES}
        people = [self.owner, self.partner, self.cm, self.acct, *self.mgr.values()]
        for u in people:
            self.login(u)
            boss = u in (self.owner, self.partner)
            r = self.client.get("/sales-analysis/")
            self.assertEqual(r.status_code == 200, boss, u.username)
            self.assertIn(r.status_code, (200, 403, 404))
            for code in BRANCHES:
                sees = boss or u == self.mgr[code]
                writes = u == self.owner or u == self.mgr[code]
                base = f"/branch/{code}/sales-files/"
                for url in (base, f"{base}{s[code].pk}/", f"{base}{s[code].pk}/download/"):
                    r = self.client.get(url)
                    self.assertEqual(r.status_code == 200, sees, (u.username, url))
                    if sees and url.endswith("download/"):
                        r.close()
                n = SalesFile.objects.count()
                self.k = getattr(self, "k", 0) + 1                                  # T-105: new content every time
                with self.captureOnCommitCallbacks(execute=True):
                    r = self.client.post(base, {"files": [up(invoice_book(inv(1, 1, "x", 10, self.k)), "sales.xlsx")]})
                self.assertEqual(SalesFile.objects.count() - n, 1 if writes else 0, (u.username, code))
                if not writes:
                    self.assertIn(r.status_code, (403, 404))
                    self.assertIn(self.client.post(f"{base}{s[code].pk}/void/", {"reason": "x"}).status_code, (403, 404))
                    with self.assertRaises(BusinessError):
                        services.add_draft(self.req(u), location=self.locs[code], f=up(invoice_book(*BASIC)))
                    with self.assertRaises(BusinessError):
                        services.void(self.req(u), s[code], "x")
                other = next(c for c in BRANCHES if c != code)                       # a file of another branch by its number
                self.assertIn(self.client.get(f"{base}{s[other].pk}/").status_code, (403, 404))
        self.assertEqual(SalesFile.objects.filter(pk__in=[f.pk for f in s.values()], is_live=True).count(), 3)
        self.client.logout()
        self.assertEqual(self.client.get("/sales-analysis/").status_code, 302)

    def test_menus(self):
        self.login(self.mgr["shahin"])
        self.assertContains(self.client.get("/branch/shahin/more/"), "/branch/shahin/sales-files/")
        self.login(self.owner)
        self.assertContains(self.client.get("/owner/more/"), "/sales-analysis/")
        for u in (self.owner, self.partner):
            self.login(u)
            self.assertContains(self.client.get("/", follow=True), "/sales-analysis/")


class AnalysisTests(Base):
    def build(self, period, day=D5):
        return analysis.build([self.locs[c] for c in BRANCHES], period, day, jalali.parse("1405/10/20"))

    def of(self, data, code):
        return next(b for b in data["branches"] if b.location.code == code)

    def test_day_numbers(self):
        self.save("fatemi", invoice_book(*BASIC), D5)
        self.save("shahin", items_book((101, "نام دیگر کالای یک", 1_000_000, 10)), D5)
        d = self.build("day")
        f, s, m = self.of(d, "fatemi"), self.of(d, "shahin"), self.of(d, "shahrara")
        self.assertEqual((f.total, f.invoices, f.average), (BASIC_TOTAL, 2, BASIC_TOTAL // 2))   # the staff invoice is no sale
        self.assertEqual((s.total, s.invoices, s.average), (10_000_000, None, None))             # no invoices in this layout
        self.assertEqual((m.total, m.invoices), (None, None))                                    # no file: never zero
        one = d["best"][0]
        self.assertEqual((one.code, one.quantity), ("101", 13))                  # by code; two prices of one night added up
        self.assertEqual([c[1] for c in one.cells if c[0].location.code == "fatemi"], [3])
        self.assertEqual([c[1] for c in one.cells if c[0].location.code == "shahrara"], [None])
        self.assertEqual([i.code for i in d["free"]], ["900"])
        self.assertNotIn("900", [i.code for i in d["all_items"]])

    def test_month_file_is_never_added_to_the_night_files(self):
        self.save("fatemi", invoice_book(inv(1, 1, "الف", 1000, 1)), D5)
        self.save("fatemi", invoice_book(inv(1, 1, "الف", 1000, 50)), D5, kind=Kind.MONTH)
        self.save("shahin", invoice_book(inv(1, 1, "الف", 1000, 2)), D5)
        month, week, day = (self.build(p) for p in ("month", "week", "day"))
        self.assertEqual([self.of(x, "fatemi").total for x in (month, week, day)], [50_000, 1000, 1000])
        self.assertEqual((self.of(month, "fatemi").from_month, self.of(month, "shahin").total), (True, 2000))
        self.assertEqual(self.of(month, "shahin").nights, 1)
        self.assertEqual(self.build("day", D5 - timedelta(days=1))["has_data"], False)

    def test_a_file_of_tonight_never_hides_a_missing_night(self):
        today = date.today()
        self.save("fatemi", invoice_book(*BASIC), today)
        first = analysis.bounds("month", today)[0]
        b = self.of(analysis.build(list(self.locs.values()), "month", today, today), "fatemi")
        self.assertEqual((b.nights, b.missing), (1, (today - first).days))

    def test_week_is_saturday_to_friday_and_month_is_jalali(self):
        first, last = analysis.bounds("week", D5)
        self.assertEqual((first.weekday(), last.weekday(), (last - first).days), (5, 4, 6))
        self.assertTrue(first <= D5 <= last)
        first, last = analysis.bounds("month", D5)
        self.assertEqual((jalali.to_jalali(first), jalali.to_jalali(last)), ((1405, 10, 1), (1405, 10, 30)))

    def test_bought_together(self):
        rows = [r for n in range(1, 5) for r in (inv(1, n, "الف", 1000, 1), inv(2, n, "ب", 1000, 1))]
        self.save("fatemi", invoice_book(*rows, inv(1, 9, "الف", 1000, 1), inv(3, 9, "پ", 1000, 1)), D5)
        self.assertEqual(self.build("day")["pairs"], [("الف", "ب", 4)])

    def test_sudden_change_only_with_enough_history(self):
        end = D5
        for i in range(12):
            self.save("fatemi", invoice_book(inv(1, 1, "الف", 1000, 4)), end - timedelta(days=i))
        t = next(t for t in analysis.trend([self.locs["fatemi"]], end))
        self.assertFalse(t.enough)
        for i in range(12, 25):
            self.save("fatemi", invoice_book(inv(1, 1, "الف", 1000, 4), inv(2, 1, "ب", 1000, 10)), end - timedelta(days=i))
        for i in range(7):
            self.save("fatemi", invoice_book(inv(1, 1, "الف", 1000, 40)), end - timedelta(days=i))
        t = analysis.trend([self.locs["fatemi"]], end)[0]
        self.assertTrue(t.enough)
        self.assertEqual([x[0] for x in t.rises], ["الف"])
        self.assertEqual([x[0] for x in t.falls], ["ب"])

    def test_page(self):
        self.save("fatemi", invoice_book(*BASIC), D5)
        self.login(self.partner)
        for period in ("day", "week", "month", "zzz"):
            page = self.client.get(f"/sales-analysis/?period={period}&date=1405/10/05").content.decode()
            for text in ("کالای یک", "داده ثبت نشده", "پرفروش‌ترین‌ها", "key--b2"):
                self.assertIn(text, page)
            self.assertNotIn(" style=", page.split("<main", 1)[1])                  # the page allows no inline style
        self.assertEqual(self.client.get("/sales-analysis/?date=bad").status_code, 200)


class SeparationTests(Base):
    def test_nothing_else_changes_and_nobody_else_reads(self):
        """Item 11: a sales file touches only its own three tables and the audit log."""
        mine = {"salesfiles.SalesFile", "salesfiles.SalesRow", "salesfiles.SalesDraft", "core.AuditLog"}
        count = lambda: {m._meta.label: list(m.objects.order_by("pk").values()) for m in django_apps.get_models()
                         if m._meta.label not in mine and m._meta.app_label not in ("sessions", "contenttypes", "auth")}
        before = count()
        for code in BRANCHES:
            self.save(code, invoice_book(*BASIC), D5)
            self.save(code, invoice_book(*BASIC), D5, kind=Kind.MONTH)
            self.save(code, items_book((1, "x", 5, 5)), D5)
        self.assertEqual(count(), before)
        root = Path(services.__file__).resolve().parents[1]
        # only the count of the missing nights, and (T-093f) the box of the open day in «گزارش صندوق» — display only,
        # the cash figures: T-107c, see "branch/cash.py" below
        # T-094 (owner): the warehouse reads the night QUANTITIES (night_rows) and the dish codes (codes_seen), never an amount
        allowed = {"home/services.py", "branch/views.py", "warehouse/use.py", "warehouse/dishes.py",
                   "core/links_registry.py",     # T-101 (D-119): only NAMES the models (LIVE / SYNC / FIXED), reads nothing
                   "branch/cash.py",             # T-107c (D-128): the total of a night file as «کل فیش» when none is typed
                   "branch/services.py"}         # T-105 (D-121): asks the sales files to check their date again (read only)
        for p in root.rglob("*.py"):
            rel = p.relative_to(root).as_posix()
            if rel.startswith("salesfiles/") or "tests" in rel:
                continue
            if "salesfiles" in p.read_text(encoding="utf-8"):
                self.assertIn(rel, allowed)
        for p in (root / "salesfiles").glob("*.py"):
            text = p.read_text(encoding="utf-8")
            if p.name == "tests.py":
                continue
            for app in ("finance", "central", "parties", "warehouse", "loans", "personnel"):
                self.assertNotIn(f"apps.{app}", text, p.name)


class DiskLineTests(Base):
    def test_line_only_for_the_owner_with_a_warning_when_low(self):
        usage = shutil._ntuple_diskusage
        for free, low in ((40, False), (3, True), (7, True)):
            with mock.patch("apps.core.disk.shutil.disk_usage", return_value=usage(100 * disk.GB, 0, free * disk.GB)):
                self.login(self.owner)
                page = self.client.get("/owner/").content.decode()
                self.assertIn("فضای آزاد سرور", page)
                self.assertEqual("diskline--low" in page, low)
                for u in (self.partner, self.mgr["shahin"]):
                    self.login(u)
                    self.assertNotIn("فضای آزاد سرور", self.client.get("/", follow=True).content.decode())
        with mock.patch("apps.core.disk.shutil.disk_usage", side_effect=OSError):
            self.assertIsNone(disk.free_space())


# ------------------------------------------------------------------ T-093f: the box in «گزارش صندوق», tidy storage, backup
D4 = jalali.parse("1405/10/04")
BOX = {"HTTP_X_DORIN_BOX": "1"}


class DayBoxTests(Base):
    def cash(self, code, day=D4):
        return self.client.get(f"/branch/{code}/cash/?date={jalali.format_input(day)}").content.decode()

    def post(self, code, data, name="sales.xlsx", day=D4, box=True, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(f"/branch/{code}/sales-files/day/",
                                    {"date": jalali.format_input(day), "file": up(data, name), **extra}, **(BOX if box else {}))

    def decide(self, code, draft, to, day=D4, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(f"/branch/{code}/sales-files/day/{draft.pk}/",
                                    {"date": jalali.format_input(day), "to": to, **extra}, **BOX)

    def test_box_under_the_charcoal_for_every_role_and_branch(self):
        for code in BRANCHES:
            for u, upload in ((self.mgr[code], True), (self.owner, True), (self.partner, False)):
                self.login(u)
                page = self.cash(code)
                self.assertIn('id="sales-day"', page, u.username)
                self.assertLess(page.index("data-charcoal"), page.index('id="sales-day"'))
                self.assertIn("فایل فروش این روز ثبت نشده است", page)
                self.assertEqual("data-sfd-file" in page, upload, u.username)
                self.assertEqual('id="sfd-form"' in page, upload, u.username)
            self.login(self.acct)                                   # the accountant never sees sales files
            self.assertNotIn('id="sales-day"', self.cash(code))

    def test_box_controls_are_outside_the_cash_form_so_typed_numbers_stay(self):
        self.login(self.mgr["fatemi"])
        page = self.cash("fatemi")
        cash_form = page.index('action="/branch/fatemi/cash/save/"') if 'action="/branch/fatemi/cash/save/"' in page else None
        self.assertIsNotNone(cash_form)
        close = page.index("</form>", cash_form)
        self.assertLess(close, page.index('<form id="sfd-form"'))                  # the box's own form is not nested
        self.assertRegex(page, r'<input type="file" form="sfd-form" name="file"[^>]*data-no-dirty')
        js = (Path(services.__file__).resolve().parents[2] / "static/js/app.js").read_text(encoding="utf-8")
        self.assertIn('setRequestHeader("X-Dorin-Box", "1")', js)   # sent by the script: only the box is replaced
        self.assertIn("data-no-dirty", js)

    def test_upload_from_the_box_finds_the_date_itself_in_every_branch(self):
        """T-105: the export moment in the name is the evidence (19:08 on 10/05 → night 10/05), not the open page day."""
        for code in BRANCHES:
            self.login(self.mgr[code])
            r = self.post(code, invoice_book(*BASIC), name="InvoiceSalesItem - 1405_10_05 19_08.xlsx")  # export time only
            self.assertContains(r, "ثبت شد برای شب")                    # T-107c: says which night
            self.assertNotContains(r, "msg--warning")
            first = SalesFile.objects.get(location=self.locs[code], is_live=True)
            self.assertEqual((first.kind, first.period_start, first.file.name, first.held),
                             (Kind.DAY, D5, f"sales/{code}/1405-10-05.xlsx", False))
            self.assertIn("InvoiceSalesItem", self.cash(code, D5))
        self.assertFalse(SalesDraft.objects.exists())

    def test_a_night_taken_by_other_sales_is_never_replaced_silently(self):
        old = self.save("shahin", invoice_book(*BASIC), D4)
        self.login(self.mgr["shahin"])
        with mock.patch("django.utils.timezone.now", return_value=_tehran("1405/10/04", 23, 50)):
            r = self.post("shahin", items_book(("7", "کالا", 1000, 4)))             # uploaded that night, other sales
        self.assertContains(r, "رسید؛ مالک تاریخ آن را تأیید می‌کند")                  # T-107c: said honestly, no question
        self.assertEqual(SalesFile.objects.get(is_live=True, held=False), old)
        new = SalesFile.objects.get(held=True)
        self.assertEqual((new.period_start, new.file.name), (D4, "sales/shahin/1405-10-04-2.xlsx"))
        self.assertFalse(services.night_rows(self.locs["shahin"], D4, D4).filter(file=new).exists())    # no stock effect
        self.assertEqual(services.owner_waiting(), [new])

    def test_a_date_in_the_name_is_used_without_a_question(self):
        self.login(self.mgr["shahrara"])
        r = self.post("shahrara", invoice_book(*BASIC), name="shahrara-1405-10-03.xlsx")
        self.assertNotContains(r, "نام فایل تاریخ")
        self.assertContains(r, "msg--error", count=0)
        self.assertEqual(SalesFile.objects.get().period_start, jalali.parse("1405/10/03"))
        self.assertContains(r, "فایل فروش این روز ثبت نشده است")                    # the open day (10/04) still has none
        self.post("shahrara", invoice_book(inv(1, 1, "x", 10, 2)), name="fatemi-1405-10-04.xlsx")   # another branch named
        self.assertEqual(SalesFile.objects.get(period_start=D4).location, self.locs["shahrara"])

    def test_without_a_script_the_post_comes_back_to_the_same_day(self):
        self.login(self.owner)
        r = self.post("fatemi", invoice_book(*BASIC), box=False, show_col="2")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/branch/fatemi/cash/?date="))
        self.assertTrue(r["Location"].endswith("&col=2#sales-day"))
        self.assertNotIn("&sd=", r["Location"])

    def test_bad_file_and_future_day(self):
        self.login(self.mgr["fatemi"])
        self.assertContains(self.post("fatemi", b"hello"), "msg--error")
        self.assertContains(self.post("fatemi", b"%PDF-1.7 x", name="a.xlsx"), "PDF")          # T-107c: by content
        future = date.today() + timedelta(days=3)
        self.login(self.owner)
        self.assertNotIn("data-sfd-file", self.cash("fatemi", future))
        self.assertFalse(SalesFile.objects.exists() or SalesDraft.objects.exists())
        self.post("fatemi", invoice_book(*BASIC), name="fatemi-1406-01-01.xlsx")     # a future date in a name: never future
        self.assertLessEqual(SalesFile.objects.get().period_start, date.today())

    def test_another_branch_and_other_roles_are_refused_by_direct_address(self):
        s = self.save("fatemi", invoice_book(*BASIC), D4)
        d = services.add_draft(self.req(self.owner), location=self.locs["fatemi"], f=up(invoice_book(*BASIC)))
        for u, status in ((self.mgr["shahin"], 404), (self.mgr["shahrara"], 404), (self.partner, 404), (self.cm, 404),
                          (self.acct, 403)):
            self.login(u)
            self.assertEqual(self.post("fatemi", invoice_book(*BASIC)).status_code, status, u.username)
            self.assertEqual(self.decide("fatemi", d, "day").status_code, status, u.username)
            if u in (self.mgr["shahin"], self.mgr["shahrara"], self.cm):
                self.assertEqual(self.client.get(f"/branch/fatemi/sales-files/{s.pk}/download/").status_code, 404)
                self.assertEqual(self.client.get(f"/branch/fatemi/cash/").status_code, 404)
        self.login(self.mgr["shahin"])                              # a manager cannot use the owner's draft of fatemi
        self.assertEqual(self.decide("shahin", d, "day").status_code, 404)
        self.assertEqual(SalesFile.objects.count(), 1)
        self.assertTrue(SalesDraft.objects.filter(pk=d.pk).exists())

    def test_a_day_without_a_report_and_older_days_never_read_the_sales_file(self):
        """(Superseded 1405/10/10, T-107c / D-128: «cash figures never read the sales file» — «کل فیش» may come from it, only
        for days from the day of the update: apps.branch.tests_t107c.)"""
        from apps.branch import cash
        from apps.branch.models import CashClosing
        loc = self.locs["fatemi"]
        before = [(r.key, [c.value for c in r.cells]) for r in cash.cash_grid(loc, D4).rows]
        n = CashClosing.objects.count()
        self.login(self.mgr["fatemi"])
        self.post("fatemi", invoice_book(*BASIC))
        self.assertTrue(SalesFile.objects.exists())
        self.assertEqual([(r.key, [c.value for c in r.cells]) for r in cash.cash_grid(loc, D4).rows], before)
        self.assertEqual(CashClosing.objects.count(), n)


class StorageTests(Base):
    def test_folder_and_file_names(self):
        """T-105 (replaces the T-093f month folders): sales/<branch>/<Jalali date>.xlsx."""
        from apps.salesfiles.models import sales_name
        far = jalali.parse("1405/01/09")
        for code in BRANCHES:
            self.assertEqual(sales_name(code, Kind.DAY, far), f"sales/{code}/1405-01-09.xlsx")
            self.assertEqual(sales_name(code, Kind.MONTH, far, 3), f"sales/{code}/1405-01-3.xlsx")
            m = self.save(code, items_book(("7", "کالا", 1000, 4)), jalali.parse("1405/08/20"), kind=Kind.MONTH)
            self.assertEqual(m.file.name, f"sales/{code}/1405-08.xlsx")
        voided = self.save("fatemi", invoice_book(*BASIC), D5)
        services.void(self.req(self.owner), voided, "شب اشتباه")
        voided.refresh_from_db()
        self.assertEqual(voided.file.name, f"sales/fatemi/old/1405-10-05_f{voided.pk}.xlsx")   # never a live name
        again = self.save("fatemi", invoice_book(*BASIC), D5)
        self.assertEqual(again.file.name, "sales/fatemi/1405-10-05.xlsx")
        rx = re.compile(r"^[A-Za-z0-9_\-/]+\.xlsx$")                              # the pull script's rule for names
        self.assertTrue(all(rx.match(p) for p in self.stored()))

    def test_tidy_command_rehearsal_then_move_never_deletes(self):
        from django.core.management import call_command
        s = self.save("shahin", invoice_book(*BASIC), D5)
        old = "sales/shahin/1405-10/shahin_1405-10-05.xlsx"                       # a name of the T-093f storage
        orig = "sales/shahin/2026/12/0123456789abcdef.xlsx"                       # the T-093c original T-093f left behind
        for p in (old, orig):
            Path(self.root, p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(Path(self.root, s.file.name), Path(self.root, p))
        Path(self.root, s.file.name).unlink()
        SalesFile.objects.filter(pk=s.pk).update(file=old)
        before = self.stored()
        out = io.StringIO()
        call_command("sales_files_tidy", stdout=out)
        self.assertIn("rehearsal", out.getvalue())
        self.assertIn(f"-> sales/shahin/1405-10-05.xlsx", out.getvalue())
        s.refresh_from_db()
        self.assertEqual((s.file.name, self.stored()), (old, before))
        data = Path(self.root, old).read_bytes()
        call_command("sales_files_tidy", "--apply", stdout=io.StringIO())
        s.refresh_from_db()
        self.assertEqual(s.file.name, "sales/shahin/1405-10-05.xlsx")
        self.assertEqual(self.stored(), sorted([s.file.name, "sales-old-names/shahin/2026/12/0123456789abcdef.xlsx"]))
        self.assertEqual(Path(self.root, s.file.name).read_bytes(), data)          # the bytes never change
        self.assertTrue(AuditLog.objects.filter(action="sales.tidy_name").exists())
        out = io.StringIO()
        call_command("sales_files_tidy", "--apply", stdout=out)
        self.assertIn("names: 0 file(s) to move; leftovers: 0", out.getvalue())

    def test_files_page_by_branch_and_month(self):
        self.save("fatemi", invoice_book(*BASIC), D5)
        self.save("fatemi", invoice_book(*BASIC), jalali.parse("1405/09/10"))
        self.save("shahin", invoice_book(*BASIC), D5)
        for u in (self.owner, self.partner):
            self.login(u)
            page = self.client.get("/branch/fatemi/sales-files/?m=1405-09").content.decode()
            self.assertIn('href="/branch/shahin/sales-files/?m=1405-09"', page)
            self.assertIn("۱۰ آذر ۱۴۰۵", page)
            self.assertNotIn("۵ دی ۱۴۰۵", page)
            self.assertIn("۵ دی ۱۴۰۵", self.client.get("/branch/fatemi/sales-files/").content.decode())
        self.login(self.mgr["fatemi"])
        page = self.client.get("/branch/fatemi/sales-files/").content.decode()
        self.assertNotIn("/branch/shahin/sales-files/", page)
        self.assertIn("فایل هر شب در «گزارش صندوق»", page)
        self.assertIn("#sales-day", page)                                           # a missing night opens its cash day


class BackupScriptTests(TestCase):
    """The nightly export sends every top file and only the RECENT sales files; --all-sales sends all; SALES.sha256 (the
    complete list) always goes. Runs the real script with GNU bash / find / tar (skipped where they are missing)."""
    ROOT = Path(__file__).resolve().parents[4]

    def bash(self):
        exe = shutil.which("bash")
        if not exe:
            self.skipTest("no bash")
        import subprocess
        try:
            ok = subprocess.run([exe, "-c", "find --version && tar --version"], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            self.skipTest("bash not usable")
        if ok.returncode or "GNU" not in ok.stdout:
            self.skipTest("no GNU find / tar")
        return exe

    def test_export_sends_only_recent_sales_files(self):
        import os
        import subprocess
        import tarfile
        import time
        exe = self.bash()
        tmp = Path(tempfile.mkdtemp(prefix="dorin-export-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        day = tmp / "nightly" / "2026-12-26"
        (day / "sales/shahin/1405-08").mkdir(parents=True)
        (day / "sales/fatemi/1405-10").mkdir(parents=True)
        for name in ("db.dump", "uploads.tar.gz", "SHA256SUMS", "SALES.sha256"):
            (day / name).write_bytes(b"x")
        old, new = day / "sales/shahin/1405-08/shahin_1405-08-01.xlsx", day / "sales/fatemi/1405-10/fatemi_1405-10-05.xlsx"
        old.write_bytes(b"old"), new.write_bytes(b"new")
        past = time.time() - 40 * 86400
        os.utime(old, (past, past))
        (tmp / "nightly/LATEST").write_text("2026-12-26\n")
        src = (self.ROOT / "scripts/server/dorin-backup-export.sh").read_text(encoding="utf-8")
        nightly = tmp.joinpath("nightly").as_posix()
        src = (src.replace("NIGHTLY=/opt/dorin/backups/nightly", f"NIGHTLY='{nightly}'")
               .replace("LOG=/var/log/dorin-backup.log", f"LOG='{tmp.as_posix()}/log'")
               .replace("[[ $EUID -eq 0 ]] ||", "true ||"))
        script = tmp / "export.sh"
        script.write_text(src, encoding="utf-8", newline="\n")

        def names(*args):
            r = subprocess.run([exe, script.as_posix(), *args], capture_output=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr.decode(errors="replace"))
            with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
                return sorted(m.name for m in t.getmembers() if m.isfile())

        top = [f"2026-12-26/{n}" for n in ("SALES.sha256", "SHA256SUMS", "db.dump", "uploads.tar.gz")]
        self.assertEqual(names(), sorted([*top, "2026-12-26/sales/fatemi/1405-10/fatemi_1405-10-05.xlsx"]))
        self.assertEqual(names("--all-sales"), sorted([*top, "2026-12-26/sales/fatemi/1405-10/fatemi_1405-10-05.xlsx",
                                                       "2026-12-26/sales/shahin/1405-08/shahin_1405-08-01.xlsx"]))
        r = subprocess.run([exe, script.as_posix(), "--other"], capture_output=True, timeout=60)
        self.assertNotEqual(r.returncode, 0)

    def test_pull_script_rules(self):
        """The Windows pull keeps a file that was not sent from its own copy, reports a missing one, never fails on it."""
        ps = (self.ROOT / "scripts/pull-server-backup.ps1").read_text(encoding="utf-8-sig")
        sync = (self.ROOT / "scripts/sales-sync.ps1").read_text(encoding="utf-8-sig")
        self.assertIn('. (Join-Path $PSScriptRoot "sales-sync.ps1")', ps)          # T-105: the logic moved there
        self.assertIn("elseif ($byHash.ContainsKey($want)", sync)                  # its own copy, also under an old name
        self.assertIn("SALES-MISSING.txt", ps)
        self.assertIn('"--all-sales"', ps)
        sh = (self.ROOT / "scripts/server/dorin-backup.sh").read_text(encoding="utf-8")
        self.assertIn('--exclude="$base/sales"', sh)                     # never twice: not inside uploads.tar.gz
        self.assertIn('cp -al -- "$SALES_STORE" "$WORK/sales"', sh)      # every night folder is complete on the server
